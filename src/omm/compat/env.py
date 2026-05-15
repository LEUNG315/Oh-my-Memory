from __future__ import annotations

from typing import Mapping


_ENV_ALIASES: dict[str, str] = {
    "OMM_MEMORY_ROOT": "OMM_RUNTIME_ROOT",
    "OMM_PROFILE": "OMM_OPERATOR_PROFILE",
    "OMM_AGENT_PROFILE": "OMM_HOST_BACKEND_PROFILE",
    "OMM_AGENT_MODE": "OMM_HOST_BACKEND_MODE",
    "OMM_AGENT_BINARY": "OMM_HOST_BACKEND_BINARY",
    "OMM_AGENT_MODEL": "OMM_HOST_BACKEND_MODEL",
    "OMM_AGENT_WORKDIR": "OMM_HOST_BACKEND_WORKDIR",
    "OMM_AGENT_EXECUTION_MODE": "OMM_HOST_BACKEND_EXECUTION_MODE",
    "OMM_AGENT_SANDBOX_MODE": "OMM_HOST_BACKEND_SANDBOX_MODE",
    "OMM_AGENT_PERMISSION_MODE": "OMM_HOST_BACKEND_PERMISSION_MODE",
    "OMM_AGENT_ALLOWED_TOOLS": "OMM_HOST_BACKEND_ALLOWED_TOOLS",
    "OMM_AGENT_ALLOWED_PATHS": "OMM_HOST_BACKEND_ALLOWED_PATHS",
    "OMM_AGENT_DENIED_TOOLS": "OMM_HOST_BACKEND_DENIED_TOOLS",
    "OMM_AGENT_DENIED_COMMANDS": "OMM_HOST_BACKEND_DENIED_COMMANDS",
    "OMM_AGENT_PATH_RULES": "OMM_HOST_BACKEND_PATH_RULES",
    "OMM_AGENT_ALLOW_DANGEROUS_SANDBOX": "OMM_HOST_BACKEND_ALLOW_DANGEROUS_SANDBOX",
    "OMM_AGENT_REASONING_EFFORT": "OMM_HOST_BACKEND_REASONING_EFFORT",
    "OMM_AGENT_TIMEOUT_SECONDS": "OMM_HOST_BACKEND_TIMEOUT_SECONDS",
}

_PROFILE_ALIASES: dict[str, str] = {
    "memory_only": "governed_memory",
    "omx_bridge": "governed_memory",
    "single_agent": "bounded_coder",
}


def apply_env_aliases(env: Mapping[str, str]) -> dict[str, str]:
    merged = dict(env)
    for alias, canonical in _ENV_ALIASES.items():
        if alias in merged and canonical not in merged:
            merged[canonical] = str(merged[alias])
    profile = str(merged.get("OMM_OPERATOR_PROFILE", "")).strip().casefold()
    if profile in _PROFILE_ALIASES:
        merged["OMM_OPERATOR_PROFILE"] = _PROFILE_ALIASES[profile]
    return merged
