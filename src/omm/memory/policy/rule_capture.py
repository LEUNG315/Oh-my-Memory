from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class RuleCaptureSignal:
    """Evidence bundle used to decide whether a rule should be recorded."""

    statement: str
    observation_count: int = 1
    evidence_score: int = 1
    conflict_count: int = 0
    explicit_operator_request: bool = False
    repeat_span_days: int = 0
    source_refs: list[str] = field(default_factory=list)


@dataclass(slots=True)
class RuleCaptureDecision:
    action: str
    reason: str
    should_record_candidate: bool
    should_promote_active_rule: bool
    requires_confirmation: bool


def decide_rule_capture(signal: RuleCaptureSignal) -> RuleCaptureDecision:
    statement = str(signal.statement).strip()
    if not statement:
        return RuleCaptureDecision(
            action="ignore",
            reason="empty_statement",
            should_record_candidate=False,
            should_promote_active_rule=False,
            requires_confirmation=False,
        )
    if signal.explicit_operator_request:
        return RuleCaptureDecision(
            action="promote_active_rule",
            reason="explicit_operator_request",
            should_record_candidate=True,
            should_promote_active_rule=True,
            requires_confirmation=False,
        )
    if signal.conflict_count > 0:
        return RuleCaptureDecision(
            action="record_candidate",
            reason="conflict_detected",
            should_record_candidate=True,
            should_promote_active_rule=False,
            requires_confirmation=True,
        )
    if signal.observation_count >= 3 and signal.evidence_score >= 4 and signal.repeat_span_days >= 3:
        return RuleCaptureDecision(
            action="promote_active_rule",
            reason="high_confidence_repeated_pattern",
            should_record_candidate=True,
            should_promote_active_rule=True,
            requires_confirmation=False,
        )
    if signal.observation_count >= 2 and signal.evidence_score >= 3:
        return RuleCaptureDecision(
            action="record_candidate",
            reason="review_ready_candidate",
            should_record_candidate=True,
            should_promote_active_rule=False,
            requires_confirmation=False,
        )
    return RuleCaptureDecision(
        action="defer",
        reason="insufficient_repetition_or_evidence",
        should_record_candidate=False,
        should_promote_active_rule=False,
        requires_confirmation=False,
    )
