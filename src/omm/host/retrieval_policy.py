from __future__ import annotations

from typing import Any

from omm.contracts import HeartbeatDecision

from .preference_learning import preference_signal_reasons


PROFILE_SIGNAL_MARKERS = (
    "i am ",
    "i'm ",
    "my name is ",
    "call me ",
    "i prefer ",
    "i like ",
    "i love ",
    "i work ",
    "i work on ",
    "i use ",
    "my timezone",
    "my goal",
    "i live ",
    "i want ",
    "i need ",
)

MEMORY_QUERY_MARKERS = (
    "remember",
    "memory",
    "recall",
    "记得",
    "记忆",
    "回忆",
    "what do you know",
    "what do you remember",
    "what have we done",
    "我们做过什么",
    "earlier",
    "之前",
    "before",
    "previously",
    "profile",
    "画像",
    "history",
    "历史",
    "past",
)

HISTORY_QUERY_MARKERS = (
    "what have we done",
    "我们做过什么",
    "history",
    "历史",
    "previously",
    "earlier",
    "之前",
    "before",
    "past",
)

MILESTONE_MARKERS = (
    "finished",
    "completed",
    "implemented",
    "实现了",
    "shipped",
    "released",
    "发布了",
    "done",
    "完成了",
    "closed",
    "merged",
    "wrapped up",
)

PLAN_QUERY_MARKERS = (
    "continue",
    "继续",
    "next",
    "下一步",
    "step",
    "步骤",
    "plan",
    "计划",
    "phase",
    "阶段",
    "status",
    "进展",
    "roadmap",
)

CLARIFICATION_QUERY_MARKERS = (
    "clarify",
    "clarification",
    "option",
    "options",
    "scope",
    "vague",
    "ambiguous",
    "具体化",
    "澄清",
    "选项",
    "方案",
    "收敛",
    "空泛",
)

EXPERIENCE_QUERY_MARKERS = (
    "error",
    "errors",
    "bug",
    "issue",
    "failure",
    "failed",
    "fix",
    "debug",
    "warning",
    "pitfall",
    "caution",
    "troubleshoot",
    "diagnose",
    "错误",
    "报错",
    "失败",
    "修复",
    "调试",
    "警告",
    "踩坑",
    "经验",
)

ACADEMIC_QUERY_MARKERS = (
    "paper",
    "papers",
    "literature",
    "research",
    "academic",
    "citation",
    "reference",
    "references",
    "source",
    "sources",
    "method",
    "theory",
    "论文",
    "文献",
    "研究",
    "学术",
    "引用",
    "参考",
    "来源",
    "方法",
    "理论",
)


class RetrievalPolicy:
    def governance_read_profile(self, *, query: str | None) -> str:
        lowered = (query or "").strip().lower()
        if not lowered:
            return "default_execution"
        if any(marker in lowered for marker in HISTORY_QUERY_MARKERS):
            return "history_recall"
        if any(marker in lowered for marker in EXPERIENCE_QUERY_MARKERS):
            return "experience_debug"
        if any(marker in lowered for marker in ACADEMIC_QUERY_MARKERS):
            return "academic_lookup"
        if any(marker in lowered for marker in CLARIFICATION_QUERY_MARKERS):
            return "clarification_resolution"
        if any(marker in lowered for marker in PLAN_QUERY_MARKERS):
            return "plan_continuation"
        if any(marker in lowered for marker in MEMORY_QUERY_MARKERS):
            return "memory_recall"
        return "default_execution"

    def decide(
        self,
        *,
        query: str | None,
        assistant_message: str | None = None,
        engine_enabled: bool,
        force_engine: bool = False,
    ) -> HeartbeatDecision:
        normalized_query = (query or "").strip()
        normalized_assistant = (assistant_message or "").strip()
        reasons: list[str] = []

        if not engine_enabled:
            return HeartbeatDecision(needs_engine_retrieval=False, decision_reasons=["engine_disabled"])

        needs_engine_retrieval = False
        retrieval_queries: list[str] = []

        if force_engine:
            needs_engine_retrieval = True
            retrieval_queries = self.expand_queries(normalized_query)
            reasons.append("force_engine")
        elif normalized_query and self.should_retrieve(normalized_query):
            needs_engine_retrieval = True
            retrieval_queries = self.expand_queries(normalized_query)
            reasons.append("memory_query")

        profile_reasons = self.profile_refresh_reasons(normalized_query)
        consolidation_reasons = self.consolidation_reasons(
            query=normalized_query,
            assistant_message=normalized_assistant,
            needs_engine_retrieval=needs_engine_retrieval,
        )
        reasons.extend(profile_reasons)
        reasons.extend(consolidation_reasons)

        return HeartbeatDecision(
            needs_engine_retrieval=needs_engine_retrieval,
            retrieval_queries=retrieval_queries,
            should_run_consolidation=bool(consolidation_reasons),
            should_refresh_profile=bool(profile_reasons),
            decision_reasons=reasons,
        )

    def should_retrieve(self, query: str) -> bool:
        normalized = query.strip().lower()
        return any(marker in normalized for marker in MEMORY_QUERY_MARKERS)

    def profile_refresh_reasons(self, query: str) -> list[str]:
        lowered = query.strip().lower()
        if not lowered:
            return []
        reasons = preference_signal_reasons(query)
        if reasons:
            return reasons
        if any(marker in lowered for marker in PROFILE_SIGNAL_MARKERS):
            return ["profile_signal"]
        return []

    def consolidation_reasons(
        self,
        *,
        query: str,
        assistant_message: str,
        needs_engine_retrieval: bool,
    ) -> list[str]:
        lowered_query = query.strip().lower()
        lowered_assistant = assistant_message.strip().lower()
        combined = "\n".join(part for part in (query.strip(), assistant_message.strip()) if part)
        reasons: list[str] = []
        if any(marker in lowered_query or marker in lowered_assistant for marker in MILESTONE_MARKERS):
            reasons.append("milestone_signal")
        if needs_engine_retrieval and any(marker in lowered_query for marker in HISTORY_QUERY_MARKERS):
            reasons.append("recall_pressure")
        if self.is_substantial_turn(combined):
            reasons.append("substantial_turn")
        deduped: list[str] = []
        for reason in reasons:
            if reason not in deduped:
                deduped.append(reason)
        return deduped

    def is_substantial_turn(self, combined_text: str) -> bool:
        text = combined_text.strip()
        if not text:
            return False
        if len(text) >= 240:
            return True
        if text.count("\n") >= 3:
            return True
        if text.count(". ") >= 3:
            return True
        return False

    def expand_queries(self, query: str) -> list[str]:
        normalized = query.strip()
        if not normalized:
            return []
        lowered = normalized.lower()
        queries = [normalized]
        if "profile" in lowered or "remember" in lowered:
            queries.append(f"user profile {normalized}")
        if "what have we done" in lowered or "previously" in lowered or "earlier" in lowered:
            queries.append(f"task history {normalized}")
        deduped: list[str] = []
        for item in queries:
            if item not in deduped:
                deduped.append(item)
        return deduped[:2]

    def governance_read_config(self, *, query: str | None) -> dict[str, Any]:
        profile = self.governance_read_profile(query=query)
        config = self._profile_config(profile)
        config["profile"] = profile
        config["decision_reasons"] = self._governance_read_reasons(query=query, profile=profile)
        return config

    def plan_read_limit(self, query: str | None) -> int:
        lowered = (query or "").strip().lower()
        if any(marker in lowered for marker in PLAN_QUERY_MARKERS):
            return 2
        return 1

    def should_include_clarification_history(self, query: str | None) -> bool:
        lowered = (query or "").strip().lower()
        return bool(lowered) and any(marker in lowered for marker in CLARIFICATION_QUERY_MARKERS + PLAN_QUERY_MARKERS)

    def should_include_experience_knowledge(self, query: str | None) -> bool:
        lowered = (query or "").strip().lower()
        return bool(lowered) and any(marker in lowered for marker in EXPERIENCE_QUERY_MARKERS)

    def should_include_academic_knowledge(self, query: str | None) -> bool:
        lowered = (query or "").strip().lower()
        return bool(lowered) and any(marker in lowered for marker in ACADEMIC_QUERY_MARKERS)

    def _profile_config(self, profile: str) -> dict[str, int]:
        profiles: dict[str, dict[str, int]] = {
            "default_execution": {
                "plan_limit": 1,
                "clarification_limit": 0,
                "experience_limit": 0,
                "academic_limit": 0,
                "daily_limit": 1,
                "weekly_limit": 1,
                "project_limit": 1,
            },
            "plan_continuation": {
                "plan_limit": 2,
                "clarification_limit": 2,
                "experience_limit": 0,
                "academic_limit": 0,
                "daily_limit": 1,
                "weekly_limit": 1,
                "project_limit": 1,
            },
            "clarification_resolution": {
                "plan_limit": 2,
                "clarification_limit": 2,
                "experience_limit": 0,
                "academic_limit": 0,
                "daily_limit": 1,
                "weekly_limit": 1,
                "project_limit": 1,
            },
            "experience_debug": {
                "plan_limit": 1,
                "clarification_limit": 1,
                "experience_limit": 2,
                "academic_limit": 0,
                "daily_limit": 2,
                "weekly_limit": 1,
                "project_limit": 1,
            },
            "academic_lookup": {
                "plan_limit": 1,
                "clarification_limit": 0,
                "experience_limit": 0,
                "academic_limit": 2,
                "daily_limit": 0,
                "weekly_limit": 0,
                "project_limit": 1,
            },
            "memory_recall": {
                "plan_limit": 1,
                "clarification_limit": 0,
                "experience_limit": 0,
                "academic_limit": 0,
                "daily_limit": 2,
                "weekly_limit": 1,
                "project_limit": 1,
            },
            "history_recall": {
                "plan_limit": 2,
                "clarification_limit": 1,
                "experience_limit": 1,
                "academic_limit": 0,
                "daily_limit": 3,
                "weekly_limit": 2,
                "project_limit": 2,
            },
        }
        return dict(profiles.get(profile, profiles["default_execution"]))

    def _governance_read_reasons(self, *, query: str | None, profile: str) -> list[str]:
        lowered = (query or "").strip().lower()
        reasons = [profile]
        if not lowered:
            return reasons
        if any(marker in lowered for marker in PLAN_QUERY_MARKERS):
            reasons.append("plan_marker")
        if any(marker in lowered for marker in CLARIFICATION_QUERY_MARKERS):
            reasons.append("clarification_marker")
        if any(marker in lowered for marker in EXPERIENCE_QUERY_MARKERS):
            reasons.append("experience_marker")
        if any(marker in lowered for marker in ACADEMIC_QUERY_MARKERS):
            reasons.append("academic_marker")
        if any(marker in lowered for marker in MEMORY_QUERY_MARKERS):
            reasons.append("memory_marker")
        if any(marker in lowered for marker in HISTORY_QUERY_MARKERS):
            reasons.append("history_marker")
        deduped: list[str] = []
        for item in reasons:
            if item not in deduped:
                deduped.append(item)
        return deduped
