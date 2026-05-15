from __future__ import annotations

from typing import Any

SCHEMA_VERSION = "omx-provider/v1"
DEFAULT_PROVIDER = "omm"


def _trim(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _string_list(values: Any) -> list[str]:
    if not isinstance(values, (list, tuple)):
        return []
    return [_trim(item) for item in values if _trim(item)]


def _dict_copy(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def build_provider_packet(packet_type: str, **payload: Any) -> dict[str, Any]:
    return {
        "provider": DEFAULT_PROVIDER,
        "schema_version": SCHEMA_VERSION,
        "packet_type": _trim(packet_type),
        **payload,
    }


def build_healthcheck_packet(
    *,
    ok: bool,
    runtime_root: str,
    memory_root: str,
    supported_hooks: list[str],
    memory: dict[str, Any],
    bridge: dict[str, Any],
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    return build_provider_packet(
        "healthcheck",
        ok=bool(ok),
        runtime_root=_trim(runtime_root),
        memory_root=_trim(memory_root),
        supported_hooks=_string_list(supported_hooks),
        memory=_dict_copy(memory),
        bridge=_dict_copy(bridge),
        warnings=_string_list(warnings),
    )


def build_memory_context_packet(
    *,
    query: str,
    memory_summary: str,
    facts: list[dict[str, Any]],
    rules: list[dict[str, Any]],
    selected_evidence: list[dict[str, Any]],
    session_recovery: dict[str, Any] | None,
    hints: dict[str, Any] | None,
    metadata: dict[str, Any] | None,
) -> dict[str, Any]:
    return build_provider_packet(
        "pre_context",
        query=_trim(query),
        memory_summary=_trim(memory_summary),
        facts=[dict(item) for item in facts],
        rules=[dict(item) for item in rules],
        selected_evidence=[dict(item) for item in selected_evidence],
        session_recovery=_dict_copy(session_recovery),
        hints=_dict_copy(hints),
        metadata=_dict_copy(metadata),
    )


def build_rule_packet(
    *,
    query: str,
    task_type: str,
    constraints: list[str],
    risk_flags: list[str],
    verification_hints: list[str],
    session_recovery: dict[str, Any] | None,
    metadata: dict[str, Any] | None,
) -> dict[str, Any]:
    return build_provider_packet(
        "pre_execution_rules",
        query=_trim(query),
        task_type=_trim(task_type) or "execution",
        constraints=_string_list(constraints),
        risk_flags=_string_list(risk_flags),
        verification_hints=_string_list(verification_hints),
        session_recovery=_dict_copy(session_recovery),
        metadata=_dict_copy(metadata),
    )


def build_session_resume_packet(
    *,
    session_id: str,
    resume_ready: bool,
    session_recovery: dict[str, Any] | None,
    metadata: dict[str, Any] | None,
) -> dict[str, Any]:
    return build_provider_packet(
        "session_resume",
        session_id=_trim(session_id),
        resume_ready=bool(resume_ready),
        session_recovery=_dict_copy(session_recovery),
        metadata=_dict_copy(metadata),
    )


def build_commit_result_packet(
    *,
    ok: bool,
    session_id: str,
    turn_id: str,
    dedupe_key: str,
    commit_mode: str,
    memory_write: dict[str, Any] | None,
    session_manifest_write: dict[str, Any] | None,
    artifact_write: dict[str, Any] | None,
    warnings: list[str] | None,
    metadata: dict[str, Any] | None,
) -> dict[str, Any]:
    return build_provider_packet(
        "post_turn_commit",
        ok=bool(ok),
        session_id=_trim(session_id),
        turn_id=_trim(turn_id),
        dedupe_key=_trim(dedupe_key),
        commit_mode=_trim(commit_mode) or "precise_turn_commit",
        memory_write=_dict_copy(memory_write),
        session_manifest_write=_dict_copy(session_manifest_write),
        artifact_write=_dict_copy(artifact_write),
        warnings=_string_list(warnings),
        metadata=_dict_copy(metadata),
    )


__all__ = [
    "DEFAULT_PROVIDER",
    "SCHEMA_VERSION",
    "build_commit_result_packet",
    "build_healthcheck_packet",
    "build_memory_context_packet",
    "build_provider_packet",
    "build_rule_packet",
    "build_session_resume_packet",
]
