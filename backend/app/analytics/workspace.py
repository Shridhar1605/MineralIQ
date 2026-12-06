"""Bounded, revision-scoped research workspace projections."""
import heapq
import json
from collections import Counter, defaultdict
from pathlib import Path
from analytics.gaps import build_matrix
from classify.resolve import OrgResolver

ROOT = Path(__file__).resolve().parents[3]
TAXONOMY = json.loads((ROOT / 'taxonomy/taxonomy_v1.json').read_text())


def brief(r):
    return {'id': r['doc_id'], 'title': r.get('title'), 'kind': r.get('kind'),
            'minerals': r.get('mineral_ids', []), 'stages': r.get('stage_ids', []),
            'applicants': r.get('applicants', []), 'filing_date': r.get('filing_date'),
            'publication_date': r.get('publication_date'),
            'sources': r.get('sources') or [r.get('source_id')], 'source_id': r.get('source_id')}


class WorkspaceIndex:
    def __init__(self, records):
        self.records = records
        self.org_records = defaultdict(list)
        self.activity = defaultdict(set)
        self.cell_orgs = defaultdict(set)
        self.cofilers = defaultdict(set)
        self.resolver = OrgResolver(ROOT / 'fixtures/org_aliases.json')
        for r in records:
            orgs = set(r.get('orgs') or [])
            cells = {(m, s) for m in r.get('mineral_ids', []) for s in r.get('stage_ids', [])}
            for org in orgs:
                self.org_records[org].append(r)
                self.cofilers[org].update(orgs - {org})
                if r.get('kind') == 'patent':
                    self.activity[org].update(cells)
                    for cell in cells:
                        self.cell_orgs[cell].add(org)
        for recs in self.org_records.values():
            recs.sort(key=lambda r: r['doc_id'])
        self.directory = sorted(({'name': o, 'count': len(rs)} for o, rs in self.org_records.items()),
                                key=lambda o: (-o['count'], o['name']))
        self.names = {o.casefold(): o for o in self.org_records}
        self.matrix = build_matrix([r for r in records if r.get('matrix_eligible',True) and r.get('relevance')!='out_of_scope'], sorted(m['id'] for m in TAXONOMY['minerals']),
                                   sorted(s['id'] for s in TAXONOMY['value_chain_stages']))
        kinds = Counter(r.get('kind') for r in records)
        mineral = sum(bool(r.get('mineral_ids')) for r in records)
        stage = sum(bool(r.get('stage_ids')) for r in records)
        both = sum(bool(r.get('mineral_ids')) and bool(r.get('stage_ids')) for r in records)
        research = kinds['rd'] + kinds['publication']
        self.coverage = {'records': len(records), 'by_kind': {k: kinds[k] for k in ('patent','rd','publication')},
                         'classified_mineral': mineral, 'classified_stage': stage, 'classified_both': both,
                         'unclassified_mineral': len(records)-mineral, 'unclassified_stage': len(records)-stage,
                         'research_comparison_available': any(r.get('kind') in ('rd','publication') and r.get('matrix_eligible',True) for r in records),
                         'research_validation': 'Independent expert review pending; exploratory counts only',
                         'research_excluded_from_matrix': sum(r.get('kind') in ('rd','publication') and not r.get('matrix_eligible',True) for r in records),
                         'research_comparison_reason': None if research else 'No research projects or publications are loaded.',
                         'taxonomy_version': TAXONOMY['version'], 'classification_method': 'Keyword lexicon; provisional evaluation',
                         'organisations': len(self.org_records),
                         'out_of_scope': sum(r.get('relevance')=='out_of_scope' for r in records),
                         'uncertain_relevance':sum(r.get('relevance')=='uncertain' for r in records)}
        versions=sorted({r['classifier_version'] for r in records if r.get('classifier_version')})
        if versions:self.coverage['classification_method']='AI-trained linear classifier '+', '.join(versions)+'; expert validation pending'

    def canonical(self, name):
        return self.names.get(name.casefold(), self.resolver.resolve(name))

    def related(self, name, limit=20):
        name = self.canonical(name)
        counts = Counter()
        for cell in self.activity[name]:
            counts.update(self.cell_orgs[cell])
        counts.pop(name, None)
        for org in self.cofilers[name]:
            counts.pop(org, None)
        best = heapq.nsmallest(limit, counts, key=lambda o: (-counts[o], o))
        return [{'org_a': name, 'org_b': org,
                 'shared_cells': [{'mineral': m, 'stage': s} for m,s in sorted(self.activity[name] & self.activity[org])]}
                for org in best]
