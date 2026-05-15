"""Optional host-side backend adapters."""

from .base import (
    BaseHostBackend,
    BUILTIN_SENSITIVE_PATH_PATTERNS,
    HostBackendCapabilities,
    HostBackendExecutionMode,
    HostToolPermissionMode,
    HostPathRule,
    HostPolicyViolationError,
    HostBackendPurpose,
    HostBackendRequest,
    HostBackendResult,
    HostBackendSandboxMode,
    HostToolPolicy,
)
from .codex_exec import CodexExecHostBackend
from .mock import MockHostBackend

__all__ = [
    "BaseHostBackend",
    "HostBackendCapabilities",
    "HostBackendExecutionMode",
    "HostToolPermissionMode",
    "HostPathRule",
    "CodexExecHostBackend",
    "HostBackendPurpose",
    "HostBackendRequest",
    "HostBackendResult",
    "HostBackendSandboxMode",
    "HostPolicyViolationError",
    "HostToolPolicy",
    "MockHostBackend",
    "BUILTIN_SENSITIVE_PATH_PATTERNS",
]
