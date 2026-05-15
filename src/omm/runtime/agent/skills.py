from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any


@dataclass(slots=True)
class SkillMetadata:
    name: str
    path: str
    description: str = ""
    category: str = ""
    tags: list[str] = field(default_factory=list)
    version: str = ""
    entry: str = ""
    summary: str = ""
    source: str = "runtime_file"

    @property
    def normalized_name(self) -> str:
        return _normalize_key(self.name or Path(self.path).stem)

    def matches(self, value: str) -> bool:
        candidate = _normalize_key(value)
        if not candidate:
            return False
        keys = {
            self.normalized_name,
            _normalize_key(Path(self.path).stem),
            _normalize_key(self.entry),
        }
        return candidate in keys

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "path": self.path,
            "description": self.description,
            "category": self.category,
            "tags": list(self.tags),
            "version": self.version,
            "entry": self.entry,
            "summary": self.summary,
            "source": self.source,
        }


@dataclass(slots=True)
class SkillRegistryIssue:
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
class SkillRegistry:
    runtime_root: str
    index_path: Path
    skills: list[SkillMetadata] = field(default_factory=list)
    issues: list[SkillRegistryIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "runtime_root": self.runtime_root,
            "index_path": str(self.index_path),
            "schema": {
                "manifest_format": "markdown_front_matter",
                "fields": ["name", "description", "category", "tags", "version", "entry"],
            },
            "summary": self.summary(),
            "skills": [skill.to_dict() for skill in self.skills],
            "issues": [issue.to_dict() for issue in self.issues],
        }

    def summary(self) -> dict[str, int]:
        return {
            "skill_count": len(self.skills),
            "issue_count": len(self.issues),
            "error_count": sum(1 for issue in self.issues if issue.severity == "error"),
            "warning_count": sum(1 for issue in self.issues if issue.severity == "warning"),
        }

    def find(self, name: str) -> SkillMetadata | None:
        for skill in self.skills:
            if skill.matches(name):
                return skill
        return None

    def doctor(self) -> dict[str, object]:
        summary = self.summary()
        return {
            "ok": summary["error_count"] == 0,
            "runtime_root": self.runtime_root,
            "index_path": str(self.index_path),
            "schema": {
                "manifest_format": "markdown_front_matter",
                "fields": ["name", "description", "category", "tags", "version", "entry"],
            },
            "summary": summary,
            "issues": [issue.to_dict() for issue in self.issues],
        }


def load_runtime_skills(runtime_root: str | Path) -> SkillRegistry:
    root = Path(runtime_root).expanduser()
    skills_dir = root / "skills"
    index_path = skills_dir / "INDEX.md"
    skills: list[SkillMetadata] = []
    issues: list[SkillRegistryIssue] = []
    linked_paths: dict[str, int] = {}

    for skill_path in sorted(skills_dir.glob("*.md")):
        if skill_path.name == "INDEX.md":
            continue
        record, record_issues = _build_skill_metadata(skill_path, skills_dir)
        skills.append(record)
        issues.extend(record_issues)

    for _, rel_path in _index_links(index_path):
        linked_paths[rel_path] = linked_paths.get(rel_path, 0) + 1
        skill_path = skills_dir / rel_path
        if not skill_path.exists():
            issues.append(
                SkillRegistryIssue(
                    code="broken_index_link",
                    message=f"Skills index points at a missing file: {rel_path}",
                    metadata={"index_path": str(index_path), "target": rel_path},
                )
            )

    if index_path.exists():
        for skill in skills:
            relative = Path(skill.path).relative_to(skills_dir).as_posix()
            if relative not in linked_paths:
                issues.append(
                    SkillRegistryIssue(
                        code="missing_from_index",
                        message=f"Skill file is not linked from INDEX.md: {relative}",
                        severity="warning",
                        metadata={"path": skill.path},
                    )
                )

    for rel_path, count in linked_paths.items():
        if count > 1:
            issues.append(
                SkillRegistryIssue(
                    code="duplicate_index_link",
                    message=f"Skills index links the same file multiple times: {rel_path}",
                    metadata={"target": rel_path, "count": count},
                )
            )

    duplicates: dict[str, list[str]] = {}
    for skill in skills:
        duplicates.setdefault(skill.normalized_name, []).append(skill.path)
    for paths in duplicates.values():
        if len(paths) > 1:
            issues.append(
                SkillRegistryIssue(
                    code="duplicate_skill_name",
                    message="Multiple skill manifests resolve to the same skill name",
                    metadata={"paths": paths},
                )
            )

    skills.sort(key=lambda item: (item.normalized_name, item.path))
    return SkillRegistry(runtime_root=str(root), index_path=index_path, skills=skills, issues=issues)


def _build_skill_metadata(path: Path, skills_dir: Path) -> tuple[SkillMetadata, list[SkillRegistryIssue]]:
    issues: list[SkillRegistryIssue] = []
    text = path.read_text(encoding="utf-8")
    manifest, body, manifest_issues = _read_skill_manifest(text, path)
    issues.extend(manifest_issues)
    title, summary = _read_skill_body(body)
    relative_path = path.relative_to(skills_dir).as_posix()
    return (
        SkillMetadata(
            name=_string_value(manifest.get("name")) or title or path.stem.replace("-", " ").title(),
            path=str(path),
            description=_string_value(manifest.get("description")) or summary,
            category=_string_value(manifest.get("category")),
            tags=_tags_value(manifest.get("tags")),
            version=_string_value(manifest.get("version")),
            entry=_string_value(manifest.get("entry")) or relative_path,
            summary=summary,
            source="runtime_file",
        ),
        issues,
    )


def _read_skill_body(text: str) -> tuple[str, str]:
    text = text.strip()
    title = ""
    summary = ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("# ") and not title:
            title = stripped[2:].strip()
            continue
        if not summary and not stripped.startswith("#"):
            summary = stripped
            break
    return title, summary


def _read_skill_manifest(text: str, path: Path) -> tuple[dict[str, Any], str, list[SkillRegistryIssue]]:
    issues: list[SkillRegistryIssue] = []
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text, issues
    manifest: dict[str, Any] = {}
    end_index = None
    for index, line in enumerate(lines[1:], start=1):
        stripped = line.strip()
        if stripped == "---":
            end_index = index
            break
        if not stripped:
            continue
        if ":" not in line:
            issues.append(
                SkillRegistryIssue(
                    code="invalid_manifest_line",
                    message=f"Invalid skill manifest line in {path}",
                    metadata={"line": stripped},
                )
            )
            continue
        key, raw_value = line.split(":", 1)
        normalized_key = key.strip().lower()
        if normalized_key not in {"name", "description", "category", "tags", "version", "entry"}:
            issues.append(
                SkillRegistryIssue(
                    code="unknown_manifest_key",
                    message=f"Unknown skill manifest key in {path}: {normalized_key}",
                    severity="warning",
                    metadata={"key": normalized_key},
                )
            )
            continue
        manifest[normalized_key] = raw_value.strip()
    if end_index is None:
        issues.append(
            SkillRegistryIssue(
                code="unterminated_manifest",
                message=f"Skill manifest is missing a closing front-matter marker: {path}",
                metadata={"path": str(path)},
            )
        )
        return manifest, text, issues
    body = "\n".join(lines[end_index + 1 :])
    return manifest, body, issues


def _index_links(index_path: Path) -> list[tuple[str, str]]:
    if not index_path.exists():
        return []
    matches = re.findall(r"\[([^\]]+)\]\(([^)]+)\)", index_path.read_text(encoding="utf-8"))
    return [(title.strip(), rel.strip()) for title, rel in matches if rel.strip()]


def _normalize_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value).strip().lower()).strip("-")


def _string_value(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _tags_value(value: Any) -> list[str]:
    if value is None:
        return []
    raw = str(value).strip()
    if raw.startswith("[") and raw.endswith("]"):
        raw = raw[1:-1]
    return [item.strip() for item in raw.split(",") if item.strip()]
