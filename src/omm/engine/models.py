from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class EngineWriteRequest:
    user_id: str
    session_id: str
    user_message: str
    assistant_message: str = ""
    auto_consolidate: bool = False
    auto_profile: bool = False

    def __post_init__(self) -> None:
        self.user_id = self.user_id.strip()
        self.session_id = self.session_id.strip()
        self.user_message = self.user_message.strip()
        self.assistant_message = self.assistant_message.strip()
        if not self.user_id:
            raise ValueError("engine write request requires user_id")
        if not self.session_id:
            raise ValueError("engine write request requires session_id")
        if not self.user_message:
            raise ValueError("engine write request requires user_message")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class EngineWriteResult:
    events_count: int
    consolidated_pages_count: int
    profile: dict[str, Any] | None
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class EngineRetrievalRequest:
    user_id: str
    query: str
    session_id: str | None = None

    def __post_init__(self) -> None:
        self.user_id = self.user_id.strip()
        self.query = self.query.strip()
        self.session_id = self.session_id.strip() if self.session_id else None
        if not self.user_id:
            raise ValueError("engine retrieval request requires user_id")
        if not self.query:
            raise ValueError("engine retrieval request requires query")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class EngineRetrievalHit:
    source: str
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.source = self.source.strip()
        self.content = self.content.strip()
        self.metadata = dict(self.metadata)
        if not self.source:
            raise ValueError("engine retrieval hit requires source")
        if not self.content:
            raise ValueError("engine retrieval hit requires content")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class EngineRetrievalResult:
    query_intent: str
    profile: dict[str, Any] | None
    hits: list[EngineRetrievalHit] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.query_intent = self.query_intent.strip() or "general"
        self.hits = list(self.hits)
        self.raw = dict(self.raw)

    def to_dict(self) -> dict[str, Any]:
        return {
            "query_intent": self.query_intent,
            "profile": self.profile,
            "hits": [hit.to_dict() for hit in self.hits],
            "raw": self.raw,
        }


@dataclass(slots=True)
class EngineProfileResult:
    user_id: str
    profile: dict[str, Any] | None

    def __post_init__(self) -> None:
        self.user_id = self.user_id.strip()
        if not self.user_id:
            raise ValueError("engine profile result requires user_id")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class EngineConsolidationResult:
    page_count: int
    raw: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.raw = list(self.raw)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class EngineHealthReport:
    ok: bool
    provider: str
    raw: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.provider = self.provider.strip() or "unknown"
        self.raw = dict(self.raw)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
