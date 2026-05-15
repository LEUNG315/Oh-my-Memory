from __future__ import annotations

from typing import Sequence

from omm.debug.cli import main as debug_main


def main(argv: Sequence[str] | None = None) -> int:
    return debug_main(argv)
