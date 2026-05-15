from __future__ import annotations

from typing import Any

from omm.memory.api import build_file_backed_memory
from omm.memory.runtime_data import default_memory_runtime_root
from omm.runtime import prepare_reasoning_context
from omm.runtime.cli_support import build_fact_view_payload, build_query_memory_payload, build_settings_payload
from omm.runtime.settings import OmmSettings


def build_memory_settings_payload(settings: OmmSettings, *, env_file: str | None) -> dict[str, Any]:
    return build_settings_payload(settings, env_file=env_file)


def build_memory_query_payload(
    settings: OmmSettings,
    *,
    user_id: str,
    query: str,
    session_id: str | None,
    force_engine: bool,
) -> dict[str, Any]:
    context = prepare_reasoning_context(
        settings,
        user_id=user_id,
        query=query,
        session_id=session_id,
        include_engine=True if force_engine else None,
    )
    return build_query_memory_payload(context, fact_view=build_fact_view_payload(settings, query=query))


def build_memory_doctor_payload(settings: OmmSettings, *, env_file: str | None) -> dict[str, Any]:
    memory_root = default_memory_runtime_root(settings.runtime_root)
    facade = build_file_backed_memory(memory_root)
    health = facade.health_check()
    return {
        "ok": bool(health.get("ok")),
        "env_file": env_file,
        "runtime_root": str(settings.runtime_root),
        "memory_root": str(memory_root),
        "settings": build_settings_payload(settings, env_file=env_file),
        "health": health,
    }
