from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


def _string(value: object) -> str:
    return str(value).strip() if value is not None else ""


def _dict_copy(value: Mapping[str, Any] | None) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _string_list(value: list[str] | tuple[str, ...] | None) -> list[str]:
    if not value:
        return []
    return [item for item in (_string(item) for item in value) if item]


def _normalize_source(value: SourceRef | Mapping[str, Any] | None) -> SourceRef | None:
    if value is None:
        return None
    if isinstance(value, SourceRef):
        return value
    if isinstance(value, Mapping):
        return SourceRef.from_dict(value)
    raise TypeError("source must be a SourceRef, mapping, or None")


@dataclass(slots=True, frozen=True)
class SourceRef:
    """Identifies where a memory object came from."""

    system: str
    path: str = ""
    external_id: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "system", _string(self.system))
        object.__setattr__(self, "path", _string(self.path))
        object.__setattr__(self, "external_id", _string(self.external_id))
        if not self.system:
            raise ValueError("source system must not be empty")

    @property
    def identity(self) -> str:
        return ":".join(item for item in (self.system, self.path, self.external_id) if item)

    def to_dict(self) -> dict[str, str]:
        return {
            "system": self.system,
            "path": self.path,
            "external_id": self.external_id,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "SourceRef":
        return cls(
            system=_string(payload.get("system")),
            path=_string(payload.get("path")),
            external_id=_string(payload.get("external_id")),
        )


@dataclass(slots=True)
class TurnRecord:
    """Canonical event object for one user/assistant turn."""

    session_id: str
    turn_id: str
    user_message: str
    assistant_message: str
    timestamp: str
    project_path: str = ""
    source: SourceRef | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.session_id = _string(self.session_id)
        self.turn_id = _string(self.turn_id)
        self.user_message = _string(self.user_message)
        self.assistant_message = _string(self.assistant_message)
        self.timestamp = _string(self.timestamp)
        self.project_path = _string(self.project_path)
        self.source = _normalize_source(self.source)
        self.metadata = _dict_copy(self.metadata)
        if not self.session_id:
            raise ValueError("turn session_id must not be empty")
        if not self.turn_id:
            raise ValueError("turn turn_id must not be empty")
        if not self.timestamp:
            raise ValueError("turn timestamp must not be empty")

    @property
    def dedupe_key(self) -> str:
        return f"{self.session_id}:{self.turn_id}"

    @property
    def search_text(self) -> str:
        return "\n".join(item for item in (self.user_message, self.assistant_message) if item)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "turn_id": self.turn_id,
            "user_message": self.user_message,
            "assistant_message": self.assistant_message,
            "timestamp": self.timestamp,
            "project_path": self.project_path,
            "source": self.source.to_dict() if self.source else None,
            "metadata": dict(self.metadata),
            "dedupe_key": self.dedupe_key,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "TurnRecord":
        return cls(
            session_id=_string(payload.get("session_id")),
            turn_id=_string(payload.get("turn_id")),
            user_message=_string(payload.get("user_message")),
            assistant_message=_string(payload.get("assistant_message")),
            timestamp=_string(payload.get("timestamp")),
            project_path=_string(payload.get("project_path")),
            source=_normalize_source(payload.get("source")),
            metadata=_dict_copy(payload.get("metadata")),
        )


@dataclass(slots=True)
class SessionRecord:
    """Canonical event object for a session batch."""

    session_id: str
    turns: list[TurnRecord] = field(default_factory=list)
    source: SourceRef | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.session_id = _string(self.session_id)
        self.turns = [item if isinstance(item, TurnRecord) else TurnRecord.from_dict(item) for item in self.turns]
        self.source = _normalize_source(self.source)
        self.metadata = _dict_copy(self.metadata)
        if not self.session_id:
            raise ValueError("session_id must not be empty")
        for turn in self.turns:
            if turn.session_id != self.session_id:
                raise ValueError("all turns in a session must share the same session_id")

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "turns": [turn.to_dict() for turn in self.turns],
            "source": self.source.to_dict() if self.source else None,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "SessionRecord":
        return cls(
            session_id=_string(payload.get("session_id")),
            turns=list(payload.get("turns", [])),
            source=_normalize_source(payload.get("source")),
            metadata=_dict_copy(payload.get("metadata")),
        )


@dataclass(slots=True)
class FactRecord:
    """Stable knowledge record derived from turns or explicit operator input."""

    fact_id: str
    statement: str
    scope: str = "global"
    status: str = "active"
    source: SourceRef | None = None
    supersedes: list[str] = field(default_factory=list)
    invalidates: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.fact_id = _string(self.fact_id)
        self.statement = _string(self.statement)
        self.scope = _string(self.scope) or "global"
        self.status = _string(self.status) or "active"
        self.source = _normalize_source(self.source)
        self.supersedes = _string_list(self.supersedes)
        self.invalidates = _string_list(self.invalidates)
        self.metadata = _dict_copy(self.metadata)
        if not self.fact_id:
            raise ValueError("fact_id must not be empty")
        if not self.statement:
            raise ValueError("fact statement must not be empty")

    @property
    def search_text(self) -> str:
        return self.statement

    def to_dict(self) -> dict[str, Any]:
        return {
            "fact_id": self.fact_id,
            "statement": self.statement,
            "scope": self.scope,
            "status": self.status,
            "source": self.source.to_dict() if self.source else None,
            "supersedes": list(self.supersedes),
            "invalidates": list(self.invalidates),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "FactRecord":
        return cls(
            fact_id=_string(payload.get("fact_id")),
            statement=_string(payload.get("statement")),
            scope=_string(payload.get("scope")) or "global",
            status=_string(payload.get("status")) or "active",
            source=_normalize_source(payload.get("source")),
            supersedes=list(payload.get("supersedes", [])),
            invalidates=list(payload.get("invalidates", [])),
            metadata=_dict_copy(payload.get("metadata")),
        )


@dataclass(slots=True)
class RuleRecord:
    """Stable behavior or governance rule."""

    rule_id: str
    statement: str
    enforcement_mode: str = "warn"
    status: str = "active"
    source: SourceRef | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.rule_id = _string(self.rule_id)
        self.statement = _string(self.statement)
        self.enforcement_mode = _string(self.enforcement_mode) or "warn"
        self.status = _string(self.status) or "active"
        self.source = _normalize_source(self.source)
        self.metadata = _dict_copy(self.metadata)
        if not self.rule_id:
            raise ValueError("rule_id must not be empty")
        if not self.statement:
            raise ValueError("rule statement must not be empty")

    @property
    def search_text(self) -> str:
        return self.statement

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "statement": self.statement,
            "enforcement_mode": self.enforcement_mode,
            "status": self.status,
            "source": self.source.to_dict() if self.source else None,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "RuleRecord":
        return cls(
            rule_id=_string(payload.get("rule_id")),
            statement=_string(payload.get("statement")),
            enforcement_mode=_string(payload.get("enforcement_mode")) or "warn",
            status=_string(payload.get("status")) or "active",
            source=_normalize_source(payload.get("source")),
            metadata=_dict_copy(payload.get("metadata")),
        )


@dataclass(slots=True)
class ArtifactRecord:
    """Derived artifact such as a plan, clarification, summary, or transcript."""

    artifact_id: str
    artifact_type: str
    title: str
    body: str
    source: SourceRef | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.artifact_id = _string(self.artifact_id)
        self.artifact_type = _string(self.artifact_type)
        self.title = _string(self.title)
        self.body = _string(self.body)
        self.source = _normalize_source(self.source)
        self.metadata = _dict_copy(self.metadata)
        if not self.artifact_id:
            raise ValueError("artifact_id must not be empty")
        if not self.artifact_type:
            raise ValueError("artifact_type must not be empty")
        if not self.title and not self.body:
            raise ValueError("artifact title or body must not both be empty")

    @property
    def search_text(self) -> str:
        return "\n".join(item for item in (self.title, self.body, self.artifact_type) if item)

    def to_dict(self) -> dict[str, Any]:
        return {
            "artifact_id": self.artifact_id,
            "artifact_type": self.artifact_type,
            "title": self.title,
            "body": self.body,
            "source": self.source.to_dict() if self.source else None,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ArtifactRecord":
        return cls(
            artifact_id=_string(payload.get("artifact_id")),
            artifact_type=_string(payload.get("artifact_type")),
            title=_string(payload.get("title")),
            body=_string(payload.get("body")),
            source=_normalize_source(payload.get("source")),
            metadata=_dict_copy(payload.get("metadata")),
        )


@dataclass(slots=True)
class QueryRequest:
    """Retrieval request for direct memory lookup."""

    query: str
    session_id: str = ""
    project_path: str = ""
    top_k: int = 8
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.query = _string(self.query)
        self.session_id = _string(self.session_id)
        self.project_path = _string(self.project_path)
        self.top_k = int(self.top_k)
        self.metadata = _dict_copy(self.metadata)
        if self.top_k < 1:
            raise ValueError("query request top_k must be positive")

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "session_id": self.session_id,
            "project_path": self.project_path,
            "top_k": self.top_k,
            "metadata": dict(self.metadata),
        }


@dataclass(slots=True)
class ContextRequest:
    """Context-building request for runtime consumption."""

    query: str
    mode: str = "execution"
    session_id: str = ""
    project_path: str = ""
    top_k: int = 8
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.query = _string(self.query)
        self.mode = _string(self.mode) or "execution"
        self.session_id = _string(self.session_id)
        self.project_path = _string(self.project_path)
        self.top_k = int(self.top_k)
        self.metadata = _dict_copy(self.metadata)
        if self.top_k < 1:
            raise ValueError("context request top_k must be positive")

    def to_query_request(self) -> QueryRequest:
        return QueryRequest(
            query=self.query,
            session_id=self.session_id,
            project_path=self.project_path,
            top_k=self.top_k,
            metadata=self.metadata,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "mode": self.mode,
            "session_id": self.session_id,
            "project_path": self.project_path,
            "top_k": self.top_k,
            "metadata": dict(self.metadata),
        }


@dataclass(slots=True)
class EvidenceItem:
    """One evidence unit included in a query or context result."""

    source_type: str
    content: str
    score: float = 0.0
    source: SourceRef | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.source_type = _string(self.source_type)
        self.content = _string(self.content)
        self.score = float(self.score)
        self.source = _normalize_source(self.source)
        self.metadata = _dict_copy(self.metadata)
        if not self.source_type:
            raise ValueError("evidence source_type must not be empty")
        if not self.content:
            raise ValueError("evidence content must not be empty")

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_type": self.source_type,
            "content": self.content,
            "score": self.score,
            "source": self.source.to_dict() if self.source else None,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "EvidenceItem":
        return cls(
            source_type=_string(payload.get("source_type")),
            content=_string(payload.get("content")),
            score=float(payload.get("score", 0.0) or 0.0),
            source=_normalize_source(payload.get("source")),
            metadata=_dict_copy(payload.get("metadata")),
        )


@dataclass(slots=True)
class ContextBundle:
    """Bundle returned to a runtime after memory lookup and evidence selection."""

    query: str
    summary: str = ""
    facts: list[FactRecord] = field(default_factory=list)
    rules: list[RuleRecord] = field(default_factory=list)
    recent_turns: list[TurnRecord] = field(default_factory=list)
    artifacts: list[ArtifactRecord] = field(default_factory=list)
    evidence: list[EvidenceItem] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.query = _string(self.query)
        self.summary = _string(self.summary)
        self.facts = [item if isinstance(item, FactRecord) else FactRecord.from_dict(item) for item in self.facts]
        self.rules = [item if isinstance(item, RuleRecord) else RuleRecord.from_dict(item) for item in self.rules]
        self.recent_turns = [
            item if isinstance(item, TurnRecord) else TurnRecord.from_dict(item) for item in self.recent_turns
        ]
        self.artifacts = [
            item if isinstance(item, ArtifactRecord) else ArtifactRecord.from_dict(item) for item in self.artifacts
        ]
        self.evidence = [item if isinstance(item, EvidenceItem) else EvidenceItem.from_dict(item) for item in self.evidence]
        self.metadata = _dict_copy(self.metadata)

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "summary": self.summary,
            "facts": [fact.to_dict() for fact in self.facts],
            "rules": [rule.to_dict() for rule in self.rules],
            "recent_turns": [turn.to_dict() for turn in self.recent_turns],
            "artifacts": [artifact.to_dict() for artifact in self.artifacts],
            "evidence": [item.to_dict() for item in self.evidence],
            "metadata": dict(self.metadata),
        }
