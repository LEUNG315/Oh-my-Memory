from __future__ import annotations

from .base import (
    BaseHostBackend,
    HostBackendCapabilities,
    HostBackendExecutionMode,
    HostBackendRequest,
    HostBackendResult,
    HostBackendSandboxMode,
    HostToolPolicy,
)


class MockHostBackend(BaseHostBackend):
    name = "mock"

    def __init__(
        self,
        *,
        execution_mode: HostBackendExecutionMode | str = HostBackendExecutionMode.TEXT_ONLY,
        sandbox_mode: HostBackendSandboxMode | str = HostBackendSandboxMode.READ_ONLY,
        tool_policy: HostToolPolicy | None = None,
    ) -> None:
        self.execution_mode = HostBackendExecutionMode(
            str(execution_mode).strip() or HostBackendExecutionMode.TEXT_ONLY.value
        )
        self.sandbox_mode = HostBackendSandboxMode(
            str(sandbox_mode).strip() or HostBackendSandboxMode.READ_ONLY.value
        )
        self.tool_policy = tool_policy

    def describe_capabilities(self) -> HostBackendCapabilities:
        return HostBackendCapabilities(
            execution_mode=self.execution_mode,
            sandbox_mode=self.sandbox_mode,
            tool_policy=self.tool_policy,
        )

    def run(self, request: HostBackendRequest) -> HostBackendResult:
        query = str(request.metadata.get("query", "")).strip() or "the request"
        fragments = [
            str(item).strip()
            for item in (
                list(request.metadata.get("engine_fragments", [])) + list(request.metadata.get("governance_fragments", []))
            )
            if str(item).strip()
        ]
        if fragments:
            content = " | ".join(fragments[:2])
            text = f"Mock response for '{query}': {content}"
        else:
            text = f"Mock response for '{query}': no relevant memory context was available."
        return HostBackendResult(
            output_text=text,
            backend_name=self.name,
            raw={
                "purpose": request.purpose.value,
                "tool_policy": request.tool_policy.to_dict() if request.tool_policy is not None else None,
            },
        )
