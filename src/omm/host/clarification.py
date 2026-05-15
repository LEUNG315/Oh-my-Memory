from __future__ import annotations

import re

from omm.contracts import ClarificationOption, ClarificationResult, ReasoningContext

from .planning import HostPlanPreparer, _build_rule_gate_message, _rule_context_notes


VAGUE_MARKERS = (
    "continue",
    "继续",
    "next",
    "下一步",
    "step",
    "步骤",
    "do this",
    "do it",
    "handle it",
    "look at this",
    "improve it",
    "optimize it",
    "fix it",
    "process it",
    "处理一下",
    "看一下",
    "改一下",
    "修一下",
    "优化一下",
    "继续一下",
)

IMPLEMENTATION_MARKERS = (
    "implement",
    "build",
    "add",
    "continue",
    "ship",
    "wire",
    "land",
    "fix",
    "complete",
    "实现",
    "增加",
    "继续",
    "接入",
    "补",
    "修",
    "完成",
)

INVESTIGATION_MARKERS = (
    "bug",
    "error",
    "debug",
    "why",
    "issue",
    "failure",
    "diagnose",
    "investigate",
    "报错",
    "错误",
    "调试",
    "为什么",
    "问题",
    "失败",
    "排查",
)

PLANNING_MARKERS = (
    "plan",
    "design",
    "roadmap",
    "proposal",
    "clarify",
    "scope",
    "计划",
    "设计",
    "方案",
    "规划",
    "收敛",
)

STOPWORDS = {
    "the",
    "and",
    "for",
    "this",
    "that",
    "with",
    "into",
    "from",
    "about",
    "please",
    "just",
    "then",
    "继续",
    "一下",
    "这个",
    "那个",
}


class HostClarifier:
    def __init__(self, *, plan_preparer: HostPlanPreparer) -> None:
        self.plan_preparer = plan_preparer

    def clarify_or_plan(
        self,
        *,
        query: str,
        user_id: str,
        session_id: str | None = None,
        reasoning_context: ReasoningContext | None = None,
    ) -> ClarificationResult:
        normalized_query = " ".join(query.split()).strip()
        if not normalized_query:
            raise ValueError("clarify_or_plan requires a non-empty query")
        gate_message = _build_rule_gate_message(
            reasoning_context,
            query=normalized_query,
            operation_label="Clarification and planning",
        )
        if gate_message is not None:
            return ClarificationResult(
                mode="gated",
                original_query=normalized_query,
                ambiguity_reasons=[],
                recommended_option_id=None,
                options=[],
                prepared_plan=None,
                reasoning_context=reasoning_context,
                gating_message=gate_message,
                notes=["execution_gated_by_rules", *_rule_context_notes(reasoning_context)],
            )

        ambiguity_reasons = self._ambiguity_reasons(normalized_query, reasoning_context=reasoning_context)
        if ambiguity_reasons:
            options, recommended_option_id = self._build_options(
                normalized_query,
                reasoning_context=reasoning_context,
            )
            return ClarificationResult(
                mode="clarify",
                original_query=normalized_query,
                ambiguity_reasons=ambiguity_reasons,
                recommended_option_id=recommended_option_id,
                options=options,
                prepared_plan=None,
                reasoning_context=reasoning_context,
                notes=["clarification_required", "deterministic_options_only", *_rule_context_notes(reasoning_context)],
            )

        prepared_plan = self.plan_preparer.prepare_plan(
            query=normalized_query,
            session_id=session_id,
            reasoning_context=reasoning_context,
        )
        return ClarificationResult(
            mode="plan",
            original_query=normalized_query,
            concretized_goal=prepared_plan.plan.goal if prepared_plan.plan is not None else "",
            ambiguity_reasons=[],
            recommended_option_id=None,
            options=[],
            prepared_plan=prepared_plan,
            reasoning_context=reasoning_context,
            notes=["query_clear_enough_for_execution", *_rule_context_notes(reasoning_context)],
        )

    def _ambiguity_reasons(
        self,
        query: str,
        *,
        reasoning_context: ReasoningContext | None,
    ) -> list[str]:
        lowered = query.casefold()
        active_plans = []
        if reasoning_context is not None:
            active_plans = reasoning_context.governance_snapshot.active_plan_fragments
        reasons: list[str] = []
        if self._contains_vague_marker(lowered):
            reasons.append("vague_marker")
        if self._meaningful_token_count(query) < 3:
            reasons.append("too_short")
        if not self._has_specific_anchor(query) and not active_plans:
            reasons.append("missing_subject")
        deduped: list[str] = []
        for item in reasons:
            if item not in deduped:
                deduped.append(item)
        if active_plans and "vague_marker" in deduped and self._looks_like_continuation(lowered):
            deduped = [item for item in deduped if item not in {"vague_marker", "missing_subject"}]
        return deduped

    def _build_options(
        self,
        query: str,
        *,
        reasoning_context: ReasoningContext | None,
    ) -> tuple[list[ClarificationOption], str]:
        active_plan_fragment = None
        if reasoning_context is not None and reasoning_context.governance_snapshot.active_plan_fragments:
            active_plan_fragment = reasoning_context.governance_snapshot.active_plan_fragments[0]

        options: list[ClarificationOption] = []
        if active_plan_fragment:
            options.append(
                ClarificationOption(
                    option_id="continue_active_plan",
                    title="Continue Active Plan",
                    concretized_goal="Continue the highest-priority active plan and focus on its current work unit.",
                    rationale="The runtime already has an active plan in bounded context, so this is the lowest-friction execution path.",
                )
            )

        options.append(
            ClarificationOption(
                option_id="implementation_slice",
                title="Implementation Slice",
                concretized_goal=f"Turn '{query}' into one concrete implementation slice with tests or checks.",
                rationale="Use this when you want immediate code or document changes instead of broader discussion.",
            )
        )
        options.append(
            ClarificationOption(
                option_id="investigate_first",
                title="Investigate First",
                concretized_goal=f"Inspect the current state behind '{query}', summarize gaps or blockers, then decide the next patch.",
                rationale="Use this when the request may hide uncertainty, regressions, or unclear current state.",
            )
        )
        options.append(
            ClarificationOption(
                option_id="refresh_plan_only",
                title="Refresh Plan",
                concretized_goal=f"Produce or update a plan for '{query}' without executing implementation work yet.",
                rationale="Use this when you want explicit structure before code changes.",
            )
        )

        recommended_option_id = self._recommended_option_id(query, active_plan_fragment=active_plan_fragment)
        trimmed = options[:3]
        if recommended_option_id not in {item.option_id for item in trimmed}:
            trimmed[-1] = next(option for option in options if option.option_id == recommended_option_id)
        return trimmed, recommended_option_id

    def _recommended_option_id(self, query: str, *, active_plan_fragment: str | None) -> str:
        lowered = query.casefold()
        if active_plan_fragment and self._looks_like_continuation(lowered):
            return "continue_active_plan"
        if any(marker in lowered for marker in INVESTIGATION_MARKERS):
            return "investigate_first"
        if any(marker in lowered for marker in PLANNING_MARKERS):
            return "refresh_plan_only"
        return "implementation_slice"

    def _contains_vague_marker(self, lowered_query: str) -> bool:
        return any(marker in lowered_query for marker in VAGUE_MARKERS)

    def _looks_like_continuation(self, lowered_query: str) -> bool:
        return any(marker in lowered_query for marker in ("continue", "继续", "next", "下一步"))

    def _has_specific_anchor(self, query: str) -> bool:
        if "/" in query or "`" in query or "_" in query:
            return True
        lowered = query.casefold()
        if any(marker in lowered for marker in IMPLEMENTATION_MARKERS + INVESTIGATION_MARKERS + PLANNING_MARKERS):
            tokens = [token for token in self._meaningful_tokens(query) if token not in STOPWORDS]
            if any(len(token) >= 5 for token in tokens):
                return True
        if re.search(r"[A-Z][A-Za-z0-9_-]{2,}", query):
            return True
        if re.search(r"[\u4e00-\u9fff]{4,}", query):
            return True
        return False

    def _meaningful_token_count(self, query: str) -> int:
        return len(self._meaningful_tokens(query))

    def _meaningful_tokens(self, query: str) -> list[str]:
        return [
            token
            for token in re.findall(r"[a-z0-9._/-]+|[\u4e00-\u9fff]{2,}", query.casefold())
            if token and token not in STOPWORDS
        ]
