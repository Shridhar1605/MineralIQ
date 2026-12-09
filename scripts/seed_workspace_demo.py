"""Synthetic browser-test data. Explicitly limited to a disposable test database."""
import os
import pathlib
import sys
import datetime as dt
import hashlib
from urllib.parse import urlparse
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'backend/app'))
from storage.postgres import PostgresRepository

if __name__ == '__main__':
    dsn = os.environ.get('DATABASE_URL', '')
    db = urlparse(dsn).path.lstrip('/')
    if not db.endswith('_test'):
        raise SystemExit('Browser seeding requires a disposable database with a name ending in _test.')
    repository = PostgresRepository()
    repository.migrate()
    if repository.snapshot()[1]:
        raise SystemExit('Browser seeding requires an empty database.')
    rows = []
    last_month=dt.date.today().replace(day=1)-dt.timedelta(days=1)
    publication=last_month.replace(day=1).isoformat()
    for i in range(90):
        number = str(202500000000 + i)
        abstract_text = 'Lithium geological mapping, mining and hydrometallurgy. Related study doi:10.1234/browser-study'
        if i < 5:
            abstract_text += ' Validated at pilot-scale.'
        rows.append({'source_id':'ipo_journal', 'kind':'patent','appl_no':number,
                     'source_url':f'https://example.test/journal#{number}', 'title':f'Lithium exploration and extraction process {i}',
                     'abstract':abstract_text,
                     'applicants':['Test Organisation A' if i < 60 else 'Test Organisation B'],
                     'filing_date':'2025-01-01','publication_date':publication,'fetched_at':dt.date.today().isoformat(),'relevance':'in_scope'})
    repository.ingest(rows, 'ipo_journal', 'browser-test', bootstrap=True)

    publications=[{'source_id':'openalex','source_url':'https://example.test/publication','kind':'publication','title':'Lithium geological mapping research','doi':'10.1234/browser-study','applicants':['Test Organisation A'],'abstract':'Lithium exploration and selective extraction.','publication_date':publication,'fetched_at':dt.date.today().isoformat(),'matrix_eligible':True,'relevance':'in_scope'}]
    for i in range(25):publications.append({'source_id':'openalex','source_url':f'https://example.test/recycling/{i}','kind':'publication','title':f'Lithium battery recycling study {i}','doi':f'10.1234/recycling-{i}','applicants':['Test Organisation A'],'abstract':'Recycling spent lithium batteries.','publication_date':publication,'fetched_at':dt.date.today().isoformat(),'matrix_eligible':True,'relevance':'in_scope'})
    repository.ingest(publications, 'openalex','browser-research',bootstrap=True)
    from ingest.research import terms
    from ingest.live import checkpoint
    for mineral,ts in terms().items():
        signature=hashlib.sha256(' OR '.join('"'+t+'"' for t in ts).encode()).hexdigest()[:10]
        checkpoint(repository,'openalex',f'example-test-only:{mineral}:{signature}:{publication}:{last_month}')
    from analytics.research_links import rebuild_links
    from quality.review import create_batch
    rebuild_links(repository)
    create_batch(repository)
