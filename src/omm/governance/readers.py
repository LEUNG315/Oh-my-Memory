from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from omm.contracts import (
    ConstraintRuleDelta,
    FactRecordDelta,
    GovernanceSnapshot,
    PreferenceCandidateDelta,
    RuleCandidateDelta,
    SessionManifestDelta,
    TaskPlanDelta,
    WorkUnitDelta,
)

from omm.audit import AuditReader
from omm.runtime.agent.skills import load_runtime_skills

from .paths import RuntimePaths


class GovernanceReader:
    def __init__(self, paths: RuntimePaths) -> None:
        self.paths = paths
        self.audit_reader = AuditReader(paths)

    def read_text(self, path: Path) -> str:
        if not path.exists():
            return ""
        return path.read_text(encoding="utf-8").strip()

    def read_state(self) -> dict[str, Any]:
        if not self.paths.state_path.exists():
            return {}
        return json.loads(self.paths.state_path.read_text(encoding="utf-8"))

    def read_soul_excerpt(self) -> str:
        return self.read_text(self.paths.soul_path)

    def read_user_excerpt(self) -> str:
        return self.read_text(self.paths.user_path)

    def read_plan_record(self, plan_id: str) -> TaskPlanDelta | None:
        path = self.paths.plan_json_path(plan_id)
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
        if not isinstance(payload, dict):
            return None
        try:
            return TaskPlanDelta.from_dict(payload)
        except (TypeError, ValueError):
            return None

    def read_active_plan_records(self, *, limit: int | None = None) -> list[TaskPlanDelta]:
        if not self.paths.planning_active_dir.exists():
            return []
        files = sorted(self.paths.planning_active_dir.glob("*.json"))
        records: list[TaskPlanDelta] = []
        for path in files:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            try:
                records.append(TaskPlanDelta.from_dict(payload))
            except (TypeError, ValueError):
                continue
            if limit is not None and len(records) >= limit:
                break
        return records

    def read_work_unit_record(self, work_unit_id: str) -> WorkUnitDelta | None:
        path = self.paths.work_unit_json_path(work_unit_id)
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
        if not isinstance(payload, dict):
            return None
        try:
            return WorkUnitDelta.from_dict(payload)
        except (TypeError, ValueError):
            return None

    def read_session_manifest(self, session_id: str) -> SessionManifestDelta | None:
        return self.audit_reader.read_session_manifest(session_id)

    def build_session_recovery_view(self, session_id: str | None) -> dict[str, Any] | None:
        return self.audit_reader.build_session_recovery_view(session_id)

    def read_durable_memory_fragments(self, *, limit: int = 3) -> list[str]:
        return self._extract_fragments(self.read_text(self.paths.memory_path), limit=limit)

    def read_skill_fragments(self, *, limit: int = 2) -> list[str]:
        registry = load_runtime_skills(self.paths.root)
        fragments = [
            f"{skill.name}: {skill.summary}".strip(": ")
            for skill in registry.skills
            if skill.name or skill.summary
        ]
        return fragments[:limit]

    def read_recent_daily_entries(self, *, limit: int = 2) -> list[str]:
        files = sorted(
            [path for path in self.paths.memory_dir.glob("*.md") if path.name != "ENTRY_TEMPLATE.md"],
            reverse=True,
        )
        entries: list[str] = []
        for path in files:
            text = self.read_text(path)
            if not text:
                continue
            entries = self._split_daily_entries(text) + entries
            if len(entries) >= limit:
                return entries[-limit:]
        return entries[-limit:]

    def read_recent_weekly_summaries(self, *, limit: int = 1) -> list[str]:
        if limit <= 0 or not self.paths.weekly_dir.exists():
            return []
        files = sorted(self.paths.weekly_dir.glob("*.md"), reverse=True)
        summaries: list[str] = []
        for path in files:
            text = self.read_text(path)
            if not text:
                continue
            summaries.append(self._collapse_markdown_summary(text))
            if len(summaries) >= limit:
                break
        return summaries[:limit]

    def read_weekly_summary_source_dates(self) -> set[str]:
        return self.audit_reader.read_weekly_summary_source_dates()

    def read_relevant_project_summaries(self, *, query: str | None = None, limit: int = 2) -> list[str]:
        if limit <= 0 or not self.paths.projects_dir.exists():
            return []
        files = sorted(self.paths.projects_dir.glob("*.md"))
        if not files:
            return []
        normalized_query = self._normalize_query_text(query)
        query_tokens = self._query_tokens(query)
        if not query_tokens:
            return []
        scored: list[tuple[int, str, str]] = []
        for path in files:
            text = self.read_text(path)
            if not text:
                continue
            collapsed = self._collapse_markdown_summary(text)
            tag_phrases = self._extract_markdown_list_section_phrases(text, heading_name="tags")
            tags = self._project_tag_tokens(tag_phrases)
            score = self._project_summary_score(
                path,
                collapsed,
                normalized_query,
                query_tokens,
                tags=tags,
                tag_phrases=tag_phrases,
            )
            if query_tokens and score <= 0:
                continue
            scored.append((score, path.name, collapsed))
        if not scored:
            return []
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [fragment for _, _, fragment in scored[:limit]]

    def read_relevant_active_plan_records(
        self,
        *,
        query: str | None = None,
        limit: int = 2,
    ) -> list[TaskPlanDelta]:
        if limit <= 0:
            return []
        records = self.read_active_plan_records()
        if not records:
            return []
        normalized_query = self._normalize_query_text(query)
        query_tokens = self._query_tokens(query)
        scored: list[tuple[int, str, TaskPlanDelta]] = []
        for record in records:
            collapsed = self._collapse_task_plan(record)
            score = self._task_plan_score(record, collapsed, normalized_query, query_tokens)
            if score <= 0:
                continue
            scored.append((score, record.plan_id, record))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [record for _, _, record in scored[:limit]]

    def read_relevant_active_plans(self, *, query: str | None = None, limit: int = 2) -> list[str]:
        records = self.read_relevant_active_plan_records(query=query, limit=limit)
        return [self._collapse_task_plan(record) for record in records]

    def read_relevant_clarification_fragments(self, *, query: str | None = None, limit: int = 2) -> list[str]:
        return self._read_relevant_knowledge_fragments(
            directory=self.paths.clarifications_dir,
            query=query,
            limit=limit,
        )

    def read_relevant_experience_fragments(self, *, query: str | None = None, limit: int = 2) -> list[str]:
        return self._read_relevant_knowledge_fragments(
            directory=self.paths.knowledge_experience_dir,
            query=query,
            limit=limit,
        )

    def read_relevant_academic_knowledge_fragments(self, *, query: str | None = None, limit: int = 2) -> list[str]:
        return self._read_relevant_knowledge_fragments(
            directory=self.paths.knowledge_academic_dir,
            query=query,
            limit=limit,
        )

    def read_preference_candidate_records(self) -> list[PreferenceCandidateDelta]:
        if not self.paths.knowledge_candidates_dir.exists():
            return []
        records: list[PreferenceCandidateDelta] = []
        for path in sorted(self.paths.knowledge_candidates_dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            try:
                records.append(PreferenceCandidateDelta.from_dict(payload))
            except (TypeError, ValueError):
                continue
        return records

    def read_rule_candidate_records(self) -> list[RuleCandidateDelta]:
        if not self.paths.knowledge_rule_candidates_dir.exists():
            return []
        records: list[RuleCandidateDelta] = []
        for path in sorted(self.paths.knowledge_rule_candidates_dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            try:
                records.append(RuleCandidateDelta.from_dict(payload))
            except (TypeError, ValueError):
                continue
        return records

    def read_fact_records(self) -> list[FactRecordDelta]:
        if not self.paths.knowledge_facts_dir.exists():
            return []
        records: list[FactRecordDelta] = []
        for path in sorted(self.paths.knowledge_facts_dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            try:
                records.append(FactRecordDelta.from_dict(payload))
            except (TypeError, ValueError):
                continue
        return records

    def read_effective_fact_records(self, *, date_text: str | None = None) -> list[FactRecordDelta]:
        effective_date = date_text or date.today().isoformat()
        records = self.read_fact_records()
        implicitly_closed_ids = {
            item_id
            for record in records
            if record.status == "active"
            for item_id in [*record.supersedes, *record.invalidates]
        }
        effective_records: list[FactRecordDelta] = []
        for record in records:
            if record.status != "active":
                continue
            if record.valid_from and record.valid_from > effective_date:
                continue
            if record.valid_until and record.valid_until < effective_date:
                continue
            if record.fact_id in implicitly_closed_ids:
                continue
            effective_records.append(record)
        effective_records.sort(key=lambda item: (-(1 if item.scope == "user" else 0), item.valid_from or "", item.fact_id))
        return effective_records

    def read_relevant_effective_fact_records(
        self,
        *,
        query: str | None = None,
        limit: int = 3,
        date_text: str | None = None,
    ) -> list[FactRecordDelta]:
        if limit <= 0:
            return []
        records = self.read_effective_fact_records(date_text=date_text)
        if not records:
            return []
        normalized_query = self._normalize_query_text(query)
        query_tokens = self._query_tokens(query)
        if not query_tokens:
            records.sort(key=lambda item: (item.scope != "user", -(1 if item.valid_from else 0), item.fact_id))
            return records[:limit]
        scored: list[tuple[int, str, FactRecordDelta]] = []
        for record in records:
            score = self._fact_record_score(
                record,
                normalized_query=normalized_query,
                query_tokens=query_tokens,
            )
            if score <= 0:
                continue
            scored.append((score, record.fact_id, record))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [record for _, _, record in scored[:limit]]

    def read_relevant_fact_fragments(
        self,
        *,
        query: str | None = None,
        limit: int = 2,
        date_text: str | None = None,
    ) -> list[str]:
        if limit <= 0:
            return []
        return [
            self._collapse_fact_record(record)
            for record in self.read_relevant_effective_fact_records(query=query, limit=limit, date_text=date_text)
        ]

    def build_fact_view(
        self,
        *,
        query: str | None = None,
        limit: int = 5,
        date_text: str | None = None,
    ) -> dict[str, Any]:
        effective_date = date_text or date.today().isoformat()
        bounded_limit = max(limit, 0)
        records = self.read_fact_records()
        effective_facts = self.read_relevant_effective_fact_records(
            query=query,
            limit=max(bounded_limit, 1),
            date_text=effective_date,
        )
        superseded_facts = [item for item in records if item.status == "superseded"]
        invalidated_facts = [item for item in records if item.status == "invalidated"]
        expired_facts = [
            item
            for item in records
            if item.status == "expired" or (item.status == "active" and item.valid_until and item.valid_until < effective_date)
        ]
        superseded_facts.sort(key=lambda item: (item.valid_until or "", item.fact_id), reverse=True)
        invalidated_facts.sort(key=lambda item: (item.valid_until or "", item.fact_id), reverse=True)
        expired_facts.sort(key=lambda item: (item.valid_until or "", item.fact_id), reverse=True)
        return {
            "as_of": effective_date,
            "summary": {
                "fact_count": len(records),
                "effective_fact_count": len(self.read_effective_fact_records(date_text=effective_date)),
                "superseded_fact_count": len(superseded_facts),
                "invalidated_fact_count": len(invalidated_facts),
                "expired_fact_count": len(expired_facts),
            },
            "effective_facts": [
                self._fact_record_view(item)
                for item in effective_facts[:bounded_limit]
            ],
            "superseded_facts": [
                self._fact_record_view(item)
                for item in superseded_facts[:bounded_limit]
            ],
            "invalidated_facts": [
                self._fact_record_view(item)
                for item in invalidated_facts[:bounded_limit]
            ],
            "expired_facts": [
                self._fact_record_view(item)
                for item in expired_facts[:bounded_limit]
            ],
        }

    def read_active_rule_records(self) -> list[ConstraintRuleDelta]:
        if not self.paths.knowledge_rules_dir.exists():
            return []
        records: list[ConstraintRuleDelta] = []
        for path in sorted(self.paths.knowledge_rules_dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            try:
                records.append(ConstraintRuleDelta.from_dict(payload))
            except (TypeError, ValueError):
                continue
        return records

    def read_effective_active_rule_records(self, *, date_text: str | None = None) -> list[ConstraintRuleDelta]:
        effective_date = date_text or date.today().isoformat()
        records: list[ConstraintRuleDelta] = []
        for record in self.read_active_rule_records():
            if record.status != "active":
                continue
            if record.valid_until and record.valid_until < effective_date:
                continue
            records.append(record)
        return records

    def read_relevant_active_rule_records(
        self,
        *,
        query: str | None = None,
        task_type: str | None = None,
        limit: int = 3,
        date_text: str | None = None,
    ) -> list[ConstraintRuleDelta]:
        if limit <= 0:
            return []
        records = self.read_effective_active_rule_records(date_text=date_text)
        if not records:
            return []
        normalized_query = self._normalize_query_text(query)
        query_tokens = self._query_tokens(query)
        normalized_task_type = self._normalize_task_type(task_type)
        scored: list[tuple[int, int, str, ConstraintRuleDelta]] = []
        for record in records:
            score = self._active_rule_score(
                record,
                normalized_query=normalized_query,
                query_tokens=query_tokens,
                normalized_task_type=normalized_task_type,
            )
            if score <= 0:
                continue
            scored.append((score, self._strength_rank(record.strength), record.rule_id, record))
        scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
        return [record for _, _, _, record in scored[:limit]]

    def read_active_rule_fragments(
        self,
        *,
        limit: int = 3,
        query: str | None = None,
        task_type: str | None = None,
        date_text: str | None = None,
    ) -> list[str]:
        if limit <= 0:
            return []
        records = self.read_relevant_active_rule_records(
            query=query,
            task_type=task_type,
            limit=limit,
            date_text=date_text,
        )
        return [self._collapse_constraint_rule(record) for record in records[:limit]]

    def build_rule_review_view(
        self,
        *,
        limit: int = 5,
        date_text: str | None = None,
    ) -> dict[str, Any]:
        effective_date = date_text or date.today().isoformat()
        bounded_limit = max(limit, 0)
        candidates = self.read_rule_candidate_records()
        active_rules = self.read_active_rule_records()
        effective_active_rules = self.read_effective_active_rule_records(date_text=effective_date)
        review_ready_candidates = [
            item
            for item in candidates
            if item.status == "candidate" and item.is_ready_for_promotion_review()
        ]
        pending_confirmation_candidates = [
            item for item in review_ready_candidates if item.requires_confirmation
        ]
        conflicting_candidates = [
            item
            for item in candidates
            if item.status == "candidate" and item.conflicts_with
        ]
        superseded_active_rules = [
            item for item in active_rules if item.status == "superseded"
        ]
        expired_active_rules = [
            item
            for item in active_rules
            if item.status == "expired" or (item.status == "active" and item.valid_until and item.valid_until < effective_date)
        ]

        review_ready_candidates.sort(
            key=lambda item: (
                -int(item.requires_confirmation),
                -item.evidence_score,
                -item.observation_count,
                item.rule_id,
            )
        )
        pending_confirmation_candidates.sort(
            key=lambda item: (
                -item.evidence_score,
                -item.observation_count,
                item.rule_id,
            )
        )
        conflicting_candidates.sort(
            key=lambda item: (
                -len(item.conflicts_with),
                -self._strength_rank(item.strength),
                item.rule_id,
            )
        )
        effective_active_rules.sort(
            key=lambda item: (
                -self._strength_rank(item.strength),
                item.rule_id,
            )
        )
        superseded_active_rules.sort(
            key=lambda item: (
                -self._strength_rank(item.strength),
                item.rule_id,
            )
        )
        expired_active_rules.sort(
            key=lambda item: (
                item.valid_until or "",
                item.rule_id,
            )
        )

        return {
            "as_of": effective_date,
            "summary": {
                "candidate_count": len(candidates),
                "review_ready_candidate_count": len(review_ready_candidates),
                "pending_confirmation_count": len(pending_confirmation_candidates),
                "conflicting_candidate_count": len(conflicting_candidates),
                "active_rule_count": len(active_rules),
                "effective_active_rule_count": len(effective_active_rules),
                "superseded_active_rule_count": len(superseded_active_rules),
                "expired_active_rule_count": len(expired_active_rules),
            },
            "review_ready_candidates": [
                self._rule_candidate_view(item)
                for item in review_ready_candidates[:bounded_limit]
            ],
            "pending_confirmation_candidates": [
                self._rule_candidate_view(item)
                for item in pending_confirmation_candidates[:bounded_limit]
            ],
            "conflicting_candidates": [
                self._rule_candidate_view(item)
                for item in conflicting_candidates[:bounded_limit]
            ],
            "effective_active_rules": [
                self._constraint_rule_view(item)
                for item in effective_active_rules[:bounded_limit]
            ],
            "superseded_active_rules": [
                self._constraint_rule_view(item)
                for item in superseded_active_rules[:bounded_limit]
            ],
            "expired_active_rules": [
                self._constraint_rule_view(item)
                for item in expired_active_rules[:bounded_limit]
            ],
        }

    def read_rule_review_fragments(
        self,
        *,
        limit: int = 2,
        date_text: str | None = None,
    ) -> list[str]:
        if limit <= 0:
            return []
        view = self.build_rule_review_view(limit=max(limit, 1), date_text=date_text)
        summary = view["summary"]
        if not any(int(value) > 0 for value in summary.values()):
            return []
        fragments = [
            (
                "Rule review summary "
                f"candidates {summary['candidate_count']} "
                f"review-ready {summary['review_ready_candidate_count']} "
                f"pending-confirmation {summary['pending_confirmation_count']} "
                f"conflicting-candidates {summary['conflicting_candidate_count']} "
                f"effective-active {summary['effective_active_rule_count']} "
                f"superseded-active {summary['superseded_active_rule_count']} "
                f"expired-active {summary['expired_active_rule_count']}"
            )
        ]
        seen_rule_ids: set[str] = set()
        for group_name in (
            "pending_confirmation_candidates",
            "conflicting_candidates",
            "review_ready_candidates",
        ):
            for item in view[group_name]:
                rule_id = str(item.get("rule_id", "")).strip()
                if not rule_id or rule_id in seen_rule_ids:
                    continue
                seen_rule_ids.add(rule_id)
                fragments.append(self._collapse_rule_review_item(item))
                if len(fragments) >= limit:
                    return fragments[:limit]
        return fragments[:limit]

    def build_snapshot(
        self,
        *,
        active_rule_limit: int = 3,
        rule_review_limit: int = 2,
        plan_limit: int = 1,
        fact_limit: int = 2,
        durable_limit: int = 3,
        skill_limit: int = 2,
        clarification_limit: int = 0,
        experience_limit: int = 0,
        academic_limit: int = 0,
        daily_limit: int = 2,
        weekly_limit: int = 1,
        project_limit: int = 2,
        query: str | None = None,
        task_type: str | None = None,
    ) -> GovernanceSnapshot:
        return GovernanceSnapshot(
            soul_excerpt=self.read_soul_excerpt(),
            user_excerpt=self.read_user_excerpt(),
            state=self.read_state(),
            active_rule_fragments=self.read_active_rule_fragments(
                limit=active_rule_limit,
                query=query,
                task_type=task_type,
            ),
            rule_review_fragments=self.read_rule_review_fragments(limit=rule_review_limit),
            active_plan_fragments=self.read_relevant_active_plans(query=query, limit=plan_limit),
            fact_fragments=self.read_relevant_fact_fragments(query=query, limit=fact_limit),
            durable_memory_fragments=self.read_durable_memory_fragments(limit=durable_limit),
            skill_fragments=self.read_skill_fragments(limit=skill_limit),
            clarification_fragments=self.read_relevant_clarification_fragments(
                query=query,
                limit=clarification_limit,
            ),
            experience_fragments=self.read_relevant_experience_fragments(query=query, limit=experience_limit),
            academic_knowledge_fragments=self.read_relevant_academic_knowledge_fragments(
                query=query,
                limit=academic_limit,
            ),
            recent_daily_entries=self.read_recent_daily_entries(limit=daily_limit),
            recent_weekly_summaries=self.read_recent_weekly_summaries(limit=weekly_limit),
            project_summaries=self.read_relevant_project_summaries(query=query, limit=project_limit),
        )

    def _extract_fragments(self, text: str, *, limit: int) -> list[str]:
        if not text:
            return []
        fragments: list[str] = []
        current: list[str] = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                if current:
                    fragments.append(" ".join(current))
                    current = []
                continue
            if line.startswith("#"):
                continue
            current.append(line)
        if current:
            fragments.append(" ".join(current))
        return fragments[:limit]

    def _split_daily_entries(self, text: str) -> list[str]:
        lines = [line.rstrip() for line in text.splitlines() if line.strip()]
        entries: list[list[str]] = []
        current: list[str] = []
        for line in lines:
            if line.startswith("- Time: ") and current:
                entries.append(current)
                current = [line]
            else:
                current.append(line)
        if current:
            entries.append(current)
        return ["\n".join(entry) for entry in entries]

    def _collapse_markdown_summary(self, text: str) -> str:
        parts: list[str] = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("Managed by `oh-my-memory`"):
                continue
            if line.startswith("#"):
                line = line.lstrip("#").strip()
            elif line.startswith("- "):
                line = line[2:].strip()
            if line:
                parts.append(line)
        return " ".join(parts).strip()

    def _collapse_task_plan(self, entry: TaskPlanDelta) -> str:
        parts = [
            f"Plan {entry.plan_id}",
            entry.title,
            f"status {entry.status}",
            f"goal {entry.goal}",
        ]
        if entry.summary:
            parts.append(f"summary {entry.summary}")
        current_work_unit = next(
            (item for item in entry.work_units if item.work_unit_id == entry.current_work_unit_id),
            None,
        )
        if current_work_unit is not None:
            parts.append(
                "current work unit "
                f"{current_work_unit.title} status {current_work_unit.status} summary {current_work_unit.summary}"
            )
        elif entry.work_units:
            first_work_unit = entry.work_units[0]
            parts.append(f"work unit {first_work_unit.title} status {first_work_unit.status}")
        return " ".join(part.strip() for part in parts if part and part.strip())

    def _collapse_constraint_rule(self, entry: ConstraintRuleDelta) -> str:
        parts = [
            f"Rule {entry.rule_id}",
            f"status {entry.status}",
            f"type {entry.rule_type}",
            f"scope {entry.scope}",
            f"strength {entry.strength}",
            f"enforcement {entry.enforcement_mode}",
            f"statement {entry.statement}",
        ]
        if entry.summary:
            parts.append(f"summary {entry.summary}")
        if entry.project:
            parts.append(f"project {entry.project}")
        if entry.plan_id:
            parts.append(f"plan {entry.plan_id}")
        if entry.task_types:
            parts.append(f"task types {' '.join(entry.task_types)}")
        if entry.valid_from:
            parts.append(f"valid from {entry.valid_from}")
        if entry.valid_until:
            parts.append(f"valid until {entry.valid_until}")
        if entry.conflicts_with:
            parts.append(f"conflicts {' '.join(entry.conflicts_with)}")
        if entry.supersedes:
            parts.append(f"supersedes {' '.join(entry.supersedes)}")
        return " ".join(part.strip() for part in parts if part and part.strip())

    def _collapse_fact_record(self, entry: FactRecordDelta) -> str:
        parts = [
            f"Fact {entry.fact_id}",
            f"scope {entry.scope}",
            f"status {entry.status}",
            f"statement {entry.statement}",
        ]
        if entry.summary:
            parts.append(f"summary {entry.summary}")
        if entry.valid_from:
            parts.append(f"valid from {entry.valid_from}")
        if entry.valid_until:
            parts.append(f"valid until {entry.valid_until}")
        if entry.supersedes:
            parts.append(f"supersedes {' '.join(entry.supersedes)}")
        if entry.invalidates:
            parts.append(f"invalidates {' '.join(entry.invalidates)}")
        if entry.superseded_by:
            parts.append(f"superseded by {entry.superseded_by}")
        if entry.invalidated_by:
            parts.append(f"invalidated by {entry.invalidated_by}")
        return " ".join(part.strip() for part in parts if part and part.strip())

    def _collapse_rule_candidate(self, entry: RuleCandidateDelta) -> str:
        parts = [
            f"Candidate {entry.rule_id}",
            f"status {entry.status}",
            f"type {entry.rule_type}",
            f"scope {entry.scope}",
            f"strength {entry.strength}",
            f"statement {entry.statement}",
            f"evidence score {entry.evidence_score}",
            f"observations {entry.observation_count}",
        ]
        if entry.is_ready_for_promotion_review():
            parts.append("review ready")
        if entry.requires_confirmation:
            parts.append("requires confirmation")
        if entry.conflicts_with:
            parts.append(f"conflicts {' '.join(entry.conflicts_with)}")
        if entry.supersedes:
            parts.append(f"supersedes {' '.join(entry.supersedes)}")
        return " ".join(part.strip() for part in parts if part and part.strip())

    def _rule_candidate_view(self, entry: RuleCandidateDelta) -> dict[str, Any]:
        return {
            "rule_id": entry.rule_id,
            "status": entry.status,
            "statement": entry.statement,
            "rule_type": entry.rule_type,
            "scope": entry.scope,
            "strength": entry.strength,
            "evidence_score": entry.evidence_score,
            "observation_count": entry.observation_count,
            "review_ready": entry.is_ready_for_promotion_review(),
            "requires_confirmation": entry.requires_confirmation,
            "conflicts_with": list(entry.conflicts_with),
            "supersedes": list(entry.supersedes),
        }

    def _constraint_rule_view(self, entry: ConstraintRuleDelta) -> dict[str, Any]:
        return {
            "rule_id": entry.rule_id,
            "status": entry.status,
            "statement": entry.statement,
            "rule_type": entry.rule_type,
            "scope": entry.scope,
            "strength": entry.strength,
            "enforcement_mode": entry.enforcement_mode,
            "summary": entry.summary,
            "project": entry.project,
            "plan_id": entry.plan_id,
            "task_types": list(entry.task_types),
            "valid_from": entry.valid_from,
            "valid_until": entry.valid_until,
            "conflicts_with": list(entry.conflicts_with),
            "supersedes": list(entry.supersedes),
            "evidence_score": entry.evidence_score,
            "observation_count": entry.observation_count,
        }

    def _fact_record_view(self, entry: FactRecordDelta) -> dict[str, Any]:
        return {
            "fact_id": entry.fact_id,
            "statement": entry.statement,
            "scope": entry.scope,
            "status": entry.status,
            "summary": entry.summary,
            "details": entry.details,
            "source_refs": list(entry.source_refs),
            "evidence": list(entry.evidence),
            "evidence_score": entry.evidence_score,
            "observation_count": entry.observation_count,
            "supersedes": list(entry.supersedes),
            "invalidates": list(entry.invalidates),
            "superseded_by": entry.superseded_by,
            "invalidated_by": entry.invalidated_by,
            "valid_from": entry.valid_from,
            "valid_until": entry.valid_until,
        }

    def _collapse_rule_review_item(self, item: dict[str, Any]) -> str:
        parts = [
            f"Rule review item {item.get('rule_id', '')}".strip(),
            f"strength {item.get('strength', '')}".strip(),
            f"scope {item.get('scope', '')}".strip(),
            f"statement {item.get('statement', '')}".strip(),
        ]
        if item.get("review_ready"):
            parts.append("review ready")
        if item.get("requires_confirmation"):
            parts.append("requires confirmation")
        conflicts_with = item.get("conflicts_with")
        if isinstance(conflicts_with, list) and conflicts_with:
            parts.append(f"conflicts {' '.join(str(value) for value in conflicts_with)}")
        supersedes = item.get("supersedes")
        if isinstance(supersedes, list) and supersedes:
            parts.append(f"supersedes {' '.join(str(value) for value in supersedes)}")
        return " ".join(part for part in parts if part)

    def _strength_rank(self, strength: str) -> int:
        return {
            "soft": 0,
            "default": 1,
            "strong": 2,
            "hard": 3,
        }.get(strength, 0)

    def _active_rule_score(
        self,
        record: ConstraintRuleDelta,
        *,
        normalized_query: str,
        query_tokens: set[str],
        normalized_task_type: str,
    ) -> int:
        score = 1
        if normalized_task_type:
            rule_task_types = {
                self._normalize_task_type(item)
                for item in record.task_types
                if self._normalize_task_type(item)
            }
            if normalized_task_type in rule_task_types:
                score += 8
        if normalized_query:
            overlap = len(query_tokens & self._constraint_rule_tokens(record))
            score += overlap * 3
            normalized_project = self._normalize_query_text(record.project)
            if normalized_project and normalized_project in normalized_query:
                score += 4
            normalized_plan_id = self._normalize_query_text(record.plan_id)
            if normalized_plan_id and normalized_plan_id in normalized_query:
                score += 4
            for pattern in record.trigger_patterns:
                normalized_pattern = self._normalize_query_text(pattern)
                if not normalized_pattern:
                    continue
                if normalized_pattern in normalized_query or normalized_query in normalized_pattern:
                    score += 6 if " " in normalized_pattern else 3
        if not record.task_types and not record.trigger_patterns and not record.project and not record.plan_id:
            score += 1
        return score

    def _constraint_rule_tokens(self, record: ConstraintRuleDelta) -> set[str]:
        combined = " ".join(
            part
            for part in (
                record.statement,
                record.summary,
                record.details,
                record.project,
                record.plan_id,
                " ".join(record.task_types),
                " ".join(record.trigger_patterns),
            )
            if part
        )
        normalized = self._normalize_query_text(combined)
        return set(normalized.split()) if normalized else set()

    def _fact_record_score(
        self,
        record: FactRecordDelta,
        *,
        normalized_query: str,
        query_tokens: set[str],
    ) -> int:
        combined = " ".join(
            part
            for part in (
                record.fact_id,
                record.statement,
                record.summary,
                record.details,
                " ".join(record.source_refs),
                " ".join(record.evidence),
            )
            if part
        )
        normalized = self._normalize_query_text(combined)
        tokens = set(normalized.split()) if normalized else set()
        score = 0
        if record.scope == "user":
            score += 1
        if record.fact_id.casefold() in normalized_query:
            score += 6
        for token in query_tokens:
            if token in tokens:
                score += 3
        return score

    def _query_tokens(self, query: str | None) -> set[str]:
        normalized = self._normalize_query_text(query)
        if not normalized:
            return set()
        return {
            token
            for token in normalized.split()
            if len(token) >= 3 and token not in {"what", "have", "with", "that", "this", "from"}
        }

    def _normalize_query_text(self, query: str | None) -> str:
        if not query:
            return ""
        return " ".join(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]{2,}", query.casefold()))

    def _normalize_task_type(self, task_type: str | None) -> str:
        normalized = self._normalize_query_text(task_type)
        return normalized.replace(" ", "_")

    def _extract_markdown_list_section_phrases(self, text: str, *, heading_name: str) -> list[str]:
        items = self._extract_markdown_list_section_lines(text, heading_name=heading_name)
        tags: list[str] = []
        for item in items:
            normalized = self._normalize_query_text(item)
            if normalized and normalized not in tags:
                tags.append(normalized)
        return tags

    def _extract_markdown_list_section_lines(self, text: str, *, heading_name: str) -> list[str]:
        lines = text.splitlines()
        tags: list[str] = []
        in_tags_section = False
        for raw_line in lines:
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("#"):
                heading = line.lstrip("#").strip().casefold()
                in_tags_section = heading == heading_name.casefold()
                continue
            if not in_tags_section:
                continue
            if line.startswith("- "):
                line = line[2:].strip()
            if line and line not in tags:
                tags.append(line)
        return tags

    def _project_tag_tokens(self, tag_phrases: list[str]) -> set[str]:
        tokens: set[str] = set()
        for phrase in tag_phrases:
            tokens.update(self._query_tokens(phrase))
        return tokens

    def _read_relevant_knowledge_fragments(
        self,
        *,
        directory: Path,
        query: str | None,
        limit: int,
    ) -> list[str]:
        if limit <= 0 or not directory.exists():
            return []
        normalized_query = self._normalize_query_text(query)
        query_tokens = self._query_tokens(query)
        if not query_tokens:
            return []
        scored: list[tuple[int, str, str]] = []
        for path in sorted(directory.glob("*.md")):
            text = self.read_text(path)
            if not text:
                continue
            collapsed = self._collapse_markdown_summary(text)
            tag_phrases = self._extract_markdown_list_section_phrases(text, heading_name="tags")
            tags = self._project_tag_tokens(tag_phrases)
            score = self._knowledge_summary_score(
                path,
                collapsed,
                normalized_query,
                query_tokens,
                tags=tags,
                tag_phrases=tag_phrases,
            )
            if score <= 0:
                continue
            scored.append((score, path.name, collapsed))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [fragment for _, _, fragment in scored[:limit]]

    def _project_summary_score(
        self,
        path: Path,
        collapsed: str,
        normalized_query: str,
        query_tokens: set[str],
        *,
        tags: set[str],
        tag_phrases: list[str],
    ) -> int:
        if not query_tokens:
            return 1
        path_tokens = self._query_tokens(path.stem.replace("-", " "))
        collapsed_tokens = self._query_tokens(collapsed)
        score = 0
        for phrase in tag_phrases:
            if phrase and phrase in normalized_query:
                score += 8
        for token in query_tokens:
            if token in tags:
                score += 4
                continue
            if token in path_tokens:
                score += 2
            if token in collapsed_tokens:
                score += 1
        return score

    def _knowledge_summary_score(
        self,
        path: Path,
        collapsed: str,
        normalized_query: str,
        query_tokens: set[str],
        *,
        tags: set[str],
        tag_phrases: list[str],
    ) -> int:
        score = self._project_summary_score(
            path,
            collapsed,
            normalized_query,
            query_tokens,
            tags=tags,
            tag_phrases=tag_phrases,
        )
        lowered = collapsed.casefold()
        if "pitfall" in lowered or "经验" in lowered or "caution" in lowered:
            score += 1
        return score

    def _task_plan_score(
        self,
        entry: TaskPlanDelta,
        collapsed: str,
        normalized_query: str,
        query_tokens: set[str],
    ) -> int:
        status_bonus = {
            "active": 6,
            "draft": 3,
            "blocked": 2,
            "completed": 1,
            "archived": 0,
        }
        score = status_bonus.get(entry.status, 0)
        if entry.current_work_unit_id:
            score += 2
        if not query_tokens:
            return score
        collapsed_tokens = self._query_tokens(collapsed)
        plan_tokens = self._query_tokens(f"{entry.plan_id} {entry.title} {entry.goal} {entry.summary}")
        if entry.plan_id.casefold() in normalized_query:
            score += 6
        for token in query_tokens:
            if token in plan_tokens:
                score += 4
            if token in collapsed_tokens:
                score += 2
        return score
