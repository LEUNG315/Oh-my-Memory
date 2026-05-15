from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any, Mapping


@dataclass(slots=True)
class McpResource:
    resource: str
    uri: str
    title: str = ""
    description: str = ""
    policy_reason: str = ""

    def matches(self, value: str) -> bool:
        candidate = _normalize_key(value)
        if not candidate:
            return False
        return candidate in {
            _normalize_key(self.resource),
            _normalize_key(self.title),
            _normalize_key(self.uri),
        }

    def to_dict(self) -> dict[str, object]:
        return {
            "resource": self.resource,
            "uri": self.uri,
            "title": self.title,
            "description": self.description,
            "policy_reason": self.policy_reason,
        }


@dataclass(slots=True)
class McpServer:
    name: str
    transport: str = "local"
    description: str = ""
    policy_reason: str = ""
    resources: list[McpResource] = field(default_factory=list)

    def matches(self, value: str) -> bool:
        candidate = _normalize_key(value)
        if not candidate:
            return False
        return candidate == _normalize_key(self.name)

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "transport": self.transport,
            "description": self.description,
            "policy_reason": self.policy_reason,
            "resources": [resource.to_dict() for resource in self.resources],
        }


@dataclass(slots=True)
class McpRegistryIssue:
    code: str
    message: str
    severity: str = "error"
    metadata: dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "message": self.message,
            "severity": self.severity,
            "metadata": dict(self.metadata),
        }


@dataclass(slots=True)
class McpRegistry:
    runtime_root: str
    registry_path: Path
    servers: list[McpServer] = field(default_factory=list)
    issues: list[McpRegistryIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "runtime_root": self.runtime_root,
            "registry_path": str(self.registry_path),
            "schema": {
                "top_level": ["servers"],
                "server_fields": ["name", "transport", "description", "policy_reason", "resources"],
                "resource_fields": ["resource", "uri", "title", "description", "policy_reason"],
            },
            "summary": self.summary(),
            "servers": [server.to_dict() for server in self.servers],
            "issues": [issue.to_dict() for issue in self.issues],
        }

    def summary(self) -> dict[str, int]:
        return {
            "server_count": len(self.servers),
            "resource_count": sum(len(server.resources) for server in self.servers),
            "issue_count": len(self.issues),
            "error_count": sum(1 for issue in self.issues if issue.severity == "error"),
            "warning_count": sum(1 for issue in self.issues if issue.severity == "warning"),
        }

    def find_server(self, name: str) -> McpServer | None:
        for server in self.servers:
            if server.matches(name):
                return server
        return None

    def doctor(self) -> dict[str, object]:
        summary = self.summary()
        return {
            "ok": summary["error_count"] == 0,
            "runtime_root": self.runtime_root,
            "registry_path": str(self.registry_path),
            "schema": {
                "top_level": ["servers"],
                "server_fields": ["name", "transport", "description", "policy_reason", "resources"],
                "resource_fields": ["resource", "uri", "title", "description", "policy_reason"],
            },
            "summary": summary,
            "issues": [issue.to_dict() for issue in self.issues],
        }


def load_mcp_registry(
    runtime_root: str | Path,
    *,
    server: str | None = None,
    resource: str | None = None,
) -> McpRegistry:
    root = Path(runtime_root).expanduser()
    registry_path = root / "mcp" / "registry.json"
    issues: list[McpRegistryIssue] = []
    if not registry_path.exists():
        return McpRegistry(runtime_root=str(root), registry_path=registry_path, servers=[], issues=issues)
    try:
        payload = json.loads(registry_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        issues.append(
            McpRegistryIssue(
                code="invalid_json",
                message=f"MCP registry contains invalid JSON: {registry_path}",
                metadata={"error": str(exc)},
            )
        )
        return McpRegistry(runtime_root=str(root), registry_path=registry_path, servers=[], issues=issues)
    servers = _parse_servers(payload, issues=issues)
    filtered_servers = _filter_servers(servers, server=server, resource=resource)
    return McpRegistry(runtime_root=str(root), registry_path=registry_path, servers=filtered_servers, issues=issues)


def _parse_servers(payload: Any, *, issues: list[McpRegistryIssue]) -> list[McpServer]:
    servers: list[McpServer] = []
    if not isinstance(payload, Mapping):
        issues.append(
            McpRegistryIssue(
                code="invalid_registry_shape",
                message="MCP registry root must be an object",
            )
        )
        return servers
    raw_servers = payload.get("servers", [])
    if not isinstance(raw_servers, list):
        issues.append(
            McpRegistryIssue(
                code="invalid_servers",
                message="MCP registry field `servers` must be a list",
            )
        )
        return servers
    seen_names: dict[str, int] = {}
    for index, item in enumerate(raw_servers):
        if not isinstance(item, Mapping):
            issues.append(
                McpRegistryIssue(
                    code="invalid_server_entry",
                    message="MCP server entries must be objects",
                    metadata={"index": index},
                )
            )
            continue
        name = str(item.get("name", "")).strip()
        if not name:
            issues.append(
                McpRegistryIssue(
                    code="missing_server_name",
                    message="MCP server entry is missing `name`",
                    metadata={"index": index},
                )
            )
            continue
        normalized_name = _normalize_key(name)
        seen_names[normalized_name] = seen_names.get(normalized_name, 0) + 1
        transport = str(item.get("transport", "local")).strip() or "local"
        raw_resources = item.get("resources", [])
        resources: list[McpResource] = []
        if not isinstance(raw_resources, list):
            issues.append(
                McpRegistryIssue(
                    code="invalid_resources",
                    message=f"MCP server `{name}` has a non-list `resources` field",
                    metadata={"server": name},
                )
            )
            raw_resources = []
        for resource_index, entry in enumerate(raw_resources):
            if not isinstance(entry, Mapping):
                issues.append(
                    McpRegistryIssue(
                        code="invalid_resource_entry",
                        message=f"MCP resource entry for `{name}` must be an object",
                        metadata={"server": name, "index": resource_index},
                    )
                )
                continue
            resource_name = str(entry.get("resource") or entry.get("name") or entry.get("title") or "").strip()
            uri = str(entry.get("uri", "")).strip()
            if not resource_name or not uri:
                issues.append(
                    McpRegistryIssue(
                        code="invalid_resource",
                        message=f"MCP resource for `{name}` must include both `resource` and `uri`",
                        metadata={"server": name, "index": resource_index},
                    )
                )
                continue
            resources.append(
                McpResource(
                    resource=resource_name,
                    uri=uri,
                    title=str(entry.get("title", "")).strip(),
                    description=str(entry.get("description", "")).strip(),
                    policy_reason=str(entry.get("policy_reason", "")).strip(),
                )
            )
        servers.append(
            McpServer(
                name=name,
                transport=transport,
                description=str(item.get("description", "")).strip(),
                policy_reason=str(item.get("policy_reason", "")).strip(),
                resources=resources,
            )
        )
    for server_name, count in seen_names.items():
        if count > 1:
            issues.append(
                McpRegistryIssue(
                    code="duplicate_server_name",
                    message="MCP registry defines the same server multiple times",
                    metadata={"server": server_name, "count": count},
                )
            )
    return servers


def _filter_servers(servers: list[McpServer], *, server: str | None, resource: str | None) -> list[McpServer]:
    filtered: list[McpServer] = []
    for item in servers:
        if server and not item.matches(server):
            continue
        resources = item.resources
        if resource:
            resources = [entry for entry in resources if entry.matches(resource)]
            if not resources:
                continue
        filtered.append(
            McpServer(
                name=item.name,
                transport=item.transport,
                description=item.description,
                policy_reason=item.policy_reason,
                resources=resources,
            )
        )
    return filtered


def _normalize_key(value: str) -> str:
    return "".join(ch if ch.isalnum() else "-" for ch in str(value).strip().lower()).strip("-")
