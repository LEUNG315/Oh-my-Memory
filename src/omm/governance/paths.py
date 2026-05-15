from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class RuntimePaths:
    root: Path

    def __post_init__(self) -> None:
        self.root = Path(self.root).expanduser()

    @property
    def soul_path(self) -> Path:
        return self.root / "SOUL.md"

    @property
    def user_path(self) -> Path:
        return self.root / "USER.md"

    @property
    def state_path(self) -> Path:
        return self.root / "STATE.json"

    @property
    def memory_path(self) -> Path:
        return self.root / "MEMORY.md"

    @property
    def tools_path(self) -> Path:
        return self.root / "TOOLS.md"

    @property
    def heartbeat_path(self) -> Path:
        return self.root / "HEARTBEAT.md"

    @property
    def skills_dir(self) -> Path:
        return self.root / "skills"

    @property
    def skills_index_path(self) -> Path:
        return self.skills_dir / "INDEX.md"

    @property
    def memory_dir(self) -> Path:
        return self.root / "memory"

    @property
    def memory_archive_dir(self) -> Path:
        return self.memory_dir / "archive"

    @property
    def memory_decay_audit_path(self) -> Path:
        return self.memory_archive_dir / "decay_audit.jsonl"

    @property
    def user_logs_dir(self) -> Path:
        return self.root / "user_logs"

    @property
    def planning_dir(self) -> Path:
        return self.root / "planning"

    @property
    def planning_active_dir(self) -> Path:
        return self.planning_dir / "active"

    @property
    def planning_archive_dir(self) -> Path:
        return self.planning_dir / "archive"

    @property
    def planning_work_units_dir(self) -> Path:
        return self.planning_active_dir / "work_units"

    @property
    def transcripts_dir(self) -> Path:
        return self.root / "transcripts"

    @property
    def transcript_sessions_dir(self) -> Path:
        return self.transcripts_dir / "sessions"

    @property
    def clarifications_dir(self) -> Path:
        return self.root / "clarifications"

    @property
    def knowledge_dir(self) -> Path:
        return self.root / "knowledge"

    @property
    def knowledge_academic_dir(self) -> Path:
        return self.knowledge_dir / "academic"

    @property
    def knowledge_experience_dir(self) -> Path:
        return self.knowledge_dir / "experience"

    @property
    def knowledge_candidates_dir(self) -> Path:
        return self.knowledge_dir / "candidates"

    @property
    def knowledge_rule_candidates_dir(self) -> Path:
        return self.knowledge_dir / "rule_candidates"

    @property
    def knowledge_facts_dir(self) -> Path:
        return self.knowledge_dir / "facts"

    @property
    def knowledge_rules_dir(self) -> Path:
        return self.knowledge_dir / "rules"

    @property
    def knowledge_index_path(self) -> Path:
        return self.knowledge_dir / "INDEX.md"

    @property
    def weekly_dir(self) -> Path:
        return self.root / "weekly"

    @property
    def projects_dir(self) -> Path:
        return self.root / "projects"

    def daily_memory_path(self, date_text: str) -> Path:
        return self.memory_dir / f"{date_text}.md"

    def user_log_path(self, date_text: str) -> Path:
        return self.user_logs_dir / f"{date_text}.md"

    def transcript_path(self, date_text: str) -> Path:
        return self.transcripts_dir / f"{date_text}.jsonl"

    def session_manifest_path(self, session_id: str) -> Path:
        return self.transcript_sessions_dir / f"{session_id}.json"

    def clarification_json_path(self, entry_id: str) -> Path:
        return self.clarifications_dir / f"{entry_id}.json"

    def clarification_markdown_path(self, entry_id: str) -> Path:
        return self.clarifications_dir / f"{entry_id}.md"

    def plan_json_path(self, plan_id: str) -> Path:
        return self.planning_active_dir / f"{plan_id}.json"

    def plan_markdown_path(self, plan_id: str) -> Path:
        return self.planning_active_dir / f"{plan_id}.md"

    def work_unit_json_path(self, work_unit_id: str) -> Path:
        return self.planning_work_units_dir / f"{work_unit_id}.json"

    def work_unit_markdown_path(self, work_unit_id: str) -> Path:
        return self.planning_work_units_dir / f"{work_unit_id}.md"

    def knowledge_academic_path(self, entry_id: str) -> Path:
        return self.knowledge_academic_dir / f"{entry_id}.md"

    def knowledge_experience_path(self, entry_id: str) -> Path:
        return self.knowledge_experience_dir / f"{entry_id}.md"

    def preference_candidate_path(self, candidate_id: str) -> Path:
        return self.knowledge_candidates_dir / f"{candidate_id}.json"

    def rule_candidate_path(self, rule_id: str) -> Path:
        return self.knowledge_rule_candidates_dir / f"{rule_id}.json"

    def fact_path(self, fact_id: str) -> Path:
        return self.knowledge_facts_dir / f"{fact_id}.json"

    def active_rule_path(self, rule_id: str) -> Path:
        return self.knowledge_rules_dir / f"{rule_id}.json"

    def weekly_summary_path(self, week_text: str) -> Path:
        return self.weekly_dir / f"{week_text}.md"

    def project_summary_path(self, project_slug: str) -> Path:
        return self.projects_dir / f"{project_slug}.md"
