from __future__ import annotations

from typing import Any

from omm.runtime import run_decay
from omm.runtime.cli_support import build_doctor_payload, build_rule_review_payload
from omm.runtime.settings import OmmSettings


def build_audit_rules_payload(settings: OmmSettings, *, limit: int, date_text: str | None) -> dict[str, Any]:
    payload = build_rule_review_payload(settings, limit=limit, date_text=date_text)
    payload.setdefault("ok", True)
    return payload


def build_audit_decay_payload(
    settings: OmmSettings,
    *,
    date_text: str,
    limit: int,
    apply: bool,
) -> dict[str, Any]:
    return run_decay(settings, date_text=date_text, limit=limit, apply=apply).to_dict()


def build_audit_doctor_payload(
    settings: OmmSettings,
    *,
    include_snapshot: bool,
    env_file: str | None,
) -> dict[str, Any]:
    payload = build_doctor_payload(settings, include_snapshot=include_snapshot, env_file=env_file)
    payload["ok"] = bool(payload.get("governance_ok"))
    return payload
