import unittest
from tempfile import TemporaryDirectory

from omm.memory import ContextRequest, QueryRequest, TurnRecord, build_file_backed_memory


class MemoryPhase1Tests(unittest.TestCase):
    def test_memory_import_surface(self) -> None:
        self.assertTrue(callable(build_file_backed_memory))

    def test_file_backed_memory_round_trip(self) -> None:
        with TemporaryDirectory() as tmpdir:
            memory = build_file_backed_memory(tmpdir)
            memory.ingest_turn(
                TurnRecord(
                    session_id='session-1',
                    turn_id='turn-1',
                    user_message='请开始构建新的 omm.memory',
                    assistant_message='先建立 memory 核心。',
                    timestamp='2026-04-22T03:30:00Z',
                    project_path='/tmp/project',
                )
            )

            hits = memory.query(QueryRequest(query='memory 核心', top_k=3))
            self.assertGreaterEqual(len(hits), 1)
            self.assertEqual(hits[0].source.system, 'omm.memory')

            context = memory.context(ContextRequest(query='新的 omm.memory', session_id='session-1', top_k=3))
            self.assertEqual(len(context.recent_turns), 1)
            self.assertEqual(context.recent_turns[0].turn_id, 'turn-1')


if __name__ == '__main__':
    unittest.main()
