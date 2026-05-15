from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from omm.contracts import SessionManifestDelta
from omm.governance.paths import RuntimePaths


class AuditReader:
    def __init__(self, paths: RuntimePaths) -> None:
        self.paths = paths

    def read_text(self, path: Path) -> str:
        if not path.exists():
            return ""
        return path.read_text(encoding="utf-8").strip()

    def read_session_manifest(self, session_id: str) -> SessionManifestDelta | None:
        path = self.paths.session_manifest_path(session_id)
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
        if not isinstance(payload, dict):
            return None
        try:
            return SessionManifestDelta.from_dict(payload)
        except (TypeError, ValueError):
            return None

    def build_session_recovery_view(self, session_id: str | None) -> dict[str, Any] | None:
        normalized_session_id = str(session_id or "").strip()
        if not normalized_session_id:
            return None
        manifest = self.read_session_manifest(normalized_session_id)
        if manifest is None:
            return None
        request_scoped_approval_expired = (
            manifest.backend_permission_mode == "default" and manifest.backend_mutation_approved
        )
        notes: list[str] = []
        if manifest.active_plan_id:
            notes.append("active_plan_available")
        if manifest.active_work_unit_id:
            notes.append("active_work_unit_available")
        if manifest.active_artifacts:
            notes.append("active_artifacts_available")
        if request_scoped_approval_expired:
            notes.append("request_scoped_backend_approval_expired")
        return {
            "session_id": manifest.session_id,
            "updated_at": manifest.updated_at,
            "last_turn_id": manifest.last_turn_id,
            "last_request_id": manifest.last_request_id or None,
            "current_goal": manifest.current_goal or None,
            "active_plan_id": manifest.active_plan_id or None,
            "active_work_unit_id": manifest.active_work_unit_id or None,
            "active_artifacts": list(manifest.active_artifacts),
            "operator_profile": manifest.operator_profile or None,
            "retrieval_profile": manifest.retrieval_profile or None,
            "host_backend_profile": manifest.host_backend_profile or None,
            "backend_name": manifest.backend_name or None,
            "backend_execution_mode": manifest.backend_execution_mode or None,
            "backend_sandbox_mode": manifest.backend_sandbox_mode or None,
            "backend_permission_mode": manifest.backend_permission_mode or None,
            "response_used_backend": manifest.response_used_backend,
            "response_used_fallback": manifest.response_used_fallback,
            "transcript_date": manifest.transcript_date or None,
            "transcript_path": manifest.transcript_path or None,
            "resume_ready": bool(
                manifest.current_goal
                or manifest.active_plan_id
                or manifest.active_work_unit_id
                or manifest.active_artifacts
                or manifest.transcript_path
            ),
            "request_scoped_approval_expired": request_scoped_approval_expired,
            "approval_recovery_note": (
                "Previous backend mutation approval was request-scoped only and must be re-approved for this turn."
                if request_scoped_approval_expired
                else None
            ),
            "notes": notes,
        }

    def read_weekly_summary_source_dates(self) -> set[str]:
        source_dates: set[str] = set()
        if not self.paths.weekly_dir.exists():
            return source_dates
        for path in sorted(self.paths.weekly_dir.glob("*.md")):
            text = self.read_text(path)
            if not text:
                continue
            for item in _extract_markdown_list_section_lines(text, heading_name="source daily files"):
                if len(item) == 10 and item[4] == "-" and item[7] == "-":
                    source_dates.add(item)
        return source_dates


def _extract_markdown_list_section_lines(text: str, *, heading_name: str) -> list[str]:
    lines = text.splitlines()
    items: list[str] = []
    in_section = False
    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            heading = line.lstrip("#").strip().casefold()
            in_section = heading == heading_name.casefold()
            continue
        if not in_section:
            continue
        if line.startswith("- "):
            line = line[2:].strip()
        if line and line not in items:
            items.append(line)
    return items
