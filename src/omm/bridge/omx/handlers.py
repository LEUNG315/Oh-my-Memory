from __future__ import annotations

from datetime import UTC, date, datetime
import json
import re
import time
from pathlib import Path
from typing import Any, Mapping

from omm.memory.runtime_data import ingest_turn_into_memory_runtime
from omm.runtime import OmmSettings, build_host_heartbeat_orchestrator, build_runtime_paths

from .models import OmxCheckpoint, OmxTurnRecord
from .parser import extract_turn_records


def default_omx_sync_cursor_path(runtime_root: str | Path) -> Path:
    return Path(runtime_root).expanduser() / "engine" / "omx_sync_state.json"


def build_ingest_payload_from_turn(turn: OmxTurnRecord, *, runtime_root: str | Path) -> dict[str, Any]:
    runtime_paths = build_runtime_paths(OmmSettings(runtime_root=Path(runtime_root)))
    memory_target = runtime_paths.daily_memory_path(turn.date_text)
    user_log_target = runtime_paths.user_log_path(turn.date_text)
    user_summary = _summarize_text(turn.user_message, limit=240)
    assistant_summary = _summarize_text(turn.assistant_message, limit=280)
    artifact_parts = [
        f"session={turn.session_id}",
        f"turn={turn.turn_id}",
    ]
    if turn.project_path:
        artifact_parts.append(f"project={turn.project_path}")
    if turn.source_path:
        artifact_parts.append(f"source={turn.source_path}")
    return {
        "governance": {
            "daily_entry": {
                "focus": user_summary,
                "operations": "automatic omx turn ingest",
                "decisions": assistant_summary,
                "artifacts": "; ".join(artifact_parts),
                "next": "none",
            },
            "user_log_entry": {
                "request": user_summary,
                "outcome": assistant_summary,
                "operations": "captured from existing omx/codex session artifact",
                "changes": "appended governed daily memory and user log from synced Codex turn",
                "verification": "omm commit_report.ok",
                "deliverables": f"{memory_target}; {user_log_target}",
                "remaining": "none",
                "session_id": turn.session_id,
                "turn_id": turn.turn_id,
                "full_user_message": turn.user_message,
                "full_assistant_message": turn.assistant_message,
            },
        },
        "engine": {
            "store_turn": False,
        },
    }


def ingest_omx_turn(
    settings: OmmSettings,
    *,
    session_id: str,
    turn_id: str,
    user_message: str,
    assistant_message: str,
    date_text: str | None = None,
    time_text: str | None = None,
    project_path: str = "",
    source_path: str = "",
    timezone: str = "UTC",
    timestamp: str = "",
    user_id: str = "default",
    cursor_file: str | Path | None = None,
) -> dict[str, Any]:
    now = datetime.now().astimezone()
    turn = OmxTurnRecord(
        session_id=session_id,
        turn_id=turn_id,
        user_message=user_message,
        assistant_message=assistant_message,
        date_text=(date_text or now.strftime("%Y-%m-%d")).strip(),
        time_text=(time_text or now.strftime("%H:%M")).strip(),
        project_path=project_path,
        source_path=str(Path(source_path).expanduser()) if source_path else "",
        timezone=timezone or "UTC",
        timestamp=timestamp,
    )
    cursor_path = _resolve_cursor_path(settings, cursor_file)
    checkpoint = _load_checkpoint(cursor_path)
    result = _ingest_turn_record(
        settings,
        turn=turn,
        user_id=user_id,
        cursor_path=cursor_path,
        checkpoint=checkpoint,
        persist_checkpoint=True,
    )
    result["cursor_file"] = str(cursor_path)
    return result


def sync_from_omx(
    settings: OmmSettings,
    *,
    sessions_root: str | Path | None = None,
    cursor_file: str | Path | None = None,
    limit: int | None = None,
    since: str | None = None,
    user_id: str = "default",
) -> dict[str, Any]:
    sessions_path = Path(sessions_root).expanduser() if sessions_root is not None else Path.home() / ".codex" / "sessions"
    cursor_path = _resolve_cursor_path(settings, cursor_file)
    checkpoint = _load_checkpoint(cursor_path)
    warnings: list[dict[str, Any]] = []
    errors: list[str] = []
    ingested_turns: list[dict[str, Any]] = []
    skipped_duplicate_count = 0
    scanned_turns = 0

    if not sessions_path.exists():
        errors.append(f"Sessions root does not exist: {sessions_path}")
        return {
            "ok": False,
            "sessions_root": str(sessions_path),
            "cursor_file": str(cursor_path),
            "scanned_files": 0,
            "scanned_turns": 0,
            "ingested_count": 0,
            "skipped_duplicate_count": 0,
            "ingested_turns": [],
            "warnings": warnings,
            "errors": errors,
            "state": checkpoint.to_dict(),
        }

    since_filter = _build_since_filter(since)
    session_files = sorted(sessions_path.rglob("*.jsonl"))
    stop_early = False
    for session_file in session_files:
        try:
            records = extract_turn_records(session_file)
        except Exception as exc:  # pragma: no cover
            warnings.append(
                {
                    "code": "parse_failed",
                    "message": f"Failed to parse {session_file}: {exc}",
                    "metadata": {"source_path": str(session_file)},
                }
            )
            continue
        for turn in records:
            if since_filter is not None and not since_filter(turn):
                continue
            scanned_turns += 1
            if checkpoint.has_processed(turn.dedupe_key):
                skipped_duplicate_count += 1
                continue
            result = _ingest_turn_record(
                settings,
                turn=turn,
                user_id=user_id,
                cursor_path=cursor_path,
                checkpoint=checkpoint,
                persist_checkpoint=False,
            )
            if result["ok"] and not result["skipped"]:
                ingested_turns.append(result)
                if limit is not None and len(ingested_turns) >= limit:
                    stop_early = True
                    break
                continue
            if result["skipped"]:
                skipped_duplicate_count += 1
                continue
            warnings.append(
                {
                    "code": "ingest_failed",
                    "message": f"Failed to ingest {turn.dedupe_key}",
                    "metadata": result,
                }
            )
        if session_file.exists():
            checkpoint.file_offsets[str(session_file)] = session_file.stat().st_size
        if stop_early:
            break

    _save_checkpoint(cursor_path, checkpoint)
    return {
        "ok": not errors,
        "sessions_root": str(sessions_path),
        "cursor_file": str(cursor_path),
        "scanned_files": len(session_files),
        "scanned_turns": scanned_turns,
        "ingested_count": len(ingested_turns),
        "skipped_duplicate_count": skipped_duplicate_count,
        "ingested_turns": ingested_turns,
        "warnings": warnings,
        "errors": errors,
        "state": checkpoint.to_dict(),
    }


def watch_omx_turns(
    settings: OmmSettings,
    *,
    interval_seconds: float = 3.0,
    sessions_root: str | Path | None = None,
    cursor_file: str | Path | None = None,
    since: str | None = None,
    limit: int | None = None,
    user_id: str = "default",
    max_iterations: int | None = None,
) -> dict[str, Any]:
    iterations = 0
    total_ingested = 0
    sync_runs: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    errors: list[str] = []
    sleep_seconds = max(0.1, float(interval_seconds))

    while True:
        iterations += 1
        try:
            payload = sync_from_omx(
                settings,
                sessions_root=sessions_root,
                cursor_file=cursor_file,
                limit=limit,
                since=since,
                user_id=user_id,
            )
            sync_runs.append(payload)
            total_ingested += int(payload.get("ingested_count", 0))
            warnings.extend(list(payload.get("warnings", [])))
            if not payload.get("ok", False):
                errors.extend([str(item) for item in payload.get("errors", []) if str(item).strip()])
        except Exception as exc:  # pragma: no cover
            warnings.append(
                {
                    "code": "watch_iteration_failed",
                    "message": str(exc),
                    "metadata": {"iteration": iterations},
                }
            )
        if max_iterations is not None and iterations >= max_iterations:
            break
        time.sleep(sleep_seconds)

    return {
        "ok": not errors,
        "iterations": iterations,
        "interval_seconds": sleep_seconds,
        "total_ingested": total_ingested,
        "sessions_root": str(Path(sessions_root).expanduser()) if sessions_root is not None else str(Path.home() / ".codex" / "sessions"),
        "cursor_file": str(_resolve_cursor_path(settings, cursor_file)),
        "warnings": warnings,
        "errors": errors,
        "sync_runs": sync_runs,
    }


def _ingest_turn_record(
    settings: OmmSettings,
    *,
    turn: OmxTurnRecord,
    user_id: str,
    cursor_path: Path,
    checkpoint: OmxCheckpoint,
    persist_checkpoint: bool,
) -> dict[str, Any]:
    if checkpoint.has_processed(turn.dedupe_key):
        return {
            "ok": True,
            "skipped": True,
            "reason": "duplicate_turn",
            "session_id": turn.session_id,
            "turn_id": turn.turn_id,
            "dedupe_key": turn.dedupe_key,
            "written_paths": [],
            "cursor_file": str(cursor_path),
        }

    orchestrator = build_host_heartbeat_orchestrator(settings)
    proposal = build_ingest_payload_from_turn(turn, runtime_root=settings.runtime_root)
    result = orchestrator.run(
        request_id=turn.turn_id,
        user_id=user_id,
        session_id=turn.session_id,
        user_message=turn.user_message,
        assistant_message=turn.assistant_message,
        proposal_provider=lambda prompt, context, decision: proposal,
        date_text=turn.date_text,
        time_text=turn.time_text,
    )
    memory_payload: dict[str, Any] = {
        "ok": False,
        "skipped": True,
        "reason": "legacy_commit_failed",
    }
    warnings: list[dict[str, Any]] = []
    if result.commit_report.ok:
        checkpoint.mark_processed(turn)
        try:
            memory_payload = ingest_turn_into_memory_runtime(
                settings.runtime_root,
                session_id=turn.session_id,
                turn_id=turn.turn_id,
                user_message=turn.user_message,
                assistant_message=turn.assistant_message,
                timestamp=_turn_timestamp_for_memory(turn),
                project_path=turn.project_path,
                source_system="omx",
                source_path=turn.source_path,
                metadata={
                    "legacy_date_text": turn.date_text,
                    "legacy_time_text": turn.time_text,
                    "timezone": turn.timezone,
                    "mirrored_from": "omm.bridge.omx",
                    "legacy_governance_files_changed": list(result.commit_report.governance_files_changed),
                },
            )
        except Exception as exc:  # pragma: no cover
            memory_payload = {
                "ok": False,
                "skipped": False,
                "reason": "memory_write_failed",
                "error": str(exc),
            }
            warnings.append(
                {
                    "code": "memory_write_failed",
                    "message": f"Failed to mirror {turn.dedupe_key} into omm.memory",
                    "metadata": {"error": str(exc)},
                }
            )
        if persist_checkpoint:
            _save_checkpoint(cursor_path, checkpoint)
    payload = {
        "ok": result.commit_report.ok,
        "skipped": False,
        "session_id": turn.session_id,
        "turn_id": turn.turn_id,
        "dedupe_key": turn.dedupe_key,
        "date_text": turn.date_text,
        "time_text": turn.time_text,
        "project_path": turn.project_path,
        "source_path": turn.source_path,
        "written_paths": list(result.commit_report.governance_files_changed),
        "commit_report": result.commit_report.to_dict(),
        "memory": memory_payload,
        "warnings": warnings,
        "cursor_file": str(cursor_path),
    }
    if persist_checkpoint:
        payload["state"] = checkpoint.to_dict()
    return payload


def _turn_timestamp_for_memory(turn: OmxTurnRecord) -> str:
    if turn.timestamp:
        return turn.timestamp
    return f"{turn.date_text}T{turn.time_text}:00"


def _resolve_cursor_path(settings: OmmSettings, cursor_file: str | Path | None) -> Path:
    if cursor_file is not None:
        return Path(cursor_file).expanduser()
    return default_omx_sync_cursor_path(settings.runtime_root)


def _load_checkpoint(cursor_path: Path) -> OmxCheckpoint:
    if not cursor_path.exists():
        return OmxCheckpoint()
    payload = json.loads(cursor_path.read_text(encoding="utf-8"))
    return OmxCheckpoint.from_dict(payload if isinstance(payload, Mapping) else None)


def _save_checkpoint(cursor_path: Path, checkpoint: OmxCheckpoint) -> None:
    cursor_path.parent.mkdir(parents=True, exist_ok=True)
    cursor_path.write_text(json.dumps(checkpoint.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _build_since_filter(since: str | None) -> Any:
    if since is None or not str(since).strip():
        return None
    raw_value = str(since).strip()
    try:
        threshold_date = date.fromisoformat(raw_value)
    except ValueError:
        threshold_dt = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
        if threshold_dt.tzinfo is None:
            threshold_dt = threshold_dt.replace(tzinfo=UTC)

        def _matches_timestamp(turn: OmxTurnRecord) -> bool:
            if turn.timestamp:
                try:
                    turn_dt = datetime.fromisoformat(turn.timestamp.replace("Z", "+00:00"))
                except ValueError:
                    turn_dt = datetime.fromisoformat(f"{turn.date_text}T{turn.time_text}:00+00:00")
            else:
                turn_dt = datetime.fromisoformat(f"{turn.date_text}T{turn.time_text}:00+00:00")
            if turn_dt.tzinfo is None:
                turn_dt = turn_dt.replace(tzinfo=UTC)
            return turn_dt >= threshold_dt

        return _matches_timestamp

    def _matches_date(turn: OmxTurnRecord) -> bool:
        return date.fromisoformat(turn.date_text) >= threshold_date

    return _matches_date


def _summarize_text(text: str, *, limit: int) -> str:
    normalized = re.sub(r"\s+", " ", str(text).strip())
    if not normalized:
        return "none"
    if len(normalized) <= limit:
        return normalized
    return normalized[: max(0, limit - 1)].rstrip() + "…"
