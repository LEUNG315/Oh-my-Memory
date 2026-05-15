from __future__ import annotations

import json
from pathlib import Path

from omm.contracts import DecayReviewItem, SessionManifestDelta, TranscriptEntryDelta, UserLogDelta
from omm.governance.formatters import format_user_log_entry
from omm.governance.paths import RuntimePaths
from omm.governance.validation import validate_date_text, validate_time_text
from omm.memory.runtime_data import (
    ingest_turn_into_memory_runtime,
    write_artifact_into_memory_runtime,
    write_session_manifest_into_memory_runtime,
)


class AuditWriter:
    def __init__(self, paths: RuntimePaths) -> None:
        self.paths = paths

    def append_user_log(self, entry: UserLogDelta, *, date_text: str, time_text: str) -> Path:
        validated_date = validate_date_text(date_text)
        validated_time = validate_time_text(time_text)
        target = self.paths.user_log_path(validated_date)
        rendered = format_user_log_entry(entry, time_text=validated_time)
        self._append_markdown_block(target, rendered, add_header=True, header_text=f"# {validated_date}\n")
        try:
            write_artifact_into_memory_runtime(
                self.paths.root,
                artifact_type="user_log_entry",
                artifact_id=f"{validated_date}-{validated_time}-user-log",
                title=f"{validated_date} {validated_time}",
                body=rendered,
                source_system="omm_audit",
                source_path=str(target),
                metadata={"date_text": validated_date, "time_text": validated_time},
            )
        except Exception:
            pass
        return target

    def append_transcript_entry(
        self,
        entry: TranscriptEntryDelta,
        *,
        date_text: str,
        time_text: str,
        request_id: str,
        session_id: str,
        user_id: str,
        user_log_entry: UserLogDelta | None = None,
    ) -> Path:
        validated_date = validate_date_text(date_text)
        validated_time = validate_time_text(time_text)
        target = self.paths.transcript_path(validated_date)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "turn_id": entry.turn_id,
            "request_id": request_id,
            "session_id": session_id,
            "user_id": user_id,
            "timestamp": f"{validated_date}T{validated_time}:00",
            "user_message": entry.user_message,
            "assistant_message": entry.assistant_message,
            "plan_id": entry.plan_id or None,
            "work_unit_id": entry.work_unit_id or None,
            "response_used_backend": entry.response_used_backend,
            "response_backend_name": entry.response_backend_name or None,
            "response_backend_capabilities": entry.response_backend_capabilities or None,
            "response_backend_permission_context": entry.response_backend_permission_context or None,
            "response_backend_activity": entry.response_backend_activity,
            "response_backend_policy_violations": entry.response_backend_policy_violations,
            "response_used_fallback": entry.response_used_fallback,
            "response_backend_error": entry.response_backend_error or None,
        }
        with target.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        try:
            ingest_turn_into_memory_runtime(
                self.paths.root,
                session_id=session_id,
                turn_id=entry.turn_id,
                user_message=entry.user_message,
                assistant_message=entry.assistant_message,
                timestamp=payload["timestamp"],
                source_system="omm_transcript",
                source_path=str(target),
                metadata={
                    "request_id": request_id,
                    "user_id": user_id,
                    "plan_id": entry.plan_id,
                    "work_unit_id": entry.work_unit_id,
                    "response_used_backend": entry.response_used_backend,
                    "response_backend_name": entry.response_backend_name,
                    "mirrored_from": "omm.audit.writer.append_transcript_entry",
                },
            )
        except Exception:
            pass
        self.append_user_log(
            user_log_entry
            or self.build_user_log_from_transcript(
                entry,
                request_id=request_id,
                session_id=session_id,
                date_text=validated_date,
            ),
            date_text=validated_date,
            time_text=validated_time,
        )
        return target

    def upsert_session_manifest(self, entry: SessionManifestDelta) -> Path:
        target = self.paths.session_manifest_path(entry.session_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(entry.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        try:
            write_session_manifest_into_memory_runtime(self.paths.root, entry, source_path=str(target))
        except Exception:
            pass
        return target

    def append_decay_audit(self, *, date_text: str, item: DecayReviewItem) -> None:
        audit_path = self.paths.memory_decay_audit_path
        payload = {
            "timestamp": f"{date_text}T00:00:00",
            "layer": item.layer,
            "entry_id": item.entry_id,
            "source_path": item.path,
            "archive_path": item.archive_path,
            "age_days": item.age_days,
            "reason_codes": item.reason_codes,
        }
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        with audit_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def build_user_log_from_transcript(
        self,
        entry: TranscriptEntryDelta,
        *,
        request_id: str,
        session_id: str,
        date_text: str,
    ) -> UserLogDelta:
        return UserLogDelta(
            request=entry.user_message,
            outcome=entry.assistant_message or "none",
            operations="automatic transcript-linked user log",
            changes="auto-appended full dialogue content to user log on transcript commit",
            verification=f"request_id={request_id}",
            deliverables=f"{self.paths.user_log_path(date_text)}; {self.paths.transcript_path(date_text)}",
            remaining="none",
            session_id=session_id,
            turn_id=entry.turn_id,
            full_user_message=entry.user_message,
            full_assistant_message=entry.assistant_message,
        )

    def _append_markdown_block(self, path: Path, block: str, *, add_header: bool, header_text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(header_text if add_header else "", encoding="utf-8")
        existing = path.read_text(encoding="utf-8")
        prefix = "\n\n" if existing.rstrip() else ""
        with path.open("a", encoding="utf-8") as handle:
            handle.write(prefix + block.rstrip() + "\n")
