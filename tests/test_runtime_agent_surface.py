import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from omm.host import HostToolMediator, HostToolPermissionMode, HostToolPolicy
from omm.runtime.agent.session import build_session_recovery_view
from omm.runtime.respond import generate_response, materialize_response_transcript


class _FakeResponseRunResult:
    def __init__(self) -> None:
        self.context = SimpleNamespace(query="生成响应")

    def to_transcript_entry(self, **kwargs):  # type: ignore[no-untyped-def]
        return {"turn_id": kwargs["turn_id"], "user_message": kwargs.get("user_message")}


class RuntimeAgentSurfaceTests(unittest.TestCase):
    def test_generate_response_delegates_to_orchestrator(self) -> None:
        settings = SimpleNamespace(max_engine_hits=7)
        result = object()
        orchestrator = SimpleNamespace(run=lambda **kwargs: result)

        with patch("omm.runtime.agent.response.build_response_orchestrator", return_value=orchestrator) as builder:
            payload = generate_response(
                settings,
                user_id="user-1",
                query="继续优化",
                session_id="session-1",
                include_prompt=True,
                acknowledge_rules=True,
                approve_backend_mutation=True,
                backend_approval_note="approved",
            )

        self.assertIs(payload, result)
        builder.assert_called_once_with(settings)

    def test_materialize_response_transcript_skips_session_manifest_without_session_id(self) -> None:
        settings = SimpleNamespace()
        fake_result = _FakeResponseRunResult()

        with patch("omm.runtime.agent.response.generate_response", return_value=fake_result):
            result, entry, session_manifest = materialize_response_transcript(
                settings,
                turn_id="turn-1",
                user_id="user-1",
                query="生成响应",
                user_message="继续",
            )

        self.assertIs(result, fake_result)
        self.assertEqual(entry["turn_id"], "turn-1")
        self.assertIsNone(session_manifest)

    def test_tool_mediator_allows_read_only_command_in_default_mode(self) -> None:
        mediator = HostToolMediator(
            workdir=Path("/tmp/workspace"),
            tool_policy=HostToolPolicy(permission_mode=HostToolPermissionMode.DEFAULT),
        )

        violation = mediator.inspect_backend_item(
            {
                "type": "command_execution",
                "command": "rg bridge src/omm",
            }
        )

        self.assertIsNone(violation)

    def test_tool_mediator_blocks_mutating_command_without_approval(self) -> None:
        mediator = HostToolMediator(
            workdir=Path("/tmp/workspace"),
            tool_policy=HostToolPolicy(permission_mode=HostToolPermissionMode.DEFAULT),
        )

        violation = mediator.inspect_backend_item(
            {
                "type": "command_execution",
                "command": "python scripts/rewrite.py",
            }
        )

        self.assertIsNotNone(violation)
        self.assertEqual(violation.violation_type, "requires_confirmation")

    def test_session_recovery_view_falls_back_to_legacy_reader_without_recursion(self) -> None:
        settings = SimpleNamespace(runtime_root=Path('/tmp/runtime'))
        legacy_reader = SimpleNamespace(build_session_recovery_view=lambda session_id: {"session_id": session_id, "source": "legacy"})

        with patch("omm.runtime.agent.session.build_memory_session_recovery_view", return_value=None):
            with patch("omm.runtime.agent.session._build_legacy_governance_reader", return_value=legacy_reader):
                payload = build_session_recovery_view(settings, "session-1")

        self.assertEqual(payload, {"session_id": "session-1", "source": "legacy"})


if __name__ == "__main__":
    unittest.main()
