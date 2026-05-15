from __future__ import annotations

import json
from typing import Any, Mapping

from omm.contracts import MemoryDelta


def normalize_memory_delta(
    raw: MemoryDelta | Mapping[str, Any] | str,
    *,
    request_id: str,
    session_id: str,
    user_id: str,
    user_message: str = "",
    assistant_message: str = "",
    fallback_store_turn: bool = False,
) -> MemoryDelta:
    payload: dict[str, Any]
    if isinstance(raw, MemoryDelta):
        payload = raw.to_dict()
    elif isinstance(raw, str):
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise TypeError("memory delta JSON must decode to an object")
        payload = dict(parsed)
    elif isinstance(raw, Mapping):
        payload = dict(raw)
    else:
        raise TypeError("raw must be a MemoryDelta, mapping, or JSON string")

    payload.setdefault("version", "1")
    payload["request_id"] = request_id
    payload["session_id"] = session_id
    payload["user_id"] = user_id

    governance = payload.setdefault("governance", {})
    engine = payload.setdefault("engine", {})
    if not isinstance(governance, dict) or not isinstance(engine, dict):
        raise TypeError("governance and engine fields must be objects")

    has_governance_content = any(
        [
            governance.get("state_patch"),
            governance.get("user_facts"),
            governance.get("durable_facts"),
            governance.get("fact_records"),
            governance.get("skill_candidates"),
            governance.get("preference_candidates"),
            governance.get("rule_candidates"),
            governance.get("active_rules"),
            governance.get("daily_entry"),
            governance.get("user_log_entry"),
            governance.get("plan_update"),
            governance.get("work_unit_updates"),
            governance.get("transcript_entry"),
            governance.get("clarification_entry"),
            governance.get("knowledge_entries"),
            governance.get("experience_entries"),
            governance.get("weekly_summary"),
            governance.get("project_summaries"),
        ]
    )
    has_engine_content = any(
        [
            engine.get("store_turn"),
            engine.get("retrieval_queries"),
            engine.get("run_consolidation"),
            engine.get("refresh_profile"),
        ]
    )
    if fallback_store_turn and not has_governance_content and not has_engine_content:
        engine["store_turn"] = True
        engine["user_message"] = user_message
        engine["assistant_message"] = assistant_message

    return MemoryDelta.from_dict(payload)
