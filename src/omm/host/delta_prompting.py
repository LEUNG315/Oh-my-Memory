from __future__ import annotations

import json

from omm.contracts import ReasoningContext


def build_memory_delta_prompt(
    context: ReasoningContext,
    *,
    request_id: str,
    session_id: str,
    user_id: str,
    user_message: str,
    assistant_message: str,
) -> str:
    prompt_payload = {
        "request_id": request_id,
        "session_id": session_id,
        "user_id": user_id,
        "user_message": user_message,
        "assistant_message": assistant_message,
        "reasoning_context": context.to_dict(),
        "required_output_schema": {
            "version": "1",
            "request_id": request_id,
            "session_id": session_id,
            "user_id": user_id,
            "governance": {
                "state_patch": {},
                "user_facts": [],
                "durable_facts": [],
                "fact_records": [
                    {
                        "fact_id": "",
                        "statement": "",
                        "scope": "durable",
                        "status": "active",
                        "summary": "",
                        "details": "",
                        "source_refs": [],
                        "evidence": [],
                        "evidence_score": 1,
                        "observation_count": 1,
                        "supersedes": [],
                        "invalidates": [],
                        "superseded_by": "",
                        "invalidated_by": "",
                        "valid_from": "",
                        "valid_until": "",
                    }
                ],
                "skill_candidates": [],
                "preference_candidates": [
                    {
                        "candidate_id": "",
                        "fact": "",
                        "evidence_score": 1,
                        "observation_count": 1,
                        "status": "candidate",
                        "rationale": "",
                        "evidence": [],
                    }
                ],
                "rule_candidates": [
                    {
                        "rule_id": "",
                        "statement": "",
                        "rule_type": "workflow_rule",
                        "scope": "project",
                        "strength": "default",
                        "status": "candidate",
                        "evidence_score": 1,
                        "observation_count": 1,
                        "rationale": "",
                        "evidence": [],
                        "source_refs": [],
                        "trigger_patterns": [],
                        "conflicts_with": [],
                        "supersedes": [],
                        "requires_confirmation": False,
                    }
                ],
                "active_rules": [
                    {
                        "rule_id": "",
                        "statement": "",
                        "rule_type": "workflow_rule",
                        "scope": "project",
                        "strength": "default",
                        "status": "active",
                        "summary": "",
                        "details": "",
                        "trigger_patterns": [],
                        "source_refs": [],
                        "evidence": [],
                        "evidence_score": 1,
                        "observation_count": 1,
                        "conflicts_with": [],
                        "supersedes": [],
                        "valid_from": "",
                        "valid_until": "",
                        "project": "",
                        "plan_id": "",
                        "task_types": [],
                    }
                ],
                "daily_entry": {
                    "focus": "",
                    "operations": "",
                    "decisions": "",
                    "artifacts": "",
                    "next": "",
                },
                "user_log_entry": {
                    "request": "",
                    "outcome": "",
                    "operations": "",
                    "changes": "",
                    "verification": "",
                    "deliverables": "",
                    "remaining": "",
                },
                "plan_update": {
                    "plan_id": "",
                    "title": "",
                    "goal": "",
                    "status": "active",
                    "summary": "",
                    "current_work_unit_id": "",
                    "work_units": [
                        {
                            "work_unit_id": "",
                            "plan_id": "",
                            "title": "",
                            "status": "pending",
                            "summary": "",
                            "notes": "",
                            "artifacts": [],
                        }
                    ],
                },
                "work_unit_updates": [
                    {
                        "work_unit_id": "",
                        "plan_id": "",
                        "title": "",
                        "status": "pending",
                        "summary": "",
                        "notes": "",
                        "artifacts": [],
                    }
                ],
                "transcript_entry": {
                    "turn_id": "",
                    "user_message": "",
                    "assistant_message": "",
                    "plan_id": "",
                    "work_unit_id": "",
                    "response_used_backend": False,
                    "response_backend_name": "",
                    "response_backend_capabilities": {},
                    "response_backend_activity": [],
                    "response_used_fallback": False,
                    "response_backend_error": "",
                },
                "clarification_entry": {
                    "entry_id": "",
                    "query": "",
                    "mode": "clarify",
                    "status": "proposed",
                    "summary": "",
                    "concretized_goal": "",
                    "ambiguity_reasons": [],
                    "recommended_option_id": "",
                    "selected_option_id": "",
                    "options": [
                        {
                            "option_id": "",
                            "title": "",
                            "concretized_goal": "",
                            "rationale": "",
                        }
                    ],
                    "notes": [],
                    "plan_id": "",
                    "work_unit_id": "",
                },
                "knowledge_entries": [
                    {
                        "entry_id": "",
                        "title": "",
                        "summary": "",
                        "details": "",
                        "sources": [],
                        "tags": [],
                        "confidence": "",
                    }
                ],
                "experience_entries": [
                    {
                        "entry_id": "",
                        "title": "",
                        "summary": "",
                        "details": "",
                        "sources": [],
                        "tags": [],
                        "confidence": "",
                    }
                ],
                "weekly_summary": {
                    "week": "",
                    "summary": "",
                    "key_points": [],
                    "next_steps": [],
                    "source_dates": [],
                },
                "project_summaries": [
                    {
                        "project": "",
                        "summary": "",
                        "key_points": [],
                        "next_steps": [],
                        "tags": [],
                    }
                ],
            },
            "engine": {
                "store_turn": False,
                "user_message": "",
                "assistant_message": "",
                "retrieval_queries": [],
                "run_consolidation": False,
                "refresh_profile": False,
            },
        },
        "instructions": [
            "Return JSON only.",
            "Only include durable governance updates when the evidence is stable.",
            "Use governance.fact_records when a non-rule fact needs explicit active, superseded, invalidated, or time-bounded state instead of plain append-only facts.",
            "Use governance.active_rules only for intentional active-rule writes, not for ordinary candidate capture.",
            "Use governance.weekly_summary only for real 7-day rollups, not for normal per-turn notes.",
            "Use governance.project_summaries only for bounded project-level summaries that can be updated deterministically.",
            "Use governance.plan_update and governance.work_unit_updates when the turn materially changes execution structure.",
            "Use governance.transcript_entry for a user-visible lossless transcript record when the host is responsible for the final assistant message.",
            "Use governance.clarification_entry when a vague request is concretized into options or a selected clarification path should become durable context.",
            "Use governance.knowledge_entries and governance.experience_entries only when the turn yields reusable knowledge.",
            "Do not invent file writes.",
            "Use engine.store_turn for episodic memory when the turn should be stored.",
            "Leave unsupported sections empty instead of fabricating content.",
        ],
    }
    return json.dumps(prompt_payload, ensure_ascii=False, indent=2)
