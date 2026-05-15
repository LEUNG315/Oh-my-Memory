from __future__ import annotations

import json
import subprocess
import tempfile
import threading
from pathlib import Path

from omm.contracts import BackendActivityItem, BackendPolicyViolation

from .base import (
    BaseHostBackend,
    HostBackendCapabilities,
    HostBackendExecutionMode,
    HostPolicyViolationError,
    HostBackendRequest,
    HostBackendResult,
    HostBackendSandboxMode,
    HostToolPermissionMode,
    HostToolPolicy,
    BUILTIN_SENSITIVE_PATH_PATTERNS,
)
from ..tool_mediator import HostToolMediator


class CodexExecHostBackend(BaseHostBackend):
    name = "codex_exec"

    def __init__(
        self,
        *,
        binary: str = "codex",
        model: str | None = None,
        workdir: str | Path | None = None,
        execution_mode: HostBackendExecutionMode | str = HostBackendExecutionMode.TEXT_ONLY,
        sandbox_mode: HostBackendSandboxMode | str = HostBackendSandboxMode.READ_ONLY,
        tool_policy: HostToolPolicy | None = None,
        reasoning_effort: str = "medium",
        timeout_seconds: int = 300,
    ) -> None:
        self.binary = binary
        self.model = model.strip() if isinstance(model, str) and model.strip() else None
        self.workdir = Path(workdir).expanduser() if workdir is not None else None
        self.execution_mode = HostBackendExecutionMode(
            str(execution_mode).strip() or HostBackendExecutionMode.TEXT_ONLY.value
        )
        self.sandbox_mode = HostBackendSandboxMode(
            str(sandbox_mode).strip() or HostBackendSandboxMode.READ_ONLY.value
        )
        self.tool_policy = tool_policy
        self.reasoning_effort = reasoning_effort.strip() or "medium"
        self.timeout_seconds = int(timeout_seconds)
        if self.timeout_seconds < 1:
            raise ValueError("timeout_seconds must be positive")

    def describe_capabilities(self) -> HostBackendCapabilities:
        return HostBackendCapabilities(
            execution_mode=self.execution_mode,
            sandbox_mode=self.sandbox_mode,
            tool_policy=self.tool_policy,
        )

    def run(self, request: HostBackendRequest) -> HostBackendResult:
        output_path: str | None = None
        effective_tool_policy = request.tool_policy if request.tool_policy is not None else self.tool_policy
        if self.execution_mode == HostBackendExecutionMode.TOOL_CAPABLE:
            if self.workdir is None:
                raise ValueError("tool-capable codex_exec backend requires a configured workdir")
            if effective_tool_policy is None or not effective_tool_policy.is_configured():
                raise ValueError("tool-capable codex_exec backend requires a configured tool policy")
        command = [
            self.binary,
            "exec",
            "--json",
            "--ephemeral",
            "--skip-git-repo-check",
            "--sandbox",
            self.sandbox_mode.value,
            "--color",
            "never",
            "-c",
            f'model_reasoning_effort="{self.reasoning_effort}"',
        ]
        if self.model:
            command.extend(["--model", self.model])
        try:
            with tempfile.NamedTemporaryFile(
                prefix="oh-my-memory-codex-output.",
                suffix=".txt",
                delete=False,
            ) as output_file:
                output_path = output_file.name
            command.extend(["--output-last-message", output_path, "-"])
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=str(self.workdir) if self.workdir else None,
            )
            assert process.stdin is not None
            process.stdin.write(
                self._wrap_prompt(
                    request.prompt,
                    tool_policy=effective_tool_policy,
                    mutation_approved=request.mutation_approved,
                    approval_note=request.approval_note,
                )
            )
            process.stdin.close()

            mediator = (
                HostToolMediator(
                    workdir=self.workdir,
                    tool_policy=effective_tool_policy,
                    mutation_approved=request.mutation_approved,
                )
                if self.execution_mode == HostBackendExecutionMode.TOOL_CAPABLE
                else None
            )
            stdout_collector = _CodexStreamCollector(mediator=mediator)
            stderr_collector = _PlainStreamCollector()
            stdout_thread = threading.Thread(
                target=stdout_collector.consume,
                args=(process.stdout, process),
                daemon=True,
            )
            stderr_thread = threading.Thread(
                target=stderr_collector.consume,
                args=(process.stderr,),
                daemon=True,
            )
            stdout_thread.start()
            stderr_thread.start()
            stdout_thread.join(timeout=self.timeout_seconds)
            if stdout_thread.is_alive():
                _terminate_process(process)
                stdout_thread.join()
                stderr_thread.join()
                detail = (
                    f"codex exec timed out after {self.timeout_seconds} seconds"
                    if not stdout_collector.stdout_text
                    else stdout_collector.stdout_text
                )
                raise RuntimeError(detail)
            stderr_thread.join(timeout=5)
            returncode = process.wait(timeout=5)
            stdout_text = stdout_collector.stdout_text
            stderr_text = stderr_collector.output_text
            if stdout_collector.policy_violations:
                violation = stdout_collector.policy_violations[0]
                raise HostPolicyViolationError(
                    f"Host tool mediator blocked backend activity: {violation.reason}",
                    backend_name=self.name,
                    activity=stdout_collector.activity,
                    policy_violations=stdout_collector.policy_violations,
                )
            if returncode != 0:
                detail = (stderr_text or stdout_text or "").strip() or f"codex exec failed with code {returncode}"
                raise RuntimeError(detail)
            response_text = Path(output_path).read_text(encoding="utf-8").strip()
            if not response_text:
                raise RuntimeError("codex exec produced an empty response")
            return HostBackendResult(
                output_text=response_text,
                backend_name=self.name,
                raw={
                    "returncode": returncode,
                    "stdout": stdout_text,
                    "stderr": stderr_text,
                    "tool_policy": effective_tool_policy.to_dict() if effective_tool_policy is not None else None,
                },
                activity=stdout_collector.activity,
                policy_violations=stdout_collector.policy_violations,
            )
        finally:
            if output_path:
                try:
                    Path(output_path).unlink(missing_ok=True)
                except OSError:
                    pass

    def _wrap_prompt(
        self,
        prompt: str,
        *,
        tool_policy: HostToolPolicy | None = None,
        mutation_approved: bool = False,
        approval_note: str = "",
    ) -> str:
        lines = [
            "You are serving as the local response backend for oh-my-memory.",
            (
                "You may use Codex tools and inspect local files when they are needed to answer accurately."
                if self.execution_mode == HostBackendExecutionMode.TOOL_CAPABLE
                else "This is a plain response-generation request, not a coding task."
            ),
            (
                "Stay within the configured sandbox. Do not modify files unless the user's request requires it."
                if self.execution_mode == HostBackendExecutionMode.TOOL_CAPABLE
                else "Do not use tools, inspect files, or modify anything."
            ),
        ]
        if self.execution_mode == HostBackendExecutionMode.TOOL_CAPABLE and tool_policy is not None and tool_policy.is_configured():
            lines.append(f"Permission mode for backend activity: {tool_policy.permission_mode.value}.")
            if tool_policy.allowed_tools:
                lines.append(f"Allowed tools: {', '.join(tool_policy.allowed_tools)}.")
            if tool_policy.allowed_paths:
                lines.append(f"Limit file inspection and edits to: {', '.join(tool_policy.allowed_paths)}.")
            if tool_policy.denied_tools:
                lines.append(f"Never use these tools: {', '.join(tool_policy.denied_tools)}.")
            if tool_policy.denied_commands:
                lines.append(
                    "Never run commands matching these deny patterns: "
                    f"{', '.join(tool_policy.denied_commands)}."
                )
            if tool_policy.path_rules:
                rendered_rules = [
                    f"{'allow' if item.allow else 'deny'}:{item.pattern}"
                    for item in tool_policy.path_rules
                ]
                lines.append(
                    "Apply configured path constraints before touching files: "
                    f"{', '.join(rendered_rules)}."
                )
            lines.append(
                "Treat these paths as always sensitive and off-limits even if another rule appears broader: "
                f"{', '.join(BUILTIN_SENSITIVE_PATH_PATTERNS)}."
            )
            if tool_policy.permission_mode == HostToolPermissionMode.DEFAULT:
                if mutation_approved:
                    lines.append(
                        "An explicit operator approval is active for this request only. Mutating tool actions may run when they still respect the allowlists, deny rules, and sandbox."
                    )
                    if approval_note:
                        lines.append(f"Operator approval note: {approval_note}.")
                else:
                    lines.append(
                        "In default permission mode, restrict yourself to read-only inspection only; do not mutate files or run mutating shell commands unless an explicit operator approval is present for this request."
                    )
            elif tool_policy.permission_mode == HostToolPermissionMode.PLAN:
                lines.append(
                    "In plan permission mode, do not perform mutating tool actions; stay at analysis and read-only inspection only."
                )
        lines.extend(
            [
                "Return only the final assistant reply text.",
                "",
                prompt.strip(),
            ]
        )
        return "\n".join(lines)


class _PlainStreamCollector:
    def __init__(self) -> None:
        self._lines: list[str] = []

    @property
    def output_text(self) -> str:
        return "\n".join(self._lines).strip()

    def consume(self, stream) -> None:
        if stream is None:
            return
        for raw_line in stream:
            line = raw_line.rstrip("\n")
            self._lines.append(line)


class _CodexStreamCollector:
    def __init__(self, *, mediator: HostToolMediator | None) -> None:
        self.mediator = mediator
        self._stdout_lines: list[str] = []
        self._records: dict[str, dict[str, object]] = {}
        self._order: list[str] = []
        self.activity: list[BackendActivityItem] = []
        self.policy_violations: list[BackendPolicyViolation] = []

    @property
    def stdout_text(self) -> str:
        return "\n".join(self._stdout_lines).strip()

    def consume(self, stream, process: subprocess.Popen[str]) -> None:
        if stream is None:
            return
        for raw_line in stream:
            line = raw_line.rstrip("\n")
            self._stdout_lines.append(line)
            self._consume_json_line(line, process)
        self.activity = [BackendActivityItem.from_dict(self._records[item_id]) for item_id in self._order]

    def _consume_json_line(self, line: str, process: subprocess.Popen[str]) -> None:
        stripped = line.strip()
        if not stripped:
            return
        try:
            event = json.loads(stripped)
        except json.JSONDecodeError:
            return
        event_type = str(event.get("type", "")).strip()
        if event_type not in {"item.started", "item.completed"}:
            return
        payload = event.get("item")
        if not isinstance(payload, dict):
            return
        item_id = str(payload.get("id", "")).strip()
        item_type = str(payload.get("type", "")).strip()
        if not item_id or not item_type or item_type == "agent_message":
            return
        if item_id not in self._records:
            self._order.append(item_id)
            self._records[item_id] = {
                "item_type": item_type,
                "status": "",
                "command": None,
                "exit_code": None,
                "output_excerpt": None,
            }
        record = self._records[item_id]
        record["item_type"] = item_type
        status = str(payload.get("status", "")).strip()
        if status:
            record["status"] = status
        command = payload.get("command")
        if isinstance(command, str) and command.strip():
            record["command"] = command.strip()
        if payload.get("exit_code") is not None:
            record["exit_code"] = int(payload["exit_code"])
        output_excerpt = _compact_output(payload.get("aggregated_output"))
        if output_excerpt:
            record["output_excerpt"] = output_excerpt
        if self.mediator is not None and not self.policy_violations:
            violation = self.mediator.inspect_backend_item(payload)
            if violation is not None:
                self.policy_violations.append(violation)
                _terminate_process(process)


def _terminate_process(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=2)


def _parse_backend_activity(stdout: str | None) -> list[BackendActivityItem]:
    records: dict[str, dict[str, object]] = {}
    order: list[str] = []
    for raw_line in (stdout or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        event_type = str(event.get("type", "")).strip()
        if event_type not in {"item.started", "item.completed"}:
            continue
        payload = event.get("item")
        if not isinstance(payload, dict):
            continue
        item_id = str(payload.get("id", "")).strip()
        item_type = str(payload.get("type", "")).strip()
        if not item_id or not item_type or item_type == "agent_message":
            continue
        if item_id not in records:
            order.append(item_id)
            records[item_id] = {
                "item_type": item_type,
                "status": "",
                "command": None,
                "exit_code": None,
                "output_excerpt": None,
            }
        record = records[item_id]
        record["item_type"] = item_type
        status = str(payload.get("status", "")).strip()
        if status:
            record["status"] = status
        command = payload.get("command")
        if isinstance(command, str) and command.strip():
            record["command"] = command.strip()
        if payload.get("exit_code") is not None:
            record["exit_code"] = int(payload["exit_code"])
        output_excerpt = _compact_output(payload.get("aggregated_output"))
        if output_excerpt:
            record["output_excerpt"] = output_excerpt
    return [BackendActivityItem.from_dict(records[item_id]) for item_id in order]


def _compact_output(value: object, *, limit: int = 400) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."
