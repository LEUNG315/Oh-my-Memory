from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any

from omm.contracts import BackendActivityItem, BackendPolicyViolation


class HostBackendPurpose(StrEnum):
    RESPONSE = "response"
    MEMORY_DELTA = "memory_delta"


class HostBackendExecutionMode(StrEnum):
    TEXT_ONLY = "text_only"
    TOOL_CAPABLE = "tool_capable"


class HostBackendSandboxMode(StrEnum):
    READ_ONLY = "read-only"
    WORKSPACE_WRITE = "workspace-write"
    DANGER_FULL_ACCESS = "danger-full-access"


class HostToolPermissionMode(StrEnum):
    DEFAULT = "default"
    PLAN = "plan"
    FULL_AUTO = "full_auto"


BUILTIN_SENSITIVE_PATH_PATTERNS: tuple[str, ...] = (
    "*/.ssh/*",
    "*/.aws/credentials",
    "*/.aws/config",
    "*/.config/gcloud/*",
    "*/.azure/*",
    "*/.gnupg/*",
    "*/.docker/config.json",
    "*/.kube/config",
)


@dataclass(slots=True)
class HostPathRule:
    pattern: str
    allow: bool = True

    def __post_init__(self) -> None:
        self.pattern = self.pattern.strip()
        if not self.pattern:
            raise ValueError("host path rule requires a non-empty pattern")

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "HostPathRule":
        return cls(
            pattern=str(payload.get("pattern", "")),
            allow=bool(payload.get("allow", True)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "pattern": self.pattern,
            "allow": self.allow,
        }


@dataclass(slots=True)
class HostToolPolicy:
    permission_mode: HostToolPermissionMode = HostToolPermissionMode.FULL_AUTO
    allowed_tools: list[str] = field(default_factory=list)
    allowed_paths: list[str] = field(default_factory=list)
    denied_tools: list[str] = field(default_factory=list)
    denied_commands: list[str] = field(default_factory=list)
    path_rules: list[HostPathRule] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.permission_mode = HostToolPermissionMode(
            str(self.permission_mode).strip() or HostToolPermissionMode.FULL_AUTO.value
        )
        self.allowed_tools = _normalize_string_list(self.allowed_tools)
        self.allowed_paths = _normalize_string_list(self.allowed_paths)
        self.denied_tools = _normalize_string_list(self.denied_tools)
        self.denied_commands = _normalize_string_list(self.denied_commands)
        normalized_path_rules: list[HostPathRule] = []
        for item in self.path_rules:
            if isinstance(item, HostPathRule):
                normalized_path_rules.append(item)
                continue
            if isinstance(item, dict):
                normalized_path_rules.append(HostPathRule.from_dict(item))
                continue
            raise TypeError("path_rules must contain HostPathRule or dict items")
        self.path_rules = normalized_path_rules

    def is_configured(self) -> bool:
        return bool(
            self.allowed_tools
            or self.allowed_paths
            or self.denied_tools
            or self.denied_commands
            or self.path_rules
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "permission_mode": self.permission_mode.value,
            "allowed_tools": list(self.allowed_tools),
            "allowed_paths": list(self.allowed_paths),
            "denied_tools": list(self.denied_tools),
            "denied_commands": list(self.denied_commands),
            "path_rules": [item.to_dict() for item in self.path_rules],
            "sensitive_path_patterns": list(BUILTIN_SENSITIVE_PATH_PATTERNS),
        }


@dataclass(slots=True)
class HostBackendCapabilities:
    execution_mode: HostBackendExecutionMode = HostBackendExecutionMode.TEXT_ONLY
    sandbox_mode: HostBackendSandboxMode = HostBackendSandboxMode.READ_ONLY
    tool_policy: HostToolPolicy | None = None

    def __post_init__(self) -> None:
        self.execution_mode = HostBackendExecutionMode(str(self.execution_mode).strip() or HostBackendExecutionMode.TEXT_ONLY.value)
        self.sandbox_mode = HostBackendSandboxMode(str(self.sandbox_mode).strip() or HostBackendSandboxMode.READ_ONLY.value)
        if self.tool_policy is not None and not isinstance(self.tool_policy, HostToolPolicy):
            raise TypeError("tool_policy must be a HostToolPolicy or None")

    def to_dict(self) -> dict[str, Any]:
        can_use_tools = self.execution_mode == HostBackendExecutionMode.TOOL_CAPABLE
        can_write_workspace = self.sandbox_mode in {
            HostBackendSandboxMode.WORKSPACE_WRITE,
            HostBackendSandboxMode.DANGER_FULL_ACCESS,
        }
        return {
            "execution_mode": self.execution_mode.value,
            "sandbox_mode": self.sandbox_mode.value,
            "can_use_tools": can_use_tools,
            "can_inspect_files": can_use_tools,
            "can_write_workspace": can_write_workspace,
            "tool_policy": self.tool_policy.to_dict() if self.tool_policy is not None else None,
        }


@dataclass(slots=True)
class HostBackendRequest:
    prompt: str
    purpose: HostBackendPurpose = HostBackendPurpose.RESPONSE
    metadata: dict[str, Any] = field(default_factory=dict)
    tool_policy: HostToolPolicy | None = None
    mutation_approved: bool = False
    approval_note: str = ""

    def __post_init__(self) -> None:
        self.prompt = self.prompt.strip()
        self.metadata = dict(self.metadata)
        self.approval_note = self.approval_note.strip()
        if self.tool_policy is not None and not isinstance(self.tool_policy, HostToolPolicy):
            raise TypeError("tool_policy must be a HostToolPolicy or None")
        if not self.prompt:
            raise ValueError("host backend request requires prompt")

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["tool_policy"] = self.tool_policy.to_dict() if self.tool_policy is not None else None
        return payload


class HostPolicyViolationError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        backend_name: str,
        activity: list[BackendActivityItem] | None = None,
        policy_violations: list[BackendPolicyViolation] | None = None,
    ) -> None:
        super().__init__(message)
        self.backend_name = backend_name.strip() or "backend"
        self.activity = list(activity or [])
        self.policy_violations = list(policy_violations or [])


@dataclass(slots=True)
class HostBackendResult:
    output_text: str
    backend_name: str
    raw: dict[str, Any] = field(default_factory=dict)
    activity: list[BackendActivityItem] = field(default_factory=list)
    policy_violations: list[BackendPolicyViolation] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.output_text = self.output_text.strip()
        self.backend_name = self.backend_name.strip()
        self.raw = dict(self.raw)
        self.activity = [
            item if isinstance(item, BackendActivityItem) else BackendActivityItem.from_dict(item)
            for item in self.activity
        ]
        self.policy_violations = [
            item
            if isinstance(item, BackendPolicyViolation)
            else BackendPolicyViolation.from_dict(item)
            for item in self.policy_violations
        ]
        if not self.output_text:
            raise ValueError("host backend result requires output_text")
        if not self.backend_name:
            raise ValueError("host backend result requires backend_name")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BaseHostBackend(ABC):
    name = "base"

    def describe_capabilities(self) -> HostBackendCapabilities:
        return HostBackendCapabilities()

    @abstractmethod
    def run(self, request: HostBackendRequest) -> HostBackendResult:
        raise NotImplementedError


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
