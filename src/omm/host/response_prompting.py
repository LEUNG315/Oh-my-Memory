from __future__ import annotations

import json

from omm.contracts import ResponseContext, ReasoningContext


def build_response_context(
    reasoning_context: ReasoningContext,
    *,
    user_id: str,
    query: str,
    session_id: str | None = None,
    used_engine_retrieval: bool = False,
    retrieval_queries: list[str] | None = None,
) -> ResponseContext:
    snapshot = reasoning_context.governance_snapshot
    engine_error = str(reasoning_context.request_metadata.get("engine_error", "")).strip()
    governance_fragments: list[str] = []
    if snapshot.soul_excerpt:
        governance_fragments.append(_clip_fragment("soul", snapshot.soul_excerpt))
    if snapshot.user_excerpt:
        governance_fragments.append(_clip_fragment("user", snapshot.user_excerpt))
    if snapshot.state:
        governance_fragments.append(_clip_fragment("state", json.dumps(snapshot.state, ensure_ascii=False, sort_keys=True)))
    for fragment in snapshot.active_rule_fragments:
        governance_fragments.append(_clip_fragment("rule", fragment))
    for fragment in snapshot.rule_review_fragments:
        governance_fragments.append(_clip_fragment("rule-review", fragment))
    for fragment in snapshot.active_plan_fragments:
        governance_fragments.append(_clip_fragment("plan", fragment))
    for fragment in snapshot.fact_fragments:
        governance_fragments.append(_clip_fragment("fact", fragment))
    for fragment in snapshot.durable_memory_fragments:
        governance_fragments.append(_clip_fragment("durable", fragment))
    for fragment in snapshot.skill_fragments:
        governance_fragments.append(_clip_fragment("skill", fragment))
    for fragment in snapshot.clarification_fragments:
        governance_fragments.append(_clip_fragment("clarification", fragment))
    for fragment in snapshot.experience_fragments:
        governance_fragments.append(_clip_fragment("experience", fragment))
    for fragment in snapshot.academic_knowledge_fragments:
        governance_fragments.append(_clip_fragment("academic", fragment))
    for fragment in snapshot.project_summaries:
        governance_fragments.append(_clip_fragment("project", fragment))
    for fragment in snapshot.recent_weekly_summaries:
        governance_fragments.append(_clip_fragment("weekly", fragment))
    for fragment in snapshot.recent_daily_entries:
        governance_fragments.append(_clip_fragment("recent", fragment))

    engine_fragments = [
        _clip_fragment(hit.source, hit.content)
        for hit in reasoning_context.engine_hits
    ]

    pre_execution_rule_check = reasoning_context.request_metadata.get("pre_execution_rule_check")
    selected_evidence = [
        item.to_dict() if hasattr(item, "to_dict") else dict(item)
        for item in getattr(reasoning_context, "selected_evidence", [])
    ]
    retrieval_plan = getattr(reasoning_context, "retrieval_plan", None)
    context_summary = {
        "governance_fragment_count": len(governance_fragments),
        "engine_fragment_count": len(engine_fragments),
        "used_engine_retrieval": used_engine_retrieval,
        "engine_degraded": bool(engine_error),
        "engine_error": engine_error or None,
        "retrieval_profile": str(reasoning_context.request_metadata.get("retrieval_profile", "")).strip() or None,
        "governance_read_config": (
            dict(reasoning_context.request_metadata.get("governance_read_config"))
            if isinstance(reasoning_context.request_metadata.get("governance_read_config"), dict)
            else None
        ),
        "retrieval_decision_reasons": (
            [
                str(item).strip()
                for item in reasoning_context.request_metadata.get("retrieval_decision_reasons", [])
                if str(item).strip()
            ]
            if isinstance(reasoning_context.request_metadata.get("retrieval_decision_reasons"), list)
            else []
        ),
        "fact_fragment_count": len(snapshot.fact_fragments),
        "evidence_package_count": len(getattr(reasoning_context, "evidence_packages", [])),
        "selected_evidence_count": len(selected_evidence),
        "selected_evidence": selected_evidence,
        "retrieval_plan": retrieval_plan.to_dict() if hasattr(retrieval_plan, "to_dict") else retrieval_plan,
        "retrieval_evaluation": (
            reasoning_context.retrieval_evaluation.to_dict()
            if getattr(reasoning_context, "retrieval_evaluation", None) is not None
            else None
        ),
        "session_recovery": (
            dict(reasoning_context.request_metadata.get("session_recovery"))
            if isinstance(reasoning_context.request_metadata.get("session_recovery"), dict)
            else None
        ),
        "memory_store": (
            dict(reasoning_context.request_metadata.get("memory_store"))
            if isinstance(reasoning_context.request_metadata.get("memory_store"), dict)
            else None
        ),
    }
    if isinstance(pre_execution_rule_check, dict):
        context_summary["pre_execution_rule_check"] = dict(pre_execution_rule_check)

    return ResponseContext(
        user_id=user_id,
        query=query,
        session_id=session_id,
        used_engine_retrieval=used_engine_retrieval,
        retrieval_queries=list(retrieval_queries or []),
        governance_fragments=governance_fragments,
        engine_fragments=engine_fragments,
        reasoning_context=reasoning_context,
        context_summary=context_summary,
    )


def build_response_prompt(context: ResponseContext) -> str:
    payload = {
        "user_id": context.user_id,
        "session_id": context.session_id,
        "query": context.query,
        "used_engine_retrieval": context.used_engine_retrieval,
        "retrieval_queries": context.retrieval_queries,
        "context_summary": context.context_summary,
        "selected_evidence": context.context_summary.get("selected_evidence", []),
        "governance_fragments": context.governance_fragments,
        "engine_fragments": context.engine_fragments,
    }
    return "\n".join(
        [
            "You are oh-my-memory's memory-aware response layer.",
            "Answer the user's query using the provided memory context only.",
            "If the context is incomplete, say so clearly instead of inventing details.",
            "Keep the answer grounded and concise.",
            "Return only the assistant reply text.",
            "",
            json.dumps(payload, ensure_ascii=False, indent=2),
        ]
    )


def build_fallback_response(context: ResponseContext, *, max_fragments: int = 4, max_chars: int = 480) -> str:
    engine_error = None
    if context.reasoning_context is not None:
        engine_error = str(context.reasoning_context.request_metadata.get("engine_error", "")).strip() or None
    selected_items = [
        item
        for item in context.context_summary.get("selected_evidence", [])
        if isinstance(item, dict) and str(item.get("excerpt", "")).strip()
    ]
    engine_supported_selected = [
        str(item.get("excerpt", "")).strip()
        for item in selected_items
        if "engine" in item.get("source_types", [])
    ]
    selected_evidence = [str(item.get("excerpt", "")).strip() for item in selected_items]
    fragments = engine_supported_selected or selected_evidence or context.engine_fragments or context.governance_fragments
    if not fragments:
        if engine_error:
            return (
                f"I do not have relevant memory context for '{context.query}' yet. "
                "The local memory engine was unavailable for this request."
            )
        return f"I do not have relevant memory context for '{context.query}' yet."
    summary = " | ".join(_strip_prefix(fragment) for fragment in fragments[:max_fragments])
    if len(summary) > max_chars:
        summary = summary[: max_chars - 3].rstrip() + "..."
    return f"Based on available memory, {summary}"


def _clip_fragment(label: str, value: str, *, limit: int = 280) -> str:
    text = " ".join(value.split()).strip()
    if len(text) > limit:
        text = text[: limit - 3].rstrip() + "..."
    return f"[{label}] {text}"


def _strip_prefix(fragment: str) -> str:
    if "] " in fragment:
        return fragment.split("] ", 1)[1]
    return fragment
