from __future__ import annotations

from dataclasses import dataclass

from omm.host.backends.base import HostToolPolicy

from ..settings import OmmSettings


def build_host_tool_policy(settings: OmmSettings) -> HostToolPolicy | None:
    if (
        not settings.host_backend_allowed_tools
        and not settings.host_backend_allowed_paths
        and not settings.host_backend_denied_tools
        and not settings.host_backend_denied_commands
        and not settings.host_backend_path_rules
    ):
        return None
    return HostToolPolicy(
        permission_mode=settings.host_backend_permission_mode,
        allowed_tools=settings.host_backend_allowed_tools,
        allowed_paths=settings.host_backend_allowed_paths,
        denied_tools=settings.host_backend_denied_tools,
        denied_commands=settings.host_backend_denied_commands,
        path_rules=settings.host_backend_path_rules,
    )


@dataclass(slots=True)
class RuntimeCapabilityAccess:
    skills_visible: bool
    mcp_visible: bool
    reasons: list[str]


def build_runtime_capability_access(settings: OmmSettings) -> RuntimeCapabilityAccess:
    tool_policy = build_host_tool_policy(settings)
    skills_visible = _capability_visible(tool_policy, aliases={"skill"})
    mcp_visible = _capability_visible(tool_policy, aliases={"list_mcp_resources", "read_mcp_resource"})
    reasons: list[str] = []
    if not skills_visible:
        reasons.append("skills_hidden_by_tool_policy")
    if not mcp_visible:
        reasons.append("mcp_hidden_by_tool_policy")
    if not reasons:
        reasons.append("runtime_capabilities_visible")
    return RuntimeCapabilityAccess(skills_visible=skills_visible, mcp_visible=mcp_visible, reasons=reasons)


def _capability_visible(tool_policy: HostToolPolicy | None, *, aliases: set[str]) -> bool:
    if tool_policy is None:
        return True
    denied = set(tool_policy.denied_tools)
    if aliases.intersection(denied):
        return False
    allowed = set(tool_policy.allowed_tools)
    if allowed and not aliases.intersection(allowed):
        return False
    return True


__all__ = [
    "build_host_tool_policy",
    "build_runtime_capability_access",
    "HostToolPolicy",
    "RuntimeCapabilityAccess",
]
