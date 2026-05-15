from __future__ import annotations

from typing import Any, Mapping

from omm.contracts import MemoryDelta


def ensure_memory_delta(value: MemoryDelta | Mapping[str, Any]) -> MemoryDelta:
    if isinstance(value, MemoryDelta):
        return value
    if isinstance(value, Mapping):
        return MemoryDelta.from_dict(value)
    raise TypeError("value must be a MemoryDelta or mapping")
