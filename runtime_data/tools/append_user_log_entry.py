#!/usr/bin/env python3
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
from typing import Optional


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Append a user-visible log entry into runtime_data/user_logs.")
    parser.add_argument("--date", help="YYYY-MM-DD; defaults to today")
    parser.add_argument("--time", help="HH:MM; defaults to current local time")
    parser.add_argument("--request", required=True)
    parser.add_argument("--outcome", required=True)
    parser.add_argument("--operations", default="none")
    parser.add_argument("--changes", default="none")
    parser.add_argument("--verification", default="none")
    parser.add_argument("--deliverables", default="none")
    parser.add_argument("--remaining", default="none")
    parser.add_argument("--full-record", default="")
    parser.add_argument("--full-record-file")
    return parser


def normalize(value: str) -> str:
    text = value.strip()
    return text if text else "none"


def load_full_record(inline_text: str, file_path: Optional[str]) -> str:
    file_text = ""
    if file_path:
        file_text = Path(file_path).read_text(encoding="utf-8").strip()
    inline_text = inline_text.strip()
    if inline_text and file_text:
        return file_text + "\n\n" + inline_text
    return file_text or inline_text


def ensure_header(path: Path, date_text: str) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# {date_text}\n", encoding="utf-8")


def append_entry(path: Path, lines: list[str]) -> None:
    existing = path.read_text(encoding="utf-8")
    prefix = "\n\n" if existing.rstrip() else ""
    with path.open("a", encoding="utf-8") as handle:
        handle.write(prefix + "\n".join(lines).rstrip() + "\n")


def main() -> int:
    args = build_parser().parse_args()
    now = datetime.now().astimezone()
    date_text = args.date or now.strftime("%Y-%m-%d")
    time_text = args.time or now.strftime("%H:%M")

    runtime_root = Path(__file__).resolve().parent.parent
    log_path = runtime_root / "user_logs" / f"{date_text}.md"
    full_record = load_full_record(args.full_record, args.full_record_file)

    ensure_header(log_path, date_text)
    entry_lines = [
        f"- Time: `{time_text}`",
        f"  Request: {normalize(args.request)}",
        f"  Outcome: {normalize(args.outcome)}",
    ]
    if full_record:
        entry_lines.extend(
            [
                "  Full record:",
                "  ```text",
                *(f"  {line}" if line else "  " for line in full_record.splitlines()),
                "  ```",
            ]
        )
    entry_lines.extend(
        [
            f"  Operations: {normalize(args.operations)}",
            f"  Changes: {normalize(args.changes)}",
            f"  Verification: {normalize(args.verification)}",
            f"  Deliverables: {normalize(args.deliverables)}",
            f"  Remaining / notes: {normalize(args.remaining)}",
        ]
    )
    append_entry(log_path, entry_lines)
    print(f"[OK] appended oh-my-memory user log: {log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
