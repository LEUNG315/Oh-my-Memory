import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from omm.bridge.omx import OmxCheckpoint, OmxTurnRecord
from omm.debug.cli import main
from omm.integrations import default_omx_sync_cursor_path, extract_turn_records


class OmxBridgeSurfaceTests(unittest.TestCase):
    def test_bridge_surface_exposes_turn_and_checkpoint_models(self) -> None:
        record = OmxTurnRecord(
            session_id="session-1",
            turn_id="turn-1",
            user_message="hello",
            assistant_message="world",
            date_text="2026-04-22",
            time_text="08:00",
        )
        checkpoint = OmxCheckpoint()

        self.assertEqual(record.dedupe_key, "session-1:turn-1")
        self.assertEqual(checkpoint.to_dict()["version"], 1)

    def test_extract_turn_records_reads_completed_codex_turn(self) -> None:
        events = [
            {
                "type": "session_meta",
                "payload": {
                    "id": "session-1",
                    "timestamp": "2026-04-22T08:00:00Z",
                    "cwd": "/tmp/project",
                },
            },
            {
                "type": "event_msg",
                "timestamp": "2026-04-22T08:01:00Z",
                "payload": {"type": "task_started", "turn_id": "turn-1"},
            },
            {
                "type": "event_msg",
                "timestamp": "2026-04-22T08:01:01Z",
                "payload": {"type": "user_message", "message": "请同步当前完成的桥接层"},
            },
            {
                "type": "turn_context",
                "payload": {
                    "turn_id": "turn-1",
                    "cwd": "/tmp/project",
                    "timezone": "Asia/Shanghai",
                    "current_date": "2026-04-22",
                },
            },
            {
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"text": "已完成当前桥接层同步。"}],
                },
            },
            {
                "type": "event_msg",
                "timestamp": "2026-04-22T08:02:00Z",
                "payload": {
                    "type": "task_complete",
                    "turn_id": "turn-1",
                    "last_agent_message": "已完成当前桥接层同步。",
                },
            },
        ]
        with TemporaryDirectory() as tmpdir:
            session_path = Path(tmpdir, "session.jsonl")
            session_path.write_text(
                "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in events),
                encoding="utf-8",
            )

            records = extract_turn_records(session_path)

        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record.session_id, "session-1")
        self.assertEqual(record.turn_id, "turn-1")
        self.assertEqual(record.user_message, "请同步当前完成的桥接层")
        self.assertEqual(record.assistant_message, "已完成当前桥接层同步。")
        self.assertEqual(record.project_path, "/tmp/project")
        self.assertEqual(record.timezone, "Asia/Shanghai")
        self.assertEqual(record.source_path, str(session_path))
        self.assertEqual(record.date_text, "2026-04-22")

    def test_default_omx_sync_cursor_path_stays_under_engine_directory(self) -> None:
        cursor = default_omx_sync_cursor_path("/tmp/omm-runtime")
        self.assertEqual(cursor, Path("/tmp/omm-runtime/engine/omx_sync_state.json"))

    def test_cli_dispatches_ingest_omx_turn_arguments(self) -> None:
        with patch("omm.debug.cli._build_settings", return_value=object()) as build_settings:
            with patch(
                "omm.debug.cli.ingest_omx_turn",
                return_value={"ok": True, "skipped": False},
            ) as ingest:
                exit_code = main(
                    [
                        "--runtime-root",
                        "/tmp/runtime",
                        "ingest-omx-turn",
                        "--session-id",
                        "session-1",
                        "--turn-id",
                        "turn-1",
                        "--user-message",
                        "hello",
                        "--assistant-message",
                        "world",
                        "--project-path",
                        "/tmp/project",
                        "--source-path",
                        "/tmp/session.jsonl",
                        "--timezone",
                        "Asia/Shanghai",
                        "--timestamp",
                        "2026-04-22T08:00:00Z",
                        "--cursor-file",
                        "/tmp/cursor.json",
                    ]
                )

        self.assertEqual(exit_code, 0)
        build_settings.assert_called_once()
        ingest.assert_called_once_with(
            build_settings.return_value,
            session_id="session-1",
            turn_id="turn-1",
            user_message="hello",
            assistant_message="world",
            date_text=None,
            time_text=None,
            project_path="/tmp/project",
            source_path="/tmp/session.jsonl",
            timezone="Asia/Shanghai",
            timestamp="2026-04-22T08:00:00Z",
            user_id="default",
            cursor_file="/tmp/cursor.json",
        )


if __name__ == "__main__":
    unittest.main()
