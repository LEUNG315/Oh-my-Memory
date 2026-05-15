from __future__ import annotations

import re

from omm.contracts import PlanPreparationResult, ReasoningContext, TaskPlanDelta, WorkUnitDelta
from omm.governance import GovernanceReader


CONTINUATION_MARKERS = (
    "continue",
    "继续",
    "resume",
    "恢复",
    "next",
    "下一步",
    "followup",
    "follow-up",
    "后续",
)


class HostPlanPreparer:
    def __init__(self, *, governance_reader: GovernanceReader) -> None:
        self.governance_reader = governance_reader

    def prepare_plan(
        self,
        *,
        query: str,
        session_id: str | None = None,
        plan_id: str | None = None,
        title: str | None = None,
        goal: str | None = None,
        work_unit_id: str | None = None,
        work_unit_title: str | None = None,
        reasoning_context: ReasoningContext | None = None,
    ) -> PlanPreparationResult:
        normalized_query = " ".join(query.split()).strip()
        if not normalized_query:
            raise ValueError("prepare_plan requires a non-empty query")
        gate_message = _build_rule_gate_message(reasoning_context, query=normalized_query, operation_label="Planning")
        if gate_message is not None:
            return PlanPreparationResult(
                plan=None,
                status="gated",
                created_new_plan=False,
                matched_existing_plan_id=None,
                reasoning_context=reasoning_context,
                gating_message=gate_message,
                notes=["execution_gated_by_rules", *_rule_context_notes(reasoning_context)],
            )

        session_recovery = _session_recovery(reasoning_context)
        recovered_plan_id = _session_text(session_recovery, "active_plan_id")
        recovered_work_unit_id = _session_text(session_recovery, "active_work_unit_id")
        recovered_goal = _session_text(session_recovery, "current_goal")

        existing_plan = self._select_existing_plan(
            query=normalized_query,
            plan_id=plan_id or recovered_plan_id,
        )
        if existing_plan is not None:
            prepared_plan = self._prepare_existing_plan(
                existing_plan,
                title=title,
                goal=goal or recovered_goal,
                work_unit_id=work_unit_id or recovered_work_unit_id,
                work_unit_title=work_unit_title,
            )
            notes = ["reused_active_plan"]
            if recovered_plan_id and existing_plan.plan_id == recovered_plan_id and not plan_id:
                notes.append("recovered_plan_from_session_manifest")
            if prepared_plan.current_work_unit_id:
                notes.append("reused_or_prepared_work_unit")
            if recovered_work_unit_id and prepared_plan.current_work_unit_id == recovered_work_unit_id and not work_unit_id:
                notes.append("recovered_work_unit_from_session_manifest")
            notes.extend(_rule_context_notes(reasoning_context))
            return PlanPreparationResult(
                plan=prepared_plan,
                status="prepared",
                created_new_plan=False,
                matched_existing_plan_id=existing_plan.plan_id,
                reasoning_context=reasoning_context,
                notes=notes,
            )

        prepared_plan = self._prepare_new_plan(
            query=normalized_query,
            session_id=session_id,
            plan_id=plan_id,
            title=title,
            goal=goal or recovered_goal,
            work_unit_id=work_unit_id or recovered_work_unit_id,
            work_unit_title=work_unit_title,
        )
        return PlanPreparationResult(
            plan=prepared_plan,
            status="prepared",
            created_new_plan=True,
            matched_existing_plan_id=None,
            reasoning_context=reasoning_context,
            notes=[
                "created_new_plan",
                "prepared_minimal_work_unit",
                *_rule_context_notes(reasoning_context),
            ],
        )

    def _select_existing_plan(self, *, query: str, plan_id: str | None) -> TaskPlanDelta | None:
        if plan_id:
            return self.governance_reader.read_plan_record(plan_id)

        candidates = self.governance_reader.read_relevant_active_plan_records(query=query, limit=2)
        if not candidates:
            return None
        if len(candidates) == 1:
            return candidates[0]
        lowered_query = query.casefold()
        if any(marker in lowered_query for marker in CONTINUATION_MARKERS):
            return candidates[0]
        return candidates[0]

    def _prepare_existing_plan(
        self,
        plan: TaskPlanDelta,
        *,
        title: str | None,
        goal: str | None,
        work_unit_id: str | None,
        work_unit_title: str | None,
    ) -> TaskPlanDelta:
        existing_units = [
            WorkUnitDelta.from_dict(item.to_dict())
            for item in plan.work_units
        ]
        selected_work_unit = self._select_existing_work_unit(existing_units, requested_id=work_unit_id)
        if selected_work_unit is None:
            selected_work_unit = self._new_work_unit(
                plan_id=plan.plan_id,
                work_unit_id=work_unit_id,
                title=work_unit_title or title or plan.title,
                summary=goal or plan.goal,
                existing_ids={item.work_unit_id for item in existing_units},
            )
            existing_units.append(selected_work_unit)

        return TaskPlanDelta(
            plan_id=plan.plan_id,
            title=(title or plan.title).strip(),
            goal=(goal or plan.goal).strip(),
            status=plan.status,
            summary=plan.summary,
            current_work_unit_id=selected_work_unit.work_unit_id,
            work_units=existing_units,
        )

    def _prepare_new_plan(
        self,
        *,
        query: str,
        session_id: str | None,
        plan_id: str | None,
        title: str | None,
        goal: str | None,
        work_unit_id: str | None,
        work_unit_title: str | None,
    ) -> TaskPlanDelta:
        active_ids = {item.plan_id for item in self.governance_reader.read_active_plan_records()}
        resolved_title = self._normalize_title(title or query)
        resolved_goal = " ".join((goal or query).split()).strip()
        resolved_plan_id = self._unique_identifier(
            preferred=plan_id or self._identifier_seed(resolved_title, session_id=session_id),
            existing=active_ids,
        )
        resolved_work_unit = self._new_work_unit(
            plan_id=resolved_plan_id,
            work_unit_id=work_unit_id,
            title=work_unit_title or resolved_title,
            summary=resolved_goal,
            existing_ids=set(),
        )
        return TaskPlanDelta(
            plan_id=resolved_plan_id,
            title=resolved_title,
            goal=resolved_goal,
            status="active",
            summary="Prepared from the current request.",
            current_work_unit_id=resolved_work_unit.work_unit_id,
            work_units=[resolved_work_unit],
        )

    def _select_existing_work_unit(
        self,
        work_units: list[WorkUnitDelta],
        *,
        requested_id: str | None,
    ) -> WorkUnitDelta | None:
        if requested_id:
            return next((item for item in work_units if item.work_unit_id == requested_id), None)
        for status in ("in_progress", "pending"):
            matched = next((item for item in work_units if item.status == status), None)
            if matched is not None:
                return matched
        return work_units[0] if work_units else None

    def _new_work_unit(
        self,
        *,
        plan_id: str,
        work_unit_id: str | None,
        title: str,
        summary: str,
        existing_ids: set[str],
    ) -> WorkUnitDelta:
        preferred_id = work_unit_id or f"{plan_id}.step1"
        resolved_id = self._unique_identifier(preferred=preferred_id, existing=existing_ids)
        return WorkUnitDelta(
            work_unit_id=resolved_id,
            plan_id=plan_id,
            title=self._normalize_title(title),
            status="pending",
            summary=summary.strip(),
            notes="Prepared by oh-my-memory's minimal planning helper.",
            artifacts=[],
        )

    def _identifier_seed(self, title: str, *, session_id: str | None) -> str:
        seed = self._slugify(title) or "task-plan"
        if session_id:
            session_suffix = self._slugify(session_id)
            if session_suffix:
                return f"{seed}-{session_suffix}"
        return seed

    def _unique_identifier(self, *, preferred: str, existing: set[str]) -> str:
        base = self._slugify(preferred) or "task-plan"
        candidate = base
        index = 2
        while candidate in existing:
            candidate = f"{base}-{index}"
            index += 1
        return candidate

    def _normalize_title(self, value: str) -> str:
        text = " ".join(value.split()).strip()
        return text[:120] if len(text) > 120 else text

    def _slugify(self, value: str) -> str:
        normalized = re.sub(r"[^a-zA-Z0-9._-]+", "-", value.strip().casefold()).strip("-")
        return normalized[:80]


def _rule_context_notes(reasoning_context: ReasoningContext | None) -> list[str]:
    if reasoning_context is None:
        return []
    notes: list[str] = []
    active_rule_fragments = reasoning_context.request_metadata.get("active_rule_fragments")
    if isinstance(active_rule_fragments, list) and active_rule_fragments:
        notes.append("active_rule_context_injected")
    rule_check = reasoning_context.request_metadata.get("pre_execution_rule_check")
    if isinstance(rule_check, dict):
        warning_codes = rule_check.get("warning_codes")
        if isinstance(warning_codes, list) and warning_codes:
            notes.append("rule_review_attention")
        if bool(rule_check.get("acknowledgement_required")):
            notes.append("rule_acknowledgement_required")
        if bool(rule_check.get("acknowledged")):
            notes.append("rule_acknowledged")
        if bool(rule_check.get("conflict_acknowledgement_required")):
            notes.append("rule_conflict_acknowledgement_required")
        if bool(rule_check.get("conflicts_acknowledged")):
            notes.append("rule_conflicts_acknowledged")
        if bool(rule_check.get("blocked")):
            notes.append("rule_check_blocked")
    notes.extend(_session_recovery_notes(reasoning_context))
    deduped: list[str] = []
    for item in notes:
        if item not in deduped:
            deduped.append(item)
    return deduped


def _build_rule_gate_message(
    reasoning_context: ReasoningContext | None,
    *,
    query: str,
    operation_label: str,
) -> str | None:
    if reasoning_context is None:
        return None
    rule_check = reasoning_context.request_metadata.get("pre_execution_rule_check")
    if not isinstance(rule_check, dict):
        return None
    if bool(rule_check.get("blocked")):
        blocking_rule_ids = _string_list(rule_check.get("blocking_rule_ids"))
        if blocking_rule_ids:
            return (
                f"{operation_label} for '{query}' is blocked because active blocking rules matched: "
                f"{', '.join(blocking_rule_ids)}."
            )
        return f"{operation_label} for '{query}' is blocked by the current rule check."
    if bool(rule_check.get("acknowledgement_required")):
        acknowledgement_rule_ids = _string_list(rule_check.get("acknowledgement_rule_ids"))
        if acknowledgement_rule_ids:
            return (
                f"{operation_label} for '{query}' requires explicit rule acknowledgement before continuing. "
                f"Matched acknowledgement rules: {', '.join(acknowledgement_rule_ids)}."
            )
        return f"{operation_label} for '{query}' requires explicit rule acknowledgement before continuing."
    if bool(rule_check.get("conflict_acknowledgement_required")):
        conflicting_rule_ids = _string_list(rule_check.get("conflicting_rule_ids"))
        if conflicting_rule_ids:
            return (
                f"{operation_label} for '{query}' requires explicit operator acknowledgement before continuing "
                f"because unresolved rule conflicts are present: {', '.join(conflicting_rule_ids)}."
            )
        return (
            f"{operation_label} for '{query}' requires explicit operator acknowledgement before continuing "
            "because unresolved rule conflicts are present."
        )
    return None


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _session_recovery(reasoning_context: ReasoningContext | None) -> dict[str, object] | None:
    if reasoning_context is None:
        return None
    session_recovery = reasoning_context.request_metadata.get("session_recovery")
    if not isinstance(session_recovery, dict):
        return None
    return dict(session_recovery)


def _session_text(session_recovery: dict[str, object] | None, key: str) -> str:
    if not isinstance(session_recovery, dict):
        return ""
    return str(session_recovery.get(key, "")).strip()


def _session_recovery_notes(reasoning_context: ReasoningContext | None) -> list[str]:
    session_recovery = _session_recovery(reasoning_context)
    if session_recovery is None:
        return []
    notes = ["session_manifest_recovery_context_injected"]
    if bool(session_recovery.get("request_scoped_approval_expired")):
        notes.append("request_scoped_backend_approval_expired")
    return notes
