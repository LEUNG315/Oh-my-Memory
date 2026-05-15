import argparse
import unittest

from omm.debug.cli import build_parser


def _subparser_choices(parser: argparse.ArgumentParser) -> set[str]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return set(action.choices)
    return set()


class DebugCliSurfaceTests(unittest.TestCase):
    def test_parser_keeps_core_standalone_commands(self) -> None:
        commands = _subparser_choices(build_parser())
        self.assertTrue(
            {
                "show-settings",
                "doctor",
                "prepare-context",
                "query-memory",
                "prepare-plan",
                "generate-response",
                "ingest-omx-turn",
                "sync-from-omx",
                "watch-omx-turns",
                "run-smoke",
            }.issubset(commands)
        )


if __name__ == "__main__":
    unittest.main()
