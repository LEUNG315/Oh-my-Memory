from __future__ import annotations

from omm.contracts import CommitReport, MemoryDelta

from .engine_committer import EngineCommitter
from .governance_committer import GovernanceCommitter


class HeartbeatCommitter:
    def __init__(
        self,
        *,
        governance_committer: GovernanceCommitter,
        engine_committer: EngineCommitter | None = None,
    ) -> None:
        self.governance_committer = governance_committer
        self.engine_committer = engine_committer

    def commit(self, delta: MemoryDelta, *, date_text: str, time_text: str) -> CommitReport:
        report = self.governance_committer.commit(delta, date_text=date_text, time_text=time_text)
        if self.engine_committer is not None:
            report.merge(self.engine_committer.commit(delta))
        return report
