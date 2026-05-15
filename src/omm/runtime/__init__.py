"""Runtime settings and composition helpers for oh-my-memory."""

from __future__ import annotations

from importlib import import_module


_EXPORTS: dict[str, tuple[str, str]] = {
    "OmmSettings": ("omm.runtime.settings", "OmmSettings"),
    "EngineRetrievalMode": ("omm.runtime.settings", "EngineRetrievalMode"),
    "HostBackendExecutionMode": ("omm.runtime.settings", "HostBackendExecutionMode"),
    "HostBackendMode": ("omm.runtime.settings", "HostBackendMode"),
    "HostBackendProfile": ("omm.runtime.settings", "HostBackendProfile"),
    "OperatorProfile": ("omm.runtime.settings", "OperatorProfile"),
    "HostToolPermissionMode": ("omm.runtime.settings", "HostToolPermissionMode"),
    "HostBackendSandboxMode": ("omm.runtime.settings", "HostBackendSandboxMode"),
    "RuntimeMode": ("omm.runtime.settings", "RuntimeMode"),
    "resolve_operator_profile_preset": ("omm.runtime.settings", "resolve_operator_profile_preset"),
    "build_runtime_paths": ("omm.runtime.factory", "build_runtime_paths"),
    "build_clarifier": ("omm.runtime.factory", "build_clarifier"),
    "build_context_builder": ("omm.runtime.factory", "build_context_builder"),
    "build_engine_adapter": ("omm.runtime.factory", "build_engine_adapter"),
    "build_governance_reader": ("omm.runtime.factory", "build_governance_reader"),
    "build_plan_preparer": ("omm.runtime.factory", "build_plan_preparer"),
    "build_host_backend": ("omm.runtime.factory", "build_host_backend"),
    "build_governance_writer": ("omm.runtime.factory", "build_governance_writer"),
    "build_heartbeat_committer": ("omm.runtime.factory", "build_heartbeat_committer"),
    "build_host_tool_policy": ("omm.runtime.agent.policy", "build_host_tool_policy"),
    "build_host_heartbeat_orchestrator": ("omm.runtime.factory", "build_host_heartbeat_orchestrator"),
    "build_retrieval_policy": ("omm.runtime.factory", "build_retrieval_policy"),
    "build_response_orchestrator": ("omm.runtime.factory", "build_response_orchestrator"),
    "clarify_or_plan": ("omm.runtime.clarification", "clarify_or_plan"),
    "materialize_clarification_entry": ("omm.runtime.clarification", "materialize_clarification_entry"),
    "commit_memory_delta": ("omm.runtime.heartbeat", "commit_memory_delta"),
    "generate_response": ("omm.runtime.agent.response", "generate_response"),
    "load_env_file": ("omm.runtime.env", "load_env_file"),
    "materialize_and_commit_response_transcript": ("omm.runtime.agent.response", "materialize_and_commit_response_transcript"),
    "materialize_response_transcript": ("omm.runtime.agent.response", "materialize_response_transcript"),
    "merged_omm_env": ("omm.runtime.env", "merged_omm_env"),
    "normalize_host_memory_delta": ("omm.runtime.heartbeat", "normalize_host_memory_delta"),
    "orchestrate_heartbeat": ("omm.runtime.heartbeat", "orchestrate_heartbeat"),
    "prepare_plan": ("omm.runtime.planning", "prepare_plan"),
    "prepare_reasoning_context": ("omm.runtime.heartbeat", "prepare_reasoning_context"),
    "prepare_response_context": ("omm.runtime.agent.response", "prepare_response_context"),
    "run_decay": ("omm.runtime.decay", "run_decay"),
    "run_heartbeat": ("omm.runtime.heartbeat", "run_heartbeat"),
    "settings_from_sources": ("omm.runtime.env", "settings_from_sources"),
}

__all__ = list(_EXPORTS)


def __getattr__(name: str):
    try:
        module_name, attr_name = _EXPORTS[name]
    except KeyError as exc:  # pragma: no cover - Python import protocol
        raise AttributeError(name) from exc
    value = getattr(import_module(module_name), attr_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
