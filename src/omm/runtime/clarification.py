from __future__ import annotations

import re

from omm.contracts import ClarificationEntryDelta, ClarificationResult

from .factory import build_clarifier, build_context_builder, build_retrieval_policy
from .planning import prepare_plan
from .settings import OmmSettings


def clarify_or_plan(
    settings: OmmSettings,
    *,
    user_id: str,
    query: str,
    session_id: str | None = None,
    acknowledge_rules: bool = False,
) -> ClarificationResult:
    policy = build_retrieval_policy(settings)
    governance_read_config = policy.governance_read_config(query=query)
    context_builder = build_context_builder(settings)
    reasoning_context = context_builder.prepare_reasoning_context(
        user_id=user_id,
        query=query,
        session_id=session_id,
        include_engine=False,
        max_engine_hits=settings.max_engine_hits,
        plan_limit=max(governance_read_config["plan_limit"], 2),
        clarification_limit=max(governance_read_config["clarification_limit"], 2),
        experience_limit=governance_read_config["experience_limit"],
        academic_limit=governance_read_config["academic_limit"],
        daily_limit=governance_read_config["daily_limit"],
        weekly_limit=governance_read_config["weekly_limit"],
        project_limit=governance_read_config["project_limit"],
        reasoning_mode="clarification",
        acknowledge_rules=acknowledge_rules,
        retrieval_profile=str(governance_read_config.get("profile", "default_execution")),
        governance_read_config=governance_read_config,
        retrieval_decision_reasons=governance_read_config.get("decision_reasons", []),
    )
    clarifier = build_clarifier(settings)
    return clarifier.clarify_or_plan(
        query=query,
        user_id=user_id,
        session_id=session_id,
        reasoning_context=reasoning_context,
    )


def materialize_clarification_entry(
    settings: OmmSettings,
    *,
    user_id: str,
    query: str,
    session_id: str | None = None,
    entry_id: str | None = None,
    selected_option_id: str | None = None,
    acknowledge_rules: bool = False,
) -> ClarificationEntryDelta:
    result = clarify_or_plan(
        settings,
        user_id=user_id,
        query=query,
        session_id=session_id,
        acknowledge_rules=acknowledge_rules,
    )
    resolved_entry_id = entry_id or _default_clarification_entry_id(query=query, session_id=session_id)
    entry = result.to_entry(entry_id=resolved_entry_id, selected_option_id=selected_option_id)
    _attach_explicit_plan_reference(
        settings,
        result=result,
        entry=entry,
        user_id=user_id,
        query=query,
        session_id=session_id,
        selected_option_id=selected_option_id,
        acknowledge_rules=acknowledge_rules,
    )
    return entry


def _attach_explicit_plan_reference(
    settings: OmmSettings,
    *,
    result: ClarificationResult,
    entry: ClarificationEntryDelta,
    user_id: str,
    query: str,
    session_id: str | None,
    selected_option_id: str | None,
    acknowledge_rules: bool,
) -> None:
    selected = (selected_option_id or "").strip()
    if result.mode != "clarify" or selected != "continue_active_plan":
        return

    prepared = prepare_plan(
        settings,
        user_id=user_id,
        query=query,
        session_id=session_id,
        acknowledge_rules=acknowledge_rules,
    )
    if not prepared.matched_existing_plan_id:
        return

    entry.plan_id = prepared.plan.plan_id
    entry.work_unit_id = prepared.plan.current_work_unit_id
    if "linked_active_plan_reference" not in entry.notes:
        entry.notes.append("linked_active_plan_reference")


def _default_clarification_entry_id(*, query: str, session_id: str | None) -> str:
    seed = re.sub(r"[^a-zA-Z0-9._-]+", "-", query.strip().casefold()).strip("-") or "clarification"
    if session_id:
        session_seed = re.sub(r"[^a-zA-Z0-9._-]+", "-", session_id.strip().casefold()).strip("-")
        if session_seed:
            return f"clarify-{session_seed}-{seed}"[:120]
    return f"clarify-{seed}"[:120]
