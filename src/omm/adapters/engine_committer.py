from __future__ import annotations

from omm.contracts import CommitReport, MemoryDelta, OperationWarning
from omm.engine import BaseEngineAdapter, EngineWriteRequest


class EngineCommitter:
    def __init__(self, adapter: BaseEngineAdapter) -> None:
        self.adapter = adapter

    def commit(self, delta: MemoryDelta) -> CommitReport:
        report = CommitReport()
        engine = delta.engine

        if engine.store_turn:
            self.adapter.add_memory(
                EngineWriteRequest(
                    user_id=delta.user_id,
                    session_id=delta.session_id,
                    user_message=engine.user_message,
                    assistant_message=engine.assistant_message,
                    auto_consolidate=False,
                    auto_profile=False,
                )
            )
            report.engine_operations_executed.append("add_memory")

        if engine.run_consolidation:
            self.adapter.consolidate(user_id=delta.user_id, session_id=delta.session_id)
            report.engine_operations_executed.append("consolidate")

        if engine.refresh_profile:
            self.adapter.refresh_profile(user_id=delta.user_id)
            report.engine_operations_executed.append("refresh_profile")

        if engine.retrieval_queries:
            report.skipped_operations.append("engine.retrieval_queries")
            report.warnings.append(
                OperationWarning(
                    code="non_commit_engine_retrieval_queries",
                    message="retrieval queries are planning-time hints and are not committed",
                )
            )

        return report
