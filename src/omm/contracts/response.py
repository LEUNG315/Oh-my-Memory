from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .memory_delta import SessionManifestDelta, TranscriptEntryDelta
from .context import ReasoningContext


def _copy_list(value: list[str] | tuple[str, ...] | None) -> list[str]:
    return list(value) if value else []


@dataclass(slots=True)
class ResponseContext:
    user_id: str
    query: str
    session_id: str | None = None
    used_engine_retrieval: bool = False
    retrieval_queries: list[str] = field(default_factory=list)
    governance_fragments: list[str] = field(default_factory=list)
    engine_fragments: list[str] = field(default_factory=list)
    reasoning_context: ReasoningContext | None = None
    context_summary: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.user_id = self.user_id.strip()
        self.query = self.query.strip()
        self.session_id = self.session_id.strip() if self.session_id else None
        self.retrieval_queries = [item.strip() for item in _copy_list(self.retrieval_queries) if item.strip()]
        self.governance_fragments = [item.strip() for item in _copy_list(self.governance_fragments) if item.strip()]
        self.engine_fragments = [item.strip() for item in _copy_list(self.engine_fragments) if item.strip()]
        self.context_summary = dict(self.context_summary)
        if self.reasoning_context is not None and not isinstance(self.reasoning_context, ReasoningContext):
            raise TypeError("reasoning_context must be a ReasoningContext or None")
        if not self.user_id:
            raise ValueError("response context requires user_id")
        if not self.query:
            raise ValueError("response context requires query")

    def to_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "query": self.query,
            "session_id": self.session_id,
            "used_engine_retrieval": self.used_engine_retrieval,
            "retrieval_queries": self.retrieval_queries,
            "governance_fragments": self.governance_fragments,
            "engine_fragments": self.engine_fragments,
            "reasoning_context": self.reasoning_context.to_dict() if self.reasoning_context else None,
            "context_summary": self.context_summary,
        }


@dataclass(slots=True)
class BackendActivityItem:
    item_type: str
    status: str = ""
    command: str | None = None
    exit_code: int | None = None
    output_excerpt: str | None = None

    def __post_init__(self) -> None:
        self.item_type = self.item_type.strip()
        self.status = self.status.strip()
        self.command = self.command.strip() if isinstance(self.command, str) and self.command.strip() else None
        self.output_excerpt = (
            self.output_excerpt.strip() if isinstance(self.output_excerpt, str) and self.output_excerpt.strip() else None
        )
        if not self.item_type:
            raise ValueError("backend activity item requires item_type")

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "BackendActivityItem":
        return cls(
            item_type=str(payload.get("item_type", "")),
            status=str(payload.get("status", "")),
            command=payload.get("command"),
            exit_code=int(payload["exit_code"]) if payload.get("exit_code") is not None else None,
            output_excerpt=payload.get("output_excerpt"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_type": self.item_type,
            "status": self.status,
            "command": self.command,
            "exit_code": self.exit_code,
            "output_excerpt": self.output_excerpt,
        }


@dataclass(slots=True)
class BackendPolicyViolation:
    violation_type: str
    reason: str
    item_type: str = ""
    tool_name: str = ""
    rule_pattern: str = ""
    path: str | None = None
    command: str | None = None

    def __post_init__(self) -> None:
        self.violation_type = self.violation_type.strip()
        self.reason = self.reason.strip()
        self.item_type = self.item_type.strip()
        self.tool_name = self.tool_name.strip()
        self.rule_pattern = self.rule_pattern.strip()
        self.path = self.path.strip() if isinstance(self.path, str) and self.path.strip() else None
        self.command = self.command.strip() if isinstance(self.command, str) and self.command.strip() else None
        if not self.violation_type:
            raise ValueError("backend policy violation requires violation_type")
        if not self.reason:
            raise ValueError("backend policy violation requires reason")

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "BackendPolicyViolation":
        return cls(
            violation_type=str(payload.get("violation_type", "")),
            reason=str(payload.get("reason", "")),
            item_type=str(payload.get("item_type", "")),
            tool_name=str(payload.get("tool_name", "")),
            rule_pattern=str(payload.get("rule_pattern", "")),
            path=payload.get("path"),
            command=payload.get("command"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "violation_type": self.violation_type,
            "reason": self.reason,
            "item_type": self.item_type,
            "tool_name": self.tool_name,
            "rule_pattern": self.rule_pattern,
            "path": self.path,
            "command": self.command,
        }


@dataclass(slots=True)
class ResponseRunResult:
    response: str
    context: ResponseContext
    used_backend: bool = False
    backend_name: str = "fallback"
    backend_capabilities: dict[str, Any] | None = None
    backend_permission_context: dict[str, Any] = field(default_factory=dict)
    backend_activity: list[BackendActivityItem] = field(default_factory=list)
    backend_policy_violations: list[BackendPolicyViolation] = field(default_factory=list)
    used_fallback: bool = False
    backend_error: str | None = None
    prompt: str | None = None

    def __post_init__(self) -> None:
        self.response = self.response.strip()
        self.backend_name = self.backend_name.strip() or "fallback"
        self.backend_capabilities = dict(self.backend_capabilities) if self.backend_capabilities is not None else None
        self.backend_permission_context = dict(self.backend_permission_context)
        self.backend_activity = [
            item if isinstance(item, BackendActivityItem) else BackendActivityItem.from_dict(item)
            for item in self.backend_activity
        ]
        self.backend_policy_violations = [
            item
            if isinstance(item, BackendPolicyViolation)
            else BackendPolicyViolation.from_dict(item)
            for item in self.backend_policy_violations
        ]
        self.backend_error = self.backend_error.strip() if self.backend_error else None
        self.prompt = self.prompt if self.prompt is None else self.prompt.strip()
        if not isinstance(self.context, ResponseContext):
            raise TypeError("context must be a ResponseContext")
        if not self.response:
            raise ValueError("response result requires response text")

    def to_dict(self) -> dict[str, Any]:
        return {
            "response": self.response,
            "context": self.context.to_dict(),
            "used_backend": self.used_backend,
            "backend_name": self.backend_name,
            "backend_capabilities": self.backend_capabilities,
            "backend_permission_context": self.backend_permission_context,
            "backend_activity": [item.to_dict() for item in self.backend_activity],
            "backend_policy_violations": [item.to_dict() for item in self.backend_policy_violations],
            "used_fallback": self.used_fallback,
            "backend_error": self.backend_error,
            "prompt": self.prompt,
        }

    def to_transcript_entry(
        self,
        *,
        turn_id: str,
        user_message: str | None = None,
        plan_id: str = "",
        work_unit_id: str = "",
    ) -> TranscriptEntryDelta:
        return TranscriptEntryDelta(
            turn_id=turn_id,
            user_message=user_message if user_message is not None else self.context.query,
            assistant_message=self.response,
            plan_id=plan_id,
            work_unit_id=work_unit_id,
            response_used_backend=self.used_backend,
            response_backend_name=self.backend_name,
            response_backend_capabilities=self.backend_capabilities or {},
            response_backend_permission_context=self.backend_permission_context,
            response_backend_activity=[item.to_dict() for item in self.backend_activity],
            response_backend_policy_violations=[
                item.to_dict() for item in self.backend_policy_violations
            ],
            response_used_fallback=self.used_fallback,
            response_backend_error=self.backend_error or "",
        )

    def to_session_manifest(
        self,
        *,
        session_id: str,
        updated_at: str,
        turn_id: str,
        request_id: str = "",
        current_goal: str = "",
        active_plan_id: str = "",
        active_work_unit_id: str = "",
        active_artifacts: list[str] | None = None,
        operator_profile: str = "",
        host_backend_profile: str = "",
        audit_posture: str = "",
        transcript_date: str = "",
        transcript_path: str = "",
    ) -> SessionManifestDelta:
        backend_capabilities = self.backend_capabilities or {}
        tool_policy = backend_capabilities.get("tool_policy", {})
        permission_mode = ""
        if isinstance(self.backend_permission_context, dict):
            permission_mode = str(self.backend_permission_context.get("permission_mode", "")).strip()
        if not permission_mode and isinstance(tool_policy, dict):
            permission_mode = str(tool_policy.get("permission_mode", "")).strip()
        return SessionManifestDelta(
            session_id=session_id,
            user_id=self.context.user_id,
            updated_at=updated_at,
            last_turn_id=turn_id,
            last_request_id=request_id,
            current_query=self.context.query,
            current_goal=current_goal or self.context.query,
            active_plan_id=active_plan_id,
            active_work_unit_id=active_work_unit_id,
            active_artifacts=list(active_artifacts or []),
            operator_profile=operator_profile,
            retrieval_profile=str(self.context.context_summary.get("retrieval_profile", "")).strip(),
            host_backend_profile=host_backend_profile,
            backend_name=self.backend_name,
            backend_execution_mode=str(backend_capabilities.get("execution_mode", "")).strip(),
            backend_sandbox_mode=str(backend_capabilities.get("sandbox_mode", "")).strip(),
            backend_permission_mode=permission_mode,
            audit_posture=audit_posture,
            backend_mutation_approved=bool(self.backend_permission_context.get("mutation_approved")),
            response_used_backend=self.used_backend,
            response_used_fallback=self.used_fallback,
            transcript_date=transcript_date,
            transcript_path=transcript_path,
        )
