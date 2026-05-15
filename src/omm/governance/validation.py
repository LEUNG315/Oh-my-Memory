from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Mapping


def validate_date_text(date_text: str) -> str:
    normalized = date_text.strip()
    datetime.strptime(normalized, "%Y-%m-%d")
    return normalized


def validate_time_text(time_text: str) -> str:
    normalized = time_text.strip()
    datetime.strptime(normalized, "%H:%M")
    return normalized


def validate_week_text(week_text: str) -> str:
    normalized = week_text.strip().upper()
    match = re.fullmatch(r"(\d{4})-W(\d{2})", normalized)
    if match is None:
        raise ValueError("week_text must use YYYY-Www format")
    year = int(match.group(1))
    week = int(match.group(2))
    datetime.fromisocalendar(year, week, 1)
    return normalized


def normalize_project_name(project: str) -> str:
    normalized = " ".join(project.split()).strip()
    if not normalized:
        raise ValueError("project name must not be empty")
    return normalized


def normalize_markdown_value(value: str) -> str:
    text = value.strip()
    return text if text else "none"


def deep_merge_state(current: Mapping[str, Any], patch: Mapping[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = dict(current)
    for key, value in patch.items():
        existing = merged.get(key)
        if isinstance(existing, Mapping) and isinstance(value, Mapping):
            merged[key] = deep_merge_state(existing, value)
        else:
            merged[key] = value
    return merged
