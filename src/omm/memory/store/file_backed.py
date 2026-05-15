from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import json
import re
from pathlib import Path
from typing import Any, Iterable, Mapping

from omm.memory.model import ArtifactRecord, EvidenceItem, FactRecord, QueryRequest, RuleRecord, SourceRef, TurnRecord

_ASCII_TOKEN_RE = re.compile(r"[a-z0-9_]+", re.IGNORECASE)
_CJK_SPAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
_STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "i",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "the",
    "to",
    "we",
    "you",
}


def _utc_now() -> str:
    return datetime.now(tz=UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _safe_date(value: str) -> str:
    return value[:10] if len(value) >= 10 else ""


def _tokenize(text: str) -> set[str]:
    lowered = text.lower()
    tokens = {token for token in _ASCII_TOKEN_RE.findall(lowered) if token not in _STOP_WORDS}
    for span in _CJK_SPAN_RE.findall(text):
        if not span:
            continue
        tokens.add(span)
        for size in (2, 3):
            if len(span) >= size:
                tokens.update(span[index : index + size] for index in range(len(span) - size + 1))
    return tokens


def _score(query: str, candidate: str) -> float:
    query_tokens = _tokenize(query)
    if not query_tokens:
        return 0.0
    candidate_tokens = _tokenize(candidate)
    if not candidate_tokens:
        return 0.0
    overlap = query_tokens & candidate_tokens
    if not overlap:
        return 0.0
    return len(overlap) / len(query_tokens)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, raw_line in enumerate(handle, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL row in {path} at line {line_no}") from exc
            if not isinstance(payload, dict):
                raise ValueError(f"JSONL row in {path} at line {line_no} must be an object")
            rows.append(payload)
    return rows


def _rewrite_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")


def _upsert_rows(rows: list[dict[str, Any]], *, key: str, payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    payload_dict = dict(payload)
    payload_key = str(payload_dict[key]).strip()
    updated = False
    normalized: list[dict[str, Any]] = []
    for row in rows:
        row_key = str(row.get(key, "")).strip()
        if row_key == payload_key:
            normalized.append(payload_dict)
            updated = True
        else:
            normalized.append(row)
    if not updated:
        normalized.append(payload_dict)
    return normalized


@dataclass(slots=True, frozen=True)
class FileBackedPaths:
    root: Path
    canonical_dir: Path
    archive_dir: Path
    state_dir: Path
    turns_path: Path
    facts_path: Path
    rules_path: Path
    artifacts_path: Path
    maintenance_path: Path

    @classmethod
    def from_root(cls, root: str | Path) -> "FileBackedPaths":
        root_path = Path(root).expanduser()
        canonical_dir = root_path / "canonical"
        archive_dir = root_path / "archive"
        state_dir = root_path / "state"
        return cls(
            root=root_path,
            canonical_dir=canonical_dir,
            archive_dir=archive_dir,
            state_dir=state_dir,
            turns_path=canonical_dir / "turns.jsonl",
            facts_path=canonical_dir / "facts.jsonl",
            rules_path=canonical_dir / "rules.jsonl",
            artifacts_path=canonical_dir / "artifacts.jsonl",
            maintenance_path=state_dir / "maintenance.json",
        )


def _read_maintenance(paths: FileBackedPaths) -> dict[str, Any]:
    if not paths.maintenance_path.exists():
        return {}
    try:
        payload = json.loads(paths.maintenance_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid maintenance file: {paths.maintenance_path}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"Maintenance file must contain an object: {paths.maintenance_path}")
    return payload


def _write_maintenance(paths: FileBackedPaths, payload: Mapping[str, Any]) -> None:
    paths.maintenance_path.parent.mkdir(parents=True, exist_ok=True)
    paths.maintenance_path.write_text(
        json.dumps(dict(payload), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


class FileBackedTurnStore:
    """JSONL-backed turn storage for the local-first OMM memory kernel."""

    def __init__(self, root: str | Path) -> None:
        self.paths = FileBackedPaths.from_root(root)

    def write_turn(self, turn: TurnRecord) -> None:
        rows = _read_jsonl(self.paths.turns_path)
        payload = turn.to_dict()
        payload.setdefault("metadata", {})
        payload["metadata"].setdefault("created_at", _utc_now())
        rows = _upsert_rows(rows, key="dedupe_key", payload=payload)
        rows.sort(key=lambda row: (str(row.get("timestamp", "")), str(row.get("dedupe_key", ""))))
        _rewrite_jsonl(self.paths.turns_path, rows)

    def list_recent_turns(self, *, session_id: str = "", limit: int = 20) -> list[TurnRecord]:
        rows = _read_jsonl(self.paths.turns_path)
        filtered = [
            TurnRecord.from_dict(row)
            for row in rows
            if not session_id or str(row.get("session_id", "")).strip() == session_id
        ]
        filtered.sort(key=lambda item: (item.timestamp, item.turn_id), reverse=True)
        return filtered[:limit]


class FileBackedKnowledgeStore:
    """JSONL-backed fact/rule storage."""

    def __init__(self, root: str | Path) -> None:
        self.paths = FileBackedPaths.from_root(root)

    def write_fact(self, fact: FactRecord) -> None:
        rows = _read_jsonl(self.paths.facts_path)
        payload = fact.to_dict()
        payload.setdefault("metadata", {})
        payload["metadata"].setdefault("created_at", _utc_now())
        rows = _upsert_rows(rows, key="fact_id", payload=payload)
        rows.sort(key=lambda row: str(row.get("fact_id", "")))
        _rewrite_jsonl(self.paths.facts_path, rows)

    def write_rule(self, rule: RuleRecord) -> None:
        rows = _read_jsonl(self.paths.rules_path)
        payload = rule.to_dict()
        payload.setdefault("metadata", {})
        payload["metadata"].setdefault("created_at", _utc_now())
        rows = _upsert_rows(rows, key="rule_id", payload=payload)
        rows.sort(key=lambda row: str(row.get("rule_id", "")))
        _rewrite_jsonl(self.paths.rules_path, rows)

    def list_relevant_facts(self, request: QueryRequest) -> list[FactRecord]:
        ranked: list[tuple[float, FactRecord]] = []
        active_facts: list[FactRecord] = []
        for row in _read_jsonl(self.paths.facts_path):
            fact = FactRecord.from_dict(row)
            if fact.status != "active":
                continue
            active_facts.append(fact)
            score = _score(request.query, fact.search_text) if request.query else 1.0
            if request.query and score <= 0:
                continue
            ranked.append((score, fact))
        ranked.sort(key=lambda item: (item[0], item[1].fact_id), reverse=True)
        if ranked:
            return [fact for _, fact in ranked[: request.top_k]]
        active_facts.sort(key=lambda item: item.fact_id, reverse=True)
        return active_facts[: request.top_k]

    def list_relevant_rules(self, request: QueryRequest) -> list[RuleRecord]:
        ranked: list[tuple[float, RuleRecord]] = []
        active_rules: list[RuleRecord] = []
        for row in _read_jsonl(self.paths.rules_path):
            rule = RuleRecord.from_dict(row)
            if rule.status != "active":
                continue
            active_rules.append(rule)
            score = _score(request.query, rule.search_text) if request.query else 1.0
            if request.query and score <= 0:
                continue
            ranked.append((score, rule))
        ranked.sort(key=lambda item: (item[0], item[1].rule_id), reverse=True)
        if ranked:
            return [rule for _, rule in ranked[: request.top_k]]
        active_rules.sort(key=lambda item: item.rule_id, reverse=True)
        return active_rules[: request.top_k]


class FileBackedArtifactStore:
    """JSONL-backed artifact storage."""

    def __init__(self, root: str | Path) -> None:
        self.paths = FileBackedPaths.from_root(root)

    def write_artifact(self, artifact: ArtifactRecord) -> None:
        rows = _read_jsonl(self.paths.artifacts_path)
        payload = artifact.to_dict()
        payload.setdefault("metadata", {})
        payload["metadata"].setdefault("created_at", _utc_now())
        rows = _upsert_rows(rows, key="artifact_id", payload=payload)
        rows.sort(key=lambda row: str(row.get("artifact_id", "")))
        _rewrite_jsonl(self.paths.artifacts_path, rows)

    def list_relevant_artifacts(self, request: QueryRequest) -> list[ArtifactRecord]:
        ranked: list[tuple[float, ArtifactRecord]] = []
        all_artifacts: list[ArtifactRecord] = []
        for row in _read_jsonl(self.paths.artifacts_path):
            artifact = ArtifactRecord.from_dict(row)
            all_artifacts.append(artifact)
            score = _score(request.query, artifact.search_text) if request.query else 1.0
            if request.query and score <= 0:
                continue
            ranked.append((score, artifact))
        ranked.sort(key=lambda item: (item[0], item[1].artifact_id), reverse=True)
        if ranked:
            return [artifact for _, artifact in ranked[: request.top_k]]
        all_artifacts.sort(key=lambda item: item.artifact_id, reverse=True)
        return all_artifacts[: request.top_k]


class FileBackedSearchIndex:
    """Lightweight lexical search across canonical JSONL records."""

    def __init__(self, root: str | Path) -> None:
        self.paths = FileBackedPaths.from_root(root)

    def query(self, request: QueryRequest) -> list[EvidenceItem]:
        evidence: list[EvidenceItem] = []
        for row in _read_jsonl(self.paths.turns_path):
            turn = TurnRecord.from_dict(row)
            score = _score(request.query, turn.search_text) if request.query else 1.0
            if request.query and score <= 0:
                continue
            evidence.append(
                EvidenceItem(
                    source_type="turn",
                    content=turn.search_text,
                    score=score,
                    source=turn.source or SourceRef(system="omm.memory", path=str(self.paths.turns_path), external_id=turn.dedupe_key),
                    metadata={
                        "session_id": turn.session_id,
                        "turn_id": turn.turn_id,
                        "project_path": turn.project_path,
                    },
                )
            )
        for row in _read_jsonl(self.paths.facts_path):
            fact = FactRecord.from_dict(row)
            if fact.status != "active":
                continue
            score = _score(request.query, fact.search_text) if request.query else 1.0
            if request.query and score <= 0:
                continue
            evidence.append(
                EvidenceItem(
                    source_type="fact",
                    content=fact.statement,
                    score=score,
                    source=fact.source or SourceRef(system="omm.memory", path=str(self.paths.facts_path), external_id=fact.fact_id),
                    metadata={"fact_id": fact.fact_id, "scope": fact.scope},
                )
            )
        for row in _read_jsonl(self.paths.rules_path):
            rule = RuleRecord.from_dict(row)
            if rule.status != "active":
                continue
            score = _score(request.query, rule.search_text) if request.query else 1.0
            if request.query and score <= 0:
                continue
            evidence.append(
                EvidenceItem(
                    source_type="rule",
                    content=rule.statement,
                    score=score,
                    source=rule.source or SourceRef(system="omm.memory", path=str(self.paths.rules_path), external_id=rule.rule_id),
                    metadata={"rule_id": rule.rule_id, "enforcement_mode": rule.enforcement_mode},
                )
            )
        for row in _read_jsonl(self.paths.artifacts_path):
            artifact = ArtifactRecord.from_dict(row)
            score = _score(request.query, artifact.search_text) if request.query else 1.0
            if request.query and score <= 0:
                continue
            evidence.append(
                EvidenceItem(
                    source_type="artifact",
                    content="\n".join(item for item in (artifact.title, artifact.body) if item),
                    score=score,
                    source=artifact.source
                    or SourceRef(system="omm.memory", path=str(self.paths.artifacts_path), external_id=artifact.artifact_id),
                    metadata={"artifact_id": artifact.artifact_id, "artifact_type": artifact.artifact_type},
                )
            )
        evidence.sort(key=lambda item: (item.score, item.source_type, item.content), reverse=True)
        return evidence[: request.top_k]

    def rebuild(self) -> None:
        maintenance = _read_maintenance(self.paths)
        maintenance["last_rebuild_at"] = _utc_now()
        _write_maintenance(self.paths, maintenance)


class FileBackedHealthStore:
    """Maintenance and health reporting for the JSONL-backed kernel."""

    def __init__(self, root: str | Path) -> None:
        self.paths = FileBackedPaths.from_root(root)

    def health_check(self) -> dict[str, object]:
        maintenance = _read_maintenance(self.paths)
        return {
            "ok": True,
            "storage_mode": "jsonl",
            "root": str(self.paths.root),
            "counts": {
                "turns": len(_read_jsonl(self.paths.turns_path)),
                "facts": len(_read_jsonl(self.paths.facts_path)),
                "rules": len(_read_jsonl(self.paths.rules_path)),
                "artifacts": len(_read_jsonl(self.paths.artifacts_path)),
            },
            "last_rebuild_at": maintenance.get("last_rebuild_at", ""),
        }

    def archive_before(self, *, before_date: str) -> int:
        turns = _read_jsonl(self.paths.turns_path)
        archived = [row for row in turns if _safe_date(str(row.get("timestamp", ""))) and _safe_date(str(row.get("timestamp", ""))) < before_date]
        kept = [row for row in turns if row not in archived]
        if archived:
            archive_path = self.paths.archive_dir / f"turns-before-{before_date}.jsonl"
            existing = _read_jsonl(archive_path)
            _rewrite_jsonl(archive_path, [*existing, *archived])
            _rewrite_jsonl(self.paths.turns_path, kept)
        maintenance = _read_maintenance(self.paths)
        maintenance["last_archive_before"] = before_date
        maintenance["last_archive_count"] = len(archived)
        _write_maintenance(self.paths, maintenance)
        return len(archived)

    def consolidate(self) -> dict[str, object]:
        turns = _read_jsonl(self.paths.turns_path)
        facts = _read_jsonl(self.paths.facts_path)
        rules = _read_jsonl(self.paths.rules_path)
        artifacts = _read_jsonl(self.paths.artifacts_path)

        deduped_turns = list({str(row.get("dedupe_key", "")): row for row in turns}.values())
        deduped_facts = list({str(row.get("fact_id", "")): row for row in facts}.values())
        deduped_rules = list({str(row.get("rule_id", "")): row for row in rules}.values())
        deduped_artifacts = list({str(row.get("artifact_id", "")): row for row in artifacts}.values())

        deduped_turns.sort(key=lambda row: (str(row.get("timestamp", "")), str(row.get("dedupe_key", ""))))
        deduped_facts.sort(key=lambda row: str(row.get("fact_id", "")))
        deduped_rules.sort(key=lambda row: str(row.get("rule_id", "")))
        deduped_artifacts.sort(key=lambda row: str(row.get("artifact_id", "")))

        _rewrite_jsonl(self.paths.turns_path, deduped_turns)
        _rewrite_jsonl(self.paths.facts_path, deduped_facts)
        _rewrite_jsonl(self.paths.rules_path, deduped_rules)
        _rewrite_jsonl(self.paths.artifacts_path, deduped_artifacts)

        maintenance = _read_maintenance(self.paths)
        maintenance["last_consolidated_at"] = _utc_now()
        _write_maintenance(self.paths, maintenance)
        return {
            "ok": True,
            "deduped": {
                "turns": max(len(turns) - len(deduped_turns), 0),
                "facts": max(len(facts) - len(deduped_facts), 0),
                "rules": max(len(rules) - len(deduped_rules), 0),
                "artifacts": max(len(artifacts) - len(deduped_artifacts), 0),
            },
            "counts": {
                "turns": len(deduped_turns),
                "facts": len(deduped_facts),
                "rules": len(deduped_rules),
                "artifacts": len(deduped_artifacts),
            },
        }
