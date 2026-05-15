from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping

from omm.compat.env import apply_env_aliases
from omm.host.backends import HostPathRule

from .settings import (
    OmmSettings,
    EngineRetrievalMode,
    HostBackendExecutionMode,
    HostBackendMode,
    HostBackendProfile,
    OperatorProfile,
    HostToolPermissionMode,
    HostBackendSandboxMode,
    RuntimeMode,
    resolve_operator_profile_preset,
)


def load_env_file(path: str | Path | None) -> dict[str, str]:
    if path is None:
        return {}
    env_path = Path(path).expanduser()
    if not env_path.exists():
        raise FileNotFoundError(f"Environment file does not exist: {env_path}")
    payload: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if value and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        payload[key] = value
    return payload


def merged_omm_env(
    *,
    env_file: str | Path | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    merged = load_env_file(env_file)
    source = dict(env) if env is not None else dict(os.environ)
    for key, value in source.items():
        if key.startswith("OMM_"):
            merged[key] = value
    merged = apply_env_aliases(merged)
    if env_file is not None:
        merged["OMM_ENV_FILE"] = str(Path(env_file).expanduser())
    return merged


def settings_from_sources(
    *,
    runtime_root: str | Path | None = None,
    operator_profile: str | None = None,
    runtime_mode: str | None = None,
    host_backend_profile: str | None = None,
    host_backend_mode: str | None = None,
    host_backend_binary: str | None = None,
    host_backend_model: str | None = None,
    host_backend_workdir: str | Path | None = None,
    host_backend_execution_mode: str | None = None,
    host_backend_sandbox_mode: str | None = None,
    host_backend_permission_mode: str | None = None,
    host_backend_allowed_tools: list[str] | tuple[str, ...] | None = None,
    host_backend_allowed_paths: list[str] | tuple[str, ...] | None = None,
    host_backend_denied_tools: list[str] | tuple[str, ...] | None = None,
    host_backend_denied_commands: list[str] | tuple[str, ...] | None = None,
    host_backend_path_rules: list[str] | tuple[str, ...] | list[HostPathRule] | None = None,
    host_backend_allow_dangerous_sandbox: bool | None = None,
    host_backend_reasoning_effort: str | None = None,
    host_backend_timeout_seconds: int | None = None,
    max_engine_hits: int | None = None,
    engine_retrieval_mode: str | None = None,
    engine_semantic_recall_limit: int | None = None,
    env_file: str | Path | None = None,
    env: Mapping[str, str] | None = None,
    allow_missing_runtime_root: bool = False,
) -> OmmSettings:
    merged_env = merged_omm_env(env_file=env_file, env=env)

    resolved_runtime_root = _pick_value(
        runtime_root,
        merged_env.get("OMM_RUNTIME_ROOT"),
        _default_runtime_root(env_file),
    )
    if resolved_runtime_root is None and not allow_missing_runtime_root:
        raise ValueError(
            "runtime_root is required via --runtime-root or OMM_RUNTIME_ROOT "
            "when no package-local runtime_data directory can be inferred"
        )
    resolved_operator_profile = OperatorProfile(
        _pick_value(
            operator_profile,
            merged_env.get("OMM_OPERATOR_PROFILE"),
            OperatorProfile.NONE.value,
        )
    )
    operator_profile_preset = resolve_operator_profile_preset(resolved_operator_profile)
    resolved_profile = HostBackendProfile(
        _pick_value(
            host_backend_profile,
            merged_env.get("OMM_HOST_BACKEND_PROFILE"),
            operator_profile_preset.host_backend_profile.value
            if operator_profile_preset is not None
            else HostBackendProfile.NONE.value,
        )
    )

    return OmmSettings(
        runtime_root=Path(resolved_runtime_root) if resolved_runtime_root is not None else Path("."),
        operator_profile=resolved_operator_profile,
        runtime_mode=RuntimeMode(
            _pick_value(
                runtime_mode,
                merged_env.get("OMM_RUNTIME_MODE"),
                operator_profile_preset.runtime_mode.value
                if operator_profile_preset is not None
                else _default_runtime_mode_for_profile(resolved_profile),
            )
        ),
        host_backend_profile=resolved_profile,
        host_backend_mode=HostBackendMode(
            _pick_value(
                host_backend_mode,
                merged_env.get("OMM_HOST_BACKEND_MODE"),
                _default_host_backend_mode_for_profile(resolved_profile),
            )
        ),
        host_backend_binary=_pick_value(host_backend_binary, merged_env.get("OMM_HOST_BACKEND_BINARY"), "codex"),
        host_backend_model=_pick_value(host_backend_model, merged_env.get("OMM_HOST_BACKEND_MODEL")),
        host_backend_workdir=_optional_path(
            _pick_value(host_backend_workdir, merged_env.get("OMM_HOST_BACKEND_WORKDIR"))
        ),
        host_backend_execution_mode=HostBackendExecutionMode(
            _pick_value(
                host_backend_execution_mode,
                merged_env.get("OMM_HOST_BACKEND_EXECUTION_MODE"),
                _default_execution_mode_for_profile(resolved_profile),
            )
        ),
        host_backend_sandbox_mode=HostBackendSandboxMode(
            _pick_value(
                host_backend_sandbox_mode,
                merged_env.get("OMM_HOST_BACKEND_SANDBOX_MODE"),
                _default_sandbox_mode_for_profile(resolved_profile),
            )
        ),
        host_backend_permission_mode=HostToolPermissionMode(
            _pick_value(
                host_backend_permission_mode,
                merged_env.get("OMM_HOST_BACKEND_PERMISSION_MODE"),
                operator_profile_preset.host_backend_permission_mode.value
                if operator_profile_preset is not None
                else HostToolPermissionMode.FULL_AUTO.value,
            )
        ),
        host_backend_allowed_tools=_optional_string_list(
            host_backend_allowed_tools,
            merged_env.get("OMM_HOST_BACKEND_ALLOWED_TOOLS"),
        ),
        host_backend_allowed_paths=_optional_string_list(
            host_backend_allowed_paths,
            merged_env.get("OMM_HOST_BACKEND_ALLOWED_PATHS"),
        ),
        host_backend_denied_tools=_optional_string_list(
            host_backend_denied_tools,
            merged_env.get("OMM_HOST_BACKEND_DENIED_TOOLS"),
        ),
        host_backend_denied_commands=_optional_string_list(
            host_backend_denied_commands,
            merged_env.get("OMM_HOST_BACKEND_DENIED_COMMANDS"),
        ),
        host_backend_path_rules=_optional_path_rules(
            host_backend_path_rules,
            merged_env.get("OMM_HOST_BACKEND_PATH_RULES"),
        ),
        host_backend_allow_dangerous_sandbox=_optional_bool(
            host_backend_allow_dangerous_sandbox,
            merged_env.get("OMM_HOST_BACKEND_ALLOW_DANGEROUS_SANDBOX"),
            False,
        ),
        host_backend_reasoning_effort=_pick_value(
            host_backend_reasoning_effort,
            merged_env.get("OMM_HOST_BACKEND_REASONING_EFFORT"),
            "medium",
        ),
        host_backend_timeout_seconds=_optional_int(
            host_backend_timeout_seconds,
            merged_env.get("OMM_HOST_BACKEND_TIMEOUT_SECONDS"),
            300,
        ),
        max_engine_hits=_optional_int(
            max_engine_hits,
            merged_env.get("OMM_MAX_ENGINE_HITS"),
            operator_profile_preset.max_engine_hits if operator_profile_preset is not None else 5,
        ),
        engine_retrieval_mode=EngineRetrievalMode(
            _pick_value(
                engine_retrieval_mode,
                merged_env.get("OMM_ENGINE_RETRIEVAL_MODE"),
                operator_profile_preset.engine_retrieval_mode.value
                if operator_profile_preset is not None
                else EngineRetrievalMode.HYBRID.value,
            )
        ),
        engine_semantic_recall_limit=_optional_int(
            engine_semantic_recall_limit,
            merged_env.get("OMM_ENGINE_SEMANTIC_RECALL_LIMIT"),
            operator_profile_preset.engine_semantic_recall_limit
            if operator_profile_preset is not None
            else 8,
        ),
    )


def _pick_value(explicit: object, env_value: str | None, default: object | None = None) -> object | None:
    if explicit is not None:
        if isinstance(explicit, str) and explicit == "":
            return env_value if env_value not in {None, ""} else default
        return explicit
    if env_value not in {None, ""}:
        return env_value
    return default


def _optional_path(value: object | None) -> Path | None:
    if value in {None, ""}:
        return None
    return Path(str(value))


def _optional_int(explicit: int | None, env_value: str | None, default: int) -> int:
    if explicit is not None:
        return int(explicit)
    if env_value not in {None, ""}:
        return int(env_value)
    return default


def _optional_bool(explicit: bool | None, env_value: str | None, default: bool) -> bool:
    if explicit is not None:
        return bool(explicit)
    if env_value in {None, ""}:
        return default
    value = str(env_value).strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean value: {env_value}")


def _optional_string_list(
    explicit: list[str] | tuple[str, ...] | None,
    env_value: str | None,
) -> list[str]:
    if explicit is not None:
        return [str(item).strip() for item in explicit if str(item).strip()]
    if env_value in {None, ""}:
        return []
    return [item.strip() for item in str(env_value).split(",") if item.strip()]


def _optional_path_rules(
    explicit: list[str] | tuple[str, ...] | list[HostPathRule] | None,
    env_value: str | None,
) -> list[HostPathRule]:
    if explicit is not None:
        return [_parse_path_rule(item) for item in explicit]
    if env_value in {None, ""}:
        return []
    return [_parse_path_rule(item) for item in str(env_value).split(",") if str(item).strip()]


def _parse_path_rule(value: str | HostPathRule) -> HostPathRule:
    if isinstance(value, HostPathRule):
        return value
    text = str(value).strip()
    if not text:
        raise ValueError("host backend path rule entries must not be empty")
    if ":" in text:
        prefix, pattern = text.split(":", 1)
        mode = prefix.strip().casefold()
        normalized_pattern = pattern.strip()
        if mode not in {"allow", "deny"}:
            raise ValueError(f"Invalid host backend path rule prefix: {prefix}")
        return HostPathRule(pattern=normalized_pattern, allow=mode == "allow")
    return HostPathRule(pattern=text, allow=False)


def _default_runtime_root(env_file: str | Path | None) -> str | None:
    env_checkout_root = _checkout_root_from_env_file(env_file)
    if env_checkout_root is not None:
        return str(env_checkout_root / "runtime_data")
    checkout_root = _find_checkout_root(Path(__file__).resolve())
    if checkout_root is not None:
        return str(checkout_root / "runtime_data")
    return None


def _default_runtime_mode_for_profile(profile: HostBackendProfile) -> str:
    if profile == HostBackendProfile.NONE:
        return RuntimeMode.GOVERNANCE_PLUS_LOCAL_ENGINE.value
    return RuntimeMode.GOVERNANCE_PLUS_LOCAL_ENGINE_PLUS_HOST_LLM.value


def _default_host_backend_mode_for_profile(profile: HostBackendProfile) -> str:
    if profile == HostBackendProfile.NONE:
        return HostBackendMode.NONE.value
    return HostBackendMode.CODEX_EXEC.value


def _default_execution_mode_for_profile(profile: HostBackendProfile) -> str:
    if profile == HostBackendProfile.BOUNDED_CODER:
        return HostBackendExecutionMode.TOOL_CAPABLE.value
    return HostBackendExecutionMode.TEXT_ONLY.value


def _default_sandbox_mode_for_profile(profile: HostBackendProfile) -> str:
    if profile == HostBackendProfile.BOUNDED_CODER:
        return HostBackendSandboxMode.WORKSPACE_WRITE.value
    return HostBackendSandboxMode.READ_ONLY.value


def _checkout_root_from_env_file(env_file: str | Path | None) -> Path | None:
    if env_file is None:
        return None
    env_path = Path(env_file).expanduser().resolve()
    for candidate in (env_path.parent.parent, env_path.parent):
        if _is_omm_checkout_root(candidate):
            return candidate
    return None


def _find_checkout_root(start: Path) -> Path | None:
    for candidate in start.parents:
        if _is_omm_checkout_root(candidate):
            return candidate
    return None


def _is_omm_checkout_root(path: Path) -> bool:
    return (
        (path / "pyproject.toml").exists()
        and (path / "src" / "omm").exists()
        and (path / "scripts" / "bootstrap.sh").exists()
    )
