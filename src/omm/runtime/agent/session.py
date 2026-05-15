from __future__ import annotations

from datetime import datetime

from omm.contracts import ResponseRunResult, SessionManifestDelta
from omm.memory.runtime_data import (
    build_memory_session_recovery_view,
    read_memory_plan_record,
    read_memory_session_manifest,
    read_memory_work_unit_record,
)

from ..settings import OmmSettings


def build_session_manifest(
    settings: OmmSettings,
    *,
    result: ResponseRunResult,
    turn_id: str,
    request_id: str,
    session_id: str | None,
    plan_id: str,
    work_unit_id: str,
    transcript_date: str,
    transcript_path: str,
) -> SessionManifestDelta | None:
    normalized_session_id = (session_id or "").strip()
    if not normalized_session_id:
        return None
    operator_profile_summary = settings.describe_operator_profile()
    reader = _build_legacy_governance_reader(settings)
    previous_manifest = read_memory_session_manifest(settings.runtime_root, normalized_session_id) or reader.read_session_manifest(normalized_session_id)
    resolved_plan_id = plan_id.strip()
    resolved_work_unit_id = work_unit_id.strip()
    current_goal = result.context.query
    active_artifacts: list[str] = []
    if previous_manifest is not None:
        if not resolved_plan_id and previous_manifest.active_plan_id:
            resolved_plan_id = previous_manifest.active_plan_id
        if not resolved_work_unit_id and previous_manifest.active_work_unit_id:
            resolved_work_unit_id = previous_manifest.active_work_unit_id
        if previous_manifest.current_goal:
            current_goal = previous_manifest.current_goal
        if previous_manifest.active_artifacts:
            active_artifacts = list(previous_manifest.active_artifacts)
    work_unit = (
        read_memory_work_unit_record(settings.runtime_root, resolved_work_unit_id) or reader.read_work_unit_record(resolved_work_unit_id)
        if resolved_work_unit_id
        else None
    )
    if work_unit is not None:
        active_artifacts = list(work_unit.artifacts)
        if not resolved_plan_id and work_unit.plan_id:
            resolved_plan_id = work_unit.plan_id
        if work_unit.summary:
            current_goal = work_unit.summary
    plan = (
        read_memory_plan_record(settings.runtime_root, resolved_plan_id) or reader.read_plan_record(resolved_plan_id)
        if resolved_plan_id
        else None
    )
    if plan is not None:
        if plan.goal:
            current_goal = plan.goal
        if not resolved_work_unit_id and plan.current_work_unit_id:
            resolved_work_unit_id = plan.current_work_unit_id
            plan_work_unit = read_memory_work_unit_record(settings.runtime_root, resolved_work_unit_id) or reader.read_work_unit_record(resolved_work_unit_id)
            if plan_work_unit is not None:
                active_artifacts = list(plan_work_unit.artifacts)
        elif not active_artifacts and resolved_work_unit_id:
            plan_work_unit = read_memory_work_unit_record(settings.runtime_root, resolved_work_unit_id) or reader.read_work_unit_record(resolved_work_unit_id)
            if plan_work_unit is not None:
                active_artifacts = list(plan_work_unit.artifacts)
    return result.to_session_manifest(
        session_id=normalized_session_id,
        updated_at=datetime.now().replace(microsecond=0).isoformat(),
        turn_id=turn_id,
        request_id=request_id,
        current_goal=current_goal,
        active_plan_id=resolved_plan_id,
        active_work_unit_id=resolved_work_unit_id,
        active_artifacts=active_artifacts,
        operator_profile=settings.operator_profile.value,
        host_backend_profile=settings.host_backend_profile.value,
        audit_posture=str(operator_profile_summary["effective"]["audit_posture"]).strip(),
        transcript_date=transcript_date,
        transcript_path=transcript_path,
    )


def read_session_manifest(settings: OmmSettings, session_id: str) -> SessionManifestDelta | None:
    normalized = str(session_id).strip()
    if not normalized:
        return None
    manifest = read_memory_session_manifest(settings.runtime_root, normalized)
    if manifest is not None:
        return manifest
    return _build_legacy_governance_reader(settings).read_session_manifest(normalized)


def build_session_recovery_view(settings: OmmSettings, session_id: str | None) -> dict[str, object] | None:
    view = build_memory_session_recovery_view(settings.runtime_root, session_id)
    if view is not None:
        return view
    return _build_legacy_governance_reader(settings).build_session_recovery_view(session_id)


def _build_legacy_governance_reader(settings: OmmSettings):
    from omm.governance import GovernanceReader
    from ..factory import build_runtime_paths

    return GovernanceReader(build_runtime_paths(settings))


__all__ = [
    "build_session_manifest",
    "build_session_recovery_view",
    "read_session_manifest",
]
