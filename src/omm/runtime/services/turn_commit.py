from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from omm.contracts import SessionManifestDelta
from omm.memory import default_memory_runtime_root
from omm.memory.runtime_data import (
    ingest_turn_into_memory_runtime,
    read_memory_session_manifest,
    write_session_manifest_into_memory_runtime,
    write_structured_artifact_into_memory_runtime,
)
from omm.runtime.settings import OmmSettings

from .provider_packets import build_commit_result_packet


def commit_omx_turn(
    settings: OmmSettings,
    *,
    session_id: str,
    turn_id: str,
    user_message: str,
    assistant_message: str,
    timestamp: str = "",
    timezone: str = "UTC",
    project_path: str = "",
    source_path: str = "",
    user_id: str = "default",
    current_goal: str = "",
    active_plan_id: str = "",
    active_work_unit_id: str = "",
    active_artifacts: list[str] | tuple[str, ...] | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    normalized_session_id = _trim(session_id)
    normalized_turn_id = _trim(turn_id)
    if not normalized_session_id:
        raise ValueError('session_id must not be empty')
    if not normalized_turn_id:
        raise ValueError('turn_id must not be empty')

    normalized_user_id = _trim(user_id) or 'default'
    normalized_project_path = _trim(project_path)
    normalized_source_path = str(Path(source_path).expanduser()) if _trim(source_path) else ''
    normalized_metadata = dict(metadata or {})
    resolved_timestamp = _resolve_timestamp(timestamp, timezone)
    previous_manifest = read_memory_session_manifest(settings.runtime_root, normalized_session_id)
    resolved_artifacts = _resolve_active_artifacts(
        active_artifacts=active_artifacts,
        previous_manifest=previous_manifest,
        project_path=normalized_project_path,
        source_path=normalized_source_path,
    )
    resolved_goal = _trim(current_goal) or (previous_manifest.current_goal if previous_manifest else '') or _trim(user_message)
    resolved_plan_id = _trim(active_plan_id) or (previous_manifest.active_plan_id if previous_manifest else '')
    resolved_work_unit_id = _trim(active_work_unit_id) or (previous_manifest.active_work_unit_id if previous_manifest else '')

    memory_write = ingest_turn_into_memory_runtime(
        settings.runtime_root,
        session_id=normalized_session_id,
        turn_id=normalized_turn_id,
        user_message=_trim(user_message),
        assistant_message=_trim(assistant_message),
        timestamp=resolved_timestamp,
        project_path=normalized_project_path,
        source_system='omx_provider',
        source_path=normalized_source_path,
        metadata={
            **normalized_metadata,
            'provider': 'omm',
            'provider_hook': 'post_turn_commit',
            'timezone': _trim(timezone) or 'UTC',
        },
    )

    manifest = SessionManifestDelta(
        session_id=normalized_session_id,
        user_id=normalized_user_id,
        updated_at=resolved_timestamp,
        last_turn_id=normalized_turn_id,
        last_request_id=normalized_turn_id,
        current_query=_trim(user_message),
        current_goal=resolved_goal,
        active_plan_id=resolved_plan_id,
        active_work_unit_id=resolved_work_unit_id,
        active_artifacts=resolved_artifacts,
        operator_profile='omx_provider',
        retrieval_profile='governed_memory',
        host_backend_profile='omx',
        backend_name='omx',
        backend_execution_mode='delegated',
        backend_sandbox_mode='',
        backend_permission_mode='',
        audit_posture='provider_managed',
        backend_mutation_approved=False,
        response_used_backend=False,
        response_used_fallback=False,
        transcript_date=resolved_timestamp[:10],
        transcript_path=normalized_source_path,
    )
    session_manifest_write = write_session_manifest_into_memory_runtime(
        settings.runtime_root,
        manifest,
        source_path=normalized_source_path,
    )

    commit_payload = {
        'session_id': normalized_session_id,
        'turn_id': normalized_turn_id,
        'user_id': normalized_user_id,
        'timestamp': resolved_timestamp,
        'timezone': _trim(timezone) or 'UTC',
        'project_path': normalized_project_path,
        'source_path': normalized_source_path,
        'current_goal': resolved_goal,
        'active_plan_id': resolved_plan_id,
        'active_work_unit_id': resolved_work_unit_id,
        'active_artifacts': resolved_artifacts,
        'user_message': _trim(user_message),
        'assistant_summary': _trim(assistant_message)[:280],
        'provider_metadata': normalized_metadata,
    }
    artifact_write = write_structured_artifact_into_memory_runtime(
        settings.runtime_root,
        artifact_type='omx_turn_commit',
        artifact_id=f'{normalized_session_id}:{normalized_turn_id}',
        title=f'OMX turn commit {normalized_session_id}:{normalized_turn_id}',
        payload=commit_payload,
        source_system='omx_provider',
        source_path=normalized_source_path,
        metadata={
            'session_id': normalized_session_id,
            'turn_id': normalized_turn_id,
            'project_path': normalized_project_path,
        },
    )

    return build_commit_result_packet(
        ok=bool(memory_write.get('ok')) and bool(session_manifest_write.get('ok')) and bool(artifact_write.get('ok')),
        session_id=normalized_session_id,
        turn_id=normalized_turn_id,
        dedupe_key=f'{normalized_session_id}:{normalized_turn_id}',
        commit_mode='precise_turn_commit',
        memory_write=memory_write,
        session_manifest_write=session_manifest_write,
        artifact_write=artifact_write,
        warnings=[],
        metadata={
            'runtime_root': str(settings.runtime_root),
            'memory_root': str(default_memory_runtime_root(settings.runtime_root)),
        },
    )


def _resolve_timestamp(timestamp: str | None, timezone: str | None) -> str:
    raw = _trim(timestamp)
    if raw:
        try:
            resolved = datetime.fromisoformat(raw.replace('Z', '+00:00'))
        except ValueError:
            resolved = datetime.now(tz=_resolve_timezone(timezone))
    else:
        resolved = datetime.now(tz=_resolve_timezone(timezone))
    if resolved.tzinfo is None:
        resolved = resolved.replace(tzinfo=UTC)
    return resolved.astimezone(_resolve_timezone(timezone)).replace(microsecond=0).isoformat()


def _resolve_timezone(timezone: str | None) -> ZoneInfo:
    name = _trim(timezone) or 'UTC'
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return ZoneInfo('UTC')


def _resolve_active_artifacts(
    *,
    active_artifacts: list[str] | tuple[str, ...] | None,
    previous_manifest: SessionManifestDelta | None,
    project_path: str,
    source_path: str,
) -> list[str]:
    values = [_trim(item) for item in (active_artifacts or []) if _trim(item)]
    if not values and previous_manifest is not None:
        values = [_trim(item) for item in previous_manifest.active_artifacts if _trim(item)]
    if not values:
        for candidate in (project_path, source_path):
            if _trim(candidate):
                values.append(_trim(candidate))
    deduped: list[str] = []
    for value in values:
        if value not in deduped:
            deduped.append(value)
    return deduped


def _trim(value: Any) -> str:
    return str(value).strip() if value is not None else ''


__all__ = ['commit_omx_turn']
