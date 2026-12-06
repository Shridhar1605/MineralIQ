"""Workspace contracts and scale regressions independent of harvested files."""
import json
import pytest
from fastapi.testclient import TestClient
import main
from analytics.workspace import WorkspaceIndex
from search.index import SearchIndex

pytestmark = pytest.mark.s4


def row(i, org, minerals=None, stages=None, **extra):
    return {'doc_id': str(i), 'title': f'Patent {i}', 'kind': 'patent', 'orgs': org,
            'applicants': org, 'mineral_ids': minerals or [], 'stage_ids': stages or [], **extra}


@pytest.fixture
def client(monkeypatch):
    rows = [row(i, [f'Company {i}'], ['LI'], ['mining']) for i in range(250)]
    rows += [row('co', ['Company 0','Partner'],['LI'],['mining'])]
    workspace = WorkspaceIndex(rows)
    monkeypatch.setattr(main, 'CACHE', None)
    monkeypatch.setattr(main, 'REPOSITORY', None)
    monkeypatch.setattr(main, 'RECORDS', rows)
    monkeypatch.setattr(main, 'INDEX', SearchIndex(rows))
    monkeypatch.setattr(main, 'BY_ID', {r['doc_id']:r for r in rows})
    monkeypatch.setattr(main, 'WORKSPACE', workspace)
    return TestClient(main.app)


def test_directory_discovery_pagination_and_errors(client):
    a = client.get('/orgs?q=COMPANY&limit=25').json()
    b = client.get('/orgs?q=COMPANY&offset=25&limit=25').json()
    assert a['count'] == 250
    assert not ({r['name'] for r in a['results']} & {r['name'] for r in b['results']})
    assert client.get('/orgs?q=absent').json()['count'] == 0
    assert client.get('/orgs/absent').status_code == 404
    assert client.get('/orgs?limit=101').status_code == 422
    profile = client.get('/orgs/records?name=COMPANY%200').json()
    assert profile['count'] == 2
    assert profile['results'][0]['title']
    assert profile['co_orgs'] == ['Partner']


def test_search_pagination_org_filter_and_ranking(client):
    all_hits = client.get('/search?limit=100').json()
    next_hits = client.get('/search?offset=100&limit=100').json()
    assert all_hits['count'] == 251
    assert not ({h['id'] for h in all_hits['results']} & {h['id'] for h in next_hits['results']})
    assert client.get('/search?org=Company%200').json()['count'] == 2
    assert client.get('/search?offset=-1').status_code == 422
    assert client.get('/search?limit=101').status_code == 422


def test_related_is_bounded_and_excludes_cofilers(client):
    assert client.get('/gaps/collaborations').json() == {'suggestions': []}
    data = client.get('/gaps/collaborations?org=Company%200&limit=100').json()
    assert len(data['suggestions']) == 100
    assert len(json.dumps(data)) < 250000
    assert all(s['org_b'] not in ('Company 0','Partner') for s in data['suggestions'])
    assert [s['org_b'] for s in data['suggestions']] == sorted(s['org_b'] for s in data['suggestions'])
    assert client.get('/gaps/collaborations?org=absent').status_code == 404
    assert client.get('/gaps/collaborations?org=Company%200&limit=101').status_code == 422


def test_coverage_and_full_grid_suppress_missing_research(client):
    coverage = client.get('/coverage').json()
    assert coverage['by_kind'] == {'patent':251,'rd':0,'publication':0}
    assert not coverage['research_comparison_available']
    assert client.get('/gaps/whitespace').json() == {'top': []}
    matrix = client.get('/gaps/matrix').json()
    assert len(matrix['minerals']) == 5 and len(matrix['stages']) == 6
    assert matrix['cells']['LI']['mining']['patents'] == 251
    assert matrix['cells']['REE']['materials'] == {'patents':0,'research':0}
    assert len(client.get('/dashboard/summary?org_limit=10').json()['top_orgs']) == 10


def test_related_matches_brute_force_reference():
    rows = [row('a',['A'],['LI','CO'],['mining']),row('b',['B'],['LI','CO'],['mining']),
            row('c',['C'],['LI'],['mining']),row('d',['D'],['GRA'],['materials']),
            row('e',['A','E'],['LI'],['mining']), row('f',['Research only'],['LI'],['mining'],kind='rd')]
    w = WorkspaceIndex(rows)
    assert [(s['org_b'],len(s['shared_cells'])) for s in w.related('A')] == [('B',2),('C',1)]
    assert not w.related('D')
    assert w.coverage['research_comparison_available']
