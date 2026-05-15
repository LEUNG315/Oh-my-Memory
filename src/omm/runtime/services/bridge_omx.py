from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from omm.bridge.omx import default_omx_sync_cursor_path, ingest_omx_turn, sync_from_omx, watch_omx_turns
from omm.runtime.settings import OmmSettings


def run_bridge_omx_command(settings: OmmSettings, args) -> dict[str, object]:  # type: ignore[no-untyped-def]
    if args.bridge_omx_command == "sync":
        return sync_from_omx(
            settings,
            sessions_root=args.sessions_root,
            cursor_file=args.cursor_file,
            limit=args.limit,
            since=args.since,
            user_id=args.user_id,
        )
    if args.bridge_omx_command == "watch":
        return watch_omx_turns(
            settings,
            interval_seconds=args.interval_seconds,
            sessions_root=args.sessions_root,
            cursor_file=args.cursor_file,
            since=args.since,
            limit=args.limit,
            user_id=args.user_id,
            max_iterations=args.max_iterations,
        )
    if args.bridge_omx_command == "ingest":
        return ingest_omx_turn(
            settings,
            session_id=args.session_id,
            turn_id=args.turn_id,
            user_message=args.user_message,
            assistant_message=args.assistant_message,
            date_text=args.date_text,
            time_text=args.time_text,
            project_path=args.project_path,
            source_path=args.source_path,
            timezone=args.timezone,
            timestamp=args.timestamp,
            user_id=args.user_id,
            cursor_file=args.cursor_file,
        )
    raise ValueError(f"Unsupported bridge command: {args.bridge_omx_command}")


def build_bridge_omx_doctor_payload(
    settings: OmmSettings,
    *,
    sessions_root: str | None,
    cursor_file: str | None,
) -> dict[str, Any]:
    sessions_path = Path(sessions_root).expanduser() if sessions_root else Path.home() / ".codex" / "sessions"
    cursor_path = Path(cursor_file).expanduser() if cursor_file else default_omx_sync_cursor_path(settings.runtime_root)
    session_files = sorted(sessions_path.rglob("*.jsonl")) if sessions_path.exists() else []
    cursor_payload: dict[str, Any] | None = None
    cursor_error = ""
    if cursor_path.exists():
        try:
            cursor_payload = json.loads(cursor_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            cursor_error = str(exc)
    ok = sessions_path.exists() and (not cursor_path.exists() or not cursor_error)
    return {
        "ok": ok,
        "sessions_root": str(sessions_path),
        "sessions_root_exists": sessions_path.exists(),
        "session_file_count": len(session_files),
        "sample_session_files": [str(path) for path in session_files[:3]],
        "cursor_file": str(cursor_path),
        "cursor_file_exists": cursor_path.exists(),
        "cursor_state": cursor_payload,
        "cursor_error": cursor_error or None,
    }
