from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from omm.memory.runtime_data import (
    build_memory_fact_view,
    build_memory_rule_review_view,
    default_memory_runtime_root,
)
from omm.runtime.agent.mcp import load_mcp_registry
from omm.runtime.agent.policy import build_runtime_capability_access
from omm.runtime.agent.skills import load_runtime_skills
from omm.host import (
    HostBackendExecutionMode,
    HostBackendPurpose,
    HostBackendRequest,
)

from .boundaries import describe_runtime_read_boundaries
from .factory import (
    build_engine_adapter,
    build_governance_reader,
    build_host_backend,
    build_runtime_paths,
)
from .settings import HostBackendMode, OmmSettings


def build_settings_payload(settings: OmmSettings, *, env_file: str | None = None) -> dict[str, Any]:
    return {
        "settings": settings.to_dict(),
        "env_file": env_file,
        "operator_profile_summary": settings.describe_operator_profile(),
        "runtime_capabilities": _runtime_capability_access_dict(settings),
        "runtime_read_boundaries": describe_runtime_read_boundaries(),
    }


def _runtime_capability_access_dict(settings: OmmSettings) -> dict[str, Any]:
    access = build_runtime_capability_access(settings)
    return {
        "skills_visible": access.skills_visible,
        "mcp_visible": access.mcp_visible,
        "reasons": list(access.reasons),
    }


def build_doctor_payload(settings: OmmSettings, *, include_snapshot: bool, env_file: str | None) -> dict[str, Any]:
    paths = build_runtime_paths(settings)
    reader = build_governance_reader(settings)
    required_files = {
        "SOUL.md": paths.soul_path.exists(),
        "USER.md": paths.user_path.exists(),
        "STATE.json": paths.state_path.exists(),
        "MEMORY.md": paths.memory_path.exists(),
        "TOOLS.md": paths.tools_path.exists(),
        "HEARTBEAT.md": paths.heartbeat_path.exists(),
        "skills/INDEX.md": paths.skills_index_path.exists(),
        "mcp/registry.json": paths.root.joinpath("mcp", "registry.json").exists(),
    }
    optional_layers = {
        "tools/": paths.root.joinpath("tools").exists(),
        "memory/": paths.memory_dir.exists(),
        "user_logs/": paths.user_logs_dir.exists(),
        "planning/": paths.planning_dir.exists(),
        "transcripts/": paths.transcripts_dir.exists(),
        "clarifications/": paths.clarifications_dir.exists(),
        "knowledge/": paths.knowledge_dir.exists(),
        "weekly/": paths.weekly_dir.exists(),
        "projects/": paths.projects_dir.exists(),
        "engine/": paths.root.joinpath("engine").exists(),
        "mcp/": paths.root.joinpath("mcp").exists(),
    }
    engine_report: dict[str, Any] = {"ok": True, "provider": "disabled"}
    if settings.enable_engine:
        adapter = build_engine_adapter(settings)
        if adapter is None:
            engine_report = {"ok": False, "provider": "missing", "error": "engine is enabled but no adapter was built"}
        else:
            try:
                engine_report = adapter.doctor().to_dict()
            except Exception as exc:
                engine_report = {"ok": False, "provider": "error", "error": str(exc)}
    host_backend = build_host_backend(settings)
    payload: dict[str, Any] = {
        **build_settings_payload(settings, env_file=env_file),
        "runtime_root_exists": settings.runtime_root.exists(),
        "required_governance_files": required_files,
        "optional_governance_layers": optional_layers,
        "engine": engine_report,
        "host_backend": {
            "configured": host_backend is not None,
            "name": getattr(host_backend, "name", "none"),
            "capabilities": host_backend.describe_capabilities().to_dict() if host_backend is not None else None,
            "policy": build_host_backend_policy_summary(settings),
        },
        "rule_review_summary": build_rule_review_payload(settings, limit=3)["summary"],
        "skills_registry_summary": {
            "count": len(load_runtime_skills(settings.runtime_root).skills),
        },
        "mcp_registry_summary": {
            "server_count": len(load_mcp_registry(settings.runtime_root).servers),
        },
        "governance_ok": all(required_files.values()),
    }
    if include_snapshot:
        payload["governance_snapshot"] = reader.build_snapshot().to_dict()
    return payload


def build_host_backend_policy_summary(settings: OmmSettings) -> dict[str, Any]:
    tool_policy_enforcement = "not_applicable"
    if settings.host_backend_mode == HostBackendMode.CODEX_EXEC and settings.host_backend_execution_mode == HostBackendExecutionMode.TOOL_CAPABLE:
        tool_policy_enforcement = "runtime_mediated_with_hard_config_gates"
    elif settings.host_backend_execution_mode == HostBackendExecutionMode.TOOL_CAPABLE:
        tool_policy_enforcement = "hard_config_gates"
    return {
        "operator_profile": settings.operator_profile.value,
        "profile": settings.host_backend_profile.value,
        "validation": "hard_gated_settings",
        "tool_policy_enforcement": tool_policy_enforcement,
        "constraint_surface": "builtin_static_policy",
        "permission_mode": settings.host_backend_permission_mode.value,
        "audit_posture": settings.describe_operator_profile()["effective"]["audit_posture"],
        "denied_tool_count": len(settings.host_backend_denied_tools),
        "denied_command_count": len(settings.host_backend_denied_commands),
        "path_rule_count": len(settings.host_backend_path_rules),
        "dangerous_sandbox_allowed": settings.host_backend_allow_dangerous_sandbox,
    }


def run_verify_host_backend(settings: OmmSettings, *, env_file: str | None) -> dict[str, Any]:
    host_backend = build_host_backend(settings)
    checks: list[dict[str, Any]] = []
    payload: dict[str, Any] = {
        "ok": False,
        **build_settings_payload(settings, env_file=env_file),
        "host_backend": {
            "configured": host_backend is not None,
            "name": getattr(host_backend, "name", "none"),
            "capabilities": host_backend.describe_capabilities().to_dict() if host_backend is not None else None,
            "policy": build_host_backend_policy_summary(settings),
        },
        "checks": checks,
    }
    if host_backend is None:
        checks.append(
            {
                "name": "backend_configured",
                "ok": False,
                "details": "No host backend was built for the current runtime/profile settings.",
            }
        )
        return payload

    checks.append({"name": "backend_configured", "ok": True, "details": f"Built backend: {host_backend.name}."})

    if settings.host_backend_mode == HostBackendMode.CODEX_EXEC:
        binary_path = shutil.which(settings.host_backend_binary)
        if binary_path is None and Path(settings.host_backend_binary).expanduser().exists():
            binary_path = str(Path(settings.host_backend_binary).expanduser())
        checks.append(
            {
                "name": "binary_available",
                "ok": bool(binary_path),
                "details": binary_path or f"Unable to resolve host backend binary: {settings.host_backend_binary}",
            }
        )
        if not binary_path:
            return payload

    try:
        text_probe = host_backend.run(
            HostBackendRequest(
                prompt=(
                    "Reply with exactly HOST_BACKEND_OK and nothing else."
                    if settings.host_backend_mode == HostBackendMode.CODEX_EXEC
                    else "Provide any short non-empty readiness reply."
                ),
                purpose=HostBackendPurpose.RESPONSE,
                metadata={"query": "host backend verification probe"},
            )
        )
        text_probe_ok = (
            "HOST_BACKEND_OK" in text_probe.output_text
            if settings.host_backend_mode == HostBackendMode.CODEX_EXEC
            else bool(text_probe.output_text.strip())
        )
        checks.append(
            {
                "name": "text_response_probe",
                "ok": text_probe_ok,
                "details": text_probe.output_text,
            }
        )
    except Exception as exc:
        checks.append(
            {
                "name": "text_response_probe",
                "ok": False,
                "details": str(exc),
            }
        )
        return payload

    if settings.host_backend_execution_mode == HostBackendExecutionMode.TOOL_CAPABLE:
        try:
            tool_probe = host_backend.run(
                HostBackendRequest(
                    prompt=(
                        "Run pwd exactly once using the available tool path, then reply with exactly HOST_BACKEND_TOOL_OK."
                        if settings.host_backend_mode == HostBackendMode.CODEX_EXEC
                        else "Provide any short non-empty tool-capable readiness reply."
                    ),
                    purpose=HostBackendPurpose.RESPONSE,
                    metadata={"query": "host backend tool verification probe"},
                )
            )
            tool_probe_ok = (
                "HOST_BACKEND_TOOL_OK" in tool_probe.output_text
                and any(getattr(item, "item_type", "") == "command_execution" for item in tool_probe.activity)
                if settings.host_backend_mode == HostBackendMode.CODEX_EXEC
                else bool(tool_probe.output_text.strip())
            )
            checks.append(
                {
                    "name": "tool_probe",
                    "ok": tool_probe_ok,
                    "details": {
                        "response": tool_probe.output_text,
                        "activity_count": len(tool_probe.activity),
                    },
                }
            )
        except Exception as exc:
            checks.append(
                {
                    "name": "tool_probe",
                    "ok": False,
                    "details": str(exc),
                }
            )
            return payload

    payload["ok"] = all(bool(check.get("ok")) for check in checks)
    return payload


def build_query_memory_payload(context: Any, *, fact_view: dict[str, Any] | None = None) -> dict[str, Any]:
    request_metadata = (
        dict(context.request_metadata)
        if hasattr(context, "request_metadata") and isinstance(context.request_metadata, dict)
        else {}
    )
    snapshot = getattr(context, "governance_snapshot", None)
    engine_hits = [
        hit.to_dict() if hasattr(hit, "to_dict") else dict(hit)
        for hit in getattr(context, "engine_hits", [])
    ]
    governance_fragments = {
        "active_rules": _bounded_string_list(getattr(snapshot, "active_rule_fragments", [])),
        "rule_review": _bounded_string_list(getattr(snapshot, "rule_review_fragments", [])),
        "plans": _bounded_string_list(getattr(snapshot, "active_plan_fragments", [])),
        "facts": _bounded_string_list(getattr(snapshot, "fact_fragments", [])),
        "durable_memory": _bounded_string_list(getattr(snapshot, "durable_memory_fragments", [])),
        "skills": _bounded_string_list(getattr(snapshot, "skill_fragments", [])),
        "clarifications": _bounded_string_list(getattr(snapshot, "clarification_fragments", [])),
        "experience": _bounded_string_list(getattr(snapshot, "experience_fragments", [])),
        "academic": _bounded_string_list(getattr(snapshot, "academic_knowledge_fragments", [])),
        "daily": _bounded_string_list(getattr(snapshot, "recent_daily_entries", [])),
        "weekly": _bounded_string_list(getattr(snapshot, "recent_weekly_summaries", [])),
        "projects": _bounded_string_list(getattr(snapshot, "project_summaries", [])),
    }
    evidence_packages = [
        package.to_dict() if hasattr(package, "to_dict") else dict(package)
        for package in getattr(context, "evidence_packages", [])
    ]
    selected_evidence = [
        item.to_dict() if hasattr(item, "to_dict") else dict(item)
        for item in getattr(context, "selected_evidence", [])
    ]
    retrieval_plan = getattr(context, "retrieval_plan", None)
    retrieval_evaluation = getattr(context, "retrieval_evaluation", None)
    return {
        "query": str(request_metadata.get("query", "")).strip() or None,
        "user_id": str(request_metadata.get("user_id", "")).strip() or None,
        "session_id": str(request_metadata.get("session_id", "")).strip() or None,
        "session_recovery": (
            dict(request_metadata.get("session_recovery"))
            if isinstance(request_metadata.get("session_recovery"), dict)
            else None
        ),
        "retrieval_profile": str(request_metadata.get("retrieval_profile", "")).strip() or None,
        "governance_read_config": (
            dict(request_metadata.get("governance_read_config"))
            if isinstance(request_metadata.get("governance_read_config"), dict)
            else {}
        ),
        "retrieval_decision_reasons": _bounded_string_list(request_metadata.get("retrieval_decision_reasons", [])),
        "retrieval_queries": _bounded_string_list(request_metadata.get("retrieval_queries", [])),
        "used_engine_retrieval": bool(request_metadata.get("include_engine")),
        "engine_degraded": bool(request_metadata.get("engine_degraded", False)),
        "engine_error": str(request_metadata.get("engine_error", "")).strip() or None,
        "engine_hits": engine_hits,
        "engine_hit_count": len(engine_hits),
        "evidence_packages": evidence_packages,
        "evidence_package_count": len(evidence_packages),
        "selected_evidence": selected_evidence,
        "selected_evidence_count": len(selected_evidence),
        "retrieval_plan": retrieval_plan.to_dict() if hasattr(retrieval_plan, "to_dict") else retrieval_plan,
        "retrieval_evaluation": (
            retrieval_evaluation.to_dict() if hasattr(retrieval_evaluation, "to_dict") else retrieval_evaluation
        ),
        "fact_view": dict(fact_view or {}),
        "memory_store": (
            dict(request_metadata.get("memory_store"))
            if isinstance(request_metadata.get("memory_store"), dict)
            else {}
        ),
        "governance_fragment_counts": {key: len(value) for key, value in governance_fragments.items()},
        "governance_fragments": governance_fragments,
        "pre_execution_rule_check": (
            dict(request_metadata.get("pre_execution_rule_check"))
            if isinstance(request_metadata.get("pre_execution_rule_check"), dict)
            else {}
        ),
    }


def build_fact_view_payload(settings: OmmSettings, *, query: str | None) -> dict[str, Any]:
    memory_root = default_memory_runtime_root(settings.runtime_root)
    if memory_root.exists():
        memory_view = build_memory_fact_view(settings.runtime_root, query=query, limit=5)
        if int(memory_view.get("summary", {}).get("fact_count", 0)) > 0:
            return memory_view
    reader = build_governance_reader(settings)
    return reader.build_fact_view(query=query)


def build_rule_review_payload(settings: OmmSettings, *, limit: int, date_text: str | None = None) -> dict[str, Any]:
    memory_root = default_memory_runtime_root(settings.runtime_root)
    if memory_root.exists():
        memory_view = build_memory_rule_review_view(settings.runtime_root, limit=limit, date_text=date_text)
        summary = dict(memory_view.get("summary", {}))
        if any(int(value or 0) > 0 for value in summary.values()):
            return memory_view
    reader = build_governance_reader(settings)
    return reader.build_rule_review_view(limit=limit, date_text=date_text)


def _bounded_string_list(values: Any) -> list[str]:
    if not isinstance(values, (list, tuple)):
        return []
    return [str(item).strip() for item in values if str(item).strip()]


__all__ = [
    "build_doctor_payload",
    "build_fact_view_payload",
    "build_host_backend_policy_summary",
    "build_query_memory_payload",
    "build_rule_review_payload",
    "build_settings_payload",
    "run_verify_host_backend",
]
