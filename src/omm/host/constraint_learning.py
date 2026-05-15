from __future__ import annotations

import re
from dataclasses import dataclass, field

from omm.contracts import ClarificationEntryDelta, ConstraintRuleDelta, KnowledgeEntryDelta, RuleCandidateDelta
from omm.governance import GovernanceReader

RULE_PROMOTION_REVIEW_MIN_SCORE = 3
RULE_PROMOTION_REVIEW_MIN_OBSERVATIONS = 2

DIRECT_ACTIVE_RULE_TYPES = {
    "anti_pattern",
    "governance_rule",
    "operator_rule",
    "retrieval_rule",
    "workflow_rule",
}

CONFIRMATION_PATTERNS: tuple[str, ...] = (
    r"\b(?:confirm|approve)\s+(?P<value>.+)",
    r"(?:确认|批准)(?P<value>.+)",
)

EXPLICIT_RULE_PATTERNS: tuple[tuple[str, str, str, int, str], ...] = (
    (r"\balways\s+(?P<value>.+)", "Always {value}", "workflow_rule", 2, "strong"),
    (r"\bnever\s+(?P<value>.+)", "Never {value}", "anti_pattern", 3, "hard"),
    (r"\bmust\s+(?P<value>.+)", "Must {value}", "workflow_rule", 3, "hard"),
    (r"\bdo not\s+(?P<value>.+)", "Do not {value}", "anti_pattern", 3, "hard"),
    (r"始终(?P<value>.+)", "始终{value}", "workflow_rule", 2, "strong"),
    (r"一定要(?P<value>.+)", "一定要{value}", "workflow_rule", 2, "strong"),
    (r"必须(?P<value>.+)", "必须{value}", "workflow_rule", 3, "hard"),
    (r"不要(?P<value>.+)", "不要{value}", "anti_pattern", 3, "hard"),
)

CLARIFICATION_OPTION_RULES: dict[str, tuple[str, str, str]] = {
    "continue_active_plan": (
        "When a request is ambiguous, prefer continuing the active plan before inventing a new branch.",
        "workflow_rule",
        "clarification_rule_signal",
    ),
    "implementation_slice": (
        "When a request is ambiguous, prefer turning it into one concrete implementation slice.",
        "workflow_rule",
        "clarification_rule_signal",
    ),
    "investigate_first": (
        "When a request is ambiguous, prefer an investigate-first path before implementation.",
        "workflow_rule",
        "clarification_rule_signal",
    ),
    "refresh_plan_only": (
        "When a request is ambiguous, prefer refreshing the plan before execution.",
        "workflow_rule",
        "clarification_rule_signal",
    ),
}


@dataclass(slots=True)
class ConstraintEvidence:
    rule_id: str
    statement: str
    rule_type: str
    scope: str
    strength: str
    score: int
    reason: str
    evidence: list[str] = field(default_factory=list)
    source_refs: list[str] = field(default_factory=list)
    trigger_patterns: list[str] = field(default_factory=list)
    conflicts_with: list[str] = field(default_factory=list)
    supersedes: list[str] = field(default_factory=list)
    requires_confirmation: bool = False


@dataclass(slots=True)
class ConstraintLearningResult:
    candidates: list[RuleCandidateDelta] = field(default_factory=list)
    active_rules: list[ConstraintRuleDelta] = field(default_factory=list)
    decision_reasons: list[str] = field(default_factory=list)


class HostConstraintLearner:
    def __init__(self, *, governance_reader: GovernanceReader) -> None:
        self.governance_reader = governance_reader

    def analyze_turn(
        self,
        *,
        user_message: str,
        assistant_message: str = "",
        date_text: str = "",
    ) -> ConstraintLearningResult:
        del assistant_message
        evidence = self._aggregate(self._extract_turn_evidence(user_message))
        return self._evaluate(evidence, date_text=date_text)

    def analyze_clarification_entry(
        self,
        entry: ClarificationEntryDelta | None,
        *,
        date_text: str = "",
    ) -> ConstraintLearningResult:
        if entry is None or entry.status != "selected" or not entry.selected_option_id:
            return ConstraintLearningResult()
        mapping = CLARIFICATION_OPTION_RULES.get(entry.selected_option_id)
        if mapping is None:
            return ConstraintLearningResult()
        statement, rule_type, reason = mapping
        return self._evaluate(
            [
                ConstraintEvidence(
                    rule_id=_slugify(statement),
                    statement=statement,
                    rule_type=rule_type,
                    scope="project",
                    strength="default",
                    score=1,
                    reason=reason,
                    evidence=[entry.query],
                    trigger_patterns=[entry.selected_option_id],
                )
            ],
            date_text=date_text,
        )

    def analyze_experience_entries(
        self,
        entries: list[KnowledgeEntryDelta],
        *,
        date_text: str = "",
    ) -> ConstraintLearningResult:
        evidence = self._aggregate(self._extract_experience_evidence(entries))
        return self._evaluate(evidence, date_text=date_text)

    def _evaluate(
        self,
        evidence: list[ConstraintEvidence],
        *,
        date_text: str = "",
    ) -> ConstraintLearningResult:
        if not evidence:
            return ConstraintLearningResult()

        existing_candidates = {
            item.rule_id: item for item in self.governance_reader.read_rule_candidate_records()
        }
        existing_active_rules = {
            item.rule_id: item
            for item in self.governance_reader.read_active_rule_records()
            if item.status == "active"
        }
        result = ConstraintLearningResult()

        for item in evidence:
            if item.reason == "rule_confirmation_signal":
                confirmation_candidate = existing_candidates.get(item.rule_id)
                if (
                    confirmation_candidate is None
                    or not confirmation_candidate.requires_confirmation
                    or not confirmation_candidate.is_ready_for_promotion_review()
                ):
                    self._append_reason(result.decision_reasons, "rule_confirmation_unmatched")
                    continue
                candidate = RuleCandidateDelta(
                    rule_id=confirmation_candidate.rule_id,
                    statement=confirmation_candidate.statement,
                    rule_type=confirmation_candidate.rule_type,
                    scope=confirmation_candidate.scope,
                    strength=confirmation_candidate.strength,
                    status="promoted",
                    evidence_score=confirmation_candidate.evidence_score + max(item.score, 1),
                    observation_count=confirmation_candidate.observation_count + 1,
                    rationale=(
                        f"{confirmation_candidate.rationale}; explicit confirmation received; "
                        f"cumulative score {confirmation_candidate.evidence_score + max(item.score, 1)}"
                    ),
                    evidence=self._merge_list(confirmation_candidate.evidence, item.evidence),
                    source_refs=self._merge_list(confirmation_candidate.source_refs, item.source_refs),
                    trigger_patterns=self._merge_list(
                        confirmation_candidate.trigger_patterns,
                        item.trigger_patterns,
                    ),
                    conflicts_with=list(confirmation_candidate.conflicts_with),
                    supersedes=list(confirmation_candidate.supersedes),
                    requires_confirmation=False,
                )
                (
                    candidate,
                    candidate_updates,
                    active_rule_updates,
                    blocked_by_conflict,
                    relation_reasons,
                ) = self._resolve_rule_relations(
                    candidate=candidate,
                    reason=item.reason,
                    existing_candidates=existing_candidates,
                    existing_active_rules=existing_active_rules,
                    date_text=date_text,
                )
                for reason in relation_reasons:
                    self._append_reason(result.decision_reasons, reason)
                for update in candidate_updates:
                    result.candidates.append(update)
                    existing_candidates[update.rule_id] = update
                for update in active_rule_updates:
                    result.active_rules.append(update)
                    existing_active_rules[update.rule_id] = update
                if blocked_by_conflict:
                    candidate.status = "candidate"
                    candidate.requires_confirmation = True
                    result.candidates.append(candidate)
                    existing_candidates[candidate.rule_id] = candidate
                    self._append_reason(result.decision_reasons, "rule_confirmation_blocked_by_conflict")
                    continue
                result.candidates.append(candidate)
                active_rule = self._build_active_rule(
                    candidate,
                    date_text=date_text,
                    existing_active=None,
                )
                result.active_rules.append(active_rule)
                existing_candidates[candidate.rule_id] = candidate
                existing_active_rules[active_rule.rule_id] = active_rule
                self._append_reason(result.decision_reasons, "rule_review_ready")
                self._append_reason(result.decision_reasons, "rule_confirmed")
                self._append_reason(result.decision_reasons, "rule_candidate_promoted")
                self._append_reason(result.decision_reasons, "active_rule_promoted")
                continue

            existing_active = existing_active_rules.get(item.rule_id)
            if existing_active is not None:
                result.active_rules.append(
                    self._reinforce_active_rule(existing_active, item, date_text=date_text)
                )
                if item.reason:
                    self._append_reason(result.decision_reasons, item.reason)
                self._append_reason(result.decision_reasons, "active_rule_reinforced")
                continue

            previous = existing_candidates.get(item.rule_id)
            previous_score = previous.evidence_score if previous is not None else 0
            previous_count = previous.observation_count if previous is not None else 0
            cumulative_score = previous_score + item.score
            cumulative_count = previous_count + 1
            requires_confirmation = item.requires_confirmation or (
                previous.requires_confirmation if previous is not None else False
            )
            candidate = RuleCandidateDelta(
                rule_id=item.rule_id,
                statement=item.statement,
                rule_type=item.rule_type,
                scope=item.scope,
                strength=item.strength,
                status="candidate",
                evidence_score=cumulative_score,
                observation_count=cumulative_count,
                rationale=(
                    f"{item.reason}; cumulative score {cumulative_score}; "
                    f"promotion review threshold score>={RULE_PROMOTION_REVIEW_MIN_SCORE} "
                    f"and observations>={RULE_PROMOTION_REVIEW_MIN_OBSERVATIONS}"
                ),
                evidence=self._merge_list(previous.evidence if previous is not None else [], item.evidence),
                source_refs=self._merge_list(previous.source_refs if previous is not None else [], item.source_refs),
                trigger_patterns=self._merge_list(
                    previous.trigger_patterns if previous is not None else [],
                    item.trigger_patterns,
                ),
                conflicts_with=self._merge_list(
                    previous.conflicts_with if previous is not None else [],
                    item.conflicts_with,
                ),
                supersedes=self._merge_list(
                    previous.supersedes if previous is not None else [],
                    item.supersedes,
                ),
                requires_confirmation=requires_confirmation,
            )
            (
                candidate,
                candidate_updates,
                active_rule_updates,
                blocked_by_conflict,
                relation_reasons,
            ) = self._resolve_rule_relations(
                candidate=candidate,
                reason=item.reason,
                existing_candidates=existing_candidates,
                existing_active_rules=existing_active_rules,
                date_text=date_text,
            )
            for reason in relation_reasons:
                self._append_reason(result.decision_reasons, reason)
            for update in candidate_updates:
                result.candidates.append(update)
                existing_candidates[update.rule_id] = update
            for update in active_rule_updates:
                result.active_rules.append(update)
                existing_active_rules[update.rule_id] = update
            direct_active = self._should_direct_activate(item, candidate)
            promoted = (candidate.can_auto_promote() or direct_active) and not blocked_by_conflict
            if promoted:
                candidate.status = "promoted"
            result.candidates.append(candidate)
            existing_candidates[candidate.rule_id] = candidate
            self._append_reason(result.decision_reasons, "rule_candidate_signal")
            if item.reason:
                self._append_reason(result.decision_reasons, item.reason)
            if candidate.is_ready_for_promotion_review():
                self._append_reason(result.decision_reasons, "rule_review_ready")
            if candidate.requires_confirmation and candidate.is_ready_for_promotion_review():
                self._append_reason(result.decision_reasons, "rule_requires_confirmation")
            if blocked_by_conflict:
                self._append_reason(result.decision_reasons, "rule_promotion_blocked_by_conflict")
            if promoted:
                self._append_reason(result.decision_reasons, "rule_candidate_promoted")
                active_rule = self._build_active_rule(
                    candidate,
                    date_text=date_text,
                    existing_active=None,
                )
                result.active_rules.append(active_rule)
                existing_active_rules[active_rule.rule_id] = active_rule
                if direct_active:
                    self._append_reason(result.decision_reasons, "direct_active_rule_signal")
                else:
                    self._append_reason(result.decision_reasons, "active_rule_promoted")
        return result

    def _extract_turn_evidence(self, text: str) -> list[ConstraintEvidence]:
        evidence: list[ConstraintEvidence] = []
        for clause in _split_clauses(text):
            confirmation = self._extract_confirmation_evidence(clause)
            if confirmation is not None:
                evidence.append(confirmation)
                continue
            for pattern, template, rule_type, score, strength in EXPLICIT_RULE_PATTERNS:
                match = re.search(pattern, clause, flags=re.IGNORECASE)
                if match is None:
                    continue
                value = _clean_value(match.groupdict().get("value", ""))
                if not value:
                    continue
                statement = template.format(value=value)
                evidence.append(
                    ConstraintEvidence(
                        rule_id=_slugify(statement),
                        statement=statement,
                        rule_type=rule_type,
                        scope="project",
                        strength=strength,
                        score=score,
                        reason="explicit_rule_signal",
                        evidence=[clause.strip()],
                        trigger_patterns=[value],
                    )
                )
                break
        return evidence

    def _extract_confirmation_evidence(self, clause: str) -> ConstraintEvidence | None:
        for pattern in CONFIRMATION_PATTERNS:
            match = re.search(pattern, clause, flags=re.IGNORECASE)
            if match is None:
                continue
            value = _clean_value(match.groupdict().get("value", ""))
            statement = self._normalize_rule_statement(value)
            if not statement:
                continue
            return ConstraintEvidence(
                rule_id=_slugify(statement),
                statement=statement,
                rule_type=self._infer_statement_rule_type(statement),
                scope="project",
                strength="strong",
                score=1,
                reason="rule_confirmation_signal",
                evidence=[clause.strip()],
                trigger_patterns=[value],
            )
        return None

    def _extract_experience_evidence(self, entries: list[KnowledgeEntryDelta]) -> list[ConstraintEvidence]:
        evidence: list[ConstraintEvidence] = []
        for entry in entries:
            statement = self._extract_experience_statement(entry)
            if not statement:
                continue
            rule_type = self._infer_rule_type(entry, statement)
            strength = self._infer_strength(statement)
            evidence.append(
                ConstraintEvidence(
                    rule_id=_slugify(statement),
                    statement=statement,
                    rule_type=rule_type,
                    scope="project",
                    strength=strength,
                    score=2,
                    reason="experience_rule_signal",
                    evidence=[entry.summary],
                    source_refs=[f"experience:{entry.entry_id}"],
                    trigger_patterns=[entry.title],
                    requires_confirmation=rule_type in {"scientific_rule", "safety_rule"},
                )
            )
        return evidence

    def _extract_experience_statement(self, entry: KnowledgeEntryDelta) -> str:
        for candidate in (entry.details, entry.summary, entry.title):
            cleaned = candidate.strip()
            lowered = cleaned.casefold()
            if any(marker in lowered for marker in ("must ", "always ", "never ", "do not ", "必须", "始终", "不要", "一定要")):
                return cleaned
        summary = entry.summary.strip()
        title = entry.title.strip()
        tags = {tag.casefold() for tag in entry.tags}
        if "pitfall" in tags or "anti-pitfall" in tags or "pitfall" in title.casefold():
            return f"Avoid {summary.rstrip('.')}."
        return ""

    def _infer_rule_type(self, entry: KnowledgeEntryDelta, statement: str) -> str:
        text = " ".join([entry.title, entry.summary, entry.details, " ".join(entry.tags), statement]).casefold()
        if "scientific" in text or "physical" in text or "literature" in text:
            return "scientific_rule"
        if "safety" in text:
            return "safety_rule"
        if "retrieval" in text:
            return "retrieval_rule"
        if "operator" in text or "transcript" in text or "audit" in text:
            return "operator_rule"
        if "pitfall" in text or statement.casefold().startswith("avoid ") or statement.casefold().startswith("never "):
            return "anti_pattern"
        return "workflow_rule"

    def _infer_strength(self, statement: str) -> str:
        lowered = statement.casefold()
        if any(marker in lowered for marker in ("must ", "always ", "never ", "do not ", "必须", "始终", "不要", "一定要")):
            return "strong"
        return "default"

    def _infer_statement_rule_type(self, statement: str) -> str:
        lowered = statement.casefold()
        if lowered.startswith("avoid ") or lowered.startswith("never ") or lowered.startswith("do not "):
            return "anti_pattern"
        if statement.startswith("不要"):
            return "anti_pattern"
        return "workflow_rule"

    def _aggregate(self, items: list[ConstraintEvidence]) -> list[ConstraintEvidence]:
        aggregated: dict[str, ConstraintEvidence] = {}
        for item in items:
            current = aggregated.get(item.rule_id)
            if current is None:
                aggregated[item.rule_id] = item
                continue
            current.score += item.score
            current.evidence = self._merge_list(current.evidence, item.evidence)
            current.source_refs = self._merge_list(current.source_refs, item.source_refs)
            current.trigger_patterns = self._merge_list(current.trigger_patterns, item.trigger_patterns)
            current.conflicts_with = self._merge_list(current.conflicts_with, item.conflicts_with)
            current.supersedes = self._merge_list(current.supersedes, item.supersedes)
            current.requires_confirmation = current.requires_confirmation or item.requires_confirmation
            if item.reason and item.reason not in current.reason:
                current.reason = f"{current.reason}, {item.reason}"
        return list(aggregated.values())

    def _should_direct_activate(self, item: ConstraintEvidence, candidate: RuleCandidateDelta) -> bool:
        return (
            item.reason == "explicit_rule_signal"
            and candidate.strength == "hard"
            and candidate.rule_type in DIRECT_ACTIVE_RULE_TYPES
            and not candidate.requires_confirmation
        )

    def _resolve_rule_relations(
        self,
        *,
        candidate: RuleCandidateDelta,
        reason: str,
        existing_candidates: dict[str, RuleCandidateDelta],
        existing_active_rules: dict[str, ConstraintRuleDelta],
        date_text: str,
    ) -> tuple[
        RuleCandidateDelta,
        list[RuleCandidateDelta],
        list[ConstraintRuleDelta],
        bool,
        list[str],
    ]:
        candidate_updates: list[RuleCandidateDelta] = []
        active_rule_updates: list[ConstraintRuleDelta] = []
        decision_reasons: list[str] = []
        blocked_by_conflict = False
        incoming_priority = self._rule_priority_for_candidate(candidate, reason=reason)

        for existing in existing_candidates.values():
            if existing.rule_id == candidate.rule_id or existing.status == "superseded":
                continue
            if not self._rules_conflict(candidate, existing):
                continue
            candidate.conflicts_with = self._merge_list(candidate.conflicts_with, [existing.rule_id])
            self._append_reason(decision_reasons, "rule_conflict_detected")
            if incoming_priority > self._rule_priority_for_candidate(existing, reason="existing_rule_candidate"):
                candidate.supersedes = self._merge_list(candidate.supersedes, [existing.rule_id])
                candidate_updates.append(
                    RuleCandidateDelta(
                        rule_id=existing.rule_id,
                        statement=existing.statement,
                        rule_type=existing.rule_type,
                        scope=existing.scope,
                        strength=existing.strength,
                        status="superseded",
                        evidence_score=existing.evidence_score,
                        observation_count=existing.observation_count,
                        rationale=(
                            f"{existing.rationale}; superseded by stronger conflicting rule {candidate.rule_id}"
                        ),
                        evidence=list(existing.evidence),
                        source_refs=list(existing.source_refs),
                        trigger_patterns=list(existing.trigger_patterns),
                        conflicts_with=self._merge_list(existing.conflicts_with, [candidate.rule_id]),
                        supersedes=list(existing.supersedes),
                        requires_confirmation=existing.requires_confirmation,
                    )
                )
                self._append_reason(decision_reasons, "rule_supersession_detected")
            else:
                blocked_by_conflict = True

        for existing in existing_active_rules.values():
            if existing.rule_id == candidate.rule_id or existing.status != "active":
                continue
            if not self._rules_conflict(candidate, existing):
                continue
            candidate.conflicts_with = self._merge_list(candidate.conflicts_with, [existing.rule_id])
            self._append_reason(decision_reasons, "rule_conflict_detected")
            if incoming_priority > self._rule_priority_for_active_rule(existing):
                candidate.supersedes = self._merge_list(candidate.supersedes, [existing.rule_id])
                active_rule_updates.append(
                    ConstraintRuleDelta(
                        rule_id=existing.rule_id,
                        statement=existing.statement,
                        rule_type=existing.rule_type,
                        scope=existing.scope,
                        strength=existing.strength,
                        status="superseded",
                        summary=existing.summary,
                        details=(
                            f"{existing.details}; superseded by stronger conflicting rule {candidate.rule_id}"
                        ).strip("; "),
                        trigger_patterns=list(existing.trigger_patterns),
                        source_refs=list(existing.source_refs),
                        evidence=list(existing.evidence),
                        evidence_score=existing.evidence_score,
                        observation_count=existing.observation_count,
                        conflicts_with=self._merge_list(existing.conflicts_with, [candidate.rule_id]),
                        supersedes=list(existing.supersedes),
                        valid_from=existing.valid_from,
                        valid_until=date_text or existing.valid_until,
                        project=existing.project,
                        plan_id=existing.plan_id,
                        task_types=list(existing.task_types),
                    )
                )
                self._append_reason(decision_reasons, "rule_supersession_detected")
            else:
                blocked_by_conflict = True

        return candidate, candidate_updates, active_rule_updates, blocked_by_conflict, decision_reasons

    def _rule_priority_for_candidate(self, candidate: RuleCandidateDelta, *, reason: str) -> tuple[int, int, int]:
        return (
            self._source_priority(reason=reason, source_refs=candidate.source_refs),
            self._strength_priority(candidate.strength),
            self._scope_priority(candidate.scope),
        )

    def _rule_priority_for_active_rule(self, rule: ConstraintRuleDelta) -> tuple[int, int, int]:
        return (
            self._source_priority(
                reason=self._active_rule_reason_hint(rule),
                source_refs=rule.source_refs,
            ),
            self._strength_priority(rule.strength),
            self._scope_priority(rule.scope),
        )

    def _active_rule_reason_hint(self, rule: ConstraintRuleDelta) -> str:
        details = rule.details.casefold()
        if "rule_confirmation_signal" in details or "explicit confirmation received" in details:
            return "rule_confirmation_signal"
        if "explicit_rule_signal" in details:
            return "explicit_rule_signal"
        if "experience_rule_signal" in details:
            return "experience_rule_signal"
        if "clarification_rule_signal" in details:
            return "clarification_rule_signal"
        return "existing_active_rule"

    def _source_priority(self, *, reason: str, source_refs: list[str]) -> int:
        if reason == "rule_confirmation_signal":
            return 5
        if reason == "explicit_rule_signal":
            return 4
        if any(ref.startswith("experience:") for ref in source_refs):
            return 2
        if any("clarification" in ref for ref in source_refs):
            return 1
        if reason == "clarification_rule_signal":
            return 1
        return 3

    def _strength_priority(self, strength: str) -> int:
        if strength == "hard":
            return 3
        if strength == "strong":
            return 2
        if strength == "default":
            return 1
        return 0

    def _scope_priority(self, scope: str) -> int:
        if scope in {"plan", "task"}:
            return 3
        if scope == "project":
            return 2
        if scope == "global":
            return 1
        return 0

    def _rules_conflict(
        self,
        candidate: RuleCandidateDelta,
        existing: RuleCandidateDelta | ConstraintRuleDelta,
    ) -> bool:
        if not self._scopes_can_conflict(candidate.scope, existing.scope):
            return False
        candidate_polarity = self._rule_polarity(candidate.statement)
        existing_polarity = self._rule_polarity(existing.statement)
        if candidate_polarity == "unknown" or existing_polarity == "unknown":
            return False
        if candidate_polarity == existing_polarity:
            return False
        candidate_tokens = self._rule_anchor_tokens(candidate.statement, candidate.trigger_patterns)
        existing_tokens = self._rule_anchor_tokens(existing.statement, existing.trigger_patterns)
        overlap = candidate_tokens & existing_tokens
        if len(overlap) >= 2:
            return True
        return any(len(token) >= 6 for token in overlap)

    def _scopes_can_conflict(self, left: str, right: str) -> bool:
        return left == right or "global" in {left, right}

    def _rule_polarity(self, statement: str) -> str:
        lowered = statement.casefold()
        if lowered.startswith(("never ", "do not ", "avoid ", "don't ")):
            return "negative"
        if statement.startswith(("不要", "避免")):
            return "negative"
        if lowered.startswith(("always ", "must ", "keep ", "use ")):
            return "positive"
        if statement.startswith(("始终", "必须", "一定要")):
            return "positive"
        return "unknown"

    def _rule_anchor_tokens(self, statement: str, trigger_patterns: list[str]) -> set[str]:
        tokens = {
            token
            for token in re.findall(r"[a-z0-9]{3,}|[\u4e00-\u9fff]{2,}", " ".join([statement, *trigger_patterns]).casefold())
            if token
            and token not in {
                "always",
                "must",
                "never",
                "avoid",
                "confirm",
                "approve",
                "不要",
                "必须",
                "始终",
            }
        }
        return tokens

    def _normalize_rule_statement(self, text: str) -> str:
        cleaned = _clean_value(text)
        lowered = cleaned.casefold()
        if any(
            marker in lowered
            for marker in ("must ", "always ", "never ", "do not ", "必须", "始终", "不要", "一定要")
        ):
            return cleaned
        for pattern, template, _, _, _ in EXPLICIT_RULE_PATTERNS:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match is None:
                continue
            value = _clean_value(match.groupdict().get("value", ""))
            if value:
                return template.format(value=value)
        return cleaned if len(cleaned) >= 8 else ""

    def _build_active_rule(
        self,
        candidate: RuleCandidateDelta,
        *,
        date_text: str,
        existing_active: ConstraintRuleDelta | None,
    ) -> ConstraintRuleDelta:
        previous_sources = existing_active.source_refs if existing_active is not None else []
        candidate_ref = f"knowledge/rule_candidates/{candidate.rule_id}.json"
        source_refs = self._merge_list(previous_sources, self._merge_list(candidate.source_refs, [candidate_ref]))
        return ConstraintRuleDelta(
            rule_id=candidate.rule_id,
            statement=candidate.statement,
            rule_type=candidate.rule_type,
            scope=candidate.scope,
            strength=candidate.strength,
            status="active",
            summary=candidate.statement,
            details=candidate.rationale,
            trigger_patterns=self._merge_list(
                existing_active.trigger_patterns if existing_active is not None else [],
                candidate.trigger_patterns,
            ),
            source_refs=source_refs,
            evidence=self._merge_list(
                existing_active.evidence if existing_active is not None else [],
                candidate.evidence,
            ),
            evidence_score=candidate.evidence_score,
            observation_count=candidate.observation_count,
            conflicts_with=self._merge_list(
                existing_active.conflicts_with if existing_active is not None else [],
                candidate.conflicts_with,
            ),
            supersedes=self._merge_list(
                existing_active.supersedes if existing_active is not None else [],
                candidate.supersedes,
            ),
            valid_from=existing_active.valid_from if existing_active is not None else date_text,
            valid_until=existing_active.valid_until if existing_active is not None else "",
            project=existing_active.project if existing_active is not None else "",
            plan_id=existing_active.plan_id if existing_active is not None else "",
            task_types=list(existing_active.task_types) if existing_active is not None else [],
        )

    def _reinforce_active_rule(
        self,
        active_rule: ConstraintRuleDelta,
        item: ConstraintEvidence,
        *,
        date_text: str,
    ) -> ConstraintRuleDelta:
        candidate = RuleCandidateDelta(
            rule_id=active_rule.rule_id,
            statement=active_rule.statement,
            rule_type=active_rule.rule_type,
            scope=active_rule.scope,
            strength=active_rule.strength,
            status="promoted",
            evidence_score=active_rule.evidence_score + item.score,
            observation_count=active_rule.observation_count + 1,
            rationale=(
                f"{item.reason}; cumulative score {active_rule.evidence_score + item.score}; "
                "existing active rule reinforced"
            ),
            evidence=self._merge_list(active_rule.evidence, item.evidence),
            source_refs=self._merge_list(active_rule.source_refs, item.source_refs),
            trigger_patterns=self._merge_list(active_rule.trigger_patterns, item.trigger_patterns),
            conflicts_with=self._merge_list(active_rule.conflicts_with, item.conflicts_with),
            supersedes=self._merge_list(active_rule.supersedes, item.supersedes),
            requires_confirmation=False,
        )
        return self._build_active_rule(candidate, date_text=date_text, existing_active=active_rule)

    def _merge_list(self, existing: list[str], incoming: list[str]) -> list[str]:
        merged = list(existing)
        for item in incoming:
            if item and item not in merged:
                merged.append(item)
        return merged[-5:]

    def _append_reason(self, reasons: list[str], reason: str) -> None:
        if reason not in reasons:
            reasons.append(reason)


def _split_clauses(text: str) -> list[str]:
    raw_parts = re.split(r"[。！？!?；;\n]+|(?:\s+and\s+)|(?:\s+but\s+)|[，,]", text)
    return [item.strip() for item in raw_parts if item and item.strip()]


def _clean_value(value: str) -> str:
    cleaned = value.strip().strip(" .,:;!?，。；：")
    cleaned = re.sub(r"\b(please|thanks)\b", "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "-", value.casefold()).strip("-")
    return slug or "rule-candidate"
