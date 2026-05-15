from __future__ import annotations

import fnmatch
import os
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from omm.contracts import BackendPolicyViolation

from omm.host.backends.base import (
    BUILTIN_SENSITIVE_PATH_PATTERNS,
    HostToolPermissionMode,
    HostToolPolicy,
)


_READ_ONLY_TOOL_ALIASES: frozenset[str] = frozenset(
    {
        "file_read",
        "read_file",
        "grep",
        "glob",
        "tool_search",
        "web_search",
        "web_fetch",
        "skill",
        "read_mcp_resource",
        "list_mcp_resources",
        "task_get",
        "task_list",
        "task_output",
        "brief",
        "sleep",
    }
)

_READ_ONLY_COMMANDS: frozenset[str] = frozenset(
    {
        "pwd",
        "ls",
        "cat",
        "sed",
        "head",
        "tail",
        "wc",
        "stat",
        "file",
        "find",
        "rg",
        "grep",
        "cut",
        "sort",
        "uniq",
        "which",
        "whereis",
        "readlink",
        "realpath",
        "env",
        "printenv",
        "echo",
        "id",
        "whoami",
        "uname",
        "date",
        "ps",
    }
)

_READ_ONLY_GIT_SUBCOMMANDS: frozenset[str] = frozenset(
    {
        "status",
        "diff",
        "show",
        "log",
        "rev-parse",
        "branch",
        "ls-files",
        "grep",
    }
)


@dataclass(frozen=True, slots=True)
class _PermissionDecision:
    allowed: bool
    reason: str = ""
    violation_type: str | None = None


@dataclass(slots=True)
class HostToolMediator:
    workdir: Path | None = None
    tool_policy: HostToolPolicy | None = None
    mutation_approved: bool = False
    _allowed_roots: list[Path] = field(init=False, default_factory=list)

    def __post_init__(self) -> None:
        self.workdir = self.workdir.expanduser().resolve() if isinstance(self.workdir, Path) else self.workdir
        self._allowed_roots = [
            Path(item).expanduser().resolve()
            for item in (self.tool_policy.allowed_paths if self.tool_policy is not None else [])
        ]

    def inspect_backend_item(self, item: dict[str, Any]) -> BackendPolicyViolation | None:
        item_type = str(item.get("type", "")).strip()
        tool_name = self._extract_tool_name(item_type=item_type, item=item)
        command = self._extract_command(item)
        file_paths = self._extract_file_paths(item, command=command)

        for path in file_paths:
            for candidate_path in _policy_match_paths(path):
                for pattern in BUILTIN_SENSITIVE_PATH_PATTERNS:
                    if fnmatch.fnmatch(candidate_path, pattern):
                        return BackendPolicyViolation(
                            violation_type="sensitive_path",
                            reason=(
                                f"Backend activity touched sensitive path {path} "
                                f"(matched built-in pattern {pattern})."
                            ),
                            item_type=item_type,
                            tool_name=tool_name,
                            rule_pattern=pattern,
                            path=path,
                            command=command,
                        )

        aliases = self._tool_aliases(item_type=item_type, tool_name=tool_name)
        if self.tool_policy is None:
            return None

        permission_decision = self._evaluate_permission_mode(
            item_type=item_type,
            tool_name=tool_name,
            aliases=aliases,
            command=command,
        )
        if not permission_decision.allowed:
            return BackendPolicyViolation(
                violation_type=permission_decision.violation_type or "permission_denied",
                reason=permission_decision.reason,
                item_type=item_type,
                tool_name=tool_name,
                command=command,
            )

        for denied_tool in self.tool_policy.denied_tools:
            if denied_tool in aliases:
                return BackendPolicyViolation(
                    violation_type="denied_tool",
                    reason=f"Backend activity used denied tool {denied_tool}.",
                    item_type=item_type,
                    tool_name=tool_name,
                    rule_pattern=denied_tool,
                    command=command,
                )

        if self.tool_policy.allowed_tools and not aliases.intersection(self.tool_policy.allowed_tools):
            return BackendPolicyViolation(
                violation_type="tool_not_allowed",
                reason=(
                    f"Backend activity used unapproved tool {tool_name or item_type}; "
                    "only explicitly allowed tools may run."
                ),
                item_type=item_type,
                tool_name=tool_name,
                command=command,
            )

        if command:
            for pattern in self.tool_policy.denied_commands:
                if fnmatch.fnmatch(command, pattern):
                    return BackendPolicyViolation(
                        violation_type="denied_command",
                        reason=f"Backend activity ran a denied command pattern: {pattern}.",
                        item_type=item_type,
                        tool_name=tool_name,
                        rule_pattern=pattern,
                        command=command,
                    )

        for path in file_paths:
            for candidate_path in _policy_match_paths(path):
                for rule in self.tool_policy.path_rules:
                    if not rule.allow and fnmatch.fnmatch(candidate_path, rule.pattern):
                        return BackendPolicyViolation(
                            violation_type="path_rule_denied",
                            reason=f"Backend activity touched path blocked by rule {rule.pattern}.",
                            item_type=item_type,
                            tool_name=tool_name,
                            rule_pattern=rule.pattern,
                            path=path,
                            command=command,
                        )
            if self._allowed_roots and not self._path_in_allowed_roots(path):
                return BackendPolicyViolation(
                    violation_type="path_not_allowed",
                    reason="Backend activity touched a path outside the configured allowed roots.",
                    item_type=item_type,
                    tool_name=tool_name,
                    path=path,
                    command=command,
                )
        return None

    def _extract_tool_name(self, *, item_type: str, item: dict[str, Any]) -> str:
        for key in ("tool_name", "name", "tool"):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return item_type

    def _extract_command(self, item: dict[str, Any]) -> str | None:
        value = item.get("command")
        if isinstance(value, str) and value.strip():
            return value.strip()
        return None

    def _extract_file_paths(self, item: dict[str, Any], *, command: str | None) -> list[str]:
        candidates: list[str] = []
        for key in ("path", "file_path", "root", "source_path", "destination_path", "target_path"):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                normalized = self._normalize_path(value)
                if normalized is not None:
                    candidates.append(normalized)
        for value in _extract_paths_from_command(command, workdir=self.workdir):
            if value not in candidates:
                candidates.append(value)
        return candidates

    def _normalize_path(self, value: str) -> str | None:
        raw = value.strip()
        if not raw:
            return None
        path = Path(raw).expanduser()
        if not path.is_absolute():
            if self.workdir is None:
                return None
            path = self.workdir / path
        try:
            return str(path.resolve(strict=False))
        except OSError:
            return str(path)

    def _tool_aliases(self, *, item_type: str, tool_name: str) -> set[str]:
        aliases = {item for item in (item_type, tool_name) if item}
        if item_type == "command_execution":
            aliases.update({"exec_command", "bash", "shell"})
        return aliases

    def _path_in_allowed_roots(self, path_text: str) -> bool:
        target = Path(path_text)
        for root in self._allowed_roots:
            if target == root or target.is_relative_to(root):
                return True
        return False

    def _evaluate_permission_mode(
        self,
        *,
        item_type: str,
        tool_name: str,
        aliases: set[str],
        command: str | None,
    ) -> _PermissionDecision:
        mode = self.tool_policy.permission_mode
        if mode == HostToolPermissionMode.FULL_AUTO:
            return _PermissionDecision(allowed=True)
        if self._is_read_only(item_type=item_type, tool_name=tool_name, aliases=aliases, command=command):
            return _PermissionDecision(allowed=True)
        if mode == HostToolPermissionMode.PLAN:
            return _PermissionDecision(
                allowed=False,
                reason="Plan permission mode blocks mutating backend activity until the operator switches modes.",
                violation_type="plan_mode_blocked",
            )
        if self.mutation_approved:
            return _PermissionDecision(allowed=True)
        return _PermissionDecision(
            allowed=False,
            reason=(
                "Default permission mode blocks mutating backend activity pending explicit confirmation. "
                "Re-run with explicit backend mutation approval or switch to host backend permission mode `full_auto` "
                "if this stronger tool path is intentionally allowed."
            ),
            violation_type="requires_confirmation",
        )

    def _is_read_only(
        self,
        *,
        item_type: str,
        tool_name: str,
        aliases: set[str],
        command: str | None,
    ) -> bool:
        if aliases.intersection(_READ_ONLY_TOOL_ALIASES):
            return True
        if "command_execution" not in aliases:
            return False
        return _command_is_read_only(command)


def _policy_match_paths(file_path: str) -> tuple[str, ...]:
    normalized = file_path.rstrip("/")
    if not normalized:
        return (file_path,)
    return (normalized, normalized + "/")


def _extract_paths_from_command(command: str | None, *, workdir: Path | None) -> list[str]:
    if not command:
        return []
    candidates: list[str] = []
    for token in _shlex_candidates(command):
        normalized = _normalize_command_path(token, workdir=workdir)
        if normalized is not None and normalized not in candidates:
            candidates.append(normalized)
    return candidates


def _shlex_candidates(command: str) -> list[str]:
    try:
        tokens = shlex.split(command)
    except ValueError:
        return []
    candidates: list[str] = []
    for index, token in enumerate(tokens):
        if index == 0:
            continue
        if token in {"-c", "-lc", "-ic"}:
            continue
        if _looks_like_embedded_command(token):
            for nested in _shlex_candidates(token):
                if nested not in candidates:
                    candidates.append(nested)
            continue
        if token not in candidates:
            candidates.append(token)
    return candidates


def _looks_like_embedded_command(token: str) -> bool:
    return " " in token and any(marker in token for marker in ("/", "./", "../", "~/"))


def _normalize_command_path(token: str, *, workdir: Path | None) -> str | None:
    if not token:
        return None
    if token.startswith("-"):
        return None
    candidate = token.rstrip(",:;")
    if not candidate:
        return None
    if not any(marker in candidate for marker in ("/", "./", "../", "~")):
        return None
    path = Path(candidate).expanduser()
    if not path.is_absolute():
        if workdir is None:
            return None
        path = workdir / path
    try:
        return str(path.resolve(strict=False))
    except OSError:
        return str(path)


def _command_is_read_only(command: str | None) -> bool:
    if not command:
        return False
    tokens = _command_tokens(command)
    if not tokens:
        return False
    executable = os.path.basename(tokens[0])
    if executable in {"bash", "sh", "zsh"}:
        nested = _nested_shell_command(tokens)
        return _command_is_read_only(nested)
    if executable in _READ_ONLY_COMMANDS:
        return True
    if executable == "git" and len(tokens) > 1:
        return tokens[1] in _READ_ONLY_GIT_SUBCOMMANDS
    return False


def _command_tokens(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return []


def _nested_shell_command(tokens: list[str]) -> str | None:
    for index, token in enumerate(tokens[:-1]):
        if token in {"-c", "-lc", "-ic"}:
            return tokens[index + 1]
    return None
