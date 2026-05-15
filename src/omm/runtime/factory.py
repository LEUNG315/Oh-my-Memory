from __future__ import annotations

from omm.adapters import EngineCommitter, GovernanceCommitter, HeartbeatCommitter
from omm.engine import BaseEngineAdapter, LocalEngineAdapter
from omm.governance import GovernanceReader, GovernanceWriter, RuntimePaths
from omm.host import (
    BaseHostBackend,
    CodexExecHostBackend,
    ContextBuilder,
    HostClarifier,
    HostConstraintLearner,
    HostHeartbeatOrchestrator,
    HostPlanPreparer,
    HostPreferenceLearner,
    MockHostBackend,
    RetrievalPolicy,
)
from omm.runtime.agent.policy import build_host_tool_policy
from omm.runtime.agent.response_orchestrator import HostResponseOrchestrator

from .settings import OmmSettings, HostBackendMode
from .memory_bridge import MemoryAwareContextBuilder, MemoryNativeGovernanceReader


def build_runtime_paths(settings: OmmSettings) -> RuntimePaths:
    return RuntimePaths(settings.runtime_root)


def build_governance_reader(settings: OmmSettings) -> GovernanceReader:
    return MemoryNativeGovernanceReader(
        settings=settings,
        legacy_reader=GovernanceReader(build_runtime_paths(settings)),
    )


def build_governance_writer(settings: OmmSettings) -> GovernanceWriter:
    return GovernanceWriter(build_runtime_paths(settings))


def build_engine_adapter(settings: OmmSettings) -> BaseEngineAdapter | None:
    if not settings.enable_engine:
        return None
    return LocalEngineAdapter(
        runtime_root=settings.runtime_root,
        retrieval_mode=settings.engine_retrieval_mode.value,
        semantic_recall_limit=settings.engine_semantic_recall_limit,
    )


def build_context_builder(settings: OmmSettings) -> ContextBuilder:
    return MemoryAwareContextBuilder(
        settings=settings,
        governance_reader=build_governance_reader(settings),
        engine_adapter=build_engine_adapter(settings),
    )


def build_retrieval_policy(settings: OmmSettings) -> RetrievalPolicy:
    return RetrievalPolicy()


def build_preference_learner(settings: OmmSettings) -> HostPreferenceLearner:
    return HostPreferenceLearner(governance_reader=build_governance_reader(settings))


def build_constraint_learner(settings: OmmSettings) -> HostConstraintLearner:
    return HostConstraintLearner(governance_reader=build_governance_reader(settings))


def build_plan_preparer(settings: OmmSettings) -> HostPlanPreparer:
    return HostPlanPreparer(governance_reader=build_governance_reader(settings))


def build_clarifier(settings: OmmSettings) -> HostClarifier:
    return HostClarifier(plan_preparer=build_plan_preparer(settings))


def build_host_backend(settings: OmmSettings) -> BaseHostBackend | None:
    if not settings.enable_host_llm:
        return None
    if settings.host_backend_mode == HostBackendMode.NONE:
        return None
    tool_policy = build_host_tool_policy(settings)
    if settings.host_backend_mode == HostBackendMode.MOCK:
        return MockHostBackend(
            execution_mode=settings.host_backend_execution_mode,
            sandbox_mode=settings.host_backend_sandbox_mode,
            tool_policy=tool_policy,
        )
    if settings.host_backend_mode == HostBackendMode.CODEX_EXEC:
        return CodexExecHostBackend(
            binary=settings.host_backend_binary,
            model=settings.host_backend_model,
            workdir=settings.host_backend_workdir,
            execution_mode=settings.host_backend_execution_mode,
            sandbox_mode=settings.host_backend_sandbox_mode,
            tool_policy=tool_policy,
            reasoning_effort=settings.host_backend_reasoning_effort,
            timeout_seconds=settings.host_backend_timeout_seconds,
        )
    raise NotImplementedError(f"Unsupported host backend mode: {settings.host_backend_mode.value}")


def build_heartbeat_committer(settings: OmmSettings) -> HeartbeatCommitter:
    governance_committer = GovernanceCommitter(build_governance_writer(settings))
    engine_adapter = build_engine_adapter(settings)
    engine_committer = EngineCommitter(engine_adapter) if engine_adapter is not None else None
    return HeartbeatCommitter(
        governance_committer=governance_committer,
        engine_committer=engine_committer,
    )


def build_host_heartbeat_orchestrator(settings: OmmSettings) -> HostHeartbeatOrchestrator:
    return HostHeartbeatOrchestrator(
        context_builder=build_context_builder(settings),
        retrieval_policy=build_retrieval_policy(settings),
        preference_learner=build_preference_learner(settings),
        constraint_learner=build_constraint_learner(settings),
        heartbeat_committer=build_heartbeat_committer(settings),
    )


def build_response_orchestrator(settings: OmmSettings) -> HostResponseOrchestrator:
    return HostResponseOrchestrator(
        context_builder=build_context_builder(settings),
        retrieval_policy=build_retrieval_policy(settings),
        backend=build_host_backend(settings),
    )
