from __future__ import annotations

from collections.abc import Callable

from omm.contracts import HeartbeatDecision, ResponseContext, ResponseRunResult

from omm.host.backends import (
    BaseHostBackend,
    HostBackendCapabilities,
    HostBackendExecutionMode,
    HostBackendPurpose,
    HostBackendRequest,
    HostPolicyViolationError,
    HostToolPermissionMode,
)
from omm.host.context_builder import ContextBuilder
from omm.host.response_prompting import build_fallback_response, build_response_context, build_response_prompt
from omm.host.retrieval_policy import RetrievalPolicy

ResponseProvider = Callable[[str, ResponseContext, HeartbeatDecision], str]


class HostResponseOrchestrator:
    def __init__(
        self,
        *,
        context_builder: ContextBuilder,
        retrieval_policy: RetrievalPolicy,
        backend: BaseHostBackend | None = None,
    ) -> None:
        self.context_builder = context_builder
        self.retrieval_policy = retrieval_policy
        self.backend = backend

    def prepare(
        self,
        *,
        user_id: str,
        query: str,
        session_id: str | None = None,
        force_engine: bool = False,
        max_engine_hits: int = 5,
        acknowledge_rules: bool = False,
    ) -> tuple[HeartbeatDecision, ResponseContext, str]:
        decision = self.retrieval_policy.decide(
            query=query,
            engine_enabled=self.context_builder.engine_adapter is not None,
            force_engine=force_engine,
        )
        governance_read_config = self.retrieval_policy.governance_read_config(query=query)
        reasoning_context = self.context_builder.prepare_reasoning_context(
            user_id=user_id,
            query=query,
            retrieval_queries=decision.retrieval_queries,
            session_id=session_id,
            include_engine=decision.needs_engine_retrieval,
            max_engine_hits=max_engine_hits,
            plan_limit=governance_read_config["plan_limit"],
            clarification_limit=governance_read_config["clarification_limit"],
            experience_limit=governance_read_config["experience_limit"],
            academic_limit=governance_read_config["academic_limit"],
            daily_limit=governance_read_config["daily_limit"],
            weekly_limit=governance_read_config["weekly_limit"],
            project_limit=governance_read_config["project_limit"],
            reasoning_mode="response",
            acknowledge_rules=acknowledge_rules,
            retrieval_profile=str(governance_read_config.get("profile", "default_execution")),
            governance_read_config=governance_read_config,
            retrieval_decision_reasons=[
                *decision.decision_reasons,
                *[
                    str(item).strip()
                    for item in governance_read_config.get("decision_reasons", [])
                    if str(item).strip() and str(item).strip() not in decision.decision_reasons
                ],
            ],
        )
        response_context = build_response_context(
            reasoning_context,
            user_id=user_id,
            query=query,
            session_id=session_id,
            used_engine_retrieval=decision.needs_engine_retrieval,
            retrieval_queries=decision.retrieval_queries,
        )
        prompt = build_response_prompt(response_context)
        return decision, response_context, prompt

    def run(
        self,
        *,
        user_id: str,
        query: str,
        session_id: str | None = None,
        response_provider: ResponseProvider | None = None,
        force_engine: bool = False,
        max_engine_hits: int = 5,
        include_prompt: bool = False,
        acknowledge_rules: bool = False,
        approve_backend_mutation: bool = False,
        backend_approval_note: str = "",
    ) -> ResponseRunResult:
        decision, response_context, prompt = self.prepare(
            user_id=user_id,
            query=query,
            session_id=session_id,
            force_engine=force_engine,
            max_engine_hits=max_engine_hits,
            acknowledge_rules=acknowledge_rules,
        )
        rule_check = response_context.context_summary.get("pre_execution_rule_check")
        if isinstance(rule_check, dict):
            if bool(rule_check.get("blocked")):
                return ResponseRunResult(
                    response=self._build_rule_check_response(query=query, rule_check=rule_check),
                    context=response_context,
                    used_backend=False,
                    backend_name="rule-check",
                    backend_capabilities=None,
                    backend_activity=[],
                    used_fallback=False,
                    backend_error=None,
                    prompt=prompt if include_prompt else None,
                )
            if bool(rule_check.get("acknowledgement_required")):
                return ResponseRunResult(
                    response=self._build_rule_check_response(query=query, rule_check=rule_check),
                    context=response_context,
                    used_backend=False,
                    backend_name="rule-check",
                    backend_capabilities=None,
                    backend_activity=[],
                    used_fallback=False,
                    backend_error=None,
                    prompt=prompt if include_prompt else None,
                )
            if bool(rule_check.get("conflict_acknowledgement_required")):
                return ResponseRunResult(
                    response=self._build_rule_check_response(query=query, rule_check=rule_check),
                    context=response_context,
                    used_backend=False,
                    backend_name="rule-check",
                    backend_capabilities=None,
                    backend_activity=[],
                    used_fallback=False,
                    backend_error=None,
                    prompt=prompt if include_prompt else None,
                )
        response_text = ""
        used_backend = False
        used_fallback = False
        backend_name = "fallback"
        backend_capabilities: dict[str, object] | None = None
        backend_permission_context: dict[str, object] = {}
        backend_activity: list[object] = []
        backend_policy_violations: list[object] = []
        backend_error: str | None = None

        if response_provider is not None:
            try:
                response_text = response_provider(prompt, response_context, decision).strip()
                if not response_text:
                    raise ValueError("response provider returned empty text")
                used_backend = True
                backend_name = "callback"
            except Exception as exc:
                backend_error = str(exc).strip() or exc.__class__.__name__

        elif self.backend is not None:
            capabilities = self.backend.describe_capabilities()
            backend_capabilities = capabilities.to_dict()
            backend_permission_context = self._build_backend_permission_context(
                capabilities=capabilities,
                approve_backend_mutation=approve_backend_mutation,
                backend_approval_note=backend_approval_note,
            )
            if backend_permission_context:
                response_context.context_summary["backend_permission_context"] = dict(backend_permission_context)
            try:
                backend_result = self.backend.run(
                    HostBackendRequest(
                        prompt=prompt,
                        purpose=HostBackendPurpose.RESPONSE,
                        metadata={
                            "user_id": user_id,
                            "session_id": session_id,
                            "query": query,
                            "governance_fragments": response_context.governance_fragments,
                            "engine_fragments": response_context.engine_fragments,
                        },
                        tool_policy=capabilities.tool_policy,
                        mutation_approved=approve_backend_mutation,
                        approval_note=backend_approval_note,
                    )
                )
                response_text = backend_result.output_text.strip()
                used_backend = True
                backend_name = backend_result.backend_name
                backend_activity = list(backend_result.activity)
                backend_policy_violations = list(backend_result.policy_violations)
            except HostPolicyViolationError as exc:
                backend_error = str(exc).strip() or exc.__class__.__name__
                backend_name = exc.backend_name
                backend_activity = list(exc.activity)
                backend_policy_violations = list(exc.policy_violations)
            except Exception as exc:
                backend_error = str(exc).strip() or exc.__class__.__name__
                backend_name = getattr(self.backend, "name", "backend")

        if not response_text:
            response_text = self._build_backend_policy_gate_response(
                query=query,
                backend_policy_violations=backend_policy_violations,
            )
        if not response_text:
            response_text = build_fallback_response(response_context)
            used_fallback = True

        return ResponseRunResult(
            response=response_text,
            context=response_context,
            used_backend=used_backend,
            backend_name=backend_name,
            backend_capabilities=backend_capabilities,
            backend_permission_context=backend_permission_context,
            backend_activity=backend_activity,
            backend_policy_violations=backend_policy_violations,
            used_fallback=used_fallback,
            backend_error=backend_error,
            prompt=prompt if include_prompt else None,
        )

    def _build_rule_check_response(self, *, query: str, rule_check: dict[str, object]) -> str:
        blocking_rule_ids = self._string_list(rule_check.get("blocking_rule_ids"))
        acknowledgement_rule_ids = self._string_list(rule_check.get("acknowledgement_rule_ids"))
        if bool(rule_check.get("blocked")) and blocking_rule_ids:
            return (
                f"Execution is blocked for '{query}' because active blocking rules matched: "
                f"{', '.join(blocking_rule_ids)}."
            )
        if bool(rule_check.get("acknowledgement_required")) and acknowledgement_rule_ids:
            return (
                f"Execution for '{query}' requires explicit rule acknowledgement before continuing. "
                f"Matched acknowledgement rules: {', '.join(acknowledgement_rule_ids)}."
            )
        conflicting_rule_ids = self._string_list(rule_check.get("conflicting_rule_ids"))
        if bool(rule_check.get("conflict_acknowledgement_required")) and conflicting_rule_ids:
            return (
                f"Execution for '{query}' requires explicit operator acknowledgement before continuing "
                f"because unresolved rule conflicts are present: {', '.join(conflicting_rule_ids)}."
            )
        return f"Execution for '{query}' is gated by the current rule check."

    def _string_list(self, value: object) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item).strip() for item in value if str(item).strip()]

    def _build_backend_permission_context(
        self,
        *,
        capabilities: HostBackendCapabilities,
        approve_backend_mutation: bool,
        backend_approval_note: str,
    ) -> dict[str, object]:
        if capabilities.execution_mode != HostBackendExecutionMode.TOOL_CAPABLE or capabilities.tool_policy is None:
            return {}
        permission_mode = capabilities.tool_policy.permission_mode
        approval_supported = permission_mode == HostToolPermissionMode.DEFAULT
        mutation_approved = bool(approve_backend_mutation and approval_supported)
        return {
            "permission_mode": permission_mode.value,
            "approval_supported": approval_supported,
            "requires_explicit_approval_for_mutation": approval_supported,
            "mutation_approved": mutation_approved,
            "approval_scope": "request" if mutation_approved else None,
            "approval_note": backend_approval_note.strip() or None,
        }

    def _build_backend_policy_gate_response(
        self,
        *,
        query: str,
        backend_policy_violations: list[object],
    ) -> str:
        for item in backend_policy_violations:
            violation = item.to_dict() if hasattr(item, "to_dict") else dict(item) if isinstance(item, dict) else None
            if not isinstance(violation, dict):
                continue
            violation_type = str(violation.get("violation_type", "")).strip()
            if violation_type == "requires_confirmation":
                return (
                    f"Execution for '{query}' requires explicit backend mutation approval before mutating tools may run "
                    "in default permission mode. If using `omm-debug`, re-run with `--approve-backend-mutation` "
                    "and optionally `--backend-approval-note`."
                )
            if violation_type == "plan_mode_blocked":
                return (
                    f"Execution for '{query}' is blocked because host backend permission mode `plan` does not allow "
                    "mutating backend activity. Switch modes before retrying."
                )
        return ""
