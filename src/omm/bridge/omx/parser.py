from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
import json
from pathlib import Path
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .models import OmxTurnRecord


@dataclass(slots=True)
class _TurnAccumulator:
    session_id: str
    turn_id: str
    user_message: str = ""
    assistant_messages: list[str] = field(default_factory=list)
    final_assistant_message: str = ""
    started_timestamp: str = ""
    completed_timestamp: str = ""
    project_path: str = ""
    timezone: str = "UTC"
    current_date: str = ""
    seen_turn_context: bool = False
    completed: bool = False


def parse_codex_session_events(source_path: str | Path) -> list[dict[str, Any]]:
    path = Path(source_path).expanduser()
    events: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, raw_line in enumerate(handle, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON in {path} at line {line_no}") from exc
            if not isinstance(event, dict):
                raise ValueError(f"Session event must be an object in {path} at line {line_no}")
            events.append(event)
    return events


def extract_turn_records(events_or_source: Iterable[Mapping[str, Any]] | str | Path) -> list[OmxTurnRecord]:
    source_path = ""
    if isinstance(events_or_source, (str, Path)):
        source_path = str(Path(events_or_source).expanduser())
        events = parse_codex_session_events(source_path)
    else:
        events = [dict(item) for item in events_or_source]

    session_id = ""
    session_timestamp = ""
    session_project_path = ""
    current_turn_id = ""
    turns: dict[str, _TurnAccumulator] = {}
    ordered_turn_ids: list[str] = []

    def ensure_turn(turn_id: str) -> _TurnAccumulator:
        turn = turns.get(turn_id)
        if turn is None:
            turn = _TurnAccumulator(
                session_id=session_id,
                turn_id=turn_id,
                project_path=session_project_path,
            )
            turns[turn_id] = turn
            ordered_turn_ids.append(turn_id)
        else:
            if session_id and not turn.session_id:
                turn.session_id = session_id
            if session_project_path and not turn.project_path:
                turn.project_path = session_project_path
        return turn

    for event in events:
        event_type = _string_value(event.get("type"))
        payload = event.get("payload")
        payload_mapping = dict(payload) if isinstance(payload, Mapping) else {}
        timestamp = _string_value(event.get("timestamp"))

        if event_type == "session_meta":
            session_id = _string_value(payload_mapping.get("id"))
            session_timestamp = _string_value(payload_mapping.get("timestamp"))
            session_project_path = _string_value(payload_mapping.get("cwd"))
            continue

        if event_type == "event_msg":
            message_type = _string_value(payload_mapping.get("type"))
            if message_type == "task_started":
                turn_id = _string_value(payload_mapping.get("turn_id"))
                if not turn_id:
                    continue
                current_turn_id = turn_id
                turn = ensure_turn(turn_id)
                if timestamp and not turn.started_timestamp:
                    turn.started_timestamp = timestamp
                continue
            if message_type == "user_message":
                if not current_turn_id:
                    continue
                turn = ensure_turn(current_turn_id)
                message = _string_value(payload_mapping.get("message"))
                if message:
                    turn.user_message = message
                continue
            if message_type == "task_complete":
                turn_id = _string_value(payload_mapping.get("turn_id")) or current_turn_id
                if not turn_id:
                    continue
                turn = ensure_turn(turn_id)
                if timestamp:
                    turn.completed_timestamp = timestamp
                message = _string_value(payload_mapping.get("last_agent_message"))
                if message:
                    turn.final_assistant_message = message
                turn.completed = True
                current_turn_id = ""
                continue

        if event_type == "turn_context":
            turn_id = _string_value(payload_mapping.get("turn_id")) or current_turn_id
            if not turn_id:
                continue
            turn = ensure_turn(turn_id)
            project_path = _string_value(payload_mapping.get("cwd"))
            timezone_name = _string_value(payload_mapping.get("timezone"))
            current_date = _string_value(payload_mapping.get("current_date"))
            if project_path:
                turn.project_path = project_path
            if timezone_name:
                turn.timezone = timezone_name
            if current_date:
                turn.current_date = current_date
            turn.seen_turn_context = True
            continue

        if event_type == "response_item":
            if not current_turn_id:
                continue
            item_type = _string_value(payload_mapping.get("type"))
            if item_type != "message":
                continue
            turn = ensure_turn(current_turn_id)
            role = _string_value(payload_mapping.get("role"))
            text = _extract_content_text(payload_mapping.get("content"))
            if not text:
                continue
            if role == "assistant":
                turn.assistant_messages.append(text)
            elif role == "user" and turn.seen_turn_context and not turn.user_message:
                turn.user_message = text

    records: list[OmxTurnRecord] = []
    for turn_id in ordered_turn_ids:
        turn = turns[turn_id]
        if not turn.completed:
            continue
        user_message = turn.user_message or "user message unavailable; see source artifact"
        assistant_message = turn.final_assistant_message or _last_nonempty(turn.assistant_messages)
        if not assistant_message:
            assistant_message = "assistant message unavailable; see source artifact"
        resolved_dt = _resolve_turn_datetime(
            turn.completed_timestamp or turn.started_timestamp or session_timestamp,
            timezone_name=turn.timezone,
            fallback_date_text=turn.current_date,
        )
        records.append(
            OmxTurnRecord(
                session_id=turn.session_id or session_id or "unknown-session",
                turn_id=turn.turn_id,
                user_message=user_message,
                assistant_message=assistant_message,
                date_text=resolved_dt.strftime("%Y-%m-%d"),
                time_text=resolved_dt.strftime("%H:%M"),
                timestamp=(turn.completed_timestamp or turn.started_timestamp or session_timestamp).strip(),
                project_path=turn.project_path or session_project_path,
                source_path=source_path,
                timezone=turn.timezone or "UTC",
            )
        )
    return records


def _resolve_turn_datetime(timestamp_text: str, *, timezone_name: str, fallback_date_text: str) -> datetime:
    if timestamp_text:
        try:
            resolved = datetime.fromisoformat(timestamp_text.replace("Z", "+00:00"))
        except ValueError:
            resolved = datetime.now(tz=UTC)
    elif fallback_date_text:
        resolved = datetime.fromisoformat(f"{fallback_date_text}T00:00:00+00:00")
    else:
        resolved = datetime.now(tz=UTC)
    if resolved.tzinfo is None:
        resolved = resolved.replace(tzinfo=UTC)
    zone = _resolve_timezone(timezone_name)
    return resolved.astimezone(zone)


def _resolve_timezone(timezone_name: str) -> ZoneInfo:
    name = timezone_name.strip() or "UTC"
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _extract_content_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, Mapping):
        text = _string_value(content.get("text"))
        if text:
            return text
        nested = content.get("content")
        if nested is not None:
            return _extract_content_text(nested)
        return ""
    if isinstance(content, Iterable):
        parts = [_extract_content_text(item) for item in content]
        return "\n\n".join(part for part in parts if part)
    return ""


def _string_value(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _last_nonempty(values: Iterable[str]) -> str:
    result = ""
    for value in values:
        cleaned = str(value).strip()
        if cleaned:
            result = cleaned
    return result
