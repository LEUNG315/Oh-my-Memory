"""Structured memory engine adapters and wrappers."""

from .base import BaseEngineAdapter
from .local_adapter import LocalEngineAdapter
from .models import (
    EngineConsolidationResult,
    EngineHealthReport,
    EngineProfileResult,
    EngineRetrievalHit,
    EngineRetrievalRequest,
    EngineRetrievalResult,
    EngineWriteRequest,
    EngineWriteResult,
)

__all__ = [
    "BaseEngineAdapter",
    "EngineConsolidationResult",
    "EngineHealthReport",
    "EngineProfileResult",
    "EngineRetrievalHit",
    "EngineRetrievalRequest",
    "EngineRetrievalResult",
    "EngineWriteRequest",
    "EngineWriteResult",
    "LocalEngineAdapter",
]
