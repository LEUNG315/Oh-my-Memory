from __future__ import annotations

from collections.abc import Callable
from typing import Any, Mapping

from omm.adapters import HeartbeatCommitter
from omm.contracts import CommitReport, HeartbeatDecision, HeartbeatRunResult, MemoryDelta, ReasoningContext

from .constraint_learning import ConstraintLearningResult, HostConstraintLearner
from .context_builder import ContextBuilder
from .delta_normalizer import normalize_memory_delta
from .delta_prompting import build_memory_delta_prompt
from .preference_learning import HostPreferenceLearner, PreferenceLearningResult
from .retrieval_policy import RetrievalPolicy

ProposalProvider = Callable[[str, ReasoningContext, HeartbeatDecision], MemoryDelta | Mapping[str, Any] | str]


class HostHeartbeatOrchestrator:
    def __init__(
        self,
        *,
        context_builder: ContextBuilder,
        retrieval_policy: RetrievalPolicy,
        heartbeat_committer: HeartbeatCommitter,
        preference_learner: HostPreferenceLearner | None = None,
        constraint_learner: HostConstraintLearner | None = None,
    ) -> None:
        self.context_builder = context_builder
        self.retrieval_policy = retrieval_policy
        self.preference_learner = preference_learner
        self.constraint_learner = constraint_learner
        self.heartbeat_committer = heartbeat_committer

    def prepare(
        self,
        *,
        request_id: str,
        user_id: str,
        session_id: str,
        user_message: str,
        assistant_message: str,
        force_engine: bool = False,
        max_engine_hits: int = 5,
    ) -> tuple[HeartbeatDecision, ReasoningContext, str]:
        decision = self.retrieval_policy.decide(
            query=user_message,
            assistant_message=assistant_message,
            engine_enabled=self.context_builder.engine_adapter is not None,
            force_engine=force_engine,
        )
        governance_read_config = self.retrieval_policy.governance_read_config(query=user_message)
        context = self.context_builder.prepare_reasoning_context(
            user_id=user_id,
            query=user_message,
            retrieval_queries=decision.retrieval_queries,
            session_id=session_id,
            include_engine=decision.needs_engine_retrieval,
            max_engine_hits=max_engine_hits,
            plan_limit=governance_read_config["plan_limit"],
            clarification_limit=governance_read_config["clarification_limit"],
            experience_limit=governance_read_config["experience_limit"],
            academic_limit=governance_read_config["academic_limit"],
            daily_limit=governance_read_config["daily_limit"],
            weekly_limit=governance_read_config["weekly_limit"],
            project_limit=governance_read_config["project_limit"],
            retrieval_profile=str(governance_read_config.get("profile", "default_execution")),
            governance_read_config=governance_read_config,
            retrieval_decision_reasons=[
                *decision.decision_reasons,
                *[
                    str(item).strip()
                    for item in governance_read_config.get("decision_reasons", [])
                    if str(item).strip() and str(item).strip() not in decision.decision_reasons
                ],
            ],
        )
        prompt = build_memory_delta_prompt(
            context,
            request_id=request_id,
            session_id=session_id,
            user_id=user_id,
            user_message=user_message,
            assistant_message=assistant_message,
        )
        return decision, context, prompt

    def normalize(
        self,
        raw_delta: MemoryDelta | Mapping[str, Any] | str,
        *,
        request_id: str,
        user_id: str,
        session_id: str,
        user_message: str,
        assistant_message: str,
        fallback_store_turn: bool = False,
    ) -> MemoryDelta:
        return normalize_memory_delta(
            raw_delta,
            request_id=request_id,
            session_id=session_id,
            user_id=user_id,
            user_message=user_message,
            assistant_message=assistant_message,
            fallback_store_turn=fallback_store_turn,
        )

    def commit(
        self,
        delta: MemoryDelta,
        *,
        date_text: str,
        time_text: str,
        should_commit: bool,
    ) -> CommitReport:
        if not should_commit:
            report = CommitReport()
            report.skipped_operations.append("commit_memory_delta")
            return report
        return self.heartbeat_committer.commit(delta, date_text=date_text, time_text=time_text)

    def run(
        self,
        *,
        request_id: str,
        user_id: str,
        session_id: str,
        user_message: str,
        assistant_message: str,
        proposal_provider: ProposalProvider,
        date_text: str,
        time_text: str,
        force_engine: bool = False,
        fallback_store_turn: bool = False,
        max_engine_hits: int = 5,
    ) -> HeartbeatRunResult:
        decision, context, prompt = self.prepare(
            request_id=request_id,
            user_id=user_id,
            session_id=session_id,
            user_message=user_message,
            assistant_message=assistant_message,
            force_engine=force_engine,
            max_engine_hits=max_engine_hits,
        )
        raw_delta = proposal_provider(prompt, context, decision)
        delta = self.normalize(
            raw_delta,
            request_id=request_id,
            user_id=user_id,
            session_id=session_id,
            user_message=user_message,
            assistant_message=assistant_message,
            fallback_store_turn=fallback_store_turn,
        )
        if self.preference_learner is not None:
            preference_result = self.preference_learner.analyze_turn(
                user_message=user_message,
                assistant_message=assistant_message,
            )
            self._merge_preference_learning(delta, preference_result)
            clarification_result = self.preference_learner.analyze_clarification_entry(
                delta.governance.clarification_entry
            )
            self._merge_preference_learning(delta, clarification_result)
            for reason in preference_result.decision_reasons:
                if reason not in decision.decision_reasons:
                    decision.decision_reasons.append(reason)
            for reason in clarification_result.decision_reasons:
                if reason not in decision.decision_reasons:
                    decision.decision_reasons.append(reason)
            if preference_result.should_refresh_profile:
                decision.should_refresh_profile = True
            if clarification_result.should_refresh_profile:
                decision.should_refresh_profile = True
        if self.constraint_learner is not None:
            turn_rule_result = self.constraint_learner.analyze_turn(
                user_message=user_message,
                assistant_message=assistant_message,
                date_text=date_text,
            )
            self._merge_constraint_learning(delta, turn_rule_result)
            clarification_rule_result = self.constraint_learner.analyze_clarification_entry(
                delta.governance.clarification_entry,
                date_text=date_text,
            )
            self._merge_constraint_learning(delta, clarification_rule_result)
            experience_rule_result = self.constraint_learner.analyze_experience_entries(
                delta.governance.experience_entries,
                date_text=date_text,
            )
            self._merge_constraint_learning(delta, experience_rule_result)
            for result in (turn_rule_result, clarification_rule_result, experience_rule_result):
                for reason in result.decision_reasons:
                    if reason not in decision.decision_reasons:
                        decision.decision_reasons.append(reason)
        if decision.should_run_consolidation:
            delta.engine.run_consolidation = True
        if decision.should_refresh_profile:
            delta.engine.refresh_profile = True
        commit_report = self.commit(
            delta,
            date_text=date_text,
            time_text=time_text,
            should_commit=decision.should_commit_delta,
        )
        return HeartbeatRunResult(
            decision=decision,
            context=context,
            prompt=prompt,
            delta=delta,
            commit_report=commit_report,
        )

    def _merge_preference_learning(self, delta: MemoryDelta, result: PreferenceLearningResult) -> None:
        for fact in result.promoted_user_facts:
            if fact not in delta.governance.user_facts:
                delta.governance.user_facts.append(fact)
        existing_candidate_ids = {
            item.candidate_id for item in delta.governance.preference_candidates
        }
        for candidate in result.candidates:
            if candidate.candidate_id not in existing_candidate_ids:
                delta.governance.preference_candidates.append(candidate)

    def _merge_constraint_learning(self, delta: MemoryDelta, result: ConstraintLearningResult) -> None:
        existing_rule_ids = {
            item.rule_id: index for index, item in enumerate(delta.governance.rule_candidates)
        }
        for candidate in result.candidates:
            existing_index = existing_rule_ids.get(candidate.rule_id)
            if existing_index is None:
                delta.governance.rule_candidates.append(candidate)
                existing_rule_ids[candidate.rule_id] = len(delta.governance.rule_candidates) - 1
            else:
                delta.governance.rule_candidates[existing_index] = candidate
        existing_active_rule_ids = {
            item.rule_id: index for index, item in enumerate(delta.governance.active_rules)
        }
        for rule in result.active_rules:
            existing_index = existing_active_rule_ids.get(rule.rule_id)
            if existing_index is None:
                delta.governance.active_rules.append(rule)
                existing_active_rule_ids[rule.rule_id] = len(delta.governance.active_rules) - 1
            else:
                delta.governance.active_rules[existing_index] = rule
