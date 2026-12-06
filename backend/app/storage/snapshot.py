"""A consistent index snapshot per request and per database revision."""
import threading
from dataclasses import dataclass
from search.index import SearchIndex
from analytics.workspace import WorkspaceIndex
from analytics.periods import PeriodAnalytics
from classify.trl import annotate_trl


@dataclass(frozen=True)
class Snapshot:
    revision: int
    records: list
    index: SearchIndex
    by_id: dict
    workspace: WorkspaceIndex
    analytics: PeriodAnalytics


class SnapshotCache:
    def __init__(self, repository):
        self.repository = repository
        self.lock = threading.Lock()
        self.current = None

    def get(self):
        with self.lock:
            revision = self.repository.revision()
            if self.current is None or revision != self.current.revision:
                revision, records, aliases, context = self.repository.snapshot(include_context=True)
                annotate_trl(records)
                by_id = {r['doc_id']:r for r in records}
                by_id.update({alias:by_id[target] for alias,target in aliases.items() if target in by_id})
                workspace=WorkspaceIndex(records)
                workspace.coverage['classifier']=context['classifier']
                if context['classifier']['status']=='provisional':workspace.coverage['classification_method']='Provisional AI classifier; expert validation pending'
                self.current = Snapshot(revision,records,SearchIndex(records),by_id,workspace,PeriodAnalytics(records,revision,context['checkpoints'],context['classifier']))
            return self.current
