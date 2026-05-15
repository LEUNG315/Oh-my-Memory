from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
import json
import re
from pathlib import Path
from typing import Any

from omm.contracts import (
    ConstraintRuleDelta,
    FactRecordDelta,
    RuleCandidateDelta,
    SessionManifestDelta,
    TaskPlanDelta,
    WorkUnitDelta,
)
from omm.memory.api import build_file_backed_memory
from omm.memory.model import ArtifactRecord, FactRecord, RuleRecord, SourceRef, TurnRecord
from omm.memory.store import FileBackedPaths

_SECTION_RE = re.compile(r"^##\s+(?P<title>.+?)\s*$")
_BULLET_RE = re.compile(r"^-\s+(?P<item>.+?)\s*$")


def _utc_now() -> str:
    return datetime.now(tz=UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _slug(value: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip()).strip("-").lower()
    return normalized or "item"


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def _iter_markdown_section_bullets(text: str) -> list[tuple[str, str]]:
    section = ""
    pairs: list[tuple[str, str]] = []
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        match = _SECTION_RE.match(line)
        if match:
            section = match.group("title").strip()
            continue
        bullet_match = _BULLET_RE.match(line)
        if bullet_match and section:
            item = bullet_match.group("item").strip()
            if item:
                pairs.append((section, item))
    return pairs


def _source_ref_for(path: Path, source_root: Path, *, external_id: str = "") -> SourceRef:
    return SourceRef(
        system="legacy_runtime",
        path=str(path.relative_to(source_root)),
        external_id=external_id,
    )


def _artifact_id_for(path: Path, source_root: Path) -> str:
    return f"legacy-artifact-{_slug(path.relative_to(source_root).as_posix())}"


def _fact_id_for(path: Path, section: str, index: int) -> str:
    return f"legacy-fact-{_slug(path.as_posix())}-{_slug(section)}-{index}"


def _rule_id_for(path: Path, section: str, index: int) -> str:
    return f"legacy-rule-{_slug(path.as_posix())}-{_slug(section)}-{index}"


def _artifact_type_for(path: Path, source_root: Path) -> str:
    relative = path.relative_to(source_root).as_posix()
    if relative == "STATE.json":
        return "runtime_state_snapshot"
    if relative in {"SOUL.md", "USER.md", "MEMORY.md", "TOOLS.md", "HEARTBEAT.md"}:
        return "governance_document"
    if relative.startswith("memory/archive/"):
        return "daily_memory_archive"
    if relative.startswith("memory/"):
        return "daily_memory"
    if relative.startswith("user_logs/"):
        return "user_log"
    if relative.startswith("transcripts/"):
        return "transcript_file"
    if relative.startswith("planning/"):
        return "planning_record"
    if relative.startswith("clarifications/"):
        return "clarification_record"
    if relative.startswith("knowledge/"):
        return "knowledge_record"
    if relative.startswith("weekly/"):
        return "weekly_summary"
    if relative.startswith("projects/"):
        return "project_summary"
    if relative.startswith("engine/"):
        return "engine_snapshot"
    if relative.startswith("skills/"):
        return "skills_document"
    return "runtime_document"


def _normalize_json_text(path: Path) -> str:
    text = _read_text(path)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return text
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)


def _migrate_markdown_facts_and_rules(
    facade,
    *,
    path: Path,
    source_root: Path,
    report: "LegacyRuntimeMigrationReport",
) -> None:
    relative = path.relative_to(source_root).as_posix()
    section_bullets = _iter_markdown_section_bullets(_read_text(path))
    for index, (section, item) in enumerate(section_bullets, start=1):
        lower_relative = relative.lower()
        lower_section = section.lower()
        if relative == "USER.md" and lower_section == "basic profile":
            facade.write_fact(
                FactRecord(
                    fact_id=_fact_id_for(Path(relative), section, index),
                    statement=item,
                    scope="user",
                    source=_source_ref_for(path, source_root, external_id=f"user-basic-profile-{index}"),
                    metadata={"section": section, "legacy_relative_path": relative},
                )
            )
            report.fact_count += 1
            continue
        if relative == "MEMORY.md" and lower_section == "durable facts":
            facade.write_fact(
                FactRecord(
                    fact_id=_fact_id_for(Path(relative), section, index),
                    statement=item,
                    scope="durable",
                    source=_source_ref_for(path, source_root, external_id=f"memory-durable-fact-{index}"),
                    metadata={"section": section, "legacy_relative_path": relative},
                )
            )
            report.fact_count += 1
            continue
        if relative == "TOOLS.md" and lower_section == "default assumptions":
            facade.write_fact(
                FactRecord(
                    fact_id=_fact_id_for(Path(relative), section, index),
                    statement=item,
                    scope="runtime",
                    source=_source_ref_for(path, source_root, external_id=f"tools-assumption-{index}"),
                    metadata={"section": section, "legacy_relative_path": relative},
                )
            )
            report.fact_count += 1
            continue

        if (
            relative == "SOUL.md"
            or (relative == "USER.md" and lower_section in {"stable preferences", "collaboration rules"})
            or (relative == "MEMORY.md" and lower_section == "guardrails")
            or relative == "HEARTBEAT.md"
        ):
            facade.write_rule(
                RuleRecord(
                    rule_id=_rule_id_for(Path(relative), section, index),
                    statement=item,
                    enforcement_mode="warn",
                    source=_source_ref_for(path, source_root, external_id=f"rule-{section}-{index}"),
                    metadata={"section": section, "legacy_relative_path": relative},
                )
            )
            report.rule_count += 1
            continue

        if lower_relative.endswith("index.md") or lower_relative == "readme.md":
            continue


def _migrate_structured_fact_rule_files(
    facade,
    *,
    path: Path,
    source_root: Path,
    report: "LegacyRuntimeMigrationReport",
) -> bool:
    relative = path.relative_to(source_root).as_posix()
    if path.suffix != ".json":
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    if not isinstance(payload, dict):
        return False

    if relative.startswith("knowledge/facts/") and payload.get("statement"):
        facade.write_fact(
            FactRecord(
                fact_id=str(payload.get("fact_id") or _slug(relative)),
                statement=str(payload.get("statement", "")).strip(),
                scope=str(payload.get("scope", "durable")).strip() or "durable",
                status=str(payload.get("status", "active")).strip() or "active",
                source=_source_ref_for(path, source_root, external_id=str(payload.get("fact_id", ""))),
                supersedes=list(payload.get("supersedes", [])) if isinstance(payload.get("supersedes"), list) else [],
                invalidates=list(payload.get("invalidates", [])) if isinstance(payload.get("invalidates"), list) else [],
                metadata={
                    "summary": str(payload.get("summary", "")).strip(),
                    "details": str(payload.get("details", "")).strip(),
                    "legacy_relative_path": relative,
                },
            )
        )
        report.fact_count += 1
        return True

    if relative.startswith("knowledge/rules/") and payload.get("statement"):
        facade.write_rule(
            RuleRecord(
                rule_id=str(payload.get("rule_id") or _slug(relative)),
                statement=str(payload.get("statement", "")).strip(),
                enforcement_mode=str(payload.get("enforcement_mode", "warn")).strip() or "warn",
                status=str(payload.get("status", "active")).strip() or "active",
                source=_source_ref_for(path, source_root, external_id=str(payload.get("rule_id", ""))),
                metadata={
                    "rule_type": str(payload.get("rule_type", "")).strip(),
                    "scope": str(payload.get("scope", "")).strip(),
                    "strength": str(payload.get("strength", "")).strip(),
                    "summary": str(payload.get("summary", "")).strip(),
                    "details": str(payload.get("details", "")).strip(),
                    "legacy_relative_path": relative,
                },
            )
        )
        report.rule_count += 1
        return True
    return False


def _migrate_transcript_file(
    facade,
    *,
    path: Path,
    source_root: Path,
    report: "LegacyRuntimeMigrationReport",
) -> int:
    if path.suffix != ".jsonl":
        return 0
    relative = path.relative_to(source_root).as_posix()
    if not relative.startswith("transcripts/"):
        return 0
    turns_written = 0
    with path.open("r", encoding="utf-8") as handle:
        for line_no, raw_line in enumerate(handle, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                report.warnings.append(f"invalid transcript jsonl at {relative}:{line_no}")
                raise ValueError(f"Invalid transcript JSONL at {relative}:{line_no}") from exc
            if not isinstance(payload, dict):
                continue
            session_id = str(payload.get("session_id", "")).strip()
            turn_id = str(payload.get("turn_id", "")).strip()
            timestamp = str(payload.get("timestamp", "")).strip()
            if not (session_id and turn_id and timestamp):
                continue
            facade.ingest_turn(
                TurnRecord(
                    session_id=session_id,
                    turn_id=turn_id,
                    user_message=str(payload.get("user_message", "")).strip(),
                    assistant_message=str(payload.get("assistant_message", "")).strip(),
                    timestamp=timestamp,
                    source=_source_ref_for(path, source_root, external_id=turn_id),
                    metadata={
                        "request_id": str(payload.get("request_id", "")).strip(),
                        "plan_id": str(payload.get("plan_id", "")).strip(),
                        "work_unit_id": str(payload.get("work_unit_id", "")).strip(),
                        "legacy_relative_path": relative,
                    },
                )
            )
            turns_written += 1
    report.turn_count += turns_written
    return turns_written


def _write_artifact_for_file(
    facade,
    *,
    path: Path,
    source_root: Path,
    report: "LegacyRuntimeMigrationReport",
) -> None:
    relative = path.relative_to(source_root).as_posix()
    body = _normalize_json_text(path) if path.suffix == ".json" else _read_text(path)
    if not body:
        return
    facade.write_artifact(
        ArtifactRecord(
            artifact_id=_artifact_id_for(path, source_root),
            artifact_type=_artifact_type_for(path, source_root),
            title=relative,
            body=body,
            source=_source_ref_for(path, source_root, external_id=relative),
            metadata={
                "legacy_relative_path": relative,
                "legacy_suffix": path.suffix,
                "migrated_at": report.migrated_at,
            },
        )
    )
    report.artifact_count += 1


def default_memory_runtime_root(source_root: str | Path) -> Path:
    return Path(source_root).expanduser() / "store"


def ingest_turn_into_memory_runtime(
    runtime_root: str | Path,
    *,
    session_id: str,
    turn_id: str,
    user_message: str,
    assistant_message: str,
    timestamp: str,
    source_system: str,
    source_path: str = "",
    project_path: str = "",
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    memory_root = default_memory_runtime_root(runtime_root)
    facade = build_file_backed_memory(memory_root)
    facade.ingest_turn(
        TurnRecord(
            session_id=session_id,
            turn_id=turn_id,
            user_message=user_message,
            assistant_message=assistant_message,
            timestamp=timestamp,
            project_path=project_path,
            source=SourceRef(
                system=str(source_system).strip() or "legacy_runtime",
                path=str(source_path).strip(),
                external_id=turn_id,
            ),
            metadata=dict(metadata or {}),
        )
    )
    turns_path = FileBackedPaths.from_root(memory_root).turns_path
    return {
        "ok": True,
        "memory_root": str(memory_root),
        "turns_path": str(turns_path),
        "dedupe_key": f"{session_id}:{turn_id}",
    }


def write_artifact_into_memory_runtime(
    runtime_root: str | Path,
    *,
    artifact_type: str,
    artifact_id: str,
    title: str,
    body: str,
    source_system: str,
    source_path: str = "",
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    memory_root = default_memory_runtime_root(runtime_root)
    facade = build_file_backed_memory(memory_root)
    facade.write_artifact(
        ArtifactRecord(
            artifact_id=artifact_id,
            artifact_type=artifact_type,
            title=title,
            body=body,
            source=SourceRef(
                system=str(source_system).strip() or "legacy_runtime",
                path=str(source_path).strip(),
                external_id=artifact_id,
            ),
            metadata=dict(metadata or {}),
        )
    )
    return {
        "ok": True,
        "memory_root": str(memory_root),
        "artifact_id": artifact_id,
        "artifact_type": artifact_type,
        "artifacts_path": str(FileBackedPaths.from_root(memory_root).artifacts_path),
    }


def write_structured_artifact_into_memory_runtime(
    runtime_root: str | Path,
    *,
    artifact_type: str,
    artifact_id: str,
    title: str,
    payload: dict[str, Any],
    source_system: str,
    source_path: str = "",
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return write_artifact_into_memory_runtime(
        runtime_root,
        artifact_type=artifact_type,
        artifact_id=artifact_id,
        title=title,
        body=json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
        source_system=source_system,
        source_path=source_path,
        metadata={"structured": True, **dict(metadata or {})},
    )


def write_fact_delta_into_memory_runtime(runtime_root: str | Path, entry: FactRecordDelta, *, source_path: str = "") -> dict[str, Any]:
    memory_root = default_memory_runtime_root(runtime_root)
    facade = build_file_backed_memory(memory_root)
    facade.write_fact(
        FactRecord(
            fact_id=entry.fact_id,
            statement=entry.statement,
            scope=entry.scope,
            status=entry.status,
            source=SourceRef(system="omm_governance", path=source_path, external_id=entry.fact_id),
            supersedes=list(entry.supersedes),
            invalidates=list(entry.invalidates),
            metadata={
                "summary": entry.summary,
                "details": entry.details,
                "source_refs": list(entry.source_refs),
                "evidence": list(entry.evidence),
                "evidence_score": entry.evidence_score,
                "observation_count": entry.observation_count,
                "superseded_by": entry.superseded_by,
                "invalidated_by": entry.invalidated_by,
                "valid_from": entry.valid_from,
                "valid_until": entry.valid_until,
            },
        )
    )
    return {
        "ok": True,
        "memory_root": str(memory_root),
        "fact_id": entry.fact_id,
        "facts_path": str(FileBackedPaths.from_root(memory_root).facts_path),
    }


def write_rule_delta_into_memory_runtime(runtime_root: str | Path, entry: ConstraintRuleDelta, *, source_path: str = "") -> dict[str, Any]:
    memory_root = default_memory_runtime_root(runtime_root)
    facade = build_file_backed_memory(memory_root)
    facade.write_rule(
        RuleRecord(
            rule_id=entry.rule_id,
            statement=entry.statement,
            enforcement_mode=entry.enforcement_mode,
            status=entry.status,
            source=SourceRef(system="omm_governance", path=source_path, external_id=entry.rule_id),
            metadata={
                "rule_type": entry.rule_type,
                "scope": entry.scope,
                "strength": entry.strength,
                "summary": entry.summary,
                "details": entry.details,
                "trigger_patterns": list(entry.trigger_patterns),
                "source_refs": list(entry.source_refs),
                "evidence": list(entry.evidence),
                "evidence_score": entry.evidence_score,
                "observation_count": entry.observation_count,
                "conflicts_with": list(entry.conflicts_with),
                "supersedes": list(entry.supersedes),
                "valid_from": entry.valid_from,
                "valid_until": entry.valid_until,
                "project": entry.project,
                "plan_id": entry.plan_id,
                "task_types": list(entry.task_types),
            },
        )
    )
    return {
        "ok": True,
        "memory_root": str(memory_root),
        "rule_id": entry.rule_id,
        "rules_path": str(FileBackedPaths.from_root(memory_root).rules_path),
    }


def write_rule_candidate_into_memory_runtime(runtime_root: str | Path, entry: RuleCandidateDelta, *, source_path: str = "") -> dict[str, Any]:
    return write_structured_artifact_into_memory_runtime(
        runtime_root,
        artifact_type="rule_candidate",
        artifact_id=entry.rule_id,
        title=entry.statement,
        payload=entry.to_dict(),
        source_system="omm_governance",
        source_path=source_path,
        metadata={"rule_id": entry.rule_id, "requires_confirmation": entry.requires_confirmation},
    )


def write_session_manifest_into_memory_runtime(runtime_root: str | Path, entry: SessionManifestDelta, *, source_path: str = "") -> dict[str, Any]:
    return write_structured_artifact_into_memory_runtime(
        runtime_root,
        artifact_type="session_manifest",
        artifact_id=entry.session_id,
        title=entry.session_id,
        payload=entry.to_dict(),
        source_system="omm_governance",
        source_path=source_path,
        metadata={"session_id": entry.session_id, "user_id": entry.user_id},
    )


def write_task_plan_into_memory_runtime(runtime_root: str | Path, entry: TaskPlanDelta, *, source_path: str = "") -> dict[str, Any]:
    return write_structured_artifact_into_memory_runtime(
        runtime_root,
        artifact_type="task_plan",
        artifact_id=entry.plan_id,
        title=entry.title,
        payload=entry.to_dict(),
        source_system="omm_governance",
        source_path=source_path,
        metadata={"plan_id": entry.plan_id, "status": entry.status},
    )


def write_work_unit_into_memory_runtime(runtime_root: str | Path, entry: WorkUnitDelta, *, source_path: str = "") -> dict[str, Any]:
    return write_structured_artifact_into_memory_runtime(
        runtime_root,
        artifact_type="work_unit",
        artifact_id=entry.work_unit_id,
        title=entry.title,
        payload=entry.to_dict(),
        source_system="omm_governance",
        source_path=source_path,
        metadata={"work_unit_id": entry.work_unit_id, "plan_id": entry.plan_id, "status": entry.status},
    )


def build_memory_fact_view(
    runtime_root: str | Path,
    *,
    query: str | None = None,
    limit: int = 5,
    date_text: str | None = None,
) -> dict[str, Any]:
    memory_root = default_memory_runtime_root(runtime_root)
    effective_date = date_text or datetime.now(tz=UTC).date().isoformat()
    facts = [_fact_delta_from_memory_record(item) for item in _read_memory_fact_records(memory_root)]
    effective_facts = [item for item in facts if _fact_is_effective(item, effective_date)]
    relevant = _relevant_facts(effective_facts, query=query, limit=limit)
    superseded = [item for item in facts if item.status == "superseded"]
    invalidated = [item for item in facts if item.status == "invalidated"]
    expired = [item for item in facts if item.status == "expired" or (item.status == "active" and item.valid_until and item.valid_until < effective_date)]
    return {
        "as_of": effective_date,
        "summary": {
            "fact_count": len(facts),
            "effective_fact_count": len(effective_facts),
            "superseded_fact_count": len(superseded),
            "invalidated_fact_count": len(invalidated),
            "expired_fact_count": len(expired),
        },
        "effective_facts": [_fact_delta_view(item) for item in relevant[:limit]],
        "superseded_facts": [_fact_delta_view(item) for item in superseded[:limit]],
        "invalidated_facts": [_fact_delta_view(item) for item in invalidated[:limit]],
        "expired_facts": [_fact_delta_view(item) for item in expired[:limit]],
    }


def build_memory_rule_review_view(
    runtime_root: str | Path,
    *,
    limit: int = 5,
    date_text: str | None = None,
) -> dict[str, Any]:
    memory_root = default_memory_runtime_root(runtime_root)
    effective_date = date_text or datetime.now(tz=UTC).date().isoformat()
    candidates = _read_memory_rule_candidates(memory_root)
    active_rules = [_rule_delta_from_memory_record(item) for item in _read_memory_rule_records(memory_root)]
    effective_active = [
        item
        for item in active_rules
        if item.status == "active"
        and (not item.valid_from or item.valid_from <= effective_date)
        and (not item.valid_until or item.valid_until >= effective_date)
    ]
    review_ready = [item for item in candidates if item.status == "candidate" and item.is_ready_for_promotion_review()]
    pending_confirmation = [item for item in review_ready if item.requires_confirmation]
    conflicting = [item for item in candidates if item.status == "candidate" and item.conflicts_with]
    superseded = [item for item in active_rules if item.status == "superseded"]
    expired = [item for item in active_rules if item.status == "expired" or (item.status == "active" and item.valid_until and item.valid_until < effective_date)]
    return {
        "as_of": effective_date,
        "summary": {
            "candidate_count": len(candidates),
            "review_ready_candidate_count": len(review_ready),
            "pending_confirmation_count": len(pending_confirmation),
            "conflicting_candidate_count": len(conflicting),
            "active_rule_count": len(active_rules),
            "effective_active_rule_count": len(effective_active),
            "superseded_active_rule_count": len(superseded),
            "expired_active_rule_count": len(expired),
        },
        "review_ready_candidates": [item.to_dict() for item in review_ready[:limit]],
        "pending_confirmation_candidates": [item.to_dict() for item in pending_confirmation[:limit]],
        "conflicting_candidates": [item.to_dict() for item in conflicting[:limit]],
        "effective_active_rules": [_constraint_rule_view(item) for item in effective_active[:limit]],
        "superseded_active_rules": [_constraint_rule_view(item) for item in superseded[:limit]],
        "expired_active_rules": [_constraint_rule_view(item) for item in expired[:limit]],
    }


def read_memory_session_manifest(runtime_root: str | Path, session_id: str) -> SessionManifestDelta | None:
    payload = _read_structured_artifact_payload(default_memory_runtime_root(runtime_root), "session_manifest", session_id)
    return SessionManifestDelta.from_dict(payload) if payload is not None else None


def build_memory_session_recovery_view(runtime_root: str | Path, session_id: str | None) -> dict[str, Any] | None:
    normalized = str(session_id or "").strip()
    if not normalized:
        return None
    manifest = read_memory_session_manifest(runtime_root, normalized)
    if manifest is None:
        return None
    request_scoped_approval_expired = manifest.backend_permission_mode == "default" and manifest.backend_mutation_approved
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
        "resume_ready": bool(manifest.current_goal or manifest.active_plan_id or manifest.active_work_unit_id or manifest.active_artifacts or manifest.transcript_path),
        "request_scoped_approval_expired": request_scoped_approval_expired,
        "approval_recovery_note": (
            "Previous backend mutation approval was request-scoped only and must be re-approved for this turn."
            if request_scoped_approval_expired
            else None
        ),
        "notes": notes,
    }


def read_memory_plan_record(runtime_root: str | Path, plan_id: str) -> TaskPlanDelta | None:
    payload = _read_structured_artifact_payload(default_memory_runtime_root(runtime_root), "task_plan", plan_id)
    return TaskPlanDelta.from_dict(payload) if payload is not None else None


def read_memory_work_unit_record(runtime_root: str | Path, work_unit_id: str) -> WorkUnitDelta | None:
    payload = _read_structured_artifact_payload(default_memory_runtime_root(runtime_root), "work_unit", work_unit_id)
    return WorkUnitDelta.from_dict(payload) if payload is not None else None


def read_memory_active_plan_records(runtime_root: str | Path) -> list[TaskPlanDelta]:
    records: list[TaskPlanDelta] = []
    for artifact in _read_memory_artifact_records(default_memory_runtime_root(runtime_root)):
        if artifact.artifact_type != "task_plan":
            continue
        payload = _structured_artifact_payload(artifact)
        if payload is None:
            continue
        try:
            plan = TaskPlanDelta.from_dict(payload)
        except Exception:
            continue
        records.append(plan)
    return records


def read_memory_relevant_active_plan_records(runtime_root: str | Path, *, query: str | None = None, limit: int = 2) -> list[TaskPlanDelta]:
    records = [item for item in read_memory_active_plan_records(runtime_root) if item.status == "active"]
    if not records:
        return []
    if not query:
        records.sort(key=lambda item: item.plan_id)
        return records[:limit]
    scored: list[tuple[float, str, TaskPlanDelta]] = []
    for item in records:
        score = _token_overlap(query, " ".join([item.title, item.goal, item.summary]))
        if score <= 0:
            continue
        scored.append((score, item.plan_id, item))
    scored.sort(key=lambda row: (-row[0], row[1]))
    return [item for _, _, item in scored[:limit]]


def read_memory_relevant_active_rule_records(
    runtime_root: str | Path,
    *,
    query: str | None = None,
    task_type: str | None = None,
    limit: int = 3,
    date_text: str | None = None,
) -> list[ConstraintRuleDelta]:
    effective_date = date_text or datetime.now(tz=UTC).date().isoformat()
    rules = [_rule_delta_from_memory_record(item) for item in _read_memory_rule_records(default_memory_runtime_root(runtime_root))]
    active = [
        item
        for item in rules
        if item.status == "active"
        and (not item.valid_from or item.valid_from <= effective_date)
        and (not item.valid_until or item.valid_until >= effective_date)
    ]
    normalized_query = _normalize_text(query)
    normalized_task_type = _normalize_text(task_type)
    scored: list[tuple[int, int, str, ConstraintRuleDelta]] = []
    for item in active:
        score = 0
        if not normalized_query:
            score = 1
        elif normalized_query and normalized_query in _normalize_text(item.statement + " " + item.summary + " " + item.details):
            score += 3
        elif _token_overlap(query, item.statement + " " + item.summary + " " + item.details) > 0:
            score += 1
        if normalized_task_type and normalized_task_type in {_normalize_text(value) for value in item.task_types}:
            score += 2
        if score <= 0:
            continue
        scored.append((score, _strength_rank(item.strength), item.rule_id, item))
    scored.sort(key=lambda row: (-row[0], -row[1], row[2]))
    return [item for _, _, _, item in scored[:limit]]


def _read_jsonl_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            payload = json.loads(line)
            if isinstance(payload, dict):
                rows.append(payload)
    return rows


def _read_memory_fact_records(memory_root: Path) -> list[FactRecord]:
    return [FactRecord.from_dict(item) for item in _read_jsonl_rows(FileBackedPaths.from_root(memory_root).facts_path)]


def _read_memory_rule_records(memory_root: Path) -> list[RuleRecord]:
    return [RuleRecord.from_dict(item) for item in _read_jsonl_rows(FileBackedPaths.from_root(memory_root).rules_path)]


def _read_memory_artifact_records(memory_root: Path) -> list[ArtifactRecord]:
    return [ArtifactRecord.from_dict(item) for item in _read_jsonl_rows(FileBackedPaths.from_root(memory_root).artifacts_path)]


def _read_memory_rule_candidates(memory_root: Path) -> list[RuleCandidateDelta]:
    records: list[RuleCandidateDelta] = []
    for artifact in _read_memory_artifact_records(memory_root):
        if artifact.artifact_type != "rule_candidate":
            continue
        payload = _structured_artifact_payload(artifact)
        if payload is None:
            continue
        try:
            records.append(RuleCandidateDelta.from_dict(payload))
        except Exception:
            continue
    return records


def _read_structured_artifact_payload(memory_root: Path, artifact_type: str, artifact_id: str) -> dict[str, Any] | None:
    for artifact in _read_memory_artifact_records(memory_root):
        if artifact.artifact_type != artifact_type or artifact.artifact_id != artifact_id:
            continue
        return _structured_artifact_payload(artifact)
    return None


def _structured_artifact_payload(artifact: ArtifactRecord) -> dict[str, Any] | None:
    try:
        payload = json.loads(artifact.body)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _fact_delta_from_memory_record(record: FactRecord) -> FactRecordDelta:
    metadata = dict(record.metadata)
    return FactRecordDelta(
        fact_id=record.fact_id,
        statement=record.statement,
        scope=record.scope if record.scope in {"user", "durable"} else "durable",
        status=record.status,
        summary=str(metadata.get("summary", "")).strip(),
        details=str(metadata.get("details", "")).strip(),
        source_refs=[str(item).strip() for item in metadata.get("source_refs", []) if str(item).strip()],
        evidence=[str(item).strip() for item in metadata.get("evidence", []) if str(item).strip()],
        evidence_score=int(metadata.get("evidence_score", 1) or 1),
        observation_count=int(metadata.get("observation_count", 1) or 1),
        supersedes=list(record.supersedes),
        invalidates=list(record.invalidates),
        superseded_by=str(metadata.get("superseded_by", "")).strip(),
        invalidated_by=str(metadata.get("invalidated_by", "")).strip(),
        valid_from=str(metadata.get("valid_from", "")).strip(),
        valid_until=str(metadata.get("valid_until", "")).strip(),
    )


def _rule_delta_from_memory_record(record: RuleRecord) -> ConstraintRuleDelta:
    metadata = dict(record.metadata)
    return ConstraintRuleDelta(
        rule_id=record.rule_id,
        statement=record.statement,
        rule_type=str(metadata.get("rule_type", "governance_rule")).strip() or "governance_rule",
        scope=str(metadata.get("scope", "global")).strip() or "global",
        strength=str(metadata.get("strength", "default")).strip() or "default",
        enforcement_mode=record.enforcement_mode,
        status=record.status,
        summary=str(metadata.get("summary", "")).strip(),
        details=str(metadata.get("details", "")).strip(),
        trigger_patterns=[str(item).strip() for item in metadata.get("trigger_patterns", []) if str(item).strip()],
        source_refs=[str(item).strip() for item in metadata.get("source_refs", []) if str(item).strip()],
        evidence=[str(item).strip() for item in metadata.get("evidence", []) if str(item).strip()],
        evidence_score=int(metadata.get("evidence_score", 1) or 1),
        observation_count=int(metadata.get("observation_count", 1) or 1),
        conflicts_with=[str(item).strip() for item in metadata.get("conflicts_with", []) if str(item).strip()],
        supersedes=[str(item).strip() for item in metadata.get("supersedes", []) if str(item).strip()],
        valid_from=str(metadata.get("valid_from", "")).strip(),
        valid_until=str(metadata.get("valid_until", "")).strip(),
        project=str(metadata.get("project", "")).strip(),
        plan_id=str(metadata.get("plan_id", "")).strip(),
        task_types=[str(item).strip() for item in metadata.get("task_types", []) if str(item).strip()],
    )


def _fact_delta_view(record: FactRecordDelta) -> dict[str, Any]:
    return record.to_dict()


def _constraint_rule_view(record: ConstraintRuleDelta) -> dict[str, Any]:
    return record.to_dict()


def _fact_is_effective(record: FactRecordDelta, effective_date: str) -> bool:
    if record.status != "active":
        return False
    if record.valid_from and record.valid_from > effective_date:
        return False
    if record.valid_until and record.valid_until < effective_date:
        return False
    return True


def _relevant_facts(records: list[FactRecordDelta], *, query: str | None, limit: int) -> list[FactRecordDelta]:
    if not query:
        prioritized = sorted(records, key=lambda item: (item.scope != "user", item.fact_id))
        return prioritized[:limit]
    scored: list[tuple[float, str, FactRecordDelta]] = []
    for item in records:
        score = _token_overlap(query, " ".join([item.statement, item.summary, item.details]))
        if score <= 0:
            continue
        scored.append((score, item.fact_id, item))
    scored.sort(key=lambda row: (-row[0], row[1]))
    return [item for _, _, item in scored[:limit]]


def _normalize_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip()).casefold()


def _token_overlap(query: str | None, candidate: str) -> float:
    query_tokens = {token for token in re.findall(r"[a-z0-9]+", _normalize_text(query)) if len(token) > 1}
    if not query_tokens:
        return 0.0
    candidate_tokens = {token for token in re.findall(r"[a-z0-9]+", _normalize_text(candidate)) if len(token) > 1}
    if not candidate_tokens:
        return 0.0
    return len(query_tokens & candidate_tokens) / len(query_tokens)


def _strength_rank(value: str) -> int:
    return {"hard": 4, "strong": 3, "default": 2, "soft": 1}.get(str(value).strip(), 0)


def _should_skip_path(path: Path, source_root: Path, target_root: Path) -> bool:
    relative = path.relative_to(source_root).as_posix()
    if relative.startswith(target_root.relative_to(source_root).as_posix() + "/") if target_root.is_relative_to(source_root) else False:
        return True
    if relative.startswith("tools/"):
        return True
    if path.name in {"ENTRY_TEMPLATE.md"}:
        return True
    return False


@dataclass(slots=True)
class LegacyRuntimeMigrationReport:
    source_root: str
    target_root: str
    migrated_at: str = field(default_factory=_utc_now)
    artifact_count: int = 0
    fact_count: int = 0
    rule_count: int = 0
    turn_count: int = 0
    skipped_file_count: int = 0
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def migrate_runtime_data(source_root: str | Path, target_root: str | Path | None = None) -> LegacyRuntimeMigrationReport:
    source_root_path = Path(source_root).expanduser()
    if target_root is None:
        target_root_path = default_memory_runtime_root(source_root_path)
    else:
        target_root_path = Path(target_root).expanduser()

    facade = build_file_backed_memory(target_root_path)
    report = LegacyRuntimeMigrationReport(
        source_root=str(source_root_path),
        target_root=str(target_root_path),
    )

    processed: set[Path] = set()
    for path in sorted(source_root_path.rglob("*")):
        if not path.is_file():
            continue
        if _should_skip_path(path, source_root_path, target_root_path):
            report.skipped_file_count += 1
            continue
        if path.suffix not in {".md", ".json", ".jsonl"}:
            report.skipped_file_count += 1
            continue

        _migrate_transcript_file(facade, path=path, source_root=source_root_path, report=report)
        _write_artifact_for_file(facade, path=path, source_root=source_root_path, report=report)
        _migrate_markdown_facts_and_rules(facade, path=path, source_root=source_root_path, report=report)
        _migrate_structured_fact_rule_files(facade, path=path, source_root=source_root_path, report=report)
        processed.add(path)

    manifest_path = FileBackedPaths.from_root(target_root_path).state_dir / "legacy_runtime_migration.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report
