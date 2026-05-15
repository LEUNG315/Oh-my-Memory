import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from omm.audit import AuditReader, AuditWriter
from omm.contracts import SessionManifestDelta, TranscriptEntryDelta, UserLogDelta
from omm.governance.paths import RuntimePaths
from omm.governance.readers import GovernanceReader
from omm.governance.writers import GovernanceWriter
from omm.runtime.boundaries import describe_runtime_read_boundaries


ROOT = Path(__file__).resolve().parents[1]


class RuntimeBoundaryEnforcementTests(unittest.TestCase):
    def test_runtime_boundary_map_captures_audit_write_ownership(self) -> None:
        boundaries = describe_runtime_read_boundaries()

        self.assertIn("session_manifest", boundaries["audit_derived_reads"])
        self.assertIn("transcript_entry", boundaries["audit_owned_writes"])
        self.assertIn("user_log_entry", boundaries["audit_owned_writes"])
        self.assertIn("task_plan", boundaries["governance_owned_writes"])
        self.assertIn("response_orchestrator", boundaries["host_compat_facades"])

    def test_governance_reader_delegates_audit_session_helpers(self) -> None:
        with TemporaryDirectory() as tmpdir:
            reader = GovernanceReader(RuntimePaths(tmpdir))
            manifest = SessionManifestDelta(session_id="session-1", user_id="default", last_turn_id="turn-1", updated_at="2026-04-23T00:00:00")
            with patch.object(AuditReader, "read_session_manifest", return_value=manifest) as read_manifest:
                with patch.object(AuditReader, "build_session_recovery_view", return_value={"session_id": "session-1"}) as recovery:
                    self.assertIs(reader.read_session_manifest("session-1"), manifest)
                    self.assertEqual(reader.build_session_recovery_view("session-1"), {"session_id": "session-1"})

        read_manifest.assert_called_once_with("session-1")
        recovery.assert_called_once_with("session-1")

    def test_governance_writer_delegates_transcript_and_session_writes_to_audit(self) -> None:
        with TemporaryDirectory() as tmpdir:
            writer = GovernanceWriter(RuntimePaths(tmpdir))
            entry = TranscriptEntryDelta(turn_id="turn-1", user_message="u", assistant_message="a")
            manifest = SessionManifestDelta(session_id="session-1", user_id="default", last_turn_id="turn-1", updated_at="2026-04-23T00:00:00")
            with patch.object(AuditWriter, "append_transcript_entry", return_value=Path(tmpdir, "transcripts", "2026-04-23.jsonl")) as transcript:
                with patch.object(AuditWriter, "upsert_session_manifest", return_value=Path(tmpdir, "transcripts", "sessions", "session-1.json")) as session:
                    writer.append_transcript_entry(
                        entry,
                        date_text="2026-04-23",
                        time_text="10:00",
                        request_id="req-1",
                        session_id="session-1",
                        user_id="default",
                    )
                    writer.upsert_session_manifest(manifest)

        transcript.assert_called_once()
        session.assert_called_once_with(manifest)

    def test_audit_writer_owns_user_log_memory_mirroring(self) -> None:
        with TemporaryDirectory() as tmpdir:
            writer = GovernanceWriter(RuntimePaths(tmpdir))
            path = writer.append_user_log(
                UserLogDelta(
                    request="continue",
                    outcome="done",
                    operations="ops",
                    changes="changes",
                    verification="verified",
                    deliverables="deliverables",
                    remaining="none",
                ),
                date_text="2026-04-23",
                time_text="10:30",
            )

            self.assertTrue(path.exists())
            artifacts_path = Path(tmpdir, "store", "canonical", "artifacts.jsonl")
            text = artifacts_path.read_text(encoding="utf-8")
            self.assertIn('"artifact_type": "user_log_entry"', text)
            self.assertIn('"system": "omm_audit"', text)

    def test_host_runtime_facades_stay_thin(self) -> None:
        response_facade = (ROOT / "src/omm/host/response_orchestrator.py").read_text(encoding="utf-8")
        tool_facade = (ROOT / "src/omm/host/tool_mediator.py").read_text(encoding="utf-8")

        self.assertIn("Compatibility facade", response_facade)
        self.assertIn("Compatibility facade", tool_facade)
        self.assertLessEqual(len(response_facade.strip().splitlines()), 5)
        self.assertLessEqual(len(tool_facade.strip().splitlines()), 5)

    def test_compat_surface_stays_shim_only(self) -> None:
        compat_files = sorted(path.name for path in (ROOT / "src/omm/compat").glob("*.py"))
        self.assertEqual(compat_files, ["__init__.py", "cli.py", "env.py"])


if __name__ == "__main__":
    unittest.main()
