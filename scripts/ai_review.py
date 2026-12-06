"""AI review CLI: exports are inputs for Codex, never a keyword auto-labeller."""
import argparse
import json
import os
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend/app'))
from storage.postgres import PostgresRepository
from quality.ai_review import create_run,export_tasks,import_assessments,status,reviews_page


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['init','export','import','status','train','activate','rollback'])
    p.add_argument('--run');p.add_argument('--split',choices=['evaluation','train','development','challenge'])
    p.add_argument('--kind',choices=['classification','organisation','link'])
    p.add_argument('--offset',type=int,default=0);p.add_argument('--limit',type=int,default=20)
    p.add_argument('--file');p.add_argument('--all',action='store_true');p.add_argument('--version')
    p.add_argument('--provisional',action='store_true');p.add_argument('--reason');p.add_argument('--verification-file')
    a=p.parse_args();repository=PostgresRepository()
    if a.command=='init':repository.migrate();result={'run':create_run(repository)}
    elif a.command=='export':result=export_tasks(repository,a.run,a.split,a.kind,a.offset,a.limit,not a.all)
    elif a.command=='status':result=status(repository)
    elif a.command=='import':
        if not a.file or not a.run:p.error('import requires --file and --run')
        result={'imported':import_assessments(repository,a.run,json.loads(Path(a.file).read_text()))}
    else:
        from quality.training import train,activate
        verification=json.loads(Path(a.verification_file).read_text()) if a.verification_file else None
        result=train(repository,a.run) if a.command=='train' else activate(repository,a.version,a.command=='rollback',provisional=a.provisional,reason=a.reason,verification=verification)
    if a.file and a.command!='import':Path(a.file).write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str));print(a.file)
    else:print(json.dumps(result,ensure_ascii=False,indent=2,default=str))

if __name__=='__main__':main()
