"""Live, provenance-preserving Indian research metadata and project portfolios."""
import datetime as dt
import hashlib
import html
import json
import os
import re
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from http.cookiejar import CookieJar
from bs4 import BeautifulSoup
from psycopg.types.json import Jsonb
from ingest.epo_ops import OPSError, Deferred
from search.store import ROOT

SINCE = dt.date(2025, 1, 1)
NML_URL = 'https://www.nmlindia.org/projects/projects-non-ferrous-processing-group'
MINES_URL = 'https://research.mines.gov.in/OngoingProjectsDetails.aspx'
SOURCES = ('openalex', 'csir_nml_live', 'mines_projects')


def normalize_doi(value):
    value = re.sub(r'^https?://(?:dx\.)?doi.org/|^doi:\s*', '', str(value or '').strip(), flags=re.I)
    return value.lower().rstrip('.,;') if re.fullmatch(r'10\.\d{4,9}/\S+', value, re.I) else None


def terms():
    tax = json.loads((ROOT / 'taxonomy/taxonomy_v1.json').read_text())
    return {m['id']: [t for t in m['lexicon'] if len(t) > 3] for m in tax['minerals']}


def relevant(title, abstract):
    text = (title + ' ' + abstract).lower()
    return any(re.search(r'(?<!\w)' + re.escape(t) + r'(?!\w)', text) for ts in terms().values() for t in ts)


def parse_openalex(work, fetched_at):
    affiliations = [i for a in (work.get('authorships') or []) for i in (a.get('institutions') or [])]
    if not any((i.get('country_code') or '').upper() == 'IN' for i in affiliations):
        return None
    if work.get('is_retracted') or work.get('type') not in ('article','review','preprint','dissertation','book-chapter','proceedings-article'):
        return None
    title = work.get('title') or work.get('display_name') or ''
    inverted = work.get('abstract_inverted_index') or {}
    tokens = {p: word for word, positions in inverted.items() for p in positions if isinstance(p,int) and 0 <= p < 50000}
    abstract = ' '.join(tokens[p] for p in sorted(tokens))
    if not title or not relevant(title, abstract):
        return None
    date = work.get('publication_date')
    if not date or date < SINCE.isoformat():
        return None
    wid = work.get('id')
    if not wid or not re.fullmatch(r'https://openalex.org/W\d+', wid):
        return None
    return {'source_id':'openalex','source_url':wid,'external_id':wid.rsplit('/',1)[-1],
            'kind':'publication','title':title,'abstract':abstract,'publication_date':date,
            'doi':normalize_doi(work.get('doi')), 'fetched_at':fetched_at,
            'applicants':sorted({i['display_name'] for i in affiliations if i.get('display_name')}),
            'institutions':[{'id':i.get('id'),'name':i.get('display_name'),'country':i.get('country_code'),'ror':i.get('ror')} for i in affiliations],
            'authors':[a['author'].get('display_name') for a in work.get('authorships',[]) if a.get('author')],
            'title_language':work.get('language'),'abstract_language':work.get('language') if abstract else None,
            'referenced_works':work.get('referenced_works',[]), 'awards':work.get('awards',[]),
            'matrix_eligible':True,'geography_evidence':'At least one OpenAlex institution has country_code IN',
            'raw_payload':json.dumps(work,ensure_ascii=False)}


def parse_nml(raw, fetched_at):
    soup = BeautifulSoup(raw, 'html.parser')
    body = soup.select_one('.field-name-body .field-item')
    headings = body.find_all('h3') if body else []
    if not headings:
        raise OPSError('CSIR-NML project structure changed: no project headings')
    records = []
    for h in headings:
        fragments = []
        for sibling in h.next_siblings:
            if getattr(sibling, 'name', None) == 'h3': break
            fragments.append(str(sibling))
        title = h.get_text(' ', strip=True)
        segment = BeautifulSoup(''.join(fragments), 'html.parser')
        # Image captions are source text, useful for the WEEE project's mineral evidence.
        caption = ' '.join(img.get('alt','') for img in segment.find_all('img'))
        abstract = segment.get_text(' ',strip=True) + (' '+caption if caption else '')
        if not relevant(title,abstract): continue
        slug = h.get('id') or hashlib.sha256(title.encode()).hexdigest()[:16]
        records.append({'source_id':'csir_nml_live','source_url':NML_URL+'#'+slug,'external_id':slug,
                        'kind':'rd','title':title,'abstract':abstract,'applicants':['CSIR-NML'],
                        'fetched_at':fetched_at,'project_status':'Portfolio entry; current status not stated',
                        'publication_date':None,'matrix_eligible':False,
                        'date_note':'Undated institutional portfolio; retrieval date is not project/publication date.',
                        'geography_evidence':'CSIR-NML official project portfolio',
                        'raw_payload':str(h)+''.join(fragments)})
    return records


def parse_mines(raw, fetched_at, expected_page=1):
    soup = BeautifulSoup(raw, 'html.parser')
    table = soup.select_one('#gvOnGoingProjectDetailsWithoutSearch')
    if not table or 'Project No' not in table.get_text():
        raise OPSError('Ministry of Mines project table changed or is unavailable')
    active=table.select('td[colspan] table span')
    actual=int(active[0].get_text(strip=True)) if active and active[0].get_text(strip=True).isdigit() else 1
    if actual!=expected_page:raise OPSError('Ministry pagination did not reach the requested page; no checkpoint committed')
    records = []
    for tr in table.find_all('tr'):
        cols = tr.find_all('td',recursive=False)
        if len(cols) != 4: continue
        ref = cols[1].get_text(' ',strip=True)
        title = cols[2].get_text(' ',strip=True)
        if not re.fullmatch(r'SNTMOM/\d+/\d{4}',ref) or not relevant(title,''): continue
        status_date = cols[3].find('span',id=re.compile('lblProjectStatusDate'))
        status = cols[3].find('span',id=re.compile('lblStatus_'))
        records.append({'source_id':'mines_projects','source_url':MINES_URL+'#'+urllib.parse.quote(ref,safe=''),
                        'external_id':ref,'project_reference':ref,'kind':'rd','title':title,'abstract':'',
                        'applicants':[], 'funder':'Ministry of Mines, Government of India',
                        'project_status':status.get_text(' ',strip=True) if status else None,
                        'status_date':status_date.get_text(strip=True) if status_date else None,
                        'fetched_at':fetched_at,'matrix_eligible':False,
                        'date_note':'Reference year and status date are not a project publication date.',
                        'geography_evidence':'Government of India Ministry of Mines S&T project registry',
                        'raw_payload':str(tr)})
    # Pagination targets and hidden values come only from the returned public form.
    pages = sorted({int(n) for n in re.findall(r'Page\$(\d+)',html.unescape(raw))})
    hidden = {i.get('name'):i.get('value','') for i in soup.select('input[type=hidden][name]')}
    return records,pages,hidden


class ResearchHTTP:
    def __init__(self, repository, source, sleep=time.sleep):
        self.repository, self.source, self.sleep = repository, source, sleep
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        self.cookie_directory = tempfile.TemporaryDirectory(prefix="mineraliq-research-")
        self.curl_cookie_file = self.cookie_directory.name + "/cookies"
        self.last = 0
        self.delay = 1.1

    def fetch(self, url, data=None, robots=False):
        day = dt.datetime.now(dt.timezone.utc).date()
        with self.repository.connection() as c:
            state = c.execute('SELECT * FROM research_usage WHERE source_id=%s AND day=%s',(self.source,day)).fetchone()
            if state and state['deferred_until'] and state['deferred_until'] > dt.datetime.now(dt.timezone.utc):
                raise Deferred('Research source deferred by rate/budget limit',state['deferred_until'])
            if state and state['requests'] >= int(os.getenv('RESEARCH_DAILY_REQUEST_LIMIT','250')):
                raise Deferred('Research daily request budget exhausted',dt.datetime.combine(day+dt.timedelta(days=1),dt.time(),dt.timezone.utc))
        for attempt in range(3):
            self.sleep(max(0,self.delay-(time.monotonic()-self.last)))
            self.last=time.monotonic()
            headers={'User-Agent':'MineralIQ/1.0 research metadata collector','Accept':'application/json' if self.source=='openalex' else 'text/html'}
            if self.source=='openalex' and os.getenv('OPENALEX_API_KEY'):
                headers['Authorization']='Bearer '+os.environ['OPENALEX_API_KEY']
            body=urllib.parse.urlencode(data).encode() if data is not None else None
            with self.repository.connection() as c:
                c.execute('INSERT INTO research_usage(source_id,day) VALUES(%s,%s) ON CONFLICT DO NOTHING',(self.source,day))
                allowed=c.execute('UPDATE research_usage SET requests=requests+1 WHERE source_id=%s AND day=%s AND requests<%s RETURNING requests',(self.source,day,int(os.getenv('RESEARCH_DAILY_REQUEST_LIMIT','250')))).fetchone()
                if not allowed:raise Deferred('Research daily request budget exhausted',dt.datetime.combine(day+dt.timedelta(days=1),dt.time(),dt.timezone.utc))
            try:
                with self.opener.open(urllib.request.Request(url,data=body,headers=headers),timeout=45) as response:
                    content=response.read(10_000_001)
                    if len(content)>10_000_000:raise OPSError('Research response exceeded 10 MB cap')
                    with self.repository.connection() as c:
                        c.execute('UPDATE research_usage SET bytes=bytes+%s WHERE source_id=%s AND day=%s',(len(content),self.source,day))
                    return content.decode('utf-8',errors='replace')
            except urllib.error.HTTPError as exc:
                if robots and exc.code in (404,410):return ''
                if exc.code==429:
                    try:seconds=max(60,int(exc.headers.get('Retry-After','900')))
                    except ValueError:seconds=900
                    until=dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=seconds)
                    with self.repository.connection() as c:
                        c.execute('UPDATE research_usage SET deferred_until=%s WHERE source_id=%s AND day=%s',(until,self.source,day))
                    raise Deferred('Research API rate limit',until) from None
                if exc.code>=500 and attempt<2:self.sleep(2**attempt);continue
                raise OPSError(f'Research source HTTP {exc.code}') from None
            except (urllib.error.URLError,TimeoutError):
                # Some local Python CA stores lack the public site's chain. The
                # system HTTPS client may have it; certificate checks stay on.
                if self.source != 'openalex':
                    args=['curl','--silent','--show-error','--location','--max-time','45','--max-filesize','10000000',
                          '--proto','=https','--proto-redir','=https','--cookie',self.curl_cookie_file,'--cookie-jar',self.curl_cookie_file,'--user-agent',headers['User-Agent'],'--write-out','\n%{http_code}',url]
                    if body is not None:args.extend(['--data-binary','@-'])
                    try:
                        proc=subprocess.run(args,input=body,capture_output=True,timeout=50)
                        content,code=proc.stdout.rsplit(b'\n',1)
                        status=int(code)
                        if proc.returncode==0 and status==200:
                            with self.repository.connection() as c:c.execute('UPDATE research_usage SET bytes=bytes+%s WHERE source_id=%s AND day=%s',(len(content),self.source,day))
                            return content.decode('utf-8',errors='replace')
                        if robots and status in (404,410):return ''
                    except (OSError,ValueError,subprocess.TimeoutExpired):pass
                if attempt<2:self.sleep(2**attempt);continue
                raise OPSError('Research source network/TLS failure; verification remains enabled') from None

    def allow(self,url):
        parsed=urllib.parse.urlsplit(url)
        raw=self.fetch(parsed.scheme+'://'+parsed.netloc+'/robots.txt',robots=True)
        rp=urllib.robotparser.RobotFileParser();rp.parse(raw.splitlines())
        if not rp.can_fetch('MineralIQ',url):raise OPSError('Research URL disallowed by robots.txt')
        self.delay=max(self.delay,float(rp.crawl_delay('MineralIQ') or rp.crawl_delay('*') or 0))


def harvest_projects(repository,source,day):
    client=ResearchHTTP(repository,source)
    url=NML_URL if source=='csir_nml_live' else MINES_URL
    client.allow(url)
    raw=client.fetch(url)
    fetched=dt.datetime.now(dt.timezone.utc).isoformat()
    initial=not repository.completed(source,'bootstrap:v1')
    records=[]
    if source=='csir_nml_live':records=parse_nml(raw,fetched)
    else:
        visited=set(); page=1
        while True:
            if page in visited:raise OPSError('Ministry project pagination repeated')
            visited.add(page)
            rows,pages,hidden=parse_mines(raw,fetched,expected_page=page)
            for row in rows:row['listing_page']=page
            records.extend(rows)
            following=[p for p in pages if p>page]
            if not following:break
            if len(visited)>=100:raise OPSError('Ministry project pagination exceeded safety cap; incomplete')
            page=min(following)
            hidden.update({'__EVENTTARGET':'gvOnGoingProjectDetailsWithoutSearch','__EVENTARGUMENT':f'Page${page}'})
            raw=client.fetch(url,data=hidden)
    if len({r['external_id'] for r in records})!=len(records):raise OPSError('Institutional listing repeated project identifiers across pages')
    result=repository.ingest(records,source,f'daily:{day}',bootstrap=initial,metadata={'retrieved':len(records),'temporal_scope':'Undated/status-dated institutional portfolio; excluded from publication-date matrix'})
    from ingest.live import checkpoint
    checkpoint(repository,source,'bootstrap:v1')
    return result


def month_windows(start,end):
    while end>=start:
        lower=max(start,end.replace(day=1))
        yield lower,end
        end=lower-dt.timedelta(days=1)


class OpenAlexHarvester:
    def __init__(self,repository,client=None,max_pages=50):
        self.repository=repository; self.client=client or ResearchHTTP(repository,'openalex')
        self.remaining=max_pages
        self.retrieved=0

    def window(self,mineral,query,start,end,cycle,initial,one_page=False):
        signature=hashlib.sha256(query.encode()).hexdigest()[:10]
        key=f'{cycle}:{mineral}:{signature}:{start}:{end}'
        if self.repository.completed('openalex',key):return
        state=self.repository.cursor('openalex',key)
        page=state.get('next_page',1)
        if state.get('done'):
            from ingest.live import checkpoint
            checkpoint(self.repository,'openalex',key,{'matched':state['total']})
            return
        while True:
            if not self.remaining:raise Deferred('OpenAlex run page budget reached; committed pages will resume',dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=15))
            params={'search':query,'filter':f'institutions.country_code:in,from_publication_date:{start},to_publication_date:{end}',
                    'sort':'publication_date:desc','per_page':100,'page':page,
                    'select':'id,doi,title,type,publication_date,language,authorships,abstract_inverted_index,referenced_works,is_retracted,primary_location'}
            payload=json.loads(self.client.fetch('https://api.openalex.org/works?'+urllib.parse.urlencode(params)))
            self.remaining-=1
            total=payload['meta']['count']
            if total>10000:
                if start==end:raise OPSError(f'Incomplete OpenAlex single-day partition {mineral} {start}')
                mid=start+(end-start)//2
                self.window(mineral,query,mid+dt.timedelta(days=1),end,cycle,initial)
                self.window(mineral,query,start,mid,cycle,initial)
                from ingest.live import checkpoint
                checkpoint(self.repository,'openalex',key,{'split':True})
                return
            if state.get('total') is not None and total!=state['total']:
                # Restart the incomplete date window; stable IDs prevent duplicates.
                page=1;state={}
                continue
            fetched=dt.datetime.now(dt.timezone.utc).isoformat()
            works=payload.get('results',[])
            if len(works)!=min(100,max(0,total-(page-1)*100)):raise OPSError('OpenAlex returned an incomplete page; partition will retry')
            rows=[r for w in works if (r:=parse_openalex(w,fetched)) and start.isoformat()<=r['publication_date']<=end.isoformat()]
            done=page*100>=total
            self.repository.ingest(rows,'openalex',f'{key}:page:{page}',bootstrap=initial,
                metadata={'retrieved':len(rows),'upstream_total':total,'query':query},
                cursor=(key,{'next_page':page+1,'total':total,'done':done}))
            self.retrieved+=len(rows)
            if done:
                from ingest.live import checkpoint
                checkpoint(self.repository,'openalex',key,{'matched':total})
                return
            if one_page:return
            page+=1
            state={'total':total}

    def harvest(self,day):
        from ingest.live import checkpoint
        initial=not self.repository.completed('openalex','bootstrap:v1')
        requested_day=day
        progress=self.repository.cursor('openalex','active-recent-day')
        if progress.get('day'):day=dt.date.fromisoformat(progress['day'])
        else:
            with self.repository.connection() as c:
                c.execute('INSERT INTO feed_cursors(source_id,partition_key,state) VALUES(%s,%s,%s) ON CONFLICT(source_id,partition_key) DO UPDATE SET state=excluded.state',('openalex','active-recent-day',Jsonb({'day':day.isoformat()})))
        recent=max(SINCE,day-dt.timedelta(days=89))
        queries={m:' OR '.join('"'+t+'"' for t in ts) for m,ts in terms().items()}
        for m,q in queries.items():self.window(m,q,recent,day,f'recent:{day}',initial,one_page=True)
        for m,q in queries.items():self.window(m,q,recent,day,f'recent:{day}',initial)
        with self.repository.connection() as c:c.execute('DELETE FROM feed_cursors WHERE source_id=%s AND partition_key=%s',('openalex','active-recent-day'))
        if day!=requested_day:
            return {'retrieved':self.retrieved,'completed_day':day.isoformat(),'coverage':'Previous recent window finished; current window queued before history'}
        # Historical reconciliation has its own stable end; it cannot starve new daily data.
        progress=self.repository.cursor('openalex','active-history-week')
        week=dt.date.fromisoformat(progress['end']) if progress.get('end') else day-dt.timedelta(days=day.weekday())
        with self.repository.connection() as c:
            c.execute('INSERT INTO feed_cursors(source_id,partition_key,state) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING',('openalex','active-history-week',Jsonb({'end':week.isoformat()})))
        for lower,upper in month_windows(SINCE,week):
            for m,q in queries.items():self.window(m,q,lower,upper,f'history-monthly-v1:{week}',initial,one_page=True)
            for m,q in queries.items():self.window(m,q,lower,upper,f'history-monthly-v1:{week}',initial)
        with self.repository.connection() as c:c.execute('DELETE FROM feed_cursors WHERE source_id=%s AND partition_key=%s',('openalex','active-history-week'))
        checkpoint(self.repository,'openalex','bootstrap:v1')
        return {'retrieved':self.retrieved,'completed_day':day.isoformat(),'coverage':'Indian institutional affiliations; publications from January 2025; incomplete abstracts retained'}
