from __future__ import annotations

from omm.contracts import PlanPreparationResult

from .factory import build_context_builder, build_plan_preparer, build_retrieval_policy
from .settings import OmmSettings


def prepare_plan(
    settings: OmmSettings,
    *,
    user_id: str,
    query: str,
    session_id: str | None = None,
    plan_id: str | None = None,
    title: str | None = None,
    goal: str | None = None,
    work_unit_id: str | None = None,
    work_unit_title: str | None = None,
    acknowledge_rules: bool = False,
) -> PlanPreparationResult:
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
        clarification_limit=max(governance_read_config["clarification_limit"], 1),
        experience_limit=0,
        academic_limit=0,
        daily_limit=governance_read_config["daily_limit"],
        weekly_limit=governance_read_config["weekly_limit"],
        project_limit=governance_read_config["project_limit"],
        reasoning_mode="planning",
        acknowledge_rules=acknowledge_rules,
        retrieval_profile=str(governance_read_config.get("profile", "default_execution")),
        governance_read_config=governance_read_config,
        retrieval_decision_reasons=governance_read_config.get("decision_reasons", []),
    )
    preparer = build_plan_preparer(settings)
    return preparer.prepare_plan(
        query=query,
        session_id=session_id,
        plan_id=plan_id,
        title=title,
        goal=goal,
        work_unit_id=work_unit_id,
        work_unit_title=work_unit_title,
        reasoning_context=reasoning_context,
    )
