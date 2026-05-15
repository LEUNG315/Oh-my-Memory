from __future__ import annotations

import re
from dataclasses import dataclass, field

from omm.contracts import ClarificationEntryDelta, PreferenceCandidateDelta
from omm.governance import GovernanceReader

STRONG_PATTERNS: tuple[tuple[str, str, str], ...] = (
    (r"\bi prefer\s+(?P<value>.+)", "prefers {value}", "explicit_preference"),
    (r"\bplease use\s+(?P<value>.+)", "prefers using {value}", "explicit_preference"),
    (r"\bdefault to\s+(?P<value>.+)", "defaults to {value}", "default_preference"),
    (r"\bcall me\s+(?P<value>.+)", "preferred address: {value}", "preferred_address"),
    (r"我(?:更)?偏好(?P<value>.+)", "偏好{value}", "explicit_preference"),
    (r"我(?:更)?喜欢(?P<value>.+)", "偏好{value}", "explicit_preference"),
    (r"默认(?:用|使用)?(?P<value>.+)", "默认使用{value}", "default_preference"),
    (r"优先(?:用|使用)?(?P<value>.+)", "优先使用{value}", "default_preference"),
    (r"请用(?P<value>.+)", "偏好使用{value}", "explicit_preference"),
    (r"不要(?P<value>.+)", "避免{value}", "negative_preference"),
    (r"别(?P<value>.+)", "避免{value}", "negative_preference"),
)

WEAK_PATTERNS: tuple[tuple[str, str, str], ...] = (
    (r"\bkeep it concise\b", "prefers concise answers", "style_hint"),
    (r"\bshort answers?\b", "prefers short answers", "style_hint"),
    (r"\bstep by step\b", "prefers step-by-step answers", "format_hint"),
    (r"\bin chinese\b", "prefers Chinese output", "language_hint"),
    (r"\bin english\b", "prefers English output", "language_hint"),
    (r"简洁一点", "偏好简洁回答", "style_hint"),
    (r"简短点", "偏好简短回答", "style_hint"),
    (r"详细一点", "偏好更详细的回答", "style_hint"),
    (r"详细点", "偏好更详细的回答", "style_hint"),
    (r"分步骤", "偏好分步骤回答", "format_hint"),
    (r"分点", "偏好分点回答", "format_hint"),
    (r"中文就行", "偏好中文输出", "language_hint"),
    (r"英文就行", "偏好英文输出", "language_hint"),
)

EPHEMERAL_MARKERS = (
    "today",
    "this time",
    "for now",
    "current task",
    "当前",
    "这次",
    "本次",
    "暂时",
    "今天",
)

CLARIFICATION_OPTION_PREFERENCES: dict[str, tuple[str, str]] = {
    "continue_active_plan": (
        "prefers continuing the active plan when a request is ambiguous",
        "clarification_continue_preference",
    ),
    "implementation_slice": (
        "prefers turning ambiguous requests into one concrete implementation slice",
        "clarification_option_preference",
    ),
    "investigate_first": (
        "prefers an investigate-first path when a request is ambiguous",
        "clarification_option_preference",
    ),
    "refresh_plan_only": (
        "prefers refreshing or reviewing the plan before execution when a request is ambiguous",
        "clarification_option_preference",
    ),
}


@dataclass(slots=True)
class PreferenceEvidence:
    candidate_id: str
    fact: str
    score: int
    reason: str
    snippet: str


@dataclass(slots=True)
class PreferenceLearningResult:
    candidates: list[PreferenceCandidateDelta] = field(default_factory=list)
    promoted_user_facts: list[str] = field(default_factory=list)
    should_refresh_profile: bool = False
    decision_reasons: list[str] = field(default_factory=list)


class HostPreferenceLearner:
    def __init__(self, *, governance_reader: GovernanceReader) -> None:
        self.governance_reader = governance_reader

    def analyze_turn(self, *, user_message: str, assistant_message: str = "") -> PreferenceLearningResult:
        del assistant_message
        evidence = self._aggregate_evidence(extract_preference_evidence(user_message))
        return self._evaluate_evidence(evidence)

    def analyze_clarification_entry(
        self,
        entry: ClarificationEntryDelta | None,
    ) -> PreferenceLearningResult:
        if entry is None or entry.status != "selected" or not entry.selected_option_id:
            return PreferenceLearningResult()
        mapping = CLARIFICATION_OPTION_PREFERENCES.get(entry.selected_option_id)
        if mapping is None:
            return PreferenceLearningResult()
        fact, reason = mapping
        result = self._evaluate_evidence(
            [
                PreferenceEvidence(
                    candidate_id=_slugify(fact),
                    fact=fact,
                    score=2,
                    reason=reason,
                    snippet=entry.query,
                )
            ]
        )
        if result.candidates:
            self._append_reason(result.decision_reasons, "clarification_feedback_signal")
        return result

    def _evaluate_evidence(self, evidence: list[PreferenceEvidence]) -> PreferenceLearningResult:
        if not evidence:
            return PreferenceLearningResult()

        existing_candidates = {
            item.candidate_id: item for item in self.governance_reader.read_preference_candidate_records()
        }
        known_user_text = self._normalize_text(self.governance_reader.read_user_excerpt())
        result = PreferenceLearningResult()

        for item in evidence:
            if self._normalize_text(item.fact) in known_user_text:
                continue
            previous = existing_candidates.get(item.candidate_id)
            previous_score = previous.evidence_score if previous is not None else 0
            previous_count = previous.observation_count if previous is not None else 0
            cumulative_score = previous_score + item.score
            cumulative_count = previous_count + 1
            if item.score < 2 and cumulative_score < 2:
                continue

            promoted = cumulative_count >= 2 and cumulative_score >= 3
            result.candidates.append(
                PreferenceCandidateDelta(
                    candidate_id=item.candidate_id,
                    fact=item.fact,
                    evidence_score=cumulative_score,
                    observation_count=cumulative_count,
                    status="promoted" if promoted else "candidate",
                    rationale=f"{item.reason}; cumulative score {cumulative_score}",
                    evidence=self._merge_evidence(previous, item.snippet),
                )
            )
            result.should_refresh_profile = True
            if promoted:
                result.promoted_user_facts.append(item.fact)
                self._append_reason(result.decision_reasons, "preference_promoted")
            else:
                self._append_reason(result.decision_reasons, "preference_candidate_signal")
            if item.score >= 2:
                self._append_reason(result.decision_reasons, "strong_preference_signal")

        return result

    def _aggregate_evidence(self, items: list[PreferenceEvidence]) -> list[PreferenceEvidence]:
        aggregated: dict[str, PreferenceEvidence] = {}
        for item in items:
            current = aggregated.get(item.candidate_id)
            if current is None:
                aggregated[item.candidate_id] = item
                continue
            current.score += item.score
            if item.reason not in current.reason:
                current.reason = f"{current.reason}, {item.reason}"
            if item.snippet and item.snippet not in current.snippet:
                current.snippet = f"{current.snippet} | {item.snippet}"
        return list(aggregated.values())

    def _merge_evidence(
        self,
        previous: PreferenceCandidateDelta | None,
        snippet: str,
    ) -> list[str]:
        evidence = list(previous.evidence) if previous is not None else []
        if snippet and snippet not in evidence:
            evidence.append(snippet)
        return evidence[-3:]

    def _normalize_text(self, value: str) -> str:
        return " ".join(value.split()).strip().casefold()

    def _append_reason(self, reasons: list[str], reason: str) -> None:
        if reason not in reasons:
            reasons.append(reason)


def preference_signal_reasons(text: str) -> list[str]:
    evidence = extract_preference_evidence(text)
    if not evidence:
        return []
    total_score = sum(item.score for item in evidence)
    reasons: list[str] = ["profile_signal"]
    if any(item.score >= 2 for item in evidence):
        reasons.append("strong_preference_signal")
    if total_score >= 2:
        reasons.append("preference_candidate_signal")
    return reasons


def extract_preference_evidence(text: str) -> list[PreferenceEvidence]:
    clauses = _split_clauses(text)
    evidence: list[PreferenceEvidence] = []
    for clause in clauses:
        if _contains_ephemeral_marker(clause):
            continue
        matched = False
        for pattern, template, reason in STRONG_PATTERNS:
            match = re.search(pattern, clause, flags=re.IGNORECASE)
            if match is None:
                continue
            value = _clean_value(match.groupdict().get("value", ""))
            if not value:
                continue
            fact = template.format(value=value)
            evidence.append(
                PreferenceEvidence(
                    candidate_id=_slugify(fact),
                    fact=fact,
                    score=2,
                    reason=reason,
                    snippet=clause.strip(),
                )
            )
            matched = True
            break
        if matched:
            continue
        for pattern, fact, reason in WEAK_PATTERNS:
            if re.search(pattern, clause, flags=re.IGNORECASE) is None:
                continue
            evidence.append(
                PreferenceEvidence(
                    candidate_id=_slugify(fact),
                    fact=fact,
                    score=1,
                    reason=reason,
                    snippet=clause.strip(),
                )
            )
            break
    return evidence


def _split_clauses(text: str) -> list[str]:
    raw_parts = re.split(r"[。！？!?；;\n]+|(?:\s+and\s+)|(?:\s+but\s+)|[，,]", text)
    return [item.strip() for item in raw_parts if item and item.strip()]


def _clean_value(value: str) -> str:
    cleaned = value.strip().strip(" .,:;!?，。；：")
    cleaned = re.sub(r"\b(please|thanks)\b", "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned


def _contains_ephemeral_marker(text: str) -> bool:
    lowered = text.casefold()
    return any(marker in lowered for marker in EPHEMERAL_MARKERS)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "-", value.casefold()).strip("-")
    return slug or "preference-candidate"
