from __future__ import annotations

from typing import Any

from omm.runtime.agent.mcp import load_mcp_registry
from omm.runtime.agent.policy import build_runtime_capability_access
from omm.runtime.agent.session import build_session_recovery_view, read_session_manifest
from omm.runtime.agent.skills import load_runtime_skills
from omm.runtime.cli_support import run_verify_host_backend
from omm.runtime.settings import OmmSettings


def build_agent_skills_list_payload(settings: OmmSettings) -> dict[str, object]:
    access = build_runtime_capability_access(settings)
    registry = load_runtime_skills(settings.runtime_root)
    return {
        "ok": True,
        "access": _access_dict(access),
        "registry": registry.to_dict(),
    }


def build_agent_skills_show_payload(settings: OmmSettings, name: str) -> dict[str, object]:
    access = build_runtime_capability_access(settings)
    registry = load_runtime_skills(settings.runtime_root)
    skill = registry.find(name)
    if skill is None:
        return {
            "ok": False,
            "access": _access_dict(access),
            "registry": registry.to_dict(),
            "error": f"Unknown skill: {name}",
        }
    return {
        "ok": True,
        "access": _access_dict(access),
        "skill": skill.to_dict(),
        "registry_summary": registry.summary(),
    }


def build_agent_skills_doctor_payload(settings: OmmSettings) -> dict[str, object]:
    access = build_runtime_capability_access(settings)
    registry = load_runtime_skills(settings.runtime_root)
    payload = registry.doctor()
    payload["access"] = _access_dict(access)
    payload["visibility"] = _visibility_payload(access.skills_visible, access.reasons, visible_reason="skills_visible")
    return payload


def build_agent_mcp_list_payload(
    settings: OmmSettings,
    *,
    server: str | None = None,
    resource: str | None = None,
) -> dict[str, object]:
    access = build_runtime_capability_access(settings)
    registry = load_mcp_registry(settings.runtime_root, server=server, resource=resource)
    return {
        "ok": True,
        "access": _access_dict(access),
        "filters": {
            "server": str(server).strip() or None,
            "resource": str(resource).strip() or None,
        },
        "visibility": _visibility_payload(access.mcp_visible, access.reasons, visible_reason="mcp_visible"),
        "registry": registry.to_dict(),
    }


def build_agent_mcp_show_payload(settings: OmmSettings, server: str) -> dict[str, object]:
    access = build_runtime_capability_access(settings)
    registry = load_mcp_registry(settings.runtime_root)
    selected_server = registry.find_server(server)
    if selected_server is None:
        return {
            "ok": False,
            "access": _access_dict(access),
            "visibility": _visibility_payload(access.mcp_visible, access.reasons, visible_reason="mcp_visible"),
            "registry": registry.to_dict(),
            "error": f"Unknown MCP server: {server}",
        }
    return {
        "ok": True,
        "access": _access_dict(access),
        "visibility": _visibility_payload(access.mcp_visible, access.reasons, visible_reason="mcp_visible"),
        "server": selected_server.to_dict(),
        "registry_summary": registry.summary(),
    }


def build_agent_mcp_doctor_payload(settings: OmmSettings) -> dict[str, object]:
    access = build_runtime_capability_access(settings)
    registry = load_mcp_registry(settings.runtime_root)
    payload = registry.doctor()
    payload["access"] = _access_dict(access)
    payload["visibility"] = _visibility_payload(access.mcp_visible, access.reasons, visible_reason="mcp_visible")
    return payload


def build_agent_doctor_payload(settings: OmmSettings, *, env_file: str | None) -> dict[str, Any]:
    skills = build_agent_skills_doctor_payload(settings)
    mcp = build_agent_mcp_doctor_payload(settings)
    backend = run_verify_host_backend(settings, env_file=env_file)
    checks = [
        {"name": "skills_registry", "ok": bool(skills.get("ok"))},
        {"name": "mcp_registry", "ok": bool(mcp.get("ok"))},
        {"name": "host_backend", "ok": bool(backend.get("ok"))},
    ]
    return {
        "ok": all(item["ok"] for item in checks),
        "checks": checks,
        "skills": skills,
        "mcp": mcp,
        "backend": backend,
    }


def build_agent_session_payload(settings: OmmSettings, session_id: str) -> dict[str, object]:
    manifest = read_session_manifest(settings, session_id)
    recovery = build_session_recovery_view(settings, session_id)
    return {
        "ok": True,
        "session_id": session_id,
        "exists": manifest is not None,
        "session_manifest": manifest.to_dict() if manifest is not None else None,
        "session_recovery": recovery,
    }


def _visibility_payload(visible: bool, reasons: list[str], *, visible_reason: str) -> dict[str, object]:
    return {
        "visible": visible,
        "reasons": [visible_reason] if visible else list(reasons),
    }


def _access_dict(access) -> dict[str, object]:
    return {
        "skills_visible": access.skills_visible,
        "mcp_visible": access.mcp_visible,
        "reasons": list(access.reasons),
    }
