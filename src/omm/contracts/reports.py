from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .context import HeartbeatDecision, ReasoningContext
from .memory_delta import MemoryDelta


@dataclass(slots=True)
class OperationWarning:
    code: str
    message: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.code = self.code.strip()
        self.message = self.message.strip()
        self.metadata = dict(self.metadata)
        if not self.code:
            raise ValueError("warning code must not be empty")
        if not self.message:
            raise ValueError("warning message must not be empty")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class CommitReport:
    governance_files_changed: list[str] = field(default_factory=list)
    engine_operations_executed: list[str] = field(default_factory=list)
    skipped_operations: list[str] = field(default_factory=list)
    warnings: list[OperationWarning] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.governance_files_changed = [item.strip() for item in self.governance_files_changed if item.strip()]
        self.engine_operations_executed = [item.strip() for item in self.engine_operations_executed if item.strip()]
        self.skipped_operations = [item.strip() for item in self.skipped_operations if item.strip()]
        self.errors = [item.strip() for item in self.errors if item.strip()]
        for warning in self.warnings:
            if not isinstance(warning, OperationWarning):
                raise TypeError("warnings must contain OperationWarning instances")

    @property
    def ok(self) -> bool:
        return not self.errors

    def merge(self, other: "CommitReport") -> None:
        self.governance_files_changed.extend(other.governance_files_changed)
        self.engine_operations_executed.extend(other.engine_operations_executed)
        self.skipped_operations.extend(other.skipped_operations)
        self.warnings.extend(other.warnings)
        self.errors.extend(other.errors)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "governance_files_changed": self.governance_files_changed,
            "engine_operations_executed": self.engine_operations_executed,
            "skipped_operations": self.skipped_operations,
            "warnings": [warning.to_dict() for warning in self.warnings],
            "errors": self.errors,
        }


@dataclass(slots=True)
class DecayReviewItem:
    layer: str
    entry_id: str
    path: str
    age_days: int
    retention_bucket: str
    recommended_action: str
    applied_action: str = "none"
    distilled: bool = False
    provenance_preserved: bool = False
    reason_codes: list[str] = field(default_factory=list)
    archive_path: str = ""

    def __post_init__(self) -> None:
        self.layer = self.layer.strip()
        self.entry_id = self.entry_id.strip()
        self.path = self.path.strip()
        self.retention_bucket = self.retention_bucket.strip()
        self.recommended_action = self.recommended_action.strip()
        self.applied_action = self.applied_action.strip()
        self.reason_codes = [item.strip() for item in self.reason_codes if item.strip()]
        self.archive_path = self.archive_path.strip()
        if not self.layer:
            raise ValueError("layer must not be empty")
        if not self.entry_id:
            raise ValueError("entry_id must not be empty")
        if not self.path:
            raise ValueError("path must not be empty")
        if self.age_days < 0:
            raise ValueError("age_days must not be negative")
        if self.retention_bucket not in {"recent_window", "review_window", "past_decay_threshold"}:
            raise ValueError("retention_bucket must be recent_window, review_window, or past_decay_threshold")
        if self.recommended_action not in {"keep", "archive"}:
            raise ValueError("recommended_action must be keep or archive")
        if self.applied_action not in {"none", "archived", "skipped"}:
            raise ValueError("applied_action must be none, archived, or skipped")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class DecayRunResult:
    date_text: str
    apply: bool
    archive_root: str
    audit_log_path: str
    items: list[DecayReviewItem] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)
    warnings: list[OperationWarning] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.date_text = self.date_text.strip()
        self.archive_root = self.archive_root.strip()
        self.audit_log_path = self.audit_log_path.strip()
        self.summary = dict(self.summary)
        self.errors = [item.strip() for item in self.errors if item.strip()]
        for item in self.items:
            if not isinstance(item, DecayReviewItem):
                raise TypeError("items must contain DecayReviewItem instances")
        for warning in self.warnings:
            if not isinstance(warning, OperationWarning):
                raise TypeError("warnings must contain OperationWarning instances")
        if not self.date_text:
            raise ValueError("date_text must not be empty")
        if not self.archive_root:
            raise ValueError("archive_root must not be empty")
        if not self.audit_log_path:
            raise ValueError("audit_log_path must not be empty")

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "date_text": self.date_text,
            "apply": self.apply,
            "archive_root": self.archive_root,
            "audit_log_path": self.audit_log_path,
            "summary": self.summary,
            "items": [item.to_dict() for item in self.items],
            "warnings": [warning.to_dict() for warning in self.warnings],
            "errors": self.errors,
        }


@dataclass(slots=True)
class HeartbeatRunResult:
    decision: HeartbeatDecision
    context: ReasoningContext
    prompt: str
    delta: MemoryDelta
    commit_report: CommitReport

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision.to_dict(),
            "context": self.context.to_dict(),
            "prompt": self.prompt,
            "delta": self.delta.to_dict(),
            "commit_report": self.commit_report.to_dict(),
        }
