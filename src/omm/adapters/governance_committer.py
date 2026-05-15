from __future__ import annotations

from omm.contracts import CommitReport, MemoryDelta
from omm.governance import GovernanceWriter


class GovernanceCommitter:
    def __init__(self, writer: GovernanceWriter) -> None:
        self.writer = writer

    def commit(self, delta: MemoryDelta, *, date_text: str, time_text: str) -> CommitReport:
        report = CommitReport()
        governance = delta.governance

        if governance.state_patch:
            self._record_path(report, self.writer.patch_state(governance.state_patch))
        if governance.daily_entry is not None:
            self._record_path(report, self.writer.append_daily_entry(governance.daily_entry, date_text=date_text, time_text=time_text))
        if governance.transcript_entry is not None:
            self._record_path(
                report,
                self.writer.append_transcript_entry(
                    governance.transcript_entry,
                    date_text=date_text,
                    time_text=time_text,
                    request_id=delta.request_id,
                    session_id=delta.session_id,
                    user_id=delta.user_id,
                    user_log_entry=governance.user_log_entry,
                ),
            )
        elif governance.user_log_entry is not None:
            self._record_path(report, self.writer.append_user_log(governance.user_log_entry, date_text=date_text, time_text=time_text))
        if governance.clarification_entry is not None:
            for path in self.writer.upsert_clarification_entry(governance.clarification_entry):
                self._record_path(report, path)
        if governance.plan_update is not None:
            for path in self.writer.upsert_task_plan(governance.plan_update):
                self._record_path(report, path)
        if governance.work_unit_updates:
            for work_unit in governance.work_unit_updates:
                for path in self.writer.upsert_work_unit(work_unit):
                    self._record_path(report, path)
        if governance.knowledge_entries:
            for entry in governance.knowledge_entries:
                for path in self.writer.upsert_academic_knowledge_entry(entry):
                    self._record_path(report, path)
        if governance.experience_entries:
            for entry in governance.experience_entries:
                for path in self.writer.upsert_experience_entry(entry):
                    self._record_path(report, path)
        if governance.weekly_summary is not None:
            self._record_path(report, self.writer.upsert_weekly_summary(governance.weekly_summary))
        if governance.project_summaries:
            for project_summary in governance.project_summaries:
                self._record_path(report, self.writer.upsert_project_summary(project_summary))
        if governance.user_facts:
            self._record_path(report, self.writer.append_user_facts(governance.user_facts))
        if governance.durable_facts:
            self._record_path(report, self.writer.append_durable_facts(governance.durable_facts))
        if governance.fact_records:
            for fact_record in governance.fact_records:
                for path in self.writer.upsert_fact_record(fact_record):
                    self._record_path(report, path)
        if governance.skill_candidates:
            for path in self.writer.promote_skill_candidates(governance.skill_candidates):
                self._record_path(report, path)
        if governance.preference_candidates:
            for candidate in governance.preference_candidates:
                self._record_path(report, self.writer.upsert_preference_candidate(candidate))
        if governance.rule_candidates:
            for candidate in governance.rule_candidates:
                self._record_path(report, self.writer.upsert_rule_candidate(candidate))
        if governance.active_rules:
            for rule in governance.active_rules:
                self._record_path(report, self.writer.upsert_active_rule(rule))

        return report

    def _record_path(self, report: CommitReport, path: object) -> None:
        if path is None:
            return
        path_text = str(path)
        if path_text not in report.governance_files_changed:
            report.governance_files_changed.append(path_text)
