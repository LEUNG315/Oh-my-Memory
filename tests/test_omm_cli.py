import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from omm.cli import build_parser, main


def _subparser_choices(parser) -> set[str]:  # type: ignore[no-untyped-def]
    for action in parser._actions:
        if action.__class__.__name__ == "_SubParsersAction":
            return set(action.choices)
    return set()


def _help_output(argv: list[str]) -> str:
    buffer = StringIO()
    with redirect_stdout(buffer):
        with unittest.TestCase().assertRaises(SystemExit) as raised:
            main(argv)
    if raised.exception.code != 0:
        raise AssertionError(f"help exited with {raised.exception.code}")
    return buffer.getvalue()


class OmmCliTests(unittest.TestCase):
    def test_parser_exposes_product_command_domains(self) -> None:
        commands = _subparser_choices(build_parser())
        self.assertTrue({"memory", "bridge", "provider", "agent", "audit", "compat"}.issubset(commands))

    def test_root_help_snapshot_mentions_primary_domains(self) -> None:
        help_text = _help_output(["--help"])
        self.assertIn("memory", help_text)
        self.assertIn("bridge", help_text)
        self.assertIn("provider", help_text)
        self.assertIn("agent", help_text)
        self.assertIn("audit", help_text)
        self.assertIn("compat", help_text)

    def test_agent_help_snapshot_mentions_runtime_surfaces(self) -> None:
        help_text = _help_output(["agent", "--help"])
        self.assertIn("doctor", help_text)
        self.assertIn("respond", help_text)
        self.assertIn("skills", help_text)
        self.assertIn("mcp", help_text)
        self.assertIn("backend", help_text)

    def test_bridge_omx_sync_calls_bridge_runtime_directly(self) -> None:
        with patch("omm.cli._build_settings", return_value=object()) as build_settings:
            with patch("omm.cli.run_bridge_omx_command", return_value={"ok": True}) as bridge_runtime:
                with patch("sys.stdout", new_callable=StringIO):
                    exit_code = main(
                        [
                            "--runtime-root",
                            "/tmp/runtime",
                            "bridge",
                            "omx",
                            "sync",
                            "--sessions-root",
                            "/tmp/sessions",
                        ]
                    )

        self.assertEqual(exit_code, 0)
        build_settings.assert_called_once()
        bridge_runtime.assert_called_once()

    def test_memory_settings_uses_direct_payload_builder(self) -> None:
        with patch("omm.cli._build_settings", return_value=object()) as build_settings:
            with patch("omm.cli.build_memory_settings_payload", return_value={"ok": True}) as builder:
                with patch("sys.stdout", new_callable=StringIO):
                    exit_code = main(
                        [
                            "--runtime-root",
                            "/tmp/runtime",
                            "memory",
                            "settings",
                        ]
                    )

        self.assertEqual(exit_code, 0)
        build_settings.assert_called_once()
        builder.assert_called_once_with(build_settings.return_value, env_file=None)

    def test_memory_doctor_uses_memory_service_payload(self) -> None:
        with patch("omm.cli._build_settings", return_value=object()) as build_settings:
            with patch("omm.cli.build_memory_doctor_payload", return_value={"ok": True}) as builder:
                with patch("sys.stdout", new_callable=StringIO):
                    exit_code = main(["--runtime-root", "/tmp/runtime", "memory", "doctor"])

        self.assertEqual(exit_code, 0)
        build_settings.assert_called_once()
        builder.assert_called_once_with(build_settings.return_value, env_file=None)

    def test_agent_respond_forwards_acknowledgement_flags(self) -> None:
        result = type("Result", (), {"to_dict": lambda self: {"ok": True}})()
        with patch("omm.cli._build_settings", return_value=object()) as build_settings:
            with patch("omm.cli.generate_response", return_value=result) as generate_response:
                with patch("sys.stdout", new_callable=StringIO):
                    exit_code = main(
                        [
                            "--runtime-root",
                            "/tmp/runtime",
                            "agent",
                            "respond",
                            "--user-id",
                            "u1",
                            "--query",
                            "continue",
                            "--acknowledge-rules",
                            "--approve-backend-mutation",
                            "--backend-approval-note",
                            "approved",
                        ]
                    )

        self.assertEqual(exit_code, 0)
        build_settings.assert_called_once()
        generate_response.assert_called_once_with(
            build_settings.return_value,
            user_id="u1",
            query="continue",
            session_id=None,
            force_engine=False,
            include_prompt=False,
            acknowledge_rules=True,
            approve_backend_mutation=True,
            backend_approval_note="approved",
        )

    def test_agent_skills_show_uses_agent_service_payload(self) -> None:
        with patch("omm.cli._build_settings", return_value=object()) as build_settings:
            with patch(
                "omm.cli.build_agent_skills_show_payload",
                return_value={"ok": True, "skill": {"name": "Bridge Sync"}},
            ) as builder:
                with patch("sys.stdout", new_callable=StringIO):
                    exit_code = main(["--runtime-root", "/tmp/runtime", "agent", "skills", "show", "bridge-sync"])

        self.assertEqual(exit_code, 0)
        build_settings.assert_called_once()
        builder.assert_called_once_with(build_settings.return_value, "bridge-sync")

    def test_agent_mcp_doctor_returns_nonzero_on_registry_errors(self) -> None:
        with patch("omm.cli._build_settings", return_value=object()):
            with patch("omm.cli.build_agent_mcp_doctor_payload", return_value={"ok": False}) as builder:
                with patch("sys.stdout", new_callable=StringIO):
                    exit_code = main(["--runtime-root", "/tmp/runtime", "agent", "mcp", "doctor"])

        self.assertEqual(exit_code, 1)
        builder.assert_called_once()

    def test_bridge_omx_doctor_uses_bridge_service_payload(self) -> None:
        with patch("omm.cli._build_settings", return_value=object()) as build_settings:
            with patch("omm.cli.build_bridge_omx_doctor_payload", return_value={"ok": True}) as builder:
                with patch("sys.stdout", new_callable=StringIO):
                    exit_code = main(
                        [
                            "--runtime-root",
                            "/tmp/runtime",
                            "bridge",
                            "omx",
                            "doctor",
                            "--sessions-root",
                            "/tmp/sessions",
                        ]
                    )

        self.assertEqual(exit_code, 0)
        build_settings.assert_called_once()
        builder.assert_called_once_with(
            build_settings.return_value,
            sessions_root="/tmp/sessions",
            cursor_file=None,
        )

    def test_audit_doctor_uses_audit_service_payload(self) -> None:
        with patch("omm.cli._build_settings", return_value=object()) as build_settings:
            with patch("omm.cli.build_audit_doctor_payload", return_value={"ok": True}) as builder:
                with patch("sys.stdout", new_callable=StringIO):
                    exit_code = main(["--runtime-root", "/tmp/runtime", "audit", "doctor", "--include-snapshot"])

        self.assertEqual(exit_code, 0)
        build_settings.assert_called_once()
        builder.assert_called_once_with(build_settings.return_value, include_snapshot=True, env_file=None)

    def test_json_output_adds_consistent_omm_envelope(self) -> None:
        with patch("omm.cli._build_settings", return_value=object()):
            with patch("omm.cli.build_memory_doctor_payload", return_value={"ok": True, "health": {}}):
                with patch("sys.stdout", new_callable=StringIO) as stdout:
                    exit_code = main(["--runtime-root", "/tmp/runtime", "memory", "doctor"])

        self.assertEqual(exit_code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["_omm"]["command"], "memory.doctor")
        self.assertTrue(payload["_omm"]["ok"])

    def test_compat_debug_still_passes_through_to_compat_shim(self) -> None:
        with patch("omm.compat.cli.main", return_value=0) as compat_main:
            exit_code = main(
                [
                    "compat",
                    "debug",
                    "show-settings",
                ]
            )

        self.assertEqual(exit_code, 0)
        compat_main.assert_called_once_with(["show-settings"])


if __name__ == "__main__":
    unittest.main()
