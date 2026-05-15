from __future__ import annotations

from abc import ABC, abstractmethod

from .models import (
    EngineConsolidationResult,
    EngineHealthReport,
    EngineProfileResult,
    EngineRetrievalRequest,
    EngineRetrievalResult,
    EngineWriteRequest,
    EngineWriteResult,
)


class BaseEngineAdapter(ABC):
    @abstractmethod
    def add_memory(self, request: EngineWriteRequest) -> EngineWriteResult:
        raise NotImplementedError

    @abstractmethod
    def retrieve_memory(self, request: EngineRetrievalRequest) -> EngineRetrievalResult:
        raise NotImplementedError

    @abstractmethod
    def refresh_profile(self, *, user_id: str) -> EngineProfileResult:
        raise NotImplementedError

    @abstractmethod
    def consolidate(self, *, user_id: str, session_id: str) -> EngineConsolidationResult:
        raise NotImplementedError

    @abstractmethod
    def get_stats(self, *, user_id: str | None = None, session_id: str | None = None) -> dict[str, int]:
        raise NotImplementedError

    @abstractmethod
    def doctor(self) -> EngineHealthReport:
        raise NotImplementedError
