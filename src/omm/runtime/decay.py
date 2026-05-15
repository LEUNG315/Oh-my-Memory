from __future__ import annotations

from datetime import date, datetime

from omm.audit import AuditWriter
from omm.contracts import DecayReviewItem, DecayRunResult, OperationWarning

from .factory import build_governance_reader, build_runtime_paths
from .settings import OmmSettings

_RECENT_KEEP_DAYS = 7
_REVIEW_KEEP_DAYS = 30


def run_decay(
    settings: OmmSettings,
    *,
    date_text: str,
    apply: bool = False,
    limit: int = 20,
) -> DecayRunResult:
    review_date = _validate_date_text(date_text)
    bounded_limit = max(limit, 0)
    paths = build_runtime_paths(settings)
    reader = build_governance_reader(settings)
    source_dates = reader.read_weekly_summary_source_dates()
    files = sorted(
        path
        for path in paths.memory_dir.glob("*.md")
        if path.name != "ENTRY_TEMPLATE.md"
    )
    if bounded_limit:
        files = files[:bounded_limit]
    else:
        files = []

    items = [
        _build_daily_memory_review_item(
            path=path,
            review_date=review_date,
            source_dates=source_dates,
        )
        for path in files
    ]
    errors: list[str] = []
    warnings: list[OperationWarning] = []

    if apply:
        for item in items:
            if item.recommended_action != "archive":
                continue
            source_path = Path(item.path)
            archive_path = paths.memory_archive_dir / source_path.name
            if archive_path.exists():
                item.applied_action = "skipped"
                item.reason_codes.append("archive_target_exists")
                warnings.append(
                    OperationWarning(
                        code="archive_target_exists",
                        message=f"Archive target already exists for {item.entry_id}.",
                        metadata={
                            "source_path": str(source_path),
                            "archive_path": str(archive_path),
                        },
                    )
                )
                continue
            try:
                archive_path.parent.mkdir(parents=True, exist_ok=True)
                source_path.rename(archive_path)
                item.applied_action = "archived"
                item.archive_path = str(archive_path)
                AuditWriter(paths).append_decay_audit(
                    date_text=review_date.isoformat(),
                    item=item,
                )
            except OSError as exc:
                item.applied_action = "skipped"
                item.reason_codes.append("archive_failed")
                errors.append(f"Failed to archive {item.entry_id}: {exc}")

    archived_count = len([item for item in items if item.applied_action == "archived"])
    archive_candidate_count = len([item for item in items if item.recommended_action == "archive"])
    return DecayRunResult(
        date_text=review_date.isoformat(),
        apply=apply,
        archive_root=str(paths.memory_archive_dir),
        audit_log_path=str(paths.memory_decay_audit_path),
        items=items,
        summary={
            "inspected_file_count": len(items),
            "recent_window_count": len([item for item in items if item.retention_bucket == "recent_window"]),
            "review_window_count": len([item for item in items if item.retention_bucket == "review_window"]),
            "past_decay_threshold_count": len([item for item in items if item.retention_bucket == "past_decay_threshold"]),
            "archive_candidate_count": archive_candidate_count,
            "archived_count": archived_count,
            "distilled_candidate_count": len([item for item in items if item.distilled]),
        },
        warnings=warnings,
        errors=errors,
    )


def _build_daily_memory_review_item(
    *,
    path: Path,
    review_date: date,
    source_dates: set[str],
) -> DecayReviewItem:
    entry_id = path.stem
    entry_date = datetime.strptime(entry_id, "%Y-%m-%d").date()
    age_days = max((review_date - entry_date).days, 0)
    if age_days <= _RECENT_KEEP_DAYS:
        return DecayReviewItem(
            layer="daily_memory",
            entry_id=entry_id,
            path=str(path),
            age_days=age_days,
            retention_bucket="recent_window",
            recommended_action="keep",
            distilled=entry_id in source_dates,
            provenance_preserved=entry_id in source_dates,
            reason_codes=["age_within_recent_window"],
        )
    if age_days <= _REVIEW_KEEP_DAYS:
        return DecayReviewItem(
            layer="daily_memory",
            entry_id=entry_id,
            path=str(path),
            age_days=age_days,
            retention_bucket="review_window",
            recommended_action="keep",
            distilled=entry_id in source_dates,
            provenance_preserved=entry_id in source_dates,
            reason_codes=["within_review_window"],
        )
    distilled = entry_id in source_dates
    reason_codes = ["past_decay_threshold"]
    if distilled:
        reason_codes.extend(["weekly_distillation_present", "archive_not_delete"])
    else:
        reason_codes.append("weekly_distillation_missing")
    return DecayReviewItem(
        layer="daily_memory",
        entry_id=entry_id,
        path=str(path),
        age_days=age_days,
        retention_bucket="past_decay_threshold",
        recommended_action="archive" if distilled else "keep",
        distilled=distilled,
        provenance_preserved=distilled,
        reason_codes=reason_codes,
    )
def _validate_date_text(value: str) -> date:
    normalized = value.strip()
    return datetime.strptime(normalized, "%Y-%m-%d").date()
