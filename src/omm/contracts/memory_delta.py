from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import re
from typing import Any, Mapping

from .clarification import ClarificationEntryDelta

def _ensure_dict(value: Mapping[str, Any] | None) -> dict[str, Any]:
    return dict(value) if value else {}


def _ensure_list(value: list[str] | tuple[str, ...] | None) -> list[str]:
    return list(value) if value else []


def _clean_text(value: str | None, *, field_name: str, allow_empty: bool = False) -> str:
    text = (value or "").strip()
    if not allow_empty and not text:
        raise ValueError(f"{field_name} must not be empty")
    return text


def _normalize_identifier(value: str | None, *, field_name: str, allow_empty: bool = False) -> str:
    text = (value or "").strip()
    if not text:
        if allow_empty:
            return ""
        raise ValueError(f"{field_name} must not be empty")
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", text) is None:
        raise ValueError(
            f"{field_name} must match [A-Za-z0-9][A-Za-z0-9._-]*"
        )
    return text


def _validate_date_text(date_text: str) -> str:
    normalized = date_text.strip()
    datetime.strptime(normalized, "%Y-%m-%d")
    return normalized


def _validate_week_text(week_text: str) -> str:
    normalized = week_text.strip().upper()
    match = re.fullmatch(r"(\d{4})-W(\d{2})", normalized)
    if match is None:
        raise ValueError("weekly_summary.week must use YYYY-Www format")
    datetime.fromisocalendar(int(match.group(1)), int(match.group(2)), 1)
    return normalized


def _normalize_project_name(project: str) -> str:
    normalized = " ".join(project.split()).strip()
    if not normalized:
        raise ValueError("project_summary.project must not be empty")
    return normalized


def _normalize_optional_project_name(value: str | None, *, field_name: str) -> str:
    normalized = " ".join((value or "").split()).strip()
    if not normalized:
        return ""
    return normalized


def _normalize_rule_type(value: str | None) -> str:
    return _normalize_status(
        value,
        field_name="rule_candidate.rule_type",
        allowed={
            "user_preference",
            "governance_rule",
            "workflow_rule",
            "retrieval_rule",
            "safety_rule",
            "scientific_rule",
            "anti_pattern",
            "operator_rule",
        },
    )


def _normalize_rule_scope(value: str | None) -> str:
    return _normalize_status(
        value,
        field_name="rule_candidate.scope",
        allowed={"global", "user", "project", "plan", "task_type"},
    )


def _normalize_rule_strength(value: str | None) -> str:
    return _normalize_status(
        value,
        field_name="rule_candidate.strength",
        allowed={"soft", "default", "strong", "hard"},
    )


def _normalize_rule_candidate_status(value: str | None) -> str:
    return _normalize_status(
        value,
        field_name="rule_candidate.status",
        allowed={"candidate", "promoted", "rejected", "superseded", "expired"},
    )


def _normalize_constraint_rule_status(value: str | None) -> str:
    return _normalize_status(
        value,
        field_name="constraint_rule.status",
        allowed={"active", "superseded", "expired", "rejected"},
    )


def _normalize_fact_scope(value: str | None) -> str:
    return _normalize_status(
        value,
        field_name="fact_record.scope",
        allowed={"user", "durable"},
    )


def _normalize_fact_status(value: str | None) -> str:
    return _normalize_status(
        value or "active",
        field_name="fact_record.status",
        allowed={"active", "superseded", "invalidated", "expired"},
    )


def _normalize_rule_enforcement(value: str | None) -> str:
    return _normalize_status(
        value or "warn",
        field_name="constraint_rule.enforcement_mode",
        allowed={"warn", "acknowledge", "block"},
    )


def _normalize_status(value: str | None, *, field_name: str, allowed: set[str]) -> str:
    normalized = re.sub(r"[\s-]+", "_", _clean_text(value, field_name=field_name)).casefold()
    if normalized not in allowed:
        allowed_text = ", ".join(sorted(allowed))
        raise ValueError(f"{field_name} must be one of: {allowed_text}")
    return normalized


def _normalize_optional_date_text(value: str | None, *, field_name: str) -> str:
    normalized = (value or "").strip()
    if not normalized:
        return ""
    try:
        return _validate_date_text(normalized)
    except ValueError as exc:
        raise ValueError(f"{field_name} must use YYYY-MM-DD format") from exc


def _normalize_timestamp_text(value: str | None, *, field_name: str) -> str:
    normalized = (value or "").strip()
    if not normalized:
        raise ValueError(f"{field_name} must not be empty")
    try:
        datetime.fromisoformat(normalized.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} must use ISO timestamp format") from exc
    return normalized


@dataclass(slots=True)
class DailyEntryDelta:
    focus: str
    operations: str
    decisions: str
    artifacts: str
    next: str

    def __post_init__(self) -> None:
        self.focus = _clean_text(self.focus, field_name="daily_entry.focus")
        self.operations = _clean_text(self.operations, field_name="daily_entry.operations")
        self.decisions = _clean_text(self.decisions, field_name="daily_entry.decisions")
        self.artifacts = _clean_text(self.artifacts, field_name="daily_entry.artifacts", allow_empty=True)
        self.next = _clean_text(self.next, field_name="daily_entry.next")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "DailyEntryDelta":
        return cls(
            focus=str(payload.get("focus", "")),
            operations=str(payload.get("operations", "")),
            decisions=str(payload.get("decisions", "")),
            artifacts=str(payload.get("artifacts", "")),
            next=str(payload.get("next", "")),
        )


@dataclass(slots=True)
class UserLogDelta:
    request: str
    outcome: str
    operations: str
    changes: str
    verification: str
    deliverables: str
    remaining: str
    session_id: str = ""
    turn_id: str = ""
    full_user_message: str = ""
    full_assistant_message: str = ""

    def __post_init__(self) -> None:
        self.request = _clean_text(self.request, field_name="user_log.request")
        self.outcome = _clean_text(self.outcome, field_name="user_log.outcome")
        self.operations = _clean_text(self.operations, field_name="user_log.operations")
        self.changes = _clean_text(self.changes, field_name="user_log.changes", allow_empty=True)
        self.verification = _clean_text(self.verification, field_name="user_log.verification", allow_empty=True)
        self.deliverables = _clean_text(self.deliverables, field_name="user_log.deliverables", allow_empty=True)
        self.remaining = _clean_text(self.remaining, field_name="user_log.remaining", allow_empty=True)
        self.session_id = _normalize_identifier(self.session_id, field_name="user_log.session_id", allow_empty=True)
        self.turn_id = _normalize_identifier(self.turn_id, field_name="user_log.turn_id", allow_empty=True)
        self.full_user_message = _clean_text(
            self.full_user_message,
            field_name="user_log.full_user_message",
            allow_empty=True,
        )
        self.full_assistant_message = _clean_text(
            self.full_assistant_message,
            field_name="user_log.full_assistant_message",
            allow_empty=True,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "UserLogDelta":
        return cls(
            request=str(payload.get("request", "")),
            outcome=str(payload.get("outcome", "")),
            operations=str(payload.get("operations", "")),
            changes=str(payload.get("changes", "")),
            verification=str(payload.get("verification", "")),
            deliverables=str(payload.get("deliverables", "")),
            remaining=str(payload.get("remaining", "")),
            session_id=str(payload.get("session_id", "")),
            turn_id=str(payload.get("turn_id", "")),
            full_user_message=str(payload.get("full_user_message", "")),
            full_assistant_message=str(payload.get("full_assistant_message", "")),
        )


@dataclass(slots=True)
class WeeklySummaryDelta:
    week: str
    summary: str
    key_points: list[str] = field(default_factory=list)
    next_steps: list[str] = field(default_factory=list)
    source_dates: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.week = _validate_week_text(self.week)
        self.summary = _clean_text(self.summary, field_name="weekly_summary.summary")
        self.key_points = [
            _clean_text(item, field_name="weekly_summary.key_points[]") for item in _ensure_list(self.key_points)
        ]
        self.next_steps = [
            _clean_text(item, field_name="weekly_summary.next_steps[]") for item in _ensure_list(self.next_steps)
        ]
        self.source_dates = [_validate_date_text(item) for item in _ensure_list(self.source_dates)]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "WeeklySummaryDelta":
        return cls(
            week=str(payload.get("week", "")),
            summary=str(payload.get("summary", "")),
            key_points=_ensure_list(payload.get("key_points")),  # type: ignore[arg-type]
            next_steps=_ensure_list(payload.get("next_steps")),  # type: ignore[arg-type]
            source_dates=_ensure_list(payload.get("source_dates")),  # type: ignore[arg-type]
        )


@dataclass(slots=True)
class ProjectSummaryDelta:
    project: str
    summary: str
    key_points: list[str] = field(default_factory=list)
    next_steps: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.project = _normalize_project_name(self.project)
        self.summary = _clean_text(self.summary, field_name="project_summary.summary")
        self.key_points = [
            _clean_text(item, field_name="project_summary.key_points[]") for item in _ensure_list(self.key_points)
        ]
        self.next_steps = [
            _clean_text(item, field_name="project_summary.next_steps[]") for item in _ensure_list(self.next_steps)
        ]
        self.tags = [
            _clean_text(item, field_name="project_summary.tags[]") for item in _ensure_list(self.tags)
        ]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ProjectSummaryDelta":
        return cls(
            project=str(payload.get("project", "")),
            summary=str(payload.get("summary", "")),
            key_points=_ensure_list(payload.get("key_points")),  # type: ignore[arg-type]
            next_steps=_ensure_list(payload.get("next_steps")),  # type: ignore[arg-type]
            tags=_ensure_list(payload.get("tags")),  # type: ignore[arg-type]
        )


@dataclass(slots=True)
class WorkUnitDelta:
    work_unit_id: str
    title: str
    plan_id: str = ""
    status: str = "pending"
    summary: str = ""
    notes: str = ""
    artifacts: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.work_unit_id = _normalize_identifier(self.work_unit_id, field_name="work_unit.work_unit_id")
        self.plan_id = _normalize_identifier(
            self.plan_id,
            field_name="work_unit.plan_id",
            allow_empty=True,
        )
        self.title = _clean_text(self.title, field_name="work_unit.title")
        self.status = _normalize_status(
            self.status,
            field_name="work_unit.status",
            allowed={"pending", "in_progress", "completed", "blocked", "cancelled"},
        )
        self.summary = _clean_text(self.summary, field_name="work_unit.summary", allow_empty=True)
        self.notes = _clean_text(self.notes, field_name="work_unit.notes", allow_empty=True)
        self.artifacts = [
            _clean_text(item, field_name="work_unit.artifacts[]") for item in _ensure_list(self.artifacts)
        ]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "WorkUnitDelta":
        return cls(
            work_unit_id=str(payload.get("work_unit_id", "")),
            title=str(payload.get("title", "")),
            plan_id=str(payload.get("plan_id", "")),
            status=str(payload.get("status", "pending")),
            summary=str(payload.get("summary", "")),
            notes=str(payload.get("notes", "")),
            artifacts=_ensure_list(payload.get("artifacts")),  # type: ignore[arg-type]
        )


@dataclass(slots=True)
class TaskPlanDelta:
    plan_id: str
    title: str
    goal: str
    status: str = "active"
    summary: str = ""
    current_work_unit_id: str = ""
    work_units: list[WorkUnitDelta] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.plan_id = _normalize_identifier(self.plan_id, field_name="plan.plan_id")
        self.title = _clean_text(self.title, field_name="plan.title")
        self.goal = _clean_text(self.goal, field_name="plan.goal")
        self.status = _normalize_status(
            self.status,
            field_name="plan.status",
            allowed={"draft", "active", "completed", "blocked", "archived"},
        )
        self.summary = _clean_text(self.summary, field_name="plan.summary", allow_empty=True)
        self.current_work_unit_id = _normalize_identifier(
            self.current_work_unit_id,
            field_name="plan.current_work_unit_id",
            allow_empty=True,
        )
        self.work_units = list(self.work_units)
        work_unit_ids: set[str] = set()
        for work_unit in self.work_units:
            if not isinstance(work_unit, WorkUnitDelta):
                raise TypeError("plan.work_units must contain WorkUnitDelta values")
            if work_unit.work_unit_id in work_unit_ids:
                raise ValueError("plan.work_units must not contain duplicate work_unit_id values")
            work_unit_ids.add(work_unit.work_unit_id)
            if work_unit.plan_id and work_unit.plan_id != self.plan_id:
                raise ValueError("plan.work_units[].plan_id must match plan.plan_id when provided")
            if not work_unit.plan_id:
                work_unit.plan_id = self.plan_id
        if self.current_work_unit_id and self.current_work_unit_id not in work_unit_ids:
            raise ValueError("plan.current_work_unit_id must reference an existing work unit")

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "title": self.title,
            "goal": self.goal,
            "status": self.status,
            "summary": self.summary,
            "current_work_unit_id": self.current_work_unit_id,
            "work_units": [item.to_dict() for item in self.work_units],
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "TaskPlanDelta":
        work_units_payload = payload.get("work_units")
        return cls(
            plan_id=str(payload.get("plan_id", "")),
            title=str(payload.get("title", "")),
            goal=str(payload.get("goal", "")),
            status=str(payload.get("status", "active")),
            summary=str(payload.get("summary", "")),
            current_work_unit_id=str(payload.get("current_work_unit_id", "")),
            work_units=[
                WorkUnitDelta.from_dict(item)
                for item in work_units_payload
                if isinstance(item, Mapping)
            ]
            if isinstance(work_units_payload, list)
            else [],
        )


@dataclass(slots=True)
class TranscriptEntryDelta:
    turn_id: str
    user_message: str
    assistant_message: str
    plan_id: str = ""
    work_unit_id: str = ""
    response_used_backend: bool = False
    response_backend_name: str = ""
    response_backend_capabilities: dict[str, Any] = field(default_factory=dict)
    response_backend_permission_context: dict[str, Any] = field(default_factory=dict)
    response_backend_activity: list[dict[str, Any]] = field(default_factory=list)
    response_backend_policy_violations: list[dict[str, Any]] = field(default_factory=list)
    response_used_fallback: bool = False
    response_backend_error: str = ""

    def __post_init__(self) -> None:
        self.turn_id = _normalize_identifier(self.turn_id, field_name="transcript.turn_id")
        self.user_message = _clean_text(self.user_message, field_name="transcript.user_message")
        self.assistant_message = _clean_text(
            self.assistant_message,
            field_name="transcript.assistant_message",
            allow_empty=True,
        )
        self.plan_id = _normalize_identifier(
            self.plan_id,
            field_name="transcript.plan_id",
            allow_empty=True,
        )
        self.work_unit_id = _normalize_identifier(
            self.work_unit_id,
            field_name="transcript.work_unit_id",
            allow_empty=True,
        )
        self.response_backend_name = _clean_text(
            self.response_backend_name,
            field_name="transcript.response_backend_name",
            allow_empty=True,
        )
        self.response_backend_capabilities = _ensure_dict(self.response_backend_capabilities)
        self.response_backend_permission_context = _ensure_dict(self.response_backend_permission_context)
        normalized_activity: list[dict[str, Any]] = []
        for item in self.response_backend_activity:
            if not isinstance(item, Mapping):
                raise TypeError("transcript.response_backend_activity must contain mapping items")
            normalized_activity.append(dict(item))
        self.response_backend_activity = normalized_activity
        normalized_violations: list[dict[str, Any]] = []
        for item in self.response_backend_policy_violations:
            if not isinstance(item, Mapping):
                raise TypeError("transcript.response_backend_policy_violations must contain mapping items")
            normalized_violations.append(dict(item))
        self.response_backend_policy_violations = normalized_violations
        self.response_backend_error = _clean_text(
            self.response_backend_error,
            field_name="transcript.response_backend_error",
            allow_empty=True,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "TranscriptEntryDelta":
        return cls(
            turn_id=str(payload.get("turn_id", "")),
            user_message=str(payload.get("user_message", "")),
            assistant_message=str(payload.get("assistant_message", "")),
            plan_id=str(payload.get("plan_id", "")),
            work_unit_id=str(payload.get("work_unit_id", "")),
            response_used_backend=bool(payload.get("response_used_backend", False)),
            response_backend_name=str(payload.get("response_backend_name", "")),
            response_backend_capabilities=_ensure_dict(payload.get("response_backend_capabilities")),  # type: ignore[arg-type]
            response_backend_permission_context=_ensure_dict(  # type: ignore[arg-type]
                payload.get("response_backend_permission_context")
            ),
            response_backend_activity=[
                dict(item)
                for item in payload.get("response_backend_activity", [])
                if isinstance(item, Mapping)
            ]
            if isinstance(payload.get("response_backend_activity"), list)
            else [],
            response_backend_policy_violations=[
                dict(item)
                for item in payload.get("response_backend_policy_violations", [])
                if isinstance(item, Mapping)
            ]
            if isinstance(payload.get("response_backend_policy_violations"), list)
            else [],
            response_used_fallback=bool(payload.get("response_used_fallback", False)),
            response_backend_error=str(payload.get("response_backend_error", "")),
        )


@dataclass(slots=True)
class SessionManifestDelta:
    session_id: str
    user_id: str
    updated_at: str
    last_turn_id: str
    last_request_id: str = ""
    current_query: str = ""
    current_goal: str = ""
    active_plan_id: str = ""
    active_work_unit_id: str = ""
    active_artifacts: list[str] = field(default_factory=list)
    operator_profile: str = ""
    retrieval_profile: str = ""
    host_backend_profile: str = ""
    backend_name: str = ""
    backend_execution_mode: str = ""
    backend_sandbox_mode: str = ""
    backend_permission_mode: str = ""
    audit_posture: str = ""
    backend_mutation_approved: bool = False
    response_used_backend: bool = False
    response_used_fallback: bool = False
    transcript_date: str = ""
    transcript_path: str = ""

    def __post_init__(self) -> None:
        self.session_id = _normalize_identifier(self.session_id, field_name="session_manifest.session_id")
        self.user_id = _normalize_identifier(self.user_id, field_name="session_manifest.user_id")
        self.updated_at = _normalize_timestamp_text(self.updated_at, field_name="session_manifest.updated_at")
        self.last_turn_id = _normalize_identifier(self.last_turn_id, field_name="session_manifest.last_turn_id")
        self.last_request_id = _normalize_identifier(
            self.last_request_id,
            field_name="session_manifest.last_request_id",
            allow_empty=True,
        )
        self.current_query = _clean_text(
            self.current_query,
            field_name="session_manifest.current_query",
            allow_empty=True,
        )
        self.current_goal = _clean_text(
            self.current_goal,
            field_name="session_manifest.current_goal",
            allow_empty=True,
        )
        self.active_plan_id = _normalize_identifier(
            self.active_plan_id,
            field_name="session_manifest.active_plan_id",
            allow_empty=True,
        )
        self.active_work_unit_id = _normalize_identifier(
            self.active_work_unit_id,
            field_name="session_manifest.active_work_unit_id",
            allow_empty=True,
        )
        self.active_artifacts = [
            _clean_text(item, field_name="session_manifest.active_artifacts[]")
            for item in _ensure_list(self.active_artifacts)
        ]
        self.operator_profile = _clean_text(
            self.operator_profile,
            field_name="session_manifest.operator_profile",
            allow_empty=True,
        )
        self.retrieval_profile = _clean_text(
            self.retrieval_profile,
            field_name="session_manifest.retrieval_profile",
            allow_empty=True,
        )
        self.host_backend_profile = _clean_text(
            self.host_backend_profile,
            field_name="session_manifest.host_backend_profile",
            allow_empty=True,
        )
        self.backend_name = _clean_text(
            self.backend_name,
            field_name="session_manifest.backend_name",
            allow_empty=True,
        )
        self.backend_execution_mode = _clean_text(
            self.backend_execution_mode,
            field_name="session_manifest.backend_execution_mode",
            allow_empty=True,
        )
        self.backend_sandbox_mode = _clean_text(
            self.backend_sandbox_mode,
            field_name="session_manifest.backend_sandbox_mode",
            allow_empty=True,
        )
        self.backend_permission_mode = _clean_text(
            self.backend_permission_mode,
            field_name="session_manifest.backend_permission_mode",
            allow_empty=True,
        )
        self.audit_posture = _clean_text(
            self.audit_posture,
            field_name="session_manifest.audit_posture",
            allow_empty=True,
        )
        self.transcript_date = _normalize_optional_date_text(
            self.transcript_date,
            field_name="session_manifest.transcript_date",
        )
        self.transcript_path = _clean_text(
            self.transcript_path,
            field_name="session_manifest.transcript_path",
            allow_empty=True,
        )
        if not self.current_goal:
            self.current_goal = self.current_query

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "SessionManifestDelta":
        return cls(
            session_id=str(payload.get("session_id", "")),
            user_id=str(payload.get("user_id", "")),
            updated_at=str(payload.get("updated_at", "")),
            last_turn_id=str(payload.get("last_turn_id", "")),
            last_request_id=str(payload.get("last_request_id", "")),
            current_query=str(payload.get("current_query", "")),
            current_goal=str(payload.get("current_goal", "")),
            active_plan_id=str(payload.get("active_plan_id", "")),
            active_work_unit_id=str(payload.get("active_work_unit_id", "")),
            active_artifacts=_ensure_list(payload.get("active_artifacts")),  # type: ignore[arg-type]
            operator_profile=str(payload.get("operator_profile", "")),
            retrieval_profile=str(payload.get("retrieval_profile", "")),
            host_backend_profile=str(payload.get("host_backend_profile", "")),
            backend_name=str(payload.get("backend_name", "")),
            backend_execution_mode=str(payload.get("backend_execution_mode", "")),
            backend_sandbox_mode=str(payload.get("backend_sandbox_mode", "")),
            backend_permission_mode=str(payload.get("backend_permission_mode", "")),
            audit_posture=str(payload.get("audit_posture", "")),
            backend_mutation_approved=bool(payload.get("backend_mutation_approved", False)),
            response_used_backend=bool(payload.get("response_used_backend", False)),
            response_used_fallback=bool(payload.get("response_used_fallback", False)),
            transcript_date=str(payload.get("transcript_date", "")),
            transcript_path=str(payload.get("transcript_path", "")),
        )


@dataclass(slots=True)
class KnowledgeEntryDelta:
    entry_id: str
    title: str
    summary: str
    details: str = ""
    sources: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    confidence: str = ""

    def __post_init__(self) -> None:
        self.entry_id = _normalize_identifier(self.entry_id, field_name="knowledge.entry_id")
        self.title = _clean_text(self.title, field_name="knowledge.title")
        self.summary = _clean_text(self.summary, field_name="knowledge.summary")
        self.details = _clean_text(self.details, field_name="knowledge.details", allow_empty=True)
        self.sources = [_clean_text(item, field_name="knowledge.sources[]") for item in _ensure_list(self.sources)]
        self.tags = [_clean_text(item, field_name="knowledge.tags[]") for item in _ensure_list(self.tags)]
        self.confidence = _clean_text(
            self.confidence,
            field_name="knowledge.confidence",
            allow_empty=True,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "KnowledgeEntryDelta":
        return cls(
            entry_id=str(payload.get("entry_id", "")),
            title=str(payload.get("title", "")),
            summary=str(payload.get("summary", "")),
            details=str(payload.get("details", "")),
            sources=_ensure_list(payload.get("sources")),  # type: ignore[arg-type]
            tags=_ensure_list(payload.get("tags")),  # type: ignore[arg-type]
            confidence=str(payload.get("confidence", "")),
        )


@dataclass(slots=True)
class PreferenceCandidateDelta:
    candidate_id: str
    fact: str
    evidence_score: int = 1
    observation_count: int = 1
    status: str = "candidate"
    rationale: str = ""
    evidence: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.candidate_id = _normalize_identifier(self.candidate_id, field_name="preference_candidate.candidate_id")
        self.fact = _clean_text(self.fact, field_name="preference_candidate.fact")
        self.rationale = _clean_text(
            self.rationale,
            field_name="preference_candidate.rationale",
            allow_empty=True,
        )
        self.evidence = [
            _clean_text(item, field_name="preference_candidate.evidence[]")
            for item in _ensure_list(self.evidence)
        ]
        self.evidence_score = int(self.evidence_score)
        self.observation_count = int(self.observation_count)
        self.status = _clean_text(self.status, field_name="preference_candidate.status").replace("-", "_")
        if self.evidence_score < 1:
            raise ValueError("preference_candidate.evidence_score must be at least 1")
        if self.observation_count < 1:
            raise ValueError("preference_candidate.observation_count must be at least 1")
        if self.status not in {"candidate", "promoted"}:
            raise ValueError("preference_candidate.status must be one of: candidate, promoted")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "PreferenceCandidateDelta":
        return cls(
            candidate_id=str(payload.get("candidate_id", "")),
            fact=str(payload.get("fact", "")),
            evidence_score=int(payload.get("evidence_score", 1)),
            observation_count=int(payload.get("observation_count", 1)),
            status=str(payload.get("status", "candidate")),
            rationale=str(payload.get("rationale", "")),
            evidence=_ensure_list(payload.get("evidence")),  # type: ignore[arg-type]
        )


@dataclass(slots=True)
class FactRecordDelta:
    fact_id: str
    statement: str
    scope: str
    status: str = "active"
    summary: str = ""
    details: str = ""
    source_refs: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    evidence_score: int = 1
    observation_count: int = 1
    supersedes: list[str] = field(default_factory=list)
    invalidates: list[str] = field(default_factory=list)
    superseded_by: str = ""
    invalidated_by: str = ""
    valid_from: str = ""
    valid_until: str = ""

    def __post_init__(self) -> None:
        self.fact_id = _normalize_identifier(self.fact_id, field_name="fact_record.fact_id")
        self.statement = _clean_text(self.statement, field_name="fact_record.statement")
        self.scope = _normalize_fact_scope(self.scope)
        self.status = _normalize_fact_status(self.status)
        self.summary = _clean_text(self.summary, field_name="fact_record.summary", allow_empty=True)
        self.details = _clean_text(self.details, field_name="fact_record.details", allow_empty=True)
        self.source_refs = [
            _clean_text(item, field_name="fact_record.source_refs[]")
            for item in _ensure_list(self.source_refs)
        ]
        self.evidence = [
            _clean_text(item, field_name="fact_record.evidence[]")
            for item in _ensure_list(self.evidence)
        ]
        self.evidence_score = int(self.evidence_score)
        self.observation_count = int(self.observation_count)
        self.supersedes = [
            _normalize_identifier(item, field_name="fact_record.supersedes[]")
            for item in _ensure_list(self.supersedes)
        ]
        self.invalidates = [
            _normalize_identifier(item, field_name="fact_record.invalidates[]")
            for item in _ensure_list(self.invalidates)
        ]
        self.superseded_by = _normalize_identifier(
            self.superseded_by,
            field_name="fact_record.superseded_by",
            allow_empty=True,
        )
        self.invalidated_by = _normalize_identifier(
            self.invalidated_by,
            field_name="fact_record.invalidated_by",
            allow_empty=True,
        )
        self.valid_from = _normalize_optional_date_text(self.valid_from, field_name="fact_record.valid_from")
        self.valid_until = _normalize_optional_date_text(self.valid_until, field_name="fact_record.valid_until")
        if self.evidence_score < 1:
            raise ValueError("fact_record.evidence_score must be at least 1")
        if self.observation_count < 1:
            raise ValueError("fact_record.observation_count must be at least 1")
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            raise ValueError("fact_record.valid_until must not be earlier than valid_from")
        if self.status == "active" and (self.superseded_by or self.invalidated_by):
            raise ValueError("active fact_record must not carry superseded_by or invalidated_by")
        if self.status == "superseded":
            if not self.superseded_by:
                raise ValueError("superseded fact_record requires superseded_by")
            if self.invalidated_by:
                raise ValueError("superseded fact_record must not also carry invalidated_by")
        if self.status == "invalidated":
            if not self.invalidated_by:
                raise ValueError("invalidated fact_record requires invalidated_by")
            if self.superseded_by:
                raise ValueError("invalidated fact_record must not also carry superseded_by")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "FactRecordDelta":
        return cls(
            fact_id=str(payload.get("fact_id", "")),
            statement=str(payload.get("statement", "")),
            scope=str(payload.get("scope", "")),
            status=str(payload.get("status", "active")),
            summary=str(payload.get("summary", "")),
            details=str(payload.get("details", "")),
            source_refs=_ensure_list(payload.get("source_refs")),  # type: ignore[arg-type]
            evidence=_ensure_list(payload.get("evidence")),  # type: ignore[arg-type]
            evidence_score=int(payload.get("evidence_score", 1)),
            observation_count=int(payload.get("observation_count", 1)),
            supersedes=_ensure_list(payload.get("supersedes")),  # type: ignore[arg-type]
            invalidates=_ensure_list(payload.get("invalidates")),  # type: ignore[arg-type]
            superseded_by=str(payload.get("superseded_by", "")),
            invalidated_by=str(payload.get("invalidated_by", "")),
            valid_from=str(payload.get("valid_from", "")),
            valid_until=str(payload.get("valid_until", "")),
        )


@dataclass(slots=True)
class RuleCandidateDelta:
    rule_id: str
    statement: str
    rule_type: str
    scope: str
    strength: str
    status: str = "candidate"
    evidence_score: int = 1
    observation_count: int = 1
    rationale: str = ""
    evidence: list[str] = field(default_factory=list)
    source_refs: list[str] = field(default_factory=list)
    trigger_patterns: list[str] = field(default_factory=list)
    conflicts_with: list[str] = field(default_factory=list)
    supersedes: list[str] = field(default_factory=list)
    requires_confirmation: bool = False

    def __post_init__(self) -> None:
        self.rule_id = _normalize_identifier(self.rule_id, field_name="rule_candidate.rule_id")
        self.statement = _clean_text(self.statement, field_name="rule_candidate.statement")
        self.rule_type = _normalize_rule_type(self.rule_type)
        self.scope = _normalize_rule_scope(self.scope)
        self.strength = _normalize_rule_strength(self.strength)
        self.status = _normalize_rule_candidate_status(self.status)
        self.rationale = _clean_text(
            self.rationale,
            field_name="rule_candidate.rationale",
            allow_empty=True,
        )
        self.evidence = [
            _clean_text(item, field_name="rule_candidate.evidence[]")
            for item in _ensure_list(self.evidence)
        ]
        self.source_refs = [
            _clean_text(item, field_name="rule_candidate.source_refs[]")
            for item in _ensure_list(self.source_refs)
        ]
        self.trigger_patterns = [
            _clean_text(item, field_name="rule_candidate.trigger_patterns[]")
            for item in _ensure_list(self.trigger_patterns)
        ]
        self.conflicts_with = [
            _normalize_identifier(item, field_name="rule_candidate.conflicts_with[]")
            for item in _ensure_list(self.conflicts_with)
        ]
        self.supersedes = [
            _normalize_identifier(item, field_name="rule_candidate.supersedes[]")
            for item in _ensure_list(self.supersedes)
        ]
        self.evidence_score = int(self.evidence_score)
        self.observation_count = int(self.observation_count)
        if self.evidence_score < 1:
            raise ValueError("rule_candidate.evidence_score must be at least 1")
        if self.observation_count < 1:
            raise ValueError("rule_candidate.observation_count must be at least 1")

    def is_ready_for_promotion_review(self) -> bool:
        return self.evidence_score >= 3 and self.observation_count >= 2

    def can_auto_promote(self) -> bool:
        return self.is_ready_for_promotion_review() and not self.requires_confirmation

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "RuleCandidateDelta":
        return cls(
            rule_id=str(payload.get("rule_id", "")),
            statement=str(payload.get("statement", "")),
            rule_type=str(payload.get("rule_type", "")),
            scope=str(payload.get("scope", "")),
            strength=str(payload.get("strength", "")),
            status=str(payload.get("status", "candidate")),
            evidence_score=int(payload.get("evidence_score", 1)),
            observation_count=int(payload.get("observation_count", 1)),
            rationale=str(payload.get("rationale", "")),
            evidence=_ensure_list(payload.get("evidence")),  # type: ignore[arg-type]
            source_refs=_ensure_list(payload.get("source_refs")),  # type: ignore[arg-type]
            trigger_patterns=_ensure_list(payload.get("trigger_patterns")),  # type: ignore[arg-type]
            conflicts_with=_ensure_list(payload.get("conflicts_with")),  # type: ignore[arg-type]
            supersedes=_ensure_list(payload.get("supersedes")),  # type: ignore[arg-type]
            requires_confirmation=bool(payload.get("requires_confirmation", False)),
        )


@dataclass(slots=True)
class ConstraintRuleDelta:
    rule_id: str
    statement: str
    rule_type: str
    scope: str
    strength: str
    enforcement_mode: str = "warn"
    status: str = "active"
    summary: str = ""
    details: str = ""
    trigger_patterns: list[str] = field(default_factory=list)
    source_refs: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    evidence_score: int = 1
    observation_count: int = 1
    conflicts_with: list[str] = field(default_factory=list)
    supersedes: list[str] = field(default_factory=list)
    valid_from: str = ""
    valid_until: str = ""
    project: str = ""
    plan_id: str = ""
    task_types: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.rule_id = _normalize_identifier(self.rule_id, field_name="constraint_rule.rule_id")
        self.statement = _clean_text(self.statement, field_name="constraint_rule.statement")
        self.rule_type = _normalize_rule_type(self.rule_type)
        self.scope = _normalize_rule_scope(self.scope)
        self.strength = _normalize_rule_strength(self.strength)
        self.enforcement_mode = _normalize_rule_enforcement(self.enforcement_mode)
        self.status = _normalize_constraint_rule_status(self.status)
        self.summary = _clean_text(
            self.summary,
            field_name="constraint_rule.summary",
            allow_empty=True,
        )
        self.details = _clean_text(
            self.details,
            field_name="constraint_rule.details",
            allow_empty=True,
        )
        self.trigger_patterns = [
            _clean_text(item, field_name="constraint_rule.trigger_patterns[]")
            for item in _ensure_list(self.trigger_patterns)
        ]
        self.source_refs = [
            _clean_text(item, field_name="constraint_rule.source_refs[]")
            for item in _ensure_list(self.source_refs)
        ]
        self.evidence = [
            _clean_text(item, field_name="constraint_rule.evidence[]")
            for item in _ensure_list(self.evidence)
        ]
        self.evidence_score = int(self.evidence_score)
        self.observation_count = int(self.observation_count)
        if self.evidence_score < 1:
            raise ValueError("constraint_rule.evidence_score must be at least 1")
        if self.observation_count < 1:
            raise ValueError("constraint_rule.observation_count must be at least 1")
        self.conflicts_with = [
            _normalize_identifier(item, field_name="constraint_rule.conflicts_with[]")
            for item in _ensure_list(self.conflicts_with)
        ]
        self.supersedes = [
            _normalize_identifier(item, field_name="constraint_rule.supersedes[]")
            for item in _ensure_list(self.supersedes)
        ]
        self.valid_from = _normalize_optional_date_text(
            self.valid_from,
            field_name="constraint_rule.valid_from",
        )
        self.valid_until = _normalize_optional_date_text(
            self.valid_until,
            field_name="constraint_rule.valid_until",
        )
        if self.valid_from and self.valid_until and self.valid_from > self.valid_until:
            raise ValueError("constraint_rule.valid_until must not be earlier than constraint_rule.valid_from")
        self.project = _normalize_optional_project_name(
            self.project,
            field_name="constraint_rule.project",
        )
        self.plan_id = _normalize_identifier(
            self.plan_id,
            field_name="constraint_rule.plan_id",
            allow_empty=True,
        )
        self.task_types = [
            _normalize_identifier(item, field_name="constraint_rule.task_types[]")
            for item in _ensure_list(self.task_types)
        ]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ConstraintRuleDelta":
        return cls(
            rule_id=str(payload.get("rule_id", "")),
            statement=str(payload.get("statement", "")),
            rule_type=str(payload.get("rule_type", "")),
            scope=str(payload.get("scope", "")),
            strength=str(payload.get("strength", "")),
            enforcement_mode=str(payload.get("enforcement_mode", "warn")),
            status=str(payload.get("status", "active")),
            summary=str(payload.get("summary", "")),
            details=str(payload.get("details", "")),
            trigger_patterns=_ensure_list(payload.get("trigger_patterns")),  # type: ignore[arg-type]
            source_refs=_ensure_list(payload.get("source_refs")),  # type: ignore[arg-type]
            evidence=_ensure_list(payload.get("evidence")),  # type: ignore[arg-type]
            evidence_score=int(payload.get("evidence_score", 1)),
            observation_count=int(payload.get("observation_count", 1)),
            conflicts_with=_ensure_list(payload.get("conflicts_with")),  # type: ignore[arg-type]
            supersedes=_ensure_list(payload.get("supersedes")),  # type: ignore[arg-type]
            valid_from=str(payload.get("valid_from", "")),
            valid_until=str(payload.get("valid_until", "")),
            project=str(payload.get("project", "")),
            plan_id=str(payload.get("plan_id", "")),
            task_types=_ensure_list(payload.get("task_types")),  # type: ignore[arg-type]
        )


@dataclass(slots=True)
class GovernanceDelta:
    state_patch: dict[str, Any] = field(default_factory=dict)
    user_facts: list[str] = field(default_factory=list)
    durable_facts: list[str] = field(default_factory=list)
    fact_records: list[FactRecordDelta] = field(default_factory=list)
    skill_candidates: list[str] = field(default_factory=list)
    preference_candidates: list[PreferenceCandidateDelta] = field(default_factory=list)
    rule_candidates: list[RuleCandidateDelta] = field(default_factory=list)
    active_rules: list[ConstraintRuleDelta] = field(default_factory=list)
    daily_entry: DailyEntryDelta | None = None
    user_log_entry: UserLogDelta | None = None
    plan_update: TaskPlanDelta | None = None
    work_unit_updates: list[WorkUnitDelta] = field(default_factory=list)
    transcript_entry: TranscriptEntryDelta | None = None
    clarification_entry: ClarificationEntryDelta | None = None
    knowledge_entries: list[KnowledgeEntryDelta] = field(default_factory=list)
    experience_entries: list[KnowledgeEntryDelta] = field(default_factory=list)
    weekly_summary: WeeklySummaryDelta | None = None
    project_summaries: list[ProjectSummaryDelta] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.state_patch = _ensure_dict(self.state_patch)
        self.user_facts = [_clean_text(item, field_name="governance.user_facts[]") for item in _ensure_list(self.user_facts)]
        self.durable_facts = [
            _clean_text(item, field_name="governance.durable_facts[]") for item in _ensure_list(self.durable_facts)
        ]
        self.fact_records = list(self.fact_records)
        for item in self.fact_records:
            if not isinstance(item, FactRecordDelta):
                raise TypeError("governance.fact_records must contain FactRecordDelta values")
        self.skill_candidates = [
            _clean_text(item, field_name="governance.skill_candidates[]") for item in _ensure_list(self.skill_candidates)
        ]
        self.preference_candidates = list(self.preference_candidates)
        for item in self.preference_candidates:
            if not isinstance(item, PreferenceCandidateDelta):
                raise TypeError("governance.preference_candidates must contain PreferenceCandidateDelta values")
        self.rule_candidates = list(self.rule_candidates)
        for item in self.rule_candidates:
            if not isinstance(item, RuleCandidateDelta):
                raise TypeError("governance.rule_candidates must contain RuleCandidateDelta values")
        self.active_rules = list(self.active_rules)
        for item in self.active_rules:
            if not isinstance(item, ConstraintRuleDelta):
                raise TypeError("governance.active_rules must contain ConstraintRuleDelta values")
        if self.daily_entry is not None and not isinstance(self.daily_entry, DailyEntryDelta):
            raise TypeError("governance.daily_entry must be a DailyEntryDelta or None")
        if self.user_log_entry is not None and not isinstance(self.user_log_entry, UserLogDelta):
            raise TypeError("governance.user_log_entry must be a UserLogDelta or None")
        if self.plan_update is not None and not isinstance(self.plan_update, TaskPlanDelta):
            raise TypeError("governance.plan_update must be a TaskPlanDelta or None")
        self.work_unit_updates = list(self.work_unit_updates)
        for work_unit in self.work_unit_updates:
            if not isinstance(work_unit, WorkUnitDelta):
                raise TypeError("governance.work_unit_updates must contain WorkUnitDelta values")
        if self.transcript_entry is not None and not isinstance(self.transcript_entry, TranscriptEntryDelta):
            raise TypeError("governance.transcript_entry must be a TranscriptEntryDelta or None")
        if self.clarification_entry is not None and not isinstance(self.clarification_entry, ClarificationEntryDelta):
            raise TypeError("governance.clarification_entry must be a ClarificationEntryDelta or None")
        self.knowledge_entries = list(self.knowledge_entries)
        for item in self.knowledge_entries:
            if not isinstance(item, KnowledgeEntryDelta):
                raise TypeError("governance.knowledge_entries must contain KnowledgeEntryDelta values")
        self.experience_entries = list(self.experience_entries)
        for item in self.experience_entries:
            if not isinstance(item, KnowledgeEntryDelta):
                raise TypeError("governance.experience_entries must contain KnowledgeEntryDelta values")
        if self.weekly_summary is not None and not isinstance(self.weekly_summary, WeeklySummaryDelta):
            raise TypeError("governance.weekly_summary must be a WeeklySummaryDelta or None")
        self.project_summaries = list(self.project_summaries)
        for project_summary in self.project_summaries:
            if not isinstance(project_summary, ProjectSummaryDelta):
                raise TypeError("governance.project_summaries must contain ProjectSummaryDelta values")

    def is_empty(self) -> bool:
        return not (
            self.state_patch
            or self.user_facts
            or self.durable_facts
            or self.fact_records
            or self.skill_candidates
            or self.preference_candidates
            or self.rule_candidates
            or self.active_rules
            or self.daily_entry is not None
            or self.user_log_entry is not None
            or self.plan_update is not None
            or self.work_unit_updates
            or self.transcript_entry is not None
            or self.clarification_entry is not None
            or self.knowledge_entries
            or self.experience_entries
            or self.weekly_summary is not None
            or self.project_summaries
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "state_patch": self.state_patch,
            "user_facts": self.user_facts,
            "durable_facts": self.durable_facts,
            "fact_records": [item.to_dict() for item in self.fact_records],
            "skill_candidates": self.skill_candidates,
            "preference_candidates": [item.to_dict() for item in self.preference_candidates],
            "rule_candidates": [item.to_dict() for item in self.rule_candidates],
            "active_rules": [item.to_dict() for item in self.active_rules],
            "daily_entry": self.daily_entry.to_dict() if self.daily_entry else None,
            "user_log_entry": self.user_log_entry.to_dict() if self.user_log_entry else None,
            "plan_update": self.plan_update.to_dict() if self.plan_update else None,
            "work_unit_updates": [item.to_dict() for item in self.work_unit_updates],
            "transcript_entry": self.transcript_entry.to_dict() if self.transcript_entry else None,
            "clarification_entry": self.clarification_entry.to_dict() if self.clarification_entry else None,
            "knowledge_entries": [item.to_dict() for item in self.knowledge_entries],
            "experience_entries": [item.to_dict() for item in self.experience_entries],
            "weekly_summary": self.weekly_summary.to_dict() if self.weekly_summary else None,
            "project_summaries": [item.to_dict() for item in self.project_summaries],
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "GovernanceDelta":
        daily_entry_payload = payload.get("daily_entry")
        user_log_payload = payload.get("user_log_entry")
        plan_update_payload = payload.get("plan_update")
        fact_records_payload = payload.get("fact_records")
        preference_candidates_payload = payload.get("preference_candidates")
        rule_candidates_payload = payload.get("rule_candidates")
        active_rules_payload = payload.get("active_rules")
        work_unit_updates_payload = payload.get("work_unit_updates")
        transcript_entry_payload = payload.get("transcript_entry")
        clarification_entry_payload = payload.get("clarification_entry")
        knowledge_entries_payload = payload.get("knowledge_entries")
        experience_entries_payload = payload.get("experience_entries")
        weekly_summary_payload = payload.get("weekly_summary")
        project_summaries_payload = payload.get("project_summaries")
        return cls(
            state_patch=_ensure_dict(payload.get("state_patch")),
            user_facts=_ensure_list(payload.get("user_facts")),  # type: ignore[arg-type]
            durable_facts=_ensure_list(payload.get("durable_facts")),  # type: ignore[arg-type]
            fact_records=[
                FactRecordDelta.from_dict(item)
                for item in fact_records_payload
                if isinstance(item, Mapping)
            ]
            if isinstance(fact_records_payload, list)
            else [],
            skill_candidates=_ensure_list(payload.get("skill_candidates")),  # type: ignore[arg-type]
            preference_candidates=[
                PreferenceCandidateDelta.from_dict(item)
                for item in preference_candidates_payload
                if isinstance(item, Mapping)
            ]
            if isinstance(preference_candidates_payload, list)
            else [],
            rule_candidates=[
                RuleCandidateDelta.from_dict(item)
                for item in rule_candidates_payload
                if isinstance(item, Mapping)
            ]
            if isinstance(rule_candidates_payload, list)
            else [],
            active_rules=[
                ConstraintRuleDelta.from_dict(item)
                for item in active_rules_payload
                if isinstance(item, Mapping)
            ]
            if isinstance(active_rules_payload, list)
            else [],
            daily_entry=DailyEntryDelta.from_dict(daily_entry_payload) if isinstance(daily_entry_payload, Mapping) else None,
            user_log_entry=UserLogDelta.from_dict(user_log_payload) if isinstance(user_log_payload, Mapping) else None,
            plan_update=TaskPlanDelta.from_dict(plan_update_payload) if isinstance(plan_update_payload, Mapping) else None,
            work_unit_updates=[
                WorkUnitDelta.from_dict(item)
                for item in work_unit_updates_payload
                if isinstance(item, Mapping)
            ]
            if isinstance(work_unit_updates_payload, list)
            else [],
            transcript_entry=(
                TranscriptEntryDelta.from_dict(transcript_entry_payload)
                if isinstance(transcript_entry_payload, Mapping)
                else None
            ),
            clarification_entry=(
                ClarificationEntryDelta.from_dict(clarification_entry_payload)
                if isinstance(clarification_entry_payload, Mapping)
                else None
            ),
            knowledge_entries=[
                KnowledgeEntryDelta.from_dict(item)
                for item in knowledge_entries_payload
                if isinstance(item, Mapping)
            ]
            if isinstance(knowledge_entries_payload, list)
            else [],
            experience_entries=[
                KnowledgeEntryDelta.from_dict(item)
                for item in experience_entries_payload
                if isinstance(item, Mapping)
            ]
            if isinstance(experience_entries_payload, list)
            else [],
            weekly_summary=(
                WeeklySummaryDelta.from_dict(weekly_summary_payload)
                if isinstance(weekly_summary_payload, Mapping)
                else None
            ),
            project_summaries=[
                ProjectSummaryDelta.from_dict(item)
                for item in project_summaries_payload
                if isinstance(item, Mapping)
            ]
            if isinstance(project_summaries_payload, list)
            else [],
        )


@dataclass(slots=True)
class EngineDelta:
    store_turn: bool = False
    user_message: str = ""
    assistant_message: str = ""
    retrieval_queries: list[str] = field(default_factory=list)
    run_consolidation: bool = False
    refresh_profile: bool = False

    def __post_init__(self) -> None:
        self.user_message = self.user_message.strip()
        self.assistant_message = self.assistant_message.strip()
        self.retrieval_queries = [
            _clean_text(item, field_name="engine.retrieval_queries[]") for item in _ensure_list(self.retrieval_queries)
        ]
        if self.store_turn and not self.user_message:
            raise ValueError("engine.user_message must not be empty when engine.store_turn is true")
        if not self.store_turn and (self.user_message or self.assistant_message):
            raise ValueError("engine messages require engine.store_turn to be true")

    def is_empty(self) -> bool:
        return not (
            self.store_turn
            or self.retrieval_queries
            or self.run_consolidation
            or self.refresh_profile
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "store_turn": self.store_turn,
            "user_message": self.user_message,
            "assistant_message": self.assistant_message,
            "retrieval_queries": self.retrieval_queries,
            "run_consolidation": self.run_consolidation,
            "refresh_profile": self.refresh_profile,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "EngineDelta":
        return cls(
            store_turn=bool(payload.get("store_turn", False)),
            user_message=str(payload.get("user_message", "")),
            assistant_message=str(payload.get("assistant_message", "")),
            retrieval_queries=_ensure_list(payload.get("retrieval_queries")),  # type: ignore[arg-type]
            run_consolidation=bool(payload.get("run_consolidation", False)),
            refresh_profile=bool(payload.get("refresh_profile", False)),
        )


@dataclass(slots=True)
class MemoryDelta:
    request_id: str
    session_id: str
    user_id: str
    governance: GovernanceDelta = field(default_factory=GovernanceDelta)
    engine: EngineDelta = field(default_factory=EngineDelta)
    version: str = "1"

    def __post_init__(self) -> None:
        self.version = _clean_text(self.version, field_name="version")
        self.request_id = _clean_text(self.request_id, field_name="request_id")
        self.session_id = _clean_text(self.session_id, field_name="session_id")
        self.user_id = _clean_text(self.user_id, field_name="user_id")
        if not isinstance(self.governance, GovernanceDelta):
            raise TypeError("governance must be a GovernanceDelta")
        if not isinstance(self.engine, EngineDelta):
            raise TypeError("engine must be an EngineDelta")
        if self.governance.is_empty() and self.engine.is_empty():
            raise ValueError("MemoryDelta must contain at least one governance or engine operation")

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "request_id": self.request_id,
            "session_id": self.session_id,
            "user_id": self.user_id,
            "governance": self.governance.to_dict(),
            "engine": self.engine.to_dict(),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "MemoryDelta":
        governance_payload = payload.get("governance", {})
        engine_payload = payload.get("engine", {})
        return cls(
            version=str(payload.get("version", "1")),
            request_id=str(payload.get("request_id", "")),
            session_id=str(payload.get("session_id", "")),
            user_id=str(payload.get("user_id", "")),
            governance=GovernanceDelta.from_dict(governance_payload if isinstance(governance_payload, Mapping) else {}),
            engine=EngineDelta.from_dict(engine_payload if isinstance(engine_payload, Mapping) else {}),
        )
