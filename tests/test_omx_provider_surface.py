import json
import unittest
from io import StringIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from omm.cli import main
from omm.integrations.omx_provider import OmxHookProviderAdapter
from omm.runtime.settings import OmmSettings


class OmxProviderSurfaceTests(unittest.TestCase):
    def test_provider_pre_context_and_resume_packets_are_structured(self) -> None:
        with TemporaryDirectory() as tmpdir:
            settings = OmmSettings(runtime_root=tmpdir)
            provider = OmxHookProviderAdapter(settings)

            commit = provider.post_turn_commit(
                session_id="session-1",
                turn_id="turn-1",
                user_message="继续昨天的 OMM/OMX 集成",
                assistant_message="已完成 provider MVP",
                project_path="/tmp/project",
                current_goal="完成 OMM hook provider",
                active_artifacts=["/tmp/project/docs/spec.md"],
                timestamp="2026-04-23T10:00:00+08:00",
                timezone="Asia/Shanghai",
            )
            pre_context = provider.pre_context(
                user_id="default",
                query="继续昨天的 OMM/OMX 集成",
                session_id="session-1",
                project_path="/tmp/project",
            )
            resume = provider.session_resume(session_id="session-1")
            rules = provider.pre_execution_rules(
                query="实现 provider 集成",
                task_type="coding",
                session_id="session-1",
                project_path="/tmp/project",
            )

        self.assertTrue(commit["ok"])
        self.assertEqual(pre_context["provider"], "omm")
        self.assertEqual(pre_context["packet_type"], "pre_context")
        self.assertEqual(pre_context["hints"]["inject_as"], "developer_context_overlay")
        self.assertEqual(resume["packet_type"], "session_resume")
        self.assertTrue(resume["resume_ready"])
        self.assertEqual(resume["session_recovery"]["current_goal"], "完成 OMM hook provider")
        self.assertEqual(rules["packet_type"], "pre_execution_rules")
        self.assertIn("validate_omm_post_turn_commit_writes_current_turn", rules["verification_hints"])

    def test_cli_provider_command_dispatches_and_emits_envelope(self) -> None:
        with patch("omm.cli._build_settings", return_value=object()):
            with patch(
                "omm.cli.run_omx_provider_command",
                return_value={"provider": "omm", "packet_type": "pre_context", "ok": True},
            ) as provider_runtime:
                with patch("sys.stdout", new_callable=StringIO) as stdout:
                    exit_code = main(
                        [
                            "--runtime-root",
                            "/tmp/runtime",
                            "provider",
                            "omx",
                            "pre-context",
                            "--user-id",
                            "default",
                            "--query",
                            "继续集成",
                        ]
                    )

        self.assertEqual(exit_code, 0)
        provider_runtime.assert_called_once()
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["_omm"]["command"], "provider.omx.pre-context")
        self.assertTrue(payload["_omm"]["ok"])


if __name__ == "__main__":
    unittest.main()
