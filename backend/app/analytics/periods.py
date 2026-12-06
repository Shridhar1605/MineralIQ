"""Publication-date observations and explicit, completed-query comparisons."""
import calendar
import collections
import datetime as dt
import hashlib
import threading
from zoneinfo import ZoneInfo
from analytics.workspace import TAXONOMY,brief
from ingest.research import terms

MINERALS=[m['id'] for m in TAXONOMY['minerals']]
STAGES=[s['id'] for s in TAXONOMY['value_chain_stages']]


def publication_date(record):
    value=record.get('publication_date')
    try:return dt.date.fromisoformat(value) if isinstance(value,str) and len(value)==10 else None
    except ValueError:return None


def in_relevance(record,selection):
    value=record.get('relevance')
    return selection=='all' or value=='in_scope' or selection=='include_uncertain' and value=='uncertain'


def month_bounds(month):
    start=dt.date.fromisoformat(month+'-01')
    return start,start.replace(day=calendar.monthrange(start.year,start.month)[1])


def months_between(start,end):
    cursor=start.replace(day=1)
    while cursor<=end:
        yield cursor.isoformat()[:7]
        cursor=(cursor.replace(day=28)+dt.timedelta(days=4)).replace(day=1)


def evidence_record(r):
    return {**brief(r),'source_url':r.get('source_url'),'orgs':r.get('orgs',[]),
            'relevance':r.get('relevance'),'classifier_version':r.get('classifier_version')}


class PeriodAnalytics:
    def __init__(self,records,revision=0,checkpoints=(),classifier=None):
        self.records=records;self.revision=revision
        self.classifier=classifier or {'version':None,'status':'baseline','expert_validated':False}
        signatures={m:hashlib.sha256(' OR '.join('"'+t+'"' for t in ts).encode()).hexdigest()[:10] for m,ts in terms().items()}
        intervals=collections.defaultdict(list)
        for row in checkpoints:
            parts=row['partition_key'].rsplit(':',4)
            if len(parts)!=5:continue
            _,mineral,signature,start,end=parts
            if signatures.get(mineral)!=signature:continue
            try:start,end=dt.date.fromisoformat(start),dt.date.fromisoformat(end)
            except ValueError:continue
            if start<=end:intervals[mineral].append((start,end))
        self.intervals=intervals;self.cache=collections.OrderedDict();self.lock=threading.Lock()

    def research_period(self,start,end):
        complete=[];touched=False
        for mineral in MINERALS:
            cursor=start
            for lower,upper in sorted(self.intervals[mineral]):
                if upper<start or lower>end:continue
                touched=True
                if lower>cursor:break
                cursor=max(cursor,upper+dt.timedelta(days=1))
                if cursor>end:break
            if cursor>end:complete.append(mineral)
        return {'status':'complete' if len(complete)==len(MINERALS) else 'partial' if touched else 'unknown',
                'completed_minerals':complete,'required_minerals':MINERALS}

    def get(self,mode,start=None,end=None,mineral=None,stage=None,relevance='in_scope',limit=10,today=None):
        today=today or dt.datetime.now(ZoneInfo('Asia/Kolkata')).date()
        start=start or dt.date(2025,1,1);end=end or today
        if start>end:raise ValueError('Start date must not be after end date')
        if end>today:raise ValueError('End date must not be in the future')
        if (end.year-start.year)*12+end.month-start.month>=120:raise ValueError('Select at most 120 months')
        key=(mode,start,end,mineral,stage,relevance,limit,today)
        with self.lock:
            if key in self.cache:self.cache.move_to_end(key);return self.cache[key]
        result=self.compute(mode,start,end,mineral,stage,relevance,limit,today)
        with self.lock:
            self.cache[key]=result
            if len(self.cache)>64:self.cache.popitem(last=False)
        return result

    def compute(self,mode,start,end,mineral,stage,relevance,limit,today):
        months=list(months_between(start,end));dates={r['doc_id']:publication_date(r) for r in self.records}
        observed=[r for r in self.records if r.get('kind') in ('patent','publication') and dates[r['doc_id']] and start<=dates[r['doc_id']]<=end]
        series=[]
        for month in months:
            lower,upper=month_bounds(month);research=self.research_period(lower,upper)
            full=lower>=start and upper<=end and upper<today.replace(day=1)
            if not full:research={**research,'status':'partial'}
            rows=[r for r in observed if dates[r['doc_id']].isoformat().startswith(month)]
            has_patents=any(r['kind']=='patent' for r in rows)
            qualified=full and research['status']=='complete' and has_patents
            selected=[r for r in rows if in_relevance(r,relevance) and (not mineral or mineral in r.get('mineral_ids',[])) and (not stage or stage in r.get('stage_ids',[]))]
            series.append({'month':month,'patents':sum(r['kind']=='patent' for r in selected),'research':sum(r['kind']=='publication' for r in selected),
                'research_coverage':research,'patent_coverage':'observed' if has_patents else 'unknown','comparable':qualified,
                'reason':None if qualified else 'Partial calendar month' if not full else 'Research retrieval incomplete or unknown' if research['status']!='complete' else 'No observed patent records'})
        comparable=[s['month'] for s in series if s['comparable']]
        excluded=collections.Counter()
        for r in self.records:
            if r.get('kind') not in ('patent','publication'):excluded['projects_outside_comparison']+=1;continue
            if not dates[r['doc_id']]:excluded['missing_publication_date']+=1;continue
            if not start<=dates[r['doc_id']]<=end:continue
            if not in_relevance(r,relevance):excluded[r.get('relevance') or 'relevance_unknown']+=1
        common={'revision':self.revision,'requested_period':{'start':start.isoformat(),'end':end.isoformat()},
            'filters':{'mineral':mineral,'stage':stage,'relevance':relevance},'classifier':self.classifier,
            'effective_months':comparable,'excluded_months':[{'month':s['month'],'reason':s['reason']} for s in series if not s['comparable']],
            'excluded_records':dict(excluded),'coverage_note':'Completed retrieval means the configured OpenAlex queries finished. Patent counts are observed IPO/OPS records; national completeness is not established.',
            'interpretation':'Exploratory observed activity; provisional classification and independent expert review pending.'}
        if mode=='trends':
            growth={'available':False,'reason':'Two consecutive qualifying three-month windows are required.'}
            closed=[s for s in series if month_bounds(s['month'])[1]<today.replace(day=1)]
            last=closed[-6:]
            if len(last)==6 and all(s['comparable'] for s in last):
                growth={'available':True,'previous_months':[s['month'] for s in last[:3]],'recent_months':[s['month'] for s in last[3:]]}
                for kind in ('patents','research'):
                    previous=sum(s[kind] for s in last[:3]);recent=sum(s[kind] for s in last[3:])
                    growth[kind]={'previous':previous,'recent':recent,'change':recent-previous,'percent_change':100*(recent-previous)/previous if previous else None}
            return {**common,'series':series,'growth':growth,'date_basis':'publication_date'}
        # Denominators cover the full classified corpus for these months; filters select cells.
        eligible=[r for r in observed if dates[r['doc_id']].isoformat()[:7] in comparable and r.get('matrix_eligible',True) and in_relevance(r,relevance) and r.get('mineral_ids') and r.get('stage_ids')]
        totals={'patents':sum(r['kind']=='patent' for r in eligible),'research':sum(r['kind']=='publication' for r in eligible)}
        cells=[];candidates=[]
        for m in MINERALS:
            for s in STAGES:
                rows=[r for r in eligible if m in r['mineral_ids'] and s in r['stage_ids']]
                patents=[r for r in rows if r['kind']=='patent'];research=[r for r in rows if r['kind']=='publication']
                ps=len(patents)/totals['patents'] if totals['patents'] else 0;rs=len(research)/totals['research'] if totals['research'] else 0
                cell={'mineral':m,'stage':s,'patents':len(patents),'research':len(research),'patent_share':ps,'research_share':rs,'difference_pp':100*(rs-ps),'empty':not rows}
                cells.append(cell)
                if (mineral and mineral!=m) or (stage and stage!=s):continue
                if len(research)<5 or min(totals.values())<20 or rs<=ps:continue
                ordered=lambda xs:sorted(xs,key=lambda r:(-dates[r['doc_id']].toordinal(),r['doc_id']))
                orgs=collections.Counter(o for r in rows for o in set(r.get('orgs',[])))
                candidates.append({**cell,'organisations':sorted(orgs.items(),key=lambda item:(-item[1],item[0]))[:10],
                    'evidence':{'patents':[evidence_record(r) for r in ordered(patents)[:5]],'research':[evidence_record(r) for r in ordered(research)[:5]]},
                    'search_filters':{'mineral':m,'stage':s,'publication_from':start.isoformat(),'publication_to':end.isoformat(),'publication_months':','.join(comparable),'relevance':relevance,'classified_only':True}})
        candidates.sort(key=lambda c:(-c['difference_pp'],-c['research'],MINERALS.index(c['mineral']),STAGES.index(c['stage'])))
        reason='No completed comparable periods are available.' if not comparable else 'At least 20 eligible records in each corpus are required.' if min(totals.values())<20 else 'No cells meet the research-support and positive-share screening rules.' if not candidates else None
        return {**common,'minerals':MINERALS,'stages':STAGES,'cells':cells,'totals':totals,'count':len(candidates),'candidates':candidates[:limit],
            'reason':reason,'method':'research_share_minus_patent_share_v1','screening':{'minimum_research_in_cell':5,'minimum_records_per_corpus':20},
            'denominator_note':'Shares use distinct dated records with both mineral and stage labels in the effective months. Multi-label records may appear in multiple cells; shares need not sum to 100%.'}
