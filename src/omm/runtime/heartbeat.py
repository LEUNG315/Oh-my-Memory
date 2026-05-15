from __future__ import annotations

from collections.abc import Callable
from typing import Any, Mapping

from omm.adapters import HeartbeatCommitter, ensure_memory_delta
from omm.contracts import CommitReport, HeartbeatRunResult, MemoryDelta, ReasoningContext
from omm.host import ContextBuilder, RetrievalPolicy, normalize_memory_delta

from .factory import (
    build_context_builder,
    build_heartbeat_committer,
    build_host_heartbeat_orchestrator,
    build_retrieval_policy,
)
from .settings import OmmSettings


def prepare_reasoning_context(
    settings: OmmSettings,
    *,
    user_id: str,
    query: str | None = None,
    session_id: str | None = None,
    include_engine: bool | None = None,
    acknowledge_rules: bool = False,
) -> ReasoningContext:
    builder: ContextBuilder = build_context_builder(settings)
    if include_engine is None:
        policy: RetrievalPolicy = build_retrieval_policy(settings)
        decision = policy.decide(
            query=query,
            assistant_message=None,
            engine_enabled=settings.enable_engine,
        )
        governance_read_config = policy.governance_read_config(query=query)
        active_include_engine = decision.needs_engine_retrieval
        active_retrieval_queries = decision.retrieval_queries
        retrieval_decision_reasons = [
            *decision.decision_reasons,
            *[
                str(item).strip()
                for item in governance_read_config.get("decision_reasons", [])
                if str(item).strip() and str(item).strip() not in decision.decision_reasons
            ],
        ]
    else:
        policy = build_retrieval_policy(settings)
        governance_read_config = policy.governance_read_config(query=query)
        active_include_engine = include_engine
        active_retrieval_queries = []
        retrieval_decision_reasons = governance_read_config.get("decision_reasons", [])
    return builder.prepare_reasoning_context(
        user_id=user_id,
        query=query,
        retrieval_queries=active_retrieval_queries,
        session_id=session_id,
        include_engine=active_include_engine,
        max_engine_hits=settings.max_engine_hits,
        plan_limit=governance_read_config["plan_limit"],
        clarification_limit=governance_read_config["clarification_limit"],
        experience_limit=governance_read_config["experience_limit"],
        academic_limit=governance_read_config["academic_limit"],
        daily_limit=governance_read_config["daily_limit"],
        weekly_limit=governance_read_config["weekly_limit"],
        project_limit=governance_read_config["project_limit"],
        retrieval_profile=str(governance_read_config.get("profile", "default_execution")),
        governance_read_config=governance_read_config,
        retrieval_decision_reasons=retrieval_decision_reasons,
        acknowledge_rules=acknowledge_rules,
    )


def commit_memory_delta(
    settings: OmmSettings,
    delta: MemoryDelta | Mapping[str, Any],
    *,
    date_text: str,
    time_text: str,
) -> CommitReport:
    committer: HeartbeatCommitter = build_heartbeat_committer(settings)
    normalized = ensure_memory_delta(delta)
    return committer.commit(normalized, date_text=date_text, time_text=time_text)


def normalize_host_memory_delta(
    raw: MemoryDelta | Mapping[str, Any] | str,
    *,
    request_id: str,
    session_id: str,
    user_id: str,
    user_message: str = "",
    assistant_message: str = "",
    fallback_store_turn: bool = False,
) -> MemoryDelta:
    return normalize_memory_delta(
        raw,
        request_id=request_id,
        session_id=session_id,
        user_id=user_id,
        user_message=user_message,
        assistant_message=assistant_message,
        fallback_store_turn=fallback_store_turn,
    )


def orchestrate_heartbeat(
    settings: OmmSettings,
    *,
    request_id: str,
    user_id: str,
    session_id: str,
    user_message: str,
    assistant_message: str,
    proposal_provider: Callable[[str, ReasoningContext, Any], MemoryDelta | Mapping[str, Any] | str],
    date_text: str,
    time_text: str,
    force_engine: bool = False,
    fallback_store_turn: bool = False,
) -> HeartbeatRunResult:
    orchestrator = build_host_heartbeat_orchestrator(settings)
    return orchestrator.run(
        request_id=request_id,
        user_id=user_id,
        session_id=session_id,
        user_message=user_message,
        assistant_message=assistant_message,
        proposal_provider=proposal_provider,
        date_text=date_text,
        time_text=time_text,
        force_engine=force_engine,
        fallback_store_turn=fallback_store_turn,
        max_engine_hits=settings.max_engine_hits,
    )


def run_heartbeat(
    settings: OmmSettings,
    delta: MemoryDelta | Mapping[str, Any],
    *,
    date_text: str,
    time_text: str,
) -> CommitReport:
    return commit_memory_delta(settings, delta, date_text=date_text, time_text=time_text)
