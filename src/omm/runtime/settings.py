from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from omm.host.backends import (
    HostBackendExecutionMode,
    HostBackendSandboxMode,
    HostPathRule,
    HostToolPermissionMode,
)


class RuntimeMode(StrEnum):
    GOVERNANCE_ONLY = "governance_only"
    GOVERNANCE_PLUS_LOCAL_ENGINE = "governance_plus_local_engine"
    GOVERNANCE_PLUS_LOCAL_ENGINE_PLUS_HOST_LLM = "governance_plus_local_engine_plus_host_llm"


class OperatorProfile(StrEnum):
    NONE = "none"
    GOVERNED_MEMORY = "governed_memory"
    TEXT_ASSIST = "text_assist"
    BOUNDED_CODER = "bounded_coder"


class HostBackendMode(StrEnum):
    NONE = "none"
    MOCK = "mock"
    CODEX_EXEC = "codex_exec"


class HostBackendProfile(StrEnum):
    NONE = "none"
    TEXT_ASSIST = "text_assist"
    BOUNDED_CODER = "bounded_coder"


class EngineRetrievalMode(StrEnum):
    LEXICAL = "lexical"
    HYBRID = "hybrid"


@dataclass(frozen=True, slots=True)
class OperatorProfilePreset:
    runtime_mode: RuntimeMode
    engine_retrieval_mode: EngineRetrievalMode
    max_engine_hits: int
    engine_semantic_recall_limit: int
    host_backend_profile: HostBackendProfile
    host_backend_permission_mode: HostToolPermissionMode
    audit_posture: str
    summary: str
    required_manual_settings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "runtime_mode": self.runtime_mode.value,
            "engine_retrieval_mode": self.engine_retrieval_mode.value,
            "max_engine_hits": self.max_engine_hits,
            "engine_semantic_recall_limit": self.engine_semantic_recall_limit,
            "host_backend_profile": self.host_backend_profile.value,
            "host_backend_permission_mode": self.host_backend_permission_mode.value,
            "audit_posture": self.audit_posture,
            "summary": self.summary,
            "required_manual_settings": list(self.required_manual_settings),
        }


_OPERATOR_PROFILE_PRESETS: dict[OperatorProfile, OperatorProfilePreset] = {
    OperatorProfile.GOVERNED_MEMORY: OperatorProfilePreset(
        runtime_mode=RuntimeMode.GOVERNANCE_PLUS_LOCAL_ENGINE,
        engine_retrieval_mode=EngineRetrievalMode.HYBRID,
        max_engine_hits=5,
        engine_semantic_recall_limit=8,
        host_backend_profile=HostBackendProfile.NONE,
        host_backend_permission_mode=HostToolPermissionMode.FULL_AUTO,
        audit_posture="bounded_governance_and_decay_audit",
        summary="Governed memory baseline with local-engine recall and no host backend.",
    ),
    OperatorProfile.TEXT_ASSIST: OperatorProfilePreset(
        runtime_mode=RuntimeMode.GOVERNANCE_PLUS_LOCAL_ENGINE_PLUS_HOST_LLM,
        engine_retrieval_mode=EngineRetrievalMode.HYBRID,
        max_engine_hits=5,
        engine_semantic_recall_limit=8,
        host_backend_profile=HostBackendProfile.TEXT_ASSIST,
        host_backend_permission_mode=HostToolPermissionMode.FULL_AUTO,
        audit_posture="bounded_response_and_transcript_audit",
        summary="Text-only host assistance with the governed retrieval baseline kept on.",
    ),
    OperatorProfile.BOUNDED_CODER: OperatorProfilePreset(
        runtime_mode=RuntimeMode.GOVERNANCE_PLUS_LOCAL_ENGINE_PLUS_HOST_LLM,
        engine_retrieval_mode=EngineRetrievalMode.HYBRID,
        max_engine_hits=5,
        engine_semantic_recall_limit=8,
        host_backend_profile=HostBackendProfile.BOUNDED_CODER,
        host_backend_permission_mode=HostToolPermissionMode.DEFAULT,
        audit_posture="bounded_response_transcript_and_session_manifest_audit",
        summary="Tool-capable bounded coding posture with request-scoped approval semantics.",
        required_manual_settings=(
            "host_backend_workdir",
            "host_backend_allowed_tools",
            "host_backend_allowed_paths",
        ),
    ),
}


def resolve_operator_profile_preset(profile: OperatorProfile) -> OperatorProfilePreset | None:
    return _OPERATOR_PROFILE_PRESETS.get(profile)


@dataclass(slots=True)
class OmmSettings:
    runtime_root: Path
    operator_profile: OperatorProfile = OperatorProfile.NONE
    runtime_mode: RuntimeMode = RuntimeMode.GOVERNANCE_PLUS_LOCAL_ENGINE
    host_backend_profile: HostBackendProfile = HostBackendProfile.NONE
    host_backend_mode: HostBackendMode = HostBackendMode.NONE
    host_backend_binary: str = "codex"
    host_backend_model: str | None = None
    host_backend_workdir: Path | None = None
    host_backend_execution_mode: HostBackendExecutionMode = HostBackendExecutionMode.TEXT_ONLY
    host_backend_sandbox_mode: HostBackendSandboxMode = HostBackendSandboxMode.READ_ONLY
    host_backend_permission_mode: HostToolPermissionMode = HostToolPermissionMode.FULL_AUTO
    host_backend_allowed_tools: list[str] = field(default_factory=list)
    host_backend_allowed_paths: list[str] = field(default_factory=list)
    host_backend_denied_tools: list[str] = field(default_factory=list)
    host_backend_denied_commands: list[str] = field(default_factory=list)
    host_backend_path_rules: list[HostPathRule] = field(default_factory=list)
    host_backend_allow_dangerous_sandbox: bool = False
    host_backend_reasoning_effort: str = "medium"
    host_backend_timeout_seconds: int = 300
    enable_engine: bool = True
    enable_host_llm: bool = True
    max_engine_hits: int = 5
    engine_retrieval_mode: EngineRetrievalMode = EngineRetrievalMode.HYBRID
    engine_semantic_recall_limit: int = 8

    def __post_init__(self) -> None:
        self.runtime_root = Path(self.runtime_root).expanduser()
        self.host_backend_workdir = (
            Path(self.host_backend_workdir).expanduser() if self.host_backend_workdir else None
        )
        self.operator_profile = OperatorProfile(str(self.operator_profile).strip() or OperatorProfile.NONE.value)
        self.host_backend_profile = HostBackendProfile(
            str(self.host_backend_profile).strip() or HostBackendProfile.NONE.value
        )
        self.host_backend_execution_mode = HostBackendExecutionMode(
            str(self.host_backend_execution_mode).strip() or HostBackendExecutionMode.TEXT_ONLY.value
        )
        self.host_backend_sandbox_mode = HostBackendSandboxMode(
            str(self.host_backend_sandbox_mode).strip() or HostBackendSandboxMode.READ_ONLY.value
        )
        self.host_backend_permission_mode = HostToolPermissionMode(
            str(self.host_backend_permission_mode).strip() or HostToolPermissionMode.FULL_AUTO.value
        )
        self.host_backend_mode = HostBackendMode(str(self.host_backend_mode).strip() or HostBackendMode.NONE.value)
        self.host_backend_allowed_tools = _normalize_string_list(self.host_backend_allowed_tools)
        self.host_backend_allowed_paths = [
            str(Path(path).expanduser())
            for path in _normalize_string_list(self.host_backend_allowed_paths)
        ]
        self.host_backend_denied_tools = _normalize_string_list(self.host_backend_denied_tools)
        self.host_backend_denied_commands = _normalize_string_list(self.host_backend_denied_commands)
        normalized_path_rules: list[HostPathRule] = []
        for item in self.host_backend_path_rules:
            if isinstance(item, HostPathRule):
                normalized_path_rules.append(item)
                continue
            if isinstance(item, dict):
                normalized_path_rules.append(HostPathRule.from_dict(item))
                continue
            raise TypeError("host_backend_path_rules must contain HostPathRule or dict items")
        self.host_backend_path_rules = normalized_path_rules
        self.host_backend_model = (
            self.host_backend_model.strip() if isinstance(self.host_backend_model, str) and self.host_backend_model.strip() else None
        )
        self.host_backend_binary = self.host_backend_binary.strip() or "codex"
        self.host_backend_reasoning_effort = self.host_backend_reasoning_effort.strip() or "medium"
        self.engine_retrieval_mode = EngineRetrievalMode(str(self.engine_retrieval_mode).strip() or "hybrid")
        if self.max_engine_hits < 1:
            raise ValueError("max_engine_hits must be at least 1")
        if self.engine_semantic_recall_limit < 1:
            raise ValueError("engine_semantic_recall_limit must be at least 1")
        if self.host_backend_timeout_seconds < 1:
            raise ValueError("host_backend_timeout_seconds must be at least 1")
        if self.runtime_mode == RuntimeMode.GOVERNANCE_ONLY:
            self.enable_engine = False
            self.enable_host_llm = False
        elif self.runtime_mode == RuntimeMode.GOVERNANCE_PLUS_LOCAL_ENGINE:
            self.enable_engine = True
            self.enable_host_llm = False
        elif self.runtime_mode == RuntimeMode.GOVERNANCE_PLUS_LOCAL_ENGINE_PLUS_HOST_LLM:
            self.enable_engine = True
            self.enable_host_llm = True
        self._validate_host_backend_policy()

    def to_dict(self) -> dict[str, Any]:
        return {
            "runtime_root": str(self.runtime_root),
            "operator_profile": self.operator_profile.value,
            "runtime_mode": self.runtime_mode.value,
            "host_backend_profile": self.host_backend_profile.value,
            "host_backend_mode": self.host_backend_mode.value,
            "host_backend_binary": self.host_backend_binary,
            "host_backend_model": self.host_backend_model,
            "host_backend_workdir": str(self.host_backend_workdir) if self.host_backend_workdir else None,
            "host_backend_execution_mode": self.host_backend_execution_mode.value,
            "host_backend_sandbox_mode": self.host_backend_sandbox_mode.value,
            "host_backend_permission_mode": self.host_backend_permission_mode.value,
            "host_backend_allowed_tools": list(self.host_backend_allowed_tools),
            "host_backend_allowed_paths": list(self.host_backend_allowed_paths),
            "host_backend_denied_tools": list(self.host_backend_denied_tools),
            "host_backend_denied_commands": list(self.host_backend_denied_commands),
            "host_backend_path_rules": [item.to_dict() for item in self.host_backend_path_rules],
            "host_backend_allow_dangerous_sandbox": self.host_backend_allow_dangerous_sandbox,
            "host_backend_reasoning_effort": self.host_backend_reasoning_effort,
            "host_backend_timeout_seconds": self.host_backend_timeout_seconds,
            "enable_engine": self.enable_engine,
            "enable_host_llm": self.enable_host_llm,
            "max_engine_hits": self.max_engine_hits,
            "engine_retrieval_mode": self.engine_retrieval_mode.value,
            "engine_semantic_recall_limit": self.engine_semantic_recall_limit,
        }

    def describe_operator_profile(self) -> dict[str, Any]:
        preset = resolve_operator_profile_preset(self.operator_profile)
        audit_posture = preset.audit_posture if preset is not None else _default_audit_posture(self)
        return {
            "name": self.operator_profile.value,
            "active": self.operator_profile != OperatorProfile.NONE,
            "defaults": preset.to_dict() if preset is not None else None,
            "effective": {
                "runtime_mode": self.runtime_mode.value,
                "engine_retrieval_mode": self.engine_retrieval_mode.value,
                "max_engine_hits": self.max_engine_hits,
                "engine_semantic_recall_limit": self.engine_semantic_recall_limit,
                "host_backend_profile": self.host_backend_profile.value,
                "host_backend_permission_mode": self.host_backend_permission_mode.value,
                "audit_posture": audit_posture,
            },
            "summary": (
                preset.summary
                if preset is not None
                else "No operator profile selected; the effective posture comes from direct settings."
            ),
            "required_manual_settings": list(preset.required_manual_settings if preset is not None else ()),
        }

    def _validate_host_backend_policy(self) -> None:
        if self.host_backend_mode != HostBackendMode.NONE and not self.enable_host_llm:
            raise ValueError(
                "host backend mode requires runtime_mode=governance_plus_local_engine_plus_host_llm"
            )
        if (
            self.host_backend_sandbox_mode == HostBackendSandboxMode.DANGER_FULL_ACCESS
            and self.host_backend_mode != HostBackendMode.NONE
            and not self.host_backend_allow_dangerous_sandbox
        ):
            raise ValueError(
                "danger-full-access sandbox requires explicit host_backend_allow_dangerous_sandbox opt-in"
            )
        if self.host_backend_execution_mode == HostBackendExecutionMode.TOOL_CAPABLE:
            if self.host_backend_mode == HostBackendMode.NONE:
                raise ValueError("tool-capable host backend requires host_backend_mode to be configured")
            if not self.enable_host_llm:
                raise ValueError(
                    "tool-capable host backend requires runtime_mode=governance_plus_local_engine_plus_host_llm"
                )
            if self.host_backend_workdir is None:
                raise ValueError("tool-capable host backend requires host_backend_workdir")
            if not self.host_backend_allowed_tools:
                raise ValueError("tool-capable host backend requires at least one allowed tool")
            if not self.host_backend_allowed_paths:
                raise ValueError("tool-capable host backend requires at least one allowed path")
        if self.host_backend_profile == HostBackendProfile.TEXT_ASSIST:
            if self.host_backend_execution_mode != HostBackendExecutionMode.TEXT_ONLY:
                raise ValueError("text_assist profile requires host_backend_execution_mode=text_only")
        if self.host_backend_profile == HostBackendProfile.BOUNDED_CODER:
            if self.host_backend_execution_mode != HostBackendExecutionMode.TOOL_CAPABLE:
                raise ValueError("bounded_coder profile requires host_backend_execution_mode=tool_capable")
            if self.host_backend_sandbox_mode != HostBackendSandboxMode.WORKSPACE_WRITE:
                raise ValueError("bounded_coder profile requires host_backend_sandbox_mode=workspace-write")


def _normalize_string_list(values: list[str] | tuple[str, ...] | None) -> list[str]:
    seen: set[str] = set()
    normalized: list[str] = []
    for raw in values or []:
        item = str(raw).strip()
        if not item or item in seen:
            continue
        seen.add(item)
        normalized.append(item)
    return normalized


def _default_audit_posture(settings: OmmSettings) -> str:
    if settings.host_backend_execution_mode == HostBackendExecutionMode.TOOL_CAPABLE:
        return "bounded_response_transcript_and_session_manifest_audit"
    if settings.enable_host_llm:
        return "bounded_response_and_transcript_audit"
    return "bounded_governance_and_decay_audit"
