from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping


@dataclass(slots=True)
class OmxTurnRecord:
    session_id: str
    turn_id: str
    user_message: str
    assistant_message: str
    date_text: str
    time_text: str
    timestamp: str = ""
    project_path: str = ""
    source_path: str = ""
    timezone: str = "UTC"

    def __post_init__(self) -> None:
        self.session_id = str(self.session_id).strip()
        self.turn_id = str(self.turn_id).strip()
        self.user_message = str(self.user_message).strip()
        self.assistant_message = str(self.assistant_message).strip()
        self.date_text = str(self.date_text).strip()
        self.time_text = str(self.time_text).strip()
        self.timestamp = str(self.timestamp).strip()
        self.project_path = str(self.project_path).strip()
        self.source_path = str(self.source_path).strip()
        self.timezone = str(self.timezone).strip() or "UTC"
        if not self.session_id:
            raise ValueError("session_id must not be empty")
        if not self.turn_id:
            raise ValueError("turn_id must not be empty")
        if not self.date_text:
            raise ValueError("date_text must not be empty")
        if not self.time_text:
            raise ValueError("time_text must not be empty")

    @property
    def dedupe_key(self) -> str:
        return f"{self.session_id}:{self.turn_id}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "turn_id": self.turn_id,
            "user_message": self.user_message,
            "assistant_message": self.assistant_message,
            "date_text": self.date_text,
            "time_text": self.time_text,
            "timestamp": self.timestamp,
            "project_path": self.project_path,
            "source_path": self.source_path,
            "timezone": self.timezone,
            "dedupe_key": self.dedupe_key,
        }


@dataclass(slots=True)
class OmxCheckpoint:
    version: int = 1
    last_file: str = ""
    last_offset: int = 0
    last_session_id: str = ""
    last_turn_id: str = ""
    processed_keys: list[str] = field(default_factory=list)
    file_offsets: dict[str, int] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any] | None) -> "OmxCheckpoint":
        if not isinstance(payload, Mapping):
            return cls()
        raw_keys = payload.get("processed_keys", [])
        raw_offsets = payload.get("file_offsets", {})
        return cls(
            version=int(payload.get("version", 1)),
            last_file=str(payload.get("last_file", "")).strip(),
            last_offset=int(payload.get("last_offset", 0) or 0),
            last_session_id=str(payload.get("last_session_id", "")).strip(),
            last_turn_id=str(payload.get("last_turn_id", "")).strip(),
            processed_keys=[str(item).strip() for item in raw_keys if str(item).strip()],
            file_offsets={
                str(key): int(value)
                for key, value in dict(raw_offsets).items()
                if str(key).strip()
            }
            if isinstance(raw_offsets, Mapping)
            else {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "last_file": self.last_file,
            "last_offset": self.last_offset,
            "last_session_id": self.last_session_id,
            "last_turn_id": self.last_turn_id,
            "processed_keys": list(self.processed_keys),
            "file_offsets": dict(self.file_offsets),
        }

    def has_processed(self, dedupe_key: str) -> bool:
        return dedupe_key in self.processed_keys

    def mark_processed(self, turn: OmxTurnRecord) -> None:
        if turn.dedupe_key not in self.processed_keys:
            self.processed_keys.append(turn.dedupe_key)
        self.last_session_id = turn.session_id
        self.last_turn_id = turn.turn_id
        self.last_file = turn.source_path
        if turn.source_path:
            source_path = Path(turn.source_path)
            if source_path.exists():
                file_size = source_path.stat().st_size
                self.last_offset = file_size
                self.file_offsets[str(source_path)] = file_size
