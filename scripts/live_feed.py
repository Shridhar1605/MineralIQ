"""Production ingestion CLI. See docs/live_feed.md for setup and recovery."""
import argparse
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend/app'))
from ingest.live import OPSHarvester, import_ipo, run_feed, serve, run_source
from storage.postgres import PostgresRepository


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['migrate','probe','import-ipo','run','serve','link','sample-quality','evaluate-quality'])
    parser.add_argument('--force',action='store_true',help='retry completed daily sources')
    parser.add_argument('--source',choices=['all','ipo_journal','epo_ops','openalex','csir_nml_live','mines_projects','nml_eprints','niscpr_nopr'],default='all')
    parser.add_argument('--no-fetch-ipo',action='store_true',help='import cached candidates only')
    args = parser.parse_args()
    repository = PostgresRepository()
    if args.command=='migrate':
        repository.migrate()
    elif args.command=='probe':
        with repository.feed_lock():
            return 0 if run_source(repository,'epo_ops',lambda: {'quality':OPSHarvester(repository).probe()},success_status='validated') else 1
    elif args.command=='import-ipo':
        with repository.feed_lock():
            return 0 if run_source(repository,'ipo_journal',lambda:import_ipo(repository,bootstrap=True)) else 1
    elif args.command=='run':
        sources = ('ipo_journal','epo_ops','openalex','csir_nml_live','mines_projects','nml_eprints','niscpr_nopr') if args.source=='all' else (args.source,)
        result = run_feed(repository,sources=sources,fetch_ipo=not args.no_fetch_ipo,force=args.force)
        return 0 if all(result.values()) else 1
    elif args.command=='link':
        from analytics.research_links import rebuild_links
        with repository.feed_lock(): print(rebuild_links(repository))
    elif args.command=='sample-quality':
        from quality.review import create_batch
        print(create_batch(repository))
    elif args.command=='evaluate-quality':
        import json
        from quality.review import quality_status
        print(json.dumps(quality_status(repository),default=str,indent=2))
    else:
        serve(repository)
    return 0


if __name__=='__main__':
    raise SystemExit(main())
