from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any, Mapping


def _ensure_list(value: list[str] | tuple[str, ...] | None) -> list[str]:
    return list(value) if value else []


def _clean_text(value: str | None, *, field_name: str, allow_empty: bool = False) -> str:
    text = (value or "").strip()
    if not allow_empty and not text:
        raise ValueError(f"{field_name} must not be empty")
    return text


def _normalize_identifier(value: str | None, *, field_name: str, allow_empty: bool = False) -> str:
    text = (value or "").strip()
    if not text:
        if allow_empty:
            return ""
        raise ValueError(f"{field_name} must not be empty")
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", text) is None:
        raise ValueError(f"{field_name} must match [A-Za-z0-9][A-Za-z0-9._-]*")
    return text


@dataclass(slots=True)
class ClarificationOption:
    option_id: str
    title: str
    concretized_goal: str
    rationale: str

    def __post_init__(self) -> None:
        self.option_id = _normalize_identifier(self.option_id, field_name="clarification_option.option_id")
        self.title = _clean_text(self.title, field_name="clarification_option.title")
        self.concretized_goal = _clean_text(
            self.concretized_goal,
            field_name="clarification_option.concretized_goal",
        )
        self.rationale = _clean_text(self.rationale, field_name="clarification_option.rationale")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ClarificationOption":
        return cls(
            option_id=str(payload.get("option_id", "")),
            title=str(payload.get("title", "")),
            concretized_goal=str(payload.get("concretized_goal", "")),
            rationale=str(payload.get("rationale", "")),
        )


@dataclass(slots=True)
class ClarificationEntryDelta:
    entry_id: str
    query: str
    mode: str
    status: str = "proposed"
    summary: str = ""
    concretized_goal: str = ""
    ambiguity_reasons: list[str] = field(default_factory=list)
    recommended_option_id: str = ""
    selected_option_id: str = ""
    options: list[ClarificationOption] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    plan_id: str = ""
    work_unit_id: str = ""

    def __post_init__(self) -> None:
        self.entry_id = _normalize_identifier(self.entry_id, field_name="clarification.entry_id")
        self.query = _clean_text(self.query, field_name="clarification.query")
        self.mode = _clean_text(self.mode, field_name="clarification.mode").replace("-", "_")
        self.status = _clean_text(self.status, field_name="clarification.status").replace("-", "_")
        self.summary = _clean_text(self.summary, field_name="clarification.summary", allow_empty=True)
        self.concretized_goal = _clean_text(
            self.concretized_goal,
            field_name="clarification.concretized_goal",
            allow_empty=True,
        )
        self.ambiguity_reasons = [
            _clean_text(item, field_name="clarification.ambiguity_reasons[]")
            for item in _ensure_list(self.ambiguity_reasons)
        ]
        self.recommended_option_id = _normalize_identifier(
            self.recommended_option_id,
            field_name="clarification.recommended_option_id",
            allow_empty=True,
        )
        self.selected_option_id = _normalize_identifier(
            self.selected_option_id,
            field_name="clarification.selected_option_id",
            allow_empty=True,
        )
        self.options = list(self.options)
        for option in self.options:
            if not isinstance(option, ClarificationOption):
                raise TypeError("clarification.options must contain ClarificationOption values")
        self.notes = [_clean_text(item, field_name="clarification.notes[]") for item in _ensure_list(self.notes)]
        self.plan_id = _normalize_identifier(
            self.plan_id,
            field_name="clarification.plan_id",
            allow_empty=True,
        )
        self.work_unit_id = _normalize_identifier(
            self.work_unit_id,
            field_name="clarification.work_unit_id",
            allow_empty=True,
        )
        if self.mode not in {"clarify", "plan", "gated"}:
            raise ValueError("clarification.mode must be one of: clarify, gated, plan")
        if self.status not in {"proposed", "selected", "prepared", "gated"}:
            raise ValueError("clarification.status must be one of: proposed, selected, prepared, gated")
        option_ids = {option.option_id for option in self.options}
        if self.mode == "clarify" and not self.options:
            raise ValueError("clarification.mode='clarify' requires at least one option")
        if self.mode == "plan" and not self.concretized_goal:
            raise ValueError("clarification.mode='plan' requires concretized_goal")
        if self.mode == "gated" and self.status != "gated":
            raise ValueError("clarification.mode='gated' requires status='gated'")
        if self.recommended_option_id and self.recommended_option_id not in option_ids:
            raise ValueError("clarification.recommended_option_id must reference an existing option")
        if self.selected_option_id and self.selected_option_id not in option_ids:
            raise ValueError("clarification.selected_option_id must reference an existing option")
        if self.status == "selected" and not self.selected_option_id:
            raise ValueError("clarification.status='selected' requires selected_option_id")
        if self.status == "prepared" and self.mode != "plan":
            raise ValueError("clarification.status='prepared' requires mode='plan'")
        if self.status == "gated" and self.mode != "gated":
            raise ValueError("clarification.status='gated' requires mode='gated'")

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "query": self.query,
            "mode": self.mode,
            "status": self.status,
            "summary": self.summary,
            "concretized_goal": self.concretized_goal,
            "ambiguity_reasons": list(self.ambiguity_reasons),
            "recommended_option_id": self.recommended_option_id,
            "selected_option_id": self.selected_option_id,
            "options": [option.to_dict() for option in self.options],
            "notes": list(self.notes),
            "plan_id": self.plan_id,
            "work_unit_id": self.work_unit_id,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ClarificationEntryDelta":
        options_payload = payload.get("options")
        return cls(
            entry_id=str(payload.get("entry_id", "")),
            query=str(payload.get("query", "")),
            mode=str(payload.get("mode", "")),
            status=str(payload.get("status", "proposed")),
            summary=str(payload.get("summary", "")),
            concretized_goal=str(payload.get("concretized_goal", "")),
            ambiguity_reasons=_ensure_list(payload.get("ambiguity_reasons")),  # type: ignore[arg-type]
            recommended_option_id=str(payload.get("recommended_option_id", "")),
            selected_option_id=str(payload.get("selected_option_id", "")),
            options=[
                ClarificationOption.from_dict(item)
                for item in options_payload
                if isinstance(item, Mapping)
            ]
            if isinstance(options_payload, list)
            else [],
            notes=_ensure_list(payload.get("notes")),  # type: ignore[arg-type]
            plan_id=str(payload.get("plan_id", "")),
            work_unit_id=str(payload.get("work_unit_id", "")),
        )
