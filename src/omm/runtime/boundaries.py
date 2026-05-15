from __future__ import annotations


def describe_runtime_read_boundaries() -> dict[str, object]:
    return {
        "memory_native_reads": [
            "fact_view",
            "rule_review_view",
            "active_plan_records",
            "work_unit_records",
            "session_turn_context",
            "skill_registry",
            "mcp_registry",
        ],
        "audit_derived_reads": [
            "session_manifest",
            "session_recovery_view",
            "transcript_log",
            "user_log",
            "weekly_summary_source_dates",
            "decay_audit_log",
        ],
        "governance_owned_writes": [
            "state_patch",
            "daily_entry",
            "fact_records",
            "rule_candidates",
            "active_rules",
            "clarification_entry",
            "task_plan",
            "work_unit",
            "knowledge_entries",
            "experience_entries",
            "weekly_summary",
            "project_summary",
            "skill_candidates",
        ],
        "audit_owned_writes": [
            "user_log_entry",
            "transcript_entry",
            "session_manifest",
            "decay_audit_log",
        ],
        "host_compat_facades": [
            "response_orchestrator",
            "tool_mediator",
        ],
        "compat_only_reads": [
            "legacy_env_aliases",
            "legacy_cli_passthrough",
        ],
    }


__all__ = ["describe_runtime_read_boundaries"]
