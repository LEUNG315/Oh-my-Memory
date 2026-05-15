from __future__ import annotations

from pathlib import Path

from omm.contracts import ResponseContext, ResponseRunResult, SessionManifestDelta, TranscriptEntryDelta

from ..factory import build_governance_writer, build_response_orchestrator
from ..settings import OmmSettings
from .response_orchestrator import ResponseProvider
from .session import build_session_manifest


def prepare_response_context(
    settings: OmmSettings,
    *,
    user_id: str,
    query: str,
    session_id: str | None = None,
    force_engine: bool = False,
    acknowledge_rules: bool = False,
) -> tuple[ResponseContext, str]:
    orchestrator = build_response_orchestrator(settings)
    _, context, prompt = orchestrator.prepare(
        user_id=user_id,
        query=query,
        session_id=session_id,
        force_engine=force_engine,
        max_engine_hits=settings.max_engine_hits,
        acknowledge_rules=acknowledge_rules,
    )
    return context, prompt


def generate_response(
    settings: OmmSettings,
    *,
    user_id: str,
    query: str,
    session_id: str | None = None,
    response_provider: ResponseProvider | None = None,
    force_engine: bool = False,
    include_prompt: bool = False,
    acknowledge_rules: bool = False,
    approve_backend_mutation: bool = False,
    backend_approval_note: str = "",
) -> ResponseRunResult:
    orchestrator = build_response_orchestrator(settings)
    return orchestrator.run(
        user_id=user_id,
        query=query,
        session_id=session_id,
        response_provider=response_provider,
        force_engine=force_engine,
        max_engine_hits=settings.max_engine_hits,
        include_prompt=include_prompt,
        acknowledge_rules=acknowledge_rules,
        approve_backend_mutation=approve_backend_mutation,
        backend_approval_note=backend_approval_note,
    )


def materialize_response_transcript(
    settings: OmmSettings,
    *,
    turn_id: str,
    user_id: str,
    query: str,
    session_id: str | None = None,
    response_provider: ResponseProvider | None = None,
    force_engine: bool = False,
    include_prompt: bool = False,
    user_message: str | None = None,
    plan_id: str = "",
    work_unit_id: str = "",
    acknowledge_rules: bool = False,
    approve_backend_mutation: bool = False,
    backend_approval_note: str = "",
) -> tuple[ResponseRunResult, TranscriptEntryDelta, SessionManifestDelta | None]:
    result = generate_response(
        settings,
        user_id=user_id,
        query=query,
        session_id=session_id,
        response_provider=response_provider,
        force_engine=force_engine,
        include_prompt=include_prompt,
        acknowledge_rules=acknowledge_rules,
        approve_backend_mutation=approve_backend_mutation,
        backend_approval_note=backend_approval_note,
    )
    entry = result.to_transcript_entry(
        turn_id=turn_id,
        user_message=user_message,
        plan_id=plan_id,
        work_unit_id=work_unit_id,
    )
    session_manifest = build_session_manifest(
        settings,
        result=result,
        turn_id=turn_id,
        request_id="",
        session_id=session_id,
        plan_id=plan_id,
        work_unit_id=work_unit_id,
        transcript_date="",
        transcript_path="",
    )
    return result, entry, session_manifest


def materialize_and_commit_response_transcript(
    settings: OmmSettings,
    *,
    turn_id: str,
    user_id: str,
    query: str,
    date_text: str,
    time_text: str,
    request_id: str | None = None,
    session_id: str | None = None,
    response_provider: ResponseProvider | None = None,
    force_engine: bool = False,
    include_prompt: bool = False,
    user_message: str | None = None,
    plan_id: str = "",
    work_unit_id: str = "",
    acknowledge_rules: bool = False,
    approve_backend_mutation: bool = False,
    backend_approval_note: str = "",
) -> tuple[ResponseRunResult, TranscriptEntryDelta, SessionManifestDelta | None, Path, Path | None]:
    result, entry, session_manifest = materialize_response_transcript(
        settings,
        turn_id=turn_id,
        user_id=user_id,
        query=query,
        session_id=session_id,
        response_provider=response_provider,
        force_engine=force_engine,
        include_prompt=include_prompt,
        user_message=user_message,
        plan_id=plan_id,
        work_unit_id=work_unit_id,
        acknowledge_rules=acknowledge_rules,
        approve_backend_mutation=approve_backend_mutation,
        backend_approval_note=backend_approval_note,
    )
    transcript_path = build_governance_writer(settings).append_transcript_entry(
        entry,
        date_text=date_text,
        time_text=time_text,
        request_id=request_id or turn_id,
        session_id=session_id or "",
        user_id=user_id,
    )
    session_manifest_path: Path | None = None
    if session_manifest is not None:
        committed_manifest = SessionManifestDelta.from_dict(
            {
                **session_manifest.to_dict(),
                "transcript_date": date_text,
                "transcript_path": str(transcript_path),
                "last_request_id": request_id or turn_id,
                "updated_at": f"{date_text}T{time_text}:00",
            }
        )
        session_manifest_path = build_governance_writer(settings).upsert_session_manifest(committed_manifest)
        session_manifest = committed_manifest
    return result, entry, session_manifest, transcript_path, session_manifest_path


__all__ = [
    "generate_response",
    "materialize_and_commit_response_transcript",
    "materialize_response_transcript",
    "prepare_response_context",
    "ResponseProvider",
]
