import unittest
from tempfile import TemporaryDirectory

from pathlib import Path

from omm.contracts import ConstraintRuleDelta, RuleCandidateDelta, TranscriptEntryDelta
from omm.governance.paths import RuntimePaths
from omm.governance.writers import GovernanceWriter
from omm.memory.policy import RuleCaptureSignal, decide_rule_capture
from omm.memory.runtime_data import build_memory_rule_review_view, default_memory_runtime_root


class MemoryRuntimeDataTests(unittest.TestCase):
    def test_governance_rule_writes_materialize_in_memory_store(self) -> None:
        with TemporaryDirectory() as tmpdir:
            writer = GovernanceWriter(RuntimePaths(tmpdir))
            writer.upsert_rule_candidate(
                RuleCandidateDelta(
                    rule_id='candidate-1',
                    statement='同类升级步骤重复三次后应抽象成规则',
                    rule_type='workflow_rule',
                    scope='project',
                    strength='strong',
                    evidence_score=3,
                    observation_count=2,
                )
            )
            writer.upsert_active_rule(
                ConstraintRuleDelta(
                    rule_id='rule-1',
                    statement='升级时优先移除旧命名与兼容层',
                    rule_type='workflow_rule',
                    scope='project',
                    strength='hard',
                    evidence_score=4,
                    observation_count=3,
                )
            )

            review = build_memory_rule_review_view(tmpdir, limit=5)
            self.assertEqual(review['summary']['candidate_count'], 1)
            self.assertEqual(review['summary']['active_rule_count'], 1)
            self.assertEqual(default_memory_runtime_root(tmpdir).name, 'store')

    def test_rule_capture_policy_distinguishes_candidate_and_active_rule(self) -> None:
        defer = decide_rule_capture(RuleCaptureSignal(statement='一次性提醒', observation_count=1, evidence_score=1))
        self.assertEqual(defer.action, 'defer')

        candidate = decide_rule_capture(RuleCaptureSignal(statement='重复出现的协作约束', observation_count=2, evidence_score=3))
        self.assertEqual(candidate.action, 'record_candidate')
        self.assertFalse(candidate.requires_confirmation)

        active = decide_rule_capture(
            RuleCaptureSignal(
                statement='多次验证过的稳定升级规则',
                observation_count=3,
                evidence_score=4,
                repeat_span_days=3,
            )
        )
        self.assertEqual(active.action, 'promote_active_rule')
        self.assertTrue(active.should_promote_active_rule)

    def test_transcript_commit_also_appends_full_dialogue_user_log(self) -> None:
        with TemporaryDirectory() as tmpdir:
            writer = GovernanceWriter(RuntimePaths(tmpdir))
            writer.append_transcript_entry(
                TranscriptEntryDelta(
                    turn_id='turn-1',
                    user_message='第一行用户问题\\n第二行补充说明',
                    assistant_message='第一行助手回复\\n第二行解决方案',
                ),
                date_text='2026-04-22',
                time_text='09:30',
                request_id='req-1',
                session_id='session-1',
                user_id='default',
            )

            user_log_text = Path(tmpdir, 'user_logs', '2026-04-22.md').read_text(encoding='utf-8')
            self.assertIn('完整对话', user_log_text)
            self.assertIn('第一行用户问题', user_log_text)
            self.assertIn('第二行补充说明', user_log_text)
            self.assertIn('第一行助手回复', user_log_text)
            self.assertIn('第二行解决方案', user_log_text)


if __name__ == '__main__':
    unittest.main()
