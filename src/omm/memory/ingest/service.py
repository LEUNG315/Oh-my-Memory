from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from omm.memory.model import ArtifactRecord, ContextBundle, ContextRequest, FactRecord, QueryRequest, RuleRecord, SessionRecord, TurnRecord
from omm.memory.store.file_backed import (
    FileBackedArtifactStore,
    FileBackedHealthStore,
    FileBackedKnowledgeStore,
    FileBackedSearchIndex,
    FileBackedTurnStore,
)
from omm.memory.store.interfaces import ArtifactStore, HealthStore, KnowledgeStore, SearchIndex, TurnStore


@dataclass(slots=True)
class MemoryService:
    """Thin service-layer shape for the standalone OMM memory kernel.

    This class is intentionally light in the rough framework stage. It defines
    the main use cases that every future interface should share.
    """

    turns: TurnStore
    knowledge: KnowledgeStore
    artifacts: ArtifactStore
    search: SearchIndex
    health: HealthStore

    def ingest_turn(self, turn: TurnRecord) -> None:
        """Persist one canonical turn event."""
        self.turns.write_turn(turn)

    def ingest_session(self, session: SessionRecord) -> None:
        """Persist one session batch by delegating to turn ingestion."""
        for turn in session.turns:
            self.ingest_turn(turn)

    def write_fact(self, fact: FactRecord) -> None:
        """Persist one fact record."""
        self.knowledge.write_fact(fact)

    def write_rule(self, rule: RuleRecord) -> None:
        """Persist one rule record."""
        self.knowledge.write_rule(rule)

    def write_artifact(self, artifact: ArtifactRecord) -> None:
        """Persist one derived artifact."""
        self.artifacts.write_artifact(artifact)

    def query_memory(self, request: QueryRequest) -> list:
        """Return direct evidence hits for memory lookup."""
        return self.search.query(request)

    def build_context(self, request: ContextRequest) -> ContextBundle:
        """Build a runtime-facing context bundle from stored memory."""
        query_request = request.to_query_request()
        facts = self.knowledge.list_relevant_facts(query_request)
        rules = self.knowledge.list_relevant_rules(query_request)
        recent_turns = self.turns.list_recent_turns(session_id=request.session_id, limit=request.top_k)
        artifacts = self.artifacts.list_relevant_artifacts(query_request)
        evidence = self.query_memory(query_request)
        return ContextBundle(
            query=request.query,
            summary=_summarize_context(
                query=request.query,
                facts=facts,
                rules=rules,
                recent_turns=recent_turns,
                artifacts=artifacts,
                evidence=evidence,
            ),
            facts=facts,
            rules=rules,
            recent_turns=recent_turns,
            artifacts=artifacts,
            evidence=evidence,
            metadata={
                "mode": request.mode,
                "session_id": request.session_id,
                "project_path": request.project_path,
                "top_k": request.top_k,
            },
        )

    def consolidate(self) -> dict[str, object]:
        """Run maintenance that compacts or promotes memory state."""
        payload = self.health.consolidate()
        self.search.rebuild()
        payload["search_index_rebuilt"] = True
        return payload

    def archive(self, *, before_date: str) -> int:
        """Archive old memory state before the given date."""
        return self.health.archive_before(before_date=before_date)

    def health_check(self) -> dict[str, object]:
        """Return health information for the kernel and storage backends."""
        payload = self.health.health_check()
        payload["query_ready"] = True
        return payload

    @classmethod
    def build_file_backed(cls, root: str | Path) -> "MemoryService":
        return cls(
            turns=FileBackedTurnStore(root),
            knowledge=FileBackedKnowledgeStore(root),
            artifacts=FileBackedArtifactStore(root),
            search=FileBackedSearchIndex(root),
            health=FileBackedHealthStore(root),
        )


def _summarize_context(
    *,
    query: str,
    facts: list[FactRecord],
    rules: list[RuleRecord],
    recent_turns: list[TurnRecord],
    artifacts: list[ArtifactRecord],
    evidence: list,
) -> str:
    counts = (
        f"facts={len(facts)}",
        f"rules={len(rules)}",
        f"recent_turns={len(recent_turns)}",
        f"artifacts={len(artifacts)}",
        f"evidence={len(evidence)}",
    )
    strongest = evidence[0].content.splitlines()[0] if evidence else ""
    if strongest:
        return f"Context for '{query}': {', '.join(counts)}. Strongest evidence: {strongest}"
    return f"Context for '{query}': {', '.join(counts)}."
