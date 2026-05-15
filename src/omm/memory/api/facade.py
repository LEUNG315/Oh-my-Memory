from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from omm.memory.ingest.service import MemoryService
from omm.memory.model import (
    ArtifactRecord,
    ContextBundle,
    ContextRequest,
    FactRecord,
    QueryRequest,
    RuleRecord,
    SessionRecord,
    TurnRecord,
)


@dataclass(slots=True)
class OmmMemoryFacade:
    """Public Python-facing facade for the shared OMM memory kernel."""

    service: MemoryService

    def ingest_turn(self, turn: TurnRecord) -> None:
        self.service.ingest_turn(turn)

    def ingest_session(self, session: SessionRecord) -> None:
        self.service.ingest_session(session)

    def write_fact(self, fact: FactRecord) -> None:
        self.service.write_fact(fact)

    def write_rule(self, rule: RuleRecord) -> None:
        self.service.write_rule(rule)

    def write_artifact(self, artifact: ArtifactRecord) -> None:
        self.service.write_artifact(artifact)

    def query(self, request: QueryRequest):
        return self.service.query_memory(request)

    def context(self, request: ContextRequest) -> ContextBundle:
        return self.service.build_context(request)

    def consolidate(self) -> dict[str, object]:
        return self.service.consolidate()

    def archive(self, *, before_date: str) -> int:
        return self.service.archive(before_date=before_date)

    def health_check(self) -> dict[str, object]:
        return self.service.health_check()

    @classmethod
    def build_file_backed(cls, root: str | Path) -> "OmmMemoryFacade":
        return cls(service=MemoryService.build_file_backed(root))


def build_file_backed_memory(root: str | Path) -> OmmMemoryFacade:
    return OmmMemoryFacade.build_file_backed(root)


def build_file_backed_facade(root: str | Path) -> OmmMemoryFacade:
    """Transitional alias while callsites move from facade wording to memory wording."""
    return build_file_backed_memory(root)
