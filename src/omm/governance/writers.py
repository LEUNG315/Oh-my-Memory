from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

from omm.contracts import (
    ClarificationEntryDelta,
    ConstraintRuleDelta,
    DailyEntryDelta,
    FactRecordDelta,
    KnowledgeEntryDelta,
    PreferenceCandidateDelta,
    ProjectSummaryDelta,
    RuleCandidateDelta,
    SessionManifestDelta,
    TaskPlanDelta,
    TranscriptEntryDelta,
    UserLogDelta,
    WeeklySummaryDelta,
    WorkUnitDelta,
)
from omm.audit import AuditWriter

from .formatters import (
    format_clarification_entry,
    format_daily_entry,
    format_knowledge_entry,
    format_project_summary,
    format_task_plan,
    format_weekly_summary,
    format_work_unit,
)
from .paths import RuntimePaths
from .validation import (
    deep_merge_state,
    normalize_markdown_value,
    normalize_project_name,
    validate_date_text,
    validate_time_text,
    validate_week_text,
)
from omm.memory.runtime_data import (
    write_artifact_into_memory_runtime,
    write_fact_delta_into_memory_runtime,
    write_rule_candidate_into_memory_runtime,
    write_rule_delta_into_memory_runtime,
    write_structured_artifact_into_memory_runtime,
    write_task_plan_into_memory_runtime,
    write_work_unit_into_memory_runtime,
)


class GovernanceWriter:
    def __init__(self, paths: RuntimePaths) -> None:
        self.paths = paths
        self.audit_writer = AuditWriter(paths)

    def patch_state(self, patch: Mapping[str, Any]) -> Path:
        current: dict[str, Any]
        if self.paths.state_path.exists():
            current = json.loads(self.paths.state_path.read_text(encoding="utf-8"))
        else:
            current = {}
        merged = deep_merge_state(current, patch)
        self.paths.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.paths.state_path.write_text(
            json.dumps(merged, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return self.paths.state_path

    def append_daily_entry(self, entry: DailyEntryDelta, *, date_text: str, time_text: str) -> Path:
        validated_date = validate_date_text(date_text)
        validated_time = validate_time_text(time_text)
        target = self.paths.daily_memory_path(validated_date)
        rendered = format_daily_entry(entry, time_text=validated_time)
        self._append_markdown_block(target, rendered, add_header=False, header_text="")
        self._mirror_memory_artifact(
            lambda: write_artifact_into_memory_runtime(
                self.paths.root,
                artifact_type="daily_entry",
                artifact_id=f"{validated_date}-{validated_time}-daily",
                title=f"{validated_date} {validated_time}",
                body=rendered,
                source_system="omm_governance",
                source_path=str(target),
                metadata={"date_text": validated_date, "time_text": validated_time},
            )
        )
        return target

    def append_user_log(self, entry: UserLogDelta, *, date_text: str, time_text: str) -> Path:
        validated_date = validate_date_text(date_text)
        validated_time = validate_time_text(time_text)
        return self.audit_writer.append_user_log(entry, date_text=validated_date, time_text=validated_time)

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
        return self.audit_writer.append_transcript_entry(
            entry,
            date_text=validated_date,
            time_text=validated_time,
            request_id=request_id,
            session_id=session_id,
            user_id=user_id,
            user_log_entry=user_log_entry,
        )

    def upsert_session_manifest(self, entry: SessionManifestDelta) -> Path:
        return self.audit_writer.upsert_session_manifest(entry)

    def upsert_clarification_entry(self, entry: ClarificationEntryDelta) -> list[Path]:
        json_path = self.paths.clarification_json_path(entry.entry_id)
        markdown_path = self.paths.clarification_markdown_path(entry.entry_id)
        self._write_json(json_path, entry.to_dict())
        self._write_managed_markdown(markdown_path, format_clarification_entry(entry))
        self._mirror_memory_artifact(
            lambda: write_structured_artifact_into_memory_runtime(
                self.paths.root,
                artifact_type="clarification",
                artifact_id=entry.entry_id,
                title=entry.query,
                payload=entry.to_dict(),
                source_system="omm_governance",
                source_path=str(json_path),
                metadata={"entry_id": entry.entry_id, "mode": entry.mode, "status": entry.status},
            )
        )
        return [json_path, markdown_path]

    def upsert_task_plan(self, entry: TaskPlanDelta) -> list[Path]:
        json_path = self.paths.plan_json_path(entry.plan_id)
        markdown_path = self.paths.plan_markdown_path(entry.plan_id)
        self._write_json(json_path, entry.to_dict())
        self._write_managed_markdown(markdown_path, format_task_plan(entry))
        self._mirror_memory_artifact(lambda: write_task_plan_into_memory_runtime(self.paths.root, entry, source_path=str(json_path)))
        changed_paths = [json_path, markdown_path]
        for work_unit in entry.work_units:
            changed_paths.extend(self.upsert_work_unit(work_unit))
        return self._unique_paths(changed_paths)

    def upsert_work_unit(self, entry: WorkUnitDelta) -> list[Path]:
        json_path = self.paths.work_unit_json_path(entry.work_unit_id)
        markdown_path = self.paths.work_unit_markdown_path(entry.work_unit_id)
        self._write_json(json_path, entry.to_dict())
        self._write_managed_markdown(markdown_path, format_work_unit(entry))
        self._mirror_memory_artifact(lambda: write_work_unit_into_memory_runtime(self.paths.root, entry, source_path=str(json_path)))
        changed_paths: list[Path] = [json_path, markdown_path]
        if entry.plan_id:
            plan_json_path = self.paths.plan_json_path(entry.plan_id)
            if plan_json_path.exists():
                payload = json.loads(plan_json_path.read_text(encoding="utf-8"))
                if isinstance(payload, dict):
                    work_units = payload.get("work_units")
                    if not isinstance(work_units, list):
                        work_units = []
                    updated = False
                    new_payload: list[dict[str, Any]] = []
                    for item in work_units:
                        if not isinstance(item, Mapping):
                            continue
                        if str(item.get("work_unit_id", "")) == entry.work_unit_id:
                            new_payload.append(entry.to_dict())
                            updated = True
                        else:
                            new_payload.append(dict(item))
                    if not updated:
                        new_payload.append(entry.to_dict())
                    payload["work_units"] = new_payload
                    if not payload.get("current_work_unit_id") and entry.status in {"pending", "in_progress"}:
                        payload["current_work_unit_id"] = entry.work_unit_id
                    self._write_json(plan_json_path, payload)
                    plan_entry = TaskPlanDelta.from_dict(payload)
                    plan_markdown_path = self.paths.plan_markdown_path(entry.plan_id)
                    self._write_managed_markdown(plan_markdown_path, format_task_plan(plan_entry))
                    changed_paths.extend([plan_json_path, plan_markdown_path])
        return self._unique_paths(changed_paths)

    def upsert_academic_knowledge_entry(self, entry: KnowledgeEntryDelta) -> list[Path]:
        changed_paths = self._upsert_knowledge_entry(
            entry,
            target=self.paths.knowledge_academic_path(entry.entry_id),
            section_header="## Academic Knowledge",
            index_line=f"- [{normalize_markdown_value(entry.title)}](academic/{entry.entry_id}.md)",
            heading="Academic Knowledge",
            intro="Managed by `oh-my-memory` as a reusable academic knowledge note.",
        )
        self._mirror_memory_artifact(
            lambda: write_structured_artifact_into_memory_runtime(
                self.paths.root,
                artifact_type="academic",
                artifact_id=entry.entry_id,
                title=entry.title,
                payload=entry.to_dict(),
                source_system="omm_governance",
                source_path=str(self.paths.knowledge_academic_path(entry.entry_id)),
                metadata={"entry_id": entry.entry_id, "confidence": entry.confidence},
            )
        )
        return changed_paths

    def upsert_experience_entry(self, entry: KnowledgeEntryDelta) -> list[Path]:
        changed_paths = self._upsert_knowledge_entry(
            entry,
            target=self.paths.knowledge_experience_path(entry.entry_id),
            section_header="## Experience Knowledge",
            index_line=f"- [{normalize_markdown_value(entry.title)}](experience/{entry.entry_id}.md)",
            heading="Experience Note",
            intro="Managed by `oh-my-memory` as an anti-pitfall or success-pattern note.",
        )
        self._mirror_memory_artifact(
            lambda: write_structured_artifact_into_memory_runtime(
                self.paths.root,
                artifact_type="experience",
                artifact_id=entry.entry_id,
                title=entry.title,
                payload=entry.to_dict(),
                source_system="omm_governance",
                source_path=str(self.paths.knowledge_experience_path(entry.entry_id)),
                metadata={"entry_id": entry.entry_id, "confidence": entry.confidence},
            )
        )
        return changed_paths

    def upsert_preference_candidate(self, entry: PreferenceCandidateDelta) -> Path:
        target = self.paths.preference_candidate_path(entry.candidate_id)
        self._write_json(target, entry.to_dict())
        self._mirror_memory_artifact(
            lambda: write_structured_artifact_into_memory_runtime(
                self.paths.root,
                artifact_type="preference_candidate",
                artifact_id=entry.candidate_id,
                title=entry.fact,
                payload=entry.to_dict(),
                source_system="omm_governance",
                source_path=str(target),
                metadata={"candidate_id": entry.candidate_id, "status": entry.status},
            )
        )
        return target

    def upsert_rule_candidate(self, entry: RuleCandidateDelta) -> Path:
        target = self.paths.rule_candidate_path(entry.rule_id)
        self._write_json(target, entry.to_dict())
        self._mirror_memory_artifact(lambda: write_rule_candidate_into_memory_runtime(self.paths.root, entry, source_path=str(target)))
        return target

    def upsert_fact_record(self, entry: FactRecordDelta) -> list[Path]:
        target = self.paths.fact_path(entry.fact_id)
        self._write_json(target, entry.to_dict())
        self._mirror_memory_artifact(lambda: write_fact_delta_into_memory_runtime(self.paths.root, entry, source_path=str(target)))
        changed_paths: list[Path] = [target]
        if entry.status == "active":
            changed_paths.extend(
                self._apply_fact_closures(
                    source_fact_id=entry.fact_id,
                    referenced_fact_ids=entry.supersedes,
                    closure_status="superseded",
                    relation_field="superseded_by",
                    valid_until=entry.valid_from,
                )
            )
            changed_paths.extend(
                self._apply_fact_closures(
                    source_fact_id=entry.fact_id,
                    referenced_fact_ids=entry.invalidates,
                    closure_status="invalidated",
                    relation_field="invalidated_by",
                    valid_until=entry.valid_from,
                )
            )
        return self._unique_paths(changed_paths)

    def upsert_active_rule(self, entry: ConstraintRuleDelta) -> Path:
        target = self.paths.active_rule_path(entry.rule_id)
        self._write_json(target, entry.to_dict())
        self._mirror_memory_artifact(lambda: write_rule_delta_into_memory_runtime(self.paths.root, entry, source_path=str(target)))
        return target

    def upsert_weekly_summary(self, entry: WeeklySummaryDelta) -> Path:
        validated_week = validate_week_text(entry.week)
        target = self.paths.weekly_summary_path(validated_week)
        rendered = format_weekly_summary(entry)
        self._write_managed_markdown(target, rendered)
        self._mirror_memory_artifact(
            lambda: write_structured_artifact_into_memory_runtime(
                self.paths.root,
                artifact_type="weekly_summary",
                artifact_id=validated_week,
                title=validated_week,
                payload=entry.to_dict(),
                source_system="omm_governance",
                source_path=str(target),
                metadata={"week": validated_week},
            )
        )
        return target

    def upsert_project_summary(self, entry: ProjectSummaryDelta) -> Path:
        project_name = normalize_project_name(entry.project)
        target = self.paths.project_summary_path(self._slugify(project_name))
        rendered = format_project_summary(entry)
        self._write_managed_markdown(target, rendered)
        self._mirror_memory_artifact(
            lambda: write_structured_artifact_into_memory_runtime(
                self.paths.root,
                artifact_type="project_summary",
                artifact_id=self._slugify(project_name),
                title=project_name,
                payload=entry.to_dict(),
                source_system="omm_governance",
                source_path=str(target),
                metadata={"project": project_name},
            )
        )
        return target

    def append_user_facts(self, facts: list[str]) -> Path | None:
        unique_facts = self._new_unique_fragments(self.paths.user_path, facts)
        if not unique_facts:
            return None
        self._upsert_bullet_section(
            self.paths.user_path,
            title_header="# USER",
            section_header="## Promoted User Facts",
            items=unique_facts,
        )
        return self.paths.user_path

    def append_durable_facts(self, facts: list[str]) -> Path | None:
        unique_facts = self._new_unique_fragments(self.paths.memory_path, facts)
        if not unique_facts:
            return None
        self._upsert_bullet_section(
            self.paths.memory_path,
            title_header="# MEMORY",
            section_header="## Promoted Durable Facts",
            items=unique_facts,
        )
        return self.paths.memory_path

    def promote_skill_candidates(self, candidates: list[str]) -> list[Path]:
        promoted_paths: list[Path] = []
        if not candidates:
            return promoted_paths
        self.paths.skills_dir.mkdir(parents=True, exist_ok=True)
        self._ensure_skills_index_exists()
        index_lines: list[str] = []
        for candidate in self._dedupe_fragments(candidates):
            title = normalize_markdown_value(candidate)
            slug = self._slugify(title)
            skill_path = self.paths.skills_dir / f"{slug}.md"
            if not skill_path.exists():
                skill_path.write_text(self._render_skill_candidate_file(title), encoding="utf-8")
                promoted_paths.append(skill_path)
            elif self._normalized_text(title) not in self._normalized_text(skill_path.read_text(encoding="utf-8")):
                skill_path.write_text(self._render_skill_candidate_file(title), encoding="utf-8")
                promoted_paths.append(skill_path)
            index_lines.append(f"- [{title}]({skill_path.name})")
        if self._upsert_section_lines(
            self.paths.skills_index_path,
            title_header="# Skills Index",
            section_header="## Active Skills",
            lines=index_lines,
        ):
            promoted_paths.append(self.paths.skills_index_path)
        return promoted_paths

    def _write_managed_markdown(self, path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if content.endswith("\n") else content + "\n", encoding="utf-8")


    def _apply_fact_closures(
        self,
        *,
        source_fact_id: str,
        referenced_fact_ids: list[str],
        closure_status: str,
        relation_field: str,
        valid_until: str,
    ) -> list[Path]:
        changed_paths: list[Path] = []
        for fact_id in referenced_fact_ids:
            target = self.paths.fact_path(fact_id)
            if not target.exists():
                continue
            try:
                payload = json.loads(target.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, Mapping):
                continue
            try:
                record = FactRecordDelta.from_dict(payload)
            except (TypeError, ValueError):
                continue
            if record.status != "active":
                continue
            relation_value = str(payload.get(relation_field, "")).strip()
            if relation_value and relation_value != source_fact_id:
                continue
            payload["status"] = closure_status
            payload[relation_field] = source_fact_id
            if valid_until and not str(payload.get("valid_until", "")).strip():
                payload["valid_until"] = valid_until
            self._write_json(target, payload)
            changed_paths.append(target)
        return changed_paths

    def _write_json(self, path: Path, payload: Mapping[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(dict(payload), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def _append_markdown_block(self, path: Path, block: str, *, add_header: bool, header_text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(header_text if add_header else "", encoding="utf-8")
        existing = path.read_text(encoding="utf-8")
        prefix = "\n\n" if existing.rstrip() else ""
        with path.open("a", encoding="utf-8") as handle:
            handle.write(prefix + block.rstrip() + "\n")

    def _upsert_bullet_section(
        self,
        path: Path,
        *,
        title_header: str,
        section_header: str,
        items: list[str],
    ) -> bool:
        bullet_lines = [f"- {normalize_markdown_value(item)}" for item in self._dedupe_fragments(items)]
        return self._upsert_section_lines(
            path,
            title_header=title_header,
            section_header=section_header,
            lines=bullet_lines,
        )

    def _upsert_section_lines(
        self,
        path: Path,
        *,
        title_header: str,
        section_header: str,
        lines: list[str],
    ) -> bool:
        path.parent.mkdir(parents=True, exist_ok=True)
        existing_text = path.read_text(encoding="utf-8") if path.exists() else f"{title_header}\n"
        normalized_existing = self._normalized_text(existing_text)
        new_lines = [line for line in lines if self._normalized_text(line) not in normalized_existing]
        if not new_lines:
            if not path.exists():
                path.write_text(existing_text if existing_text.endswith("\n") else existing_text + "\n", encoding="utf-8")
            return False

        existing_lines = existing_text.splitlines()
        if not existing_lines:
            existing_lines = [title_header]
        section_index = self._find_line_index(existing_lines, section_header)
        if section_index == -1:
            updated = existing_text.rstrip()
            if updated:
                updated += "\n\n"
            updated += section_header + "\n\n" + "\n".join(new_lines) + "\n"
            path.write_text(updated, encoding="utf-8")
            return True

        insert_at = self._section_end_index(existing_lines, section_index)
        insert_lines = list(new_lines)
        updated_lines = list(existing_lines[:insert_at]) + insert_lines + list(existing_lines[insert_at:])
        path.write_text("\n".join(updated_lines).rstrip() + "\n", encoding="utf-8")
        return True

    def _ensure_skills_index_exists(self) -> None:
        if self.paths.skills_index_path.exists():
            return
        self.paths.skills_index_path.parent.mkdir(parents=True, exist_ok=True)
        self.paths.skills_index_path.write_text(
            "\n".join(
                [
                    "# Skills Index",
                    "",
                    "This directory stores reusable procedural memory.",
                    "",
                    "## Active Skills",
                    "",
                ]
            ),
            encoding="utf-8",
        )

    def _ensure_knowledge_index_exists(self) -> None:
        if self.paths.knowledge_index_path.exists():
            return
        self.paths.knowledge_index_path.parent.mkdir(parents=True, exist_ok=True)
        self.paths.knowledge_index_path.write_text(
            "\n".join(
                [
                    "# Knowledge Index",
                    "",
                    "This directory stores reusable academic and experience notes promoted by `oh-my-memory`.",
                    "",
                    "## Academic Knowledge",
                    "",
                    "## Experience Knowledge",
                    "",
                    "## Active Rules",
                    "",
                    "## Rule Candidates",
                    "",
                ]
            ),
            encoding="utf-8",
        )

    def _render_skill_candidate_file(self, title: str) -> str:
        return "\n".join(
            [
                f"# {title}",
                "",
                "Promoted from `governance.skill_candidates`.",
                "",
                f"Candidate: {title}",
                "",
                "Expand this file into a reusable procedure before relying on it as a stable skill.",
                "",
            ]
        )

    def _upsert_knowledge_entry(
        self,
        entry: KnowledgeEntryDelta,
        *,
        target: Path,
        section_header: str,
        index_line: str,
        heading: str,
        intro: str,
    ) -> list[Path]:
        self._write_managed_markdown(
            target,
            format_knowledge_entry(entry, heading=heading, intro=intro),
        )
        self._ensure_knowledge_index_exists()
        changed_paths = [target]
        if self._upsert_section_lines(
            self.paths.knowledge_index_path,
            title_header="# Knowledge Index",
            section_header=section_header,
            lines=[index_line],
        ):
            changed_paths.append(self.paths.knowledge_index_path)
        return changed_paths

    def _new_unique_fragments(self, path: Path, fragments: list[str]) -> list[str]:
        existing_text = path.read_text(encoding="utf-8") if path.exists() else ""
        normalized_existing = self._normalized_text(existing_text)
        unique: list[str] = []
        seen: set[str] = set()
        for fragment in fragments:
            normalized_fragment = self._normalized_text(fragment)
            if not normalized_fragment or normalized_fragment in seen or normalized_fragment in normalized_existing:
                continue
            seen.add(normalized_fragment)
            unique.append(fragment.strip())
        return unique

    def _mirror_memory_artifact(self, writer_call) -> None:
        try:
            writer_call()
        except Exception:
            pass

    def _dedupe_fragments(self, fragments: list[str]) -> list[str]:
        deduped: list[str] = []
        seen: set[str] = set()
        for fragment in fragments:
            normalized = self._normalized_text(fragment)
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            deduped.append(fragment.strip())
        return deduped

    def _normalized_text(self, value: str) -> str:
        return " ".join(value.split()).strip().casefold()

    def _slugify(self, value: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
        return slug or "skill-candidate"

    def _unique_paths(self, paths: list[Path]) -> list[Path]:
        unique: list[Path] = []
        seen: set[str] = set()
        for path in paths:
            key = str(path)
            if key in seen:
                continue
            seen.add(key)
            unique.append(path)
        return unique

    def _find_line_index(self, lines: list[str], target: str) -> int:
        for index, line in enumerate(lines):
            if line.strip() == target:
                return index
        return -1

    def _section_end_index(self, lines: list[str], section_index: int) -> int:
        for index in range(section_index + 1, len(lines)):
            stripped = lines[index].strip()
            if stripped.startswith("#") and stripped != lines[section_index].strip():
                return index
        return len(lines)
