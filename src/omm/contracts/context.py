from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .clarification import ClarificationEntryDelta, ClarificationOption
from .memory_delta import TaskPlanDelta


def _list_copy(value: list[str] | tuple[str, ...] | None) -> list[str]:
    return list(value) if value else []


@dataclass(slots=True)
class GovernanceSnapshot:
    soul_excerpt: str = ""
    user_excerpt: str = ""
    state: dict[str, Any] = field(default_factory=dict)
    active_rule_fragments: list[str] = field(default_factory=list)
    rule_review_fragments: list[str] = field(default_factory=list)
    active_plan_fragments: list[str] = field(default_factory=list)
    fact_fragments: list[str] = field(default_factory=list)
    durable_memory_fragments: list[str] = field(default_factory=list)
    skill_fragments: list[str] = field(default_factory=list)
    clarification_fragments: list[str] = field(default_factory=list)
    experience_fragments: list[str] = field(default_factory=list)
    academic_knowledge_fragments: list[str] = field(default_factory=list)
    recent_daily_entries: list[str] = field(default_factory=list)
    recent_weekly_summaries: list[str] = field(default_factory=list)
    project_summaries: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.state = dict(self.state)
        self.active_rule_fragments = [item.strip() for item in _list_copy(self.active_rule_fragments) if item.strip()]
        self.rule_review_fragments = [item.strip() for item in _list_copy(self.rule_review_fragments) if item.strip()]
        self.active_plan_fragments = [item.strip() for item in _list_copy(self.active_plan_fragments) if item.strip()]
        self.fact_fragments = [item.strip() for item in _list_copy(self.fact_fragments) if item.strip()]
        self.durable_memory_fragments = [item.strip() for item in _list_copy(self.durable_memory_fragments) if item.strip()]
        self.skill_fragments = [item.strip() for item in _list_copy(self.skill_fragments) if item.strip()]
        self.clarification_fragments = [item.strip() for item in _list_copy(self.clarification_fragments) if item.strip()]
        self.experience_fragments = [item.strip() for item in _list_copy(self.experience_fragments) if item.strip()]
        self.academic_knowledge_fragments = [
            item.strip() for item in _list_copy(self.academic_knowledge_fragments) if item.strip()
        ]
        self.recent_daily_entries = [item.strip() for item in _list_copy(self.recent_daily_entries) if item.strip()]
        self.recent_weekly_summaries = [item.strip() for item in _list_copy(self.recent_weekly_summaries) if item.strip()]
        self.project_summaries = [item.strip() for item in _list_copy(self.project_summaries) if item.strip()]
        self.soul_excerpt = self.soul_excerpt.strip()
        self.user_excerpt = self.user_excerpt.strip()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class EngineHit:
    source: str
    content: str
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.source = self.source.strip()
        self.content = self.content.strip()
        self.metadata = dict(self.metadata)
        self.score = float(self.score)
        if not self.source:
            raise ValueError("engine hit source must not be empty")
        if not self.content:
            raise ValueError("engine hit content must not be empty")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class EvidencePackage:
    source_type: str
    layer: str
    item_count: int
    excerpts: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.source_type = self.source_type.strip()
        self.layer = self.layer.strip()
        self.item_count = int(self.item_count)
        self.excerpts = [item.strip() for item in _list_copy(self.excerpts) if item.strip()]
        self.metadata = dict(self.metadata)
        if self.source_type not in {"governance", "engine"}:
            raise ValueError("source_type must be one of: engine, governance")
        if not self.layer:
            raise ValueError("evidence package layer must not be empty")
        if self.item_count < 0:
            raise ValueError("evidence package item_count must be non-negative")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class EvidenceSelection:
    excerpt: str
    source_types: list[str] = field(default_factory=list)
    layers: list[str] = field(default_factory=list)
    support_count: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.excerpt = self.excerpt.strip()
        self.source_types = [item.strip() for item in _list_copy(self.source_types) if item.strip()]
        self.layers = [item.strip() for item in _list_copy(self.layers) if item.strip()]
        self.support_count = int(self.support_count)
        self.metadata = dict(self.metadata)
        if not self.excerpt:
            raise ValueError("evidence selection excerpt must not be empty")
        if self.support_count < 1:
            raise ValueError("evidence selection support_count must be positive")
        if any(item not in {"governance", "engine"} for item in self.source_types):
            raise ValueError("evidence selection source_types must contain only governance or engine")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class RetrievalPlan:
    profile: str = "default_execution"
    query: str = ""
    retrieval_queries: list[str] = field(default_factory=list)
    decision_reasons: list[str] = field(default_factory=list)
    governance_read_config: dict[str, Any] = field(default_factory=dict)
    governance_focus_layers: list[str] = field(default_factory=list)
    engine_requested: bool = False
    engine_available: bool = False
    max_engine_hits: int = 0
    selected_evidence_limit: int = 6
    selection_strategy: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.profile = self.profile.strip() or "default_execution"
        self.query = self.query.strip()
        self.retrieval_queries = [item.strip() for item in _list_copy(self.retrieval_queries) if item.strip()]
        self.decision_reasons = [item.strip() for item in _list_copy(self.decision_reasons) if item.strip()]
        self.governance_read_config = dict(self.governance_read_config)
        self.governance_focus_layers = [item.strip() for item in _list_copy(self.governance_focus_layers) if item.strip()]
        self.max_engine_hits = int(self.max_engine_hits)
        self.selected_evidence_limit = int(self.selected_evidence_limit)
        self.selection_strategy = [item.strip() for item in _list_copy(self.selection_strategy) if item.strip()]
        self.metadata = dict(self.metadata)
        if self.max_engine_hits < 0:
            raise ValueError("retrieval plan max_engine_hits must be non-negative")
        if self.selected_evidence_limit < 1:
            raise ValueError("retrieval plan selected_evidence_limit must be positive")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class RetrievalEvaluation:
    governance_fragment_count: int = 0
    evidence_package_count: int = 0
    selected_evidence_count: int = 0
    merged_evidence_group_count: int = 0
    cross_source_overlap_count: int = 0
    duplicate_governance_fragment_count: int = 0
    duplicate_governance_layers: list[str] = field(default_factory=list)
    engine_hit_count: int = 0
    multi_query_engine_hit_count: int = 0
    stale_engine_hit_count: int = 0
    low_confidence_engine_hit_count: int = 0
    warning_codes: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.governance_fragment_count = int(self.governance_fragment_count)
        self.evidence_package_count = int(self.evidence_package_count)
        self.selected_evidence_count = int(self.selected_evidence_count)
        self.merged_evidence_group_count = int(self.merged_evidence_group_count)
        self.cross_source_overlap_count = int(self.cross_source_overlap_count)
        self.duplicate_governance_fragment_count = int(self.duplicate_governance_fragment_count)
        self.duplicate_governance_layers = [
            item.strip() for item in _list_copy(self.duplicate_governance_layers) if item.strip()
        ]
        self.engine_hit_count = int(self.engine_hit_count)
        self.multi_query_engine_hit_count = int(self.multi_query_engine_hit_count)
        self.stale_engine_hit_count = int(self.stale_engine_hit_count)
        self.low_confidence_engine_hit_count = int(self.low_confidence_engine_hit_count)
        self.warning_codes = [item.strip() for item in _list_copy(self.warning_codes) if item.strip()]
        self.metadata = dict(self.metadata)
        for value in (
            self.governance_fragment_count,
            self.evidence_package_count,
            self.selected_evidence_count,
            self.merged_evidence_group_count,
            self.cross_source_overlap_count,
            self.duplicate_governance_fragment_count,
            self.engine_hit_count,
            self.multi_query_engine_hit_count,
            self.stale_engine_hit_count,
            self.low_confidence_engine_hit_count,
        ):
            if value < 0:
                raise ValueError("retrieval evaluation counts must be non-negative")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ReasoningContext:
    governance_snapshot: GovernanceSnapshot
    engine_hits: list[EngineHit] = field(default_factory=list)
    evidence_packages: list[EvidencePackage] = field(default_factory=list)
    selected_evidence: list[EvidenceSelection] = field(default_factory=list)
    retrieval_plan: RetrievalPlan | None = None
    retrieval_evaluation: RetrievalEvaluation | None = None
    request_metadata: dict[str, Any] = field(default_factory=dict)
    reasoning_mode: str = "default"

    def __post_init__(self) -> None:
        if not isinstance(self.governance_snapshot, GovernanceSnapshot):
            raise TypeError("governance_snapshot must be a GovernanceSnapshot")
        self.engine_hits = list(self.engine_hits)
        self.evidence_packages = list(self.evidence_packages)
        self.selected_evidence = list(self.selected_evidence)
        for package in self.evidence_packages:
            if not isinstance(package, EvidencePackage):
                raise TypeError("evidence_packages must contain EvidencePackage values")
        for item in self.selected_evidence:
            if not isinstance(item, EvidenceSelection):
                raise TypeError("selected_evidence must contain EvidenceSelection values")
        if self.retrieval_plan is not None and not isinstance(self.retrieval_plan, RetrievalPlan):
            raise TypeError("retrieval_plan must be a RetrievalPlan or None")
        if self.retrieval_evaluation is not None and not isinstance(self.retrieval_evaluation, RetrievalEvaluation):
            raise TypeError("retrieval_evaluation must be a RetrievalEvaluation or None")
        self.request_metadata = dict(self.request_metadata)
        self.reasoning_mode = self.reasoning_mode.strip() or "default"

    def to_dict(self) -> dict[str, Any]:
        return {
            "governance_snapshot": self.governance_snapshot.to_dict(),
            "engine_hits": [hit.to_dict() for hit in self.engine_hits],
            "evidence_packages": [package.to_dict() for package in self.evidence_packages],
            "selected_evidence": [item.to_dict() for item in self.selected_evidence],
            "retrieval_plan": self.retrieval_plan.to_dict() if self.retrieval_plan else None,
            "retrieval_evaluation": self.retrieval_evaluation.to_dict() if self.retrieval_evaluation else None,
            "request_metadata": self.request_metadata,
            "reasoning_mode": self.reasoning_mode,
        }


@dataclass(slots=True)
class PlanPreparationResult:
    plan: TaskPlanDelta | None = None
    status: str = "prepared"
    created_new_plan: bool = False
    matched_existing_plan_id: str | None = None
    reasoning_context: ReasoningContext | None = None
    gating_message: str = ""
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.status = self.status.strip() or "prepared"
        if self.plan is not None and not isinstance(self.plan, TaskPlanDelta):
            raise TypeError("plan must be a TaskPlanDelta or None")
        self.matched_existing_plan_id = (
            self.matched_existing_plan_id.strip() if self.matched_existing_plan_id else None
        )
        if self.reasoning_context is not None and not isinstance(self.reasoning_context, ReasoningContext):
            raise TypeError("reasoning_context must be a ReasoningContext or None")
        self.gating_message = self.gating_message.strip()
        self.notes = [item.strip() for item in _list_copy(self.notes) if item.strip()]
        if self.status not in {"prepared", "gated"}:
            raise ValueError("status must be one of: gated, prepared")
        if self.status == "prepared" and self.plan is None:
            raise ValueError("prepared status requires plan")
        if self.status == "gated" and self.plan is not None:
            raise ValueError("gated status must not include plan")
        if self.status == "gated" and not self.gating_message:
            raise ValueError("gated status requires gating_message")

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan": self.plan.to_dict() if self.plan else None,
            "status": self.status,
            "created_new_plan": self.created_new_plan,
            "matched_existing_plan_id": self.matched_existing_plan_id,
            "reasoning_context": self.reasoning_context.to_dict() if self.reasoning_context else None,
            "gating_message": self.gating_message or None,
            "notes": self.notes,
        }


@dataclass(slots=True)
class ClarificationResult:
    mode: str
    original_query: str
    concretized_goal: str = ""
    ambiguity_reasons: list[str] = field(default_factory=list)
    recommended_option_id: str | None = None
    options: list[ClarificationOption] = field(default_factory=list)
    prepared_plan: PlanPreparationResult | None = None
    reasoning_context: ReasoningContext | None = None
    gating_message: str = ""
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.mode = self.mode.strip()
        self.original_query = self.original_query.strip()
        self.concretized_goal = self.concretized_goal.strip()
        self.ambiguity_reasons = [item.strip() for item in _list_copy(self.ambiguity_reasons) if item.strip()]
        self.recommended_option_id = self.recommended_option_id.strip() if self.recommended_option_id else None
        self.options = list(self.options)
        for option in self.options:
            if not isinstance(option, ClarificationOption):
                raise TypeError("options must contain ClarificationOption values")
        if self.prepared_plan is not None and not isinstance(self.prepared_plan, PlanPreparationResult):
            raise TypeError("prepared_plan must be a PlanPreparationResult or None")
        if self.reasoning_context is not None and not isinstance(self.reasoning_context, ReasoningContext):
            raise TypeError("reasoning_context must be a ReasoningContext or None")
        self.gating_message = self.gating_message.strip()
        self.notes = [item.strip() for item in _list_copy(self.notes) if item.strip()]
        if self.mode not in {"plan", "clarify", "gated"}:
            raise ValueError("mode must be one of: clarify, gated, plan")
        if not self.original_query:
            raise ValueError("original_query must not be empty")
        if self.mode == "plan" and self.prepared_plan is None:
            raise ValueError("plan mode requires prepared_plan")
        if self.mode == "plan" and self.prepared_plan.status != "prepared":
            raise ValueError("plan mode requires a prepared plan result")
        if self.mode == "clarify" and not self.options:
            raise ValueError("clarify mode requires at least one option")
        if self.mode == "gated":
            if self.prepared_plan is not None:
                raise ValueError("gated mode must not include prepared_plan")
            if self.options:
                raise ValueError("gated mode must not include clarification options")
            if not self.gating_message:
                raise ValueError("gated mode requires gating_message")

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "original_query": self.original_query,
            "concretized_goal": self.concretized_goal or None,
            "ambiguity_reasons": self.ambiguity_reasons,
            "recommended_option_id": self.recommended_option_id,
            "options": [option.to_dict() for option in self.options],
            "prepared_plan": self.prepared_plan.to_dict() if self.prepared_plan else None,
            "reasoning_context": self.reasoning_context.to_dict() if self.reasoning_context else None,
            "gating_message": self.gating_message or None,
            "notes": self.notes,
        }

    def to_entry(
        self,
        *,
        entry_id: str,
        selected_option_id: str | None = None,
    ) -> ClarificationEntryDelta:
        selected_option_id = selected_option_id.strip() if selected_option_id else ""
        if self.mode == "plan":
            if self.prepared_plan is None or self.prepared_plan.plan is None:
                raise ValueError("plan mode requires prepared_plan.plan")
            plan = self.prepared_plan.plan
            return ClarificationEntryDelta(
                entry_id=entry_id,
                query=self.original_query,
                mode="plan",
                status="prepared",
                summary="Prepared an execution-ready clarification record.",
                concretized_goal=self.concretized_goal or plan.goal,
                ambiguity_reasons=self.ambiguity_reasons,
                options=[],
                notes=self.notes,
                plan_id=plan.plan_id,
                work_unit_id=plan.current_work_unit_id,
            )

        if self.mode == "gated":
            return ClarificationEntryDelta(
                entry_id=entry_id,
                query=self.original_query,
                mode="gated",
                status="gated",
                summary="Stopped before clarification or planning because active rules gated this request.",
                concretized_goal="",
                ambiguity_reasons=[],
                options=[],
                notes=self.notes,
            )

        if selected_option_id:
            selected_option = next((option for option in self.options if option.option_id == selected_option_id), None)
            if selected_option is None:
                raise ValueError("selected_option_id must reference one of the clarification options")
            status = "selected"
            summary = "Captured deterministic clarification options and the selected execution direction."
            concretized_goal = selected_option.concretized_goal
        else:
            status = "proposed"
            summary = "Captured deterministic clarification options for an ambiguous request."
            concretized_goal = ""

        return ClarificationEntryDelta(
            entry_id=entry_id,
            query=self.original_query,
            mode="clarify",
            status=status,
            summary=summary,
            concretized_goal=concretized_goal,
            ambiguity_reasons=self.ambiguity_reasons,
            recommended_option_id=self.recommended_option_id or "",
            selected_option_id=selected_option_id,
            options=self.options,
            notes=self.notes,
        )


@dataclass(slots=True)
class HeartbeatDecision:
    needs_engine_retrieval: bool = False
    retrieval_queries: list[str] = field(default_factory=list)
    should_propose_delta: bool = True
    should_commit_delta: bool = True
    should_run_consolidation: bool = False
    should_refresh_profile: bool = False
    decision_reasons: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.retrieval_queries = [item.strip() for item in _list_copy(self.retrieval_queries) if item.strip()]
        self.decision_reasons = [item.strip() for item in _list_copy(self.decision_reasons) if item.strip()]
        if self.retrieval_queries and not self.needs_engine_retrieval:
            raise ValueError("retrieval_queries require needs_engine_retrieval to be true")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
