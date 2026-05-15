from __future__ import annotations

from typing import Any

from omm.contracts import (
    ConstraintRuleDelta,
    EngineHit,
    EvidencePackage,
    EvidenceSelection,
    GovernanceSnapshot,
    ReasoningContext,
    RetrievalEvaluation,
    RetrievalPlan,
)
from omm.host import ContextBuilder
from omm.memory import ContextRequest, build_file_backed_memory, default_memory_runtime_root
from omm.memory.runtime_data import (
    build_memory_fact_view,
    build_memory_rule_review_view,
    read_memory_active_plan_records,
    read_memory_plan_record,
    read_memory_relevant_active_plan_records,
    read_memory_relevant_active_rule_records,
    read_memory_work_unit_record,
)
from omm.runtime.agent.session import build_session_recovery_view, read_session_manifest

from .settings import OmmSettings


class MemoryAwareContextBuilder(ContextBuilder):
    """memory-first runtime context builder with legacy fallback."""

    def __init__(
        self,
        *,
        settings: OmmSettings,
        governance_reader,
        engine_adapter=None,
    ) -> None:
        super().__init__(governance_reader=governance_reader, engine_adapter=engine_adapter)
        self.settings = settings

    def prepare_reasoning_context(
        self,
        *,
        user_id: str,
        query: str | None = None,
        retrieval_queries: list[str] | tuple[str, ...] | None = None,
        session_id: str | None = None,
        include_engine: bool = False,
        max_engine_hits: int = 5,
        plan_limit: int = 1,
        durable_limit: int = 3,
        skill_limit: int = 2,
        clarification_limit: int = 0,
        experience_limit: int = 0,
        academic_limit: int = 0,
        daily_limit: int = 2,
        weekly_limit: int = 1,
        project_limit: int = 2,
        reasoning_mode: str = "default",
        acknowledge_rules: bool = False,
        retrieval_profile: str = "default_execution",
        governance_read_config: dict[str, Any] | None = None,
        retrieval_decision_reasons: list[str] | tuple[str, ...] | None = None,
    ) -> ReasoningContext:
        memory_root = default_memory_runtime_root(self.settings.runtime_root)
        memory_payload = _load_memory_payload(
            memory_root,
            query=query,
            session_id=session_id,
            top_k=max(1, min(int(max_engine_hits), 8)),
        )
        if memory_payload["available"] and memory_payload["populated"]:
            return self._prepare_memory_first_reasoning_context(
                user_id=user_id,
                query=query,
                retrieval_queries=retrieval_queries,
                session_id=session_id,
                include_engine=include_engine,
                max_engine_hits=max_engine_hits,
                skill_limit=skill_limit,
                daily_limit=daily_limit,
                weekly_limit=weekly_limit,
                project_limit=project_limit,
                reasoning_mode=reasoning_mode,
                acknowledge_rules=acknowledge_rules,
                retrieval_profile=retrieval_profile,
                governance_read_config=governance_read_config,
                retrieval_decision_reasons=retrieval_decision_reasons,
                memory_payload=memory_payload,
            )

        context = super().prepare_reasoning_context(
            user_id=user_id,
            query=query,
            retrieval_queries=retrieval_queries,
            session_id=session_id,
            include_engine=include_engine,
            max_engine_hits=max_engine_hits,
            plan_limit=plan_limit,
            durable_limit=durable_limit,
            skill_limit=skill_limit,
            clarification_limit=clarification_limit,
            experience_limit=experience_limit,
            academic_limit=academic_limit,
            daily_limit=daily_limit,
            weekly_limit=weekly_limit,
            project_limit=project_limit,
            reasoning_mode=reasoning_mode,
            acknowledge_rules=acknowledge_rules,
            retrieval_profile=retrieval_profile,
            governance_read_config=governance_read_config,
            retrieval_decision_reasons=retrieval_decision_reasons,
        )
        context.request_metadata["memory_store"] = {
            **{key: value for key, value in memory_payload.items() if key != "context"},
            "mode": "legacy_fallback",
        }
        return context

    def _prepare_memory_first_reasoning_context(
        self,
        *,
        user_id: str,
        query: str | None,
        retrieval_queries: list[str] | tuple[str, ...] | None,
        session_id: str | None,
        include_engine: bool,
        max_engine_hits: int,
        skill_limit: int,
        daily_limit: int,
        weekly_limit: int,
        project_limit: int,
        reasoning_mode: str,
        acknowledge_rules: bool,
        retrieval_profile: str,
        governance_read_config: dict[str, Any] | None,
        retrieval_decision_reasons: list[str] | tuple[str, ...] | None,
        memory_payload: dict[str, Any],
    ) -> ReasoningContext:
        memory_context = memory_payload["context"]
        normalized_task_type = reasoning_mode if reasoning_mode and reasoning_mode != "default" else None
        active_queries = self._normalize_queries(query=query, retrieval_queries=retrieval_queries)

        active_rule_records: list[ConstraintRuleDelta] = read_memory_relevant_active_rule_records(
            self.settings.runtime_root,
            query=query,
            task_type=normalized_task_type,
            limit=max(len(memory_context.rules), 3),
        )
        rule_review_view = build_memory_rule_review_view(self.settings.runtime_root, limit=5)
        rule_fragments = [f"[memory rule:{item.rule_id}] {item.statement}" for item in memory_context.rules]
        rule_review_fragments = self.governance_reader.build_snapshot(
            plan_limit=0,
            durable_limit=0,
            skill_limit=0,
            clarification_limit=0,
            experience_limit=0,
            academic_limit=0,
            daily_limit=0,
            weekly_limit=0,
            project_limit=0,
            query=query,
            task_type=normalized_task_type,
        ).rule_review_fragments
        pre_execution_rule_check = self._build_pre_execution_rule_check(
            active_rule_records=active_rule_records,
            rule_review_view=rule_review_view,
            active_rule_fragments=rule_fragments,
            rule_review_fragments=rule_review_fragments,
            acknowledge_rules=acknowledge_rules,
        )

        engine_hits: list[EngineHit] = []
        request_metadata = {
            "user_id": user_id,
            "session_id": session_id,
            "query": query,
            "retrieval_queries": active_queries,
            "include_engine": include_engine,
            "acknowledge_rules": acknowledge_rules,
            "retrieval_profile": retrieval_profile,
            "governance_read_config": dict(governance_read_config or {}),
            "retrieval_decision_reasons": [str(item).strip() for item in (retrieval_decision_reasons or []) if str(item).strip()],
            "session_recovery": build_memory_session_recovery_view(self.settings.runtime_root, session_id),
            "pre_execution_rule_check": pre_execution_rule_check,
            "memory_store": {
                **{key: value for key, value in memory_payload.items() if key != "context"},
                "mode": "primary",
            },
            "active_rule_fragments": list(rule_fragments),
        }
        if include_engine and active_queries:
            if self.engine_adapter is None:
                request_metadata["engine_degraded"] = True
                request_metadata["engine_error"] = "engine retrieval requested but no adapter is configured"
            else:
                try:
                    engine_hits = self._retrieve_engine_hits(
                        user_id=user_id,
                        session_id=session_id,
                        retrieval_queries=active_queries,
                        max_engine_hits=max_engine_hits,
                    )
                except Exception as exc:
                    request_metadata["engine_degraded"] = True
                    request_metadata["engine_error"] = str(exc).strip() or exc.__class__.__name__

        snapshot = GovernanceSnapshot(
            soul_excerpt=self.governance_reader.read_soul_excerpt(),
            user_excerpt=self.governance_reader.read_user_excerpt(),
            state=self.governance_reader.read_state(),
            active_rule_fragments=rule_fragments,
            rule_review_fragments=rule_review_fragments,
            active_plan_fragments=_artifact_fragments(memory_context.artifacts, artifact_types={"plan", "planning_record", "task_plan"}),
            fact_fragments=[f"[memory fact] {item.statement}" for item in memory_context.facts],
            durable_memory_fragments=_artifact_fragments(memory_context.artifacts, artifact_types={"governance_document", "summary", "runtime_document"}),
            skill_fragments=self.governance_reader.read_skill_fragments(limit=skill_limit),
            clarification_fragments=_artifact_fragments(memory_context.artifacts, artifact_types={"clarification", "clarification_record"}),
            experience_fragments=_artifact_fragments(memory_context.artifacts, artifact_types={"experience", "knowledge_record"}),
            academic_knowledge_fragments=_artifact_fragments(memory_context.artifacts, artifact_types={"academic", "knowledge_record"}),
            recent_daily_entries=_recent_turn_fragments(memory_context.recent_turns, limit=daily_limit),
            recent_weekly_summaries=_artifact_fragments(memory_context.artifacts, artifact_types={"weekly_summary"}, limit=weekly_limit),
            project_summaries=_artifact_fragments(memory_context.artifacts, artifact_types={"project_summary"}, limit=project_limit),
        )

        memory_package = EvidencePackage(
            source_type="governance",
            layer="memory_store",
            item_count=len(memory_context.evidence),
            excerpts=[_clip(item.content, limit=180) for item in memory_context.evidence[:3] if item.content.strip()],
            metadata={
                "root": memory_payload["root"],
                "fact_count": len(memory_context.facts),
                "rule_count": len(memory_context.rules),
                "artifact_count": len(memory_context.artifacts),
                "recent_turn_count": len(memory_context.recent_turns),
            },
        )
        evidence_packages = [memory_package]
        if engine_hits:
            evidence_packages.append(
                EvidencePackage(
                    source_type="engine",
                    layer="engine",
                    item_count=len(engine_hits),
                    excerpts=[_clip(hit.content, limit=180) for hit in engine_hits[:3]],
                    metadata={"sources": [hit.source for hit in engine_hits[:3]]},
                )
            )

        selected_evidence = [
            EvidenceSelection(
                excerpt=_clip(item.content, limit=280),
                source_types=["governance"],
                layers=["memory_store"],
                support_count=1,
                metadata={
                    "selection_reasons": ["memory_primary"],
                    "memory_source_type": item.source_type,
                    "score_breakdown": {
                        "memory_score": item.score,
                        "layer_weight": 1.0,
                        "query_overlap": 1.0 if str(query or "").strip() else 0.0,
                        "query_sequence": 0.0,
                        "query_phrase": 0.0,
                        "cross_source": 0.0,
                        "engine_support": 0.0,
                    },
                    "source": item.source.to_dict() if item.source else None,
                },
            )
            for item in memory_context.evidence[:3]
            if item.content.strip()
        ]
        selected_evidence.extend(
            EvidenceSelection(
                excerpt=_clip(hit.content, limit=280),
                source_types=["engine"],
                layers=[hit.source],
                support_count=1,
                metadata={
                    "selection_reasons": ["engine_support"],
                    "score_breakdown": {"engine_score": hit.score},
                },
            )
            for hit in engine_hits[:2]
            if hit.content.strip()
        )

        retrieval_plan = RetrievalPlan(
            profile=retrieval_profile,
            query=str(query or "").strip(),
            retrieval_queries=active_queries,
            decision_reasons=list(request_metadata["retrieval_decision_reasons"]),
            governance_read_config=dict(governance_read_config or {}),
            governance_focus_layers=["memory_store", "plans", "facts", "rules", "artifacts", "turns"],
            engine_requested=include_engine,
            engine_available=self.engine_adapter is not None,
            max_engine_hits=max_engine_hits,
            selected_evidence_limit=max(3, len(selected_evidence)),
            selection_strategy=[
                "memory_primary",
                "memory_evidence_selection",
                "profile_shaped_governance_reads",
                "query_overlap_ranking",
                "query_sequence_ranking",
                "query_phrase_ranking",
                *(["engine_support"] if engine_hits else []),
            ],
            metadata={
                "selection_hints": {
                    "preferred_layers": ["plans", "facts", "rules", "artifacts", "turns", "memory_store"],
                    "query_overlap_bonus": 1.0,
                    "query_sequence_bonus": 0.0,
                    "query_phrase_bonus": 0.0,
                    "local_engine_score_bonus": 0.6 if include_engine else 0.0,
                },
                "memory_store": {
                    "root": memory_payload["root"],
                    "health": memory_payload["health"],
                    "fact_count": len(memory_context.facts),
                    "rule_count": len(memory_context.rules),
                    "artifact_count": len(memory_context.artifacts),
                    "recent_turn_count": len(memory_context.recent_turns),
                    "evidence_count": len(memory_context.evidence),
                }
            },
        )

        retrieval_evaluation = RetrievalEvaluation(
            governance_fragment_count=_governance_fragment_count(snapshot),
            evidence_package_count=len(evidence_packages),
            selected_evidence_count=len(selected_evidence),
            merged_evidence_group_count=0,
            cross_source_overlap_count=sum(1 for item in selected_evidence if len(set(item.source_types)) > 1),
            duplicate_governance_fragment_count=0,
            duplicate_governance_layers=[],
            engine_hit_count=len(engine_hits),
            multi_query_engine_hit_count=sum(
                1 for hit in engine_hits if len(hit.metadata.get("matched_queries", [])) > 1
            ),
            stale_engine_hit_count=0,
            low_confidence_engine_hit_count=sum(1 for hit in engine_hits if hit.score < 0.5),
            warning_codes=[],
            metadata={
                "memory_primary": True,
                "memory_store": {
                    "fact_count": len(memory_context.facts),
                    "rule_count": len(memory_context.rules),
                    "artifact_count": len(memory_context.artifacts),
                    "recent_turn_count": len(memory_context.recent_turns),
                    "evidence_count": len(memory_context.evidence),
                },
                "governance_layer_counts": {
                    "facts": len(snapshot.fact_fragments),
                    "rules": len(snapshot.active_rule_fragments),
                    "artifacts": len(snapshot.durable_memory_fragments),
                    "recent_turns": len(snapshot.recent_daily_entries),
                },
                "preferred_layer_selection_precision": 1.0 if selected_evidence else 0.0,
                "preferred_layer_selection_recall": 1.0 if selected_evidence else 0.0,
                "near_duplicate_merged_group_count": 0,
                "token_overlap_merged_group_count": 0,
                "summary_overlap_merged_group_count": 0,
                "weight_promoted_candidate_count": 0,
                "query_overlap_selected_count": len(selected_evidence),
                "query_overlap_selected_precision": 1.0 if selected_evidence else 0.0,
                "query_sequence_selected_count": 0,
                "query_sequence_selected_precision": 0.0,
                "query_phrase_selected_count": 0,
                "query_phrase_selected_precision": 0.0,
                "local_engine_confident_candidate_count": sum(1 for hit in engine_hits if hit.score >= 0.85),
                "selected_reason_counts": {
                    "memory_primary": sum(
                        1
                        for item in selected_evidence
                        if "memory_primary" in item.metadata.get("selection_reasons", [])
                    ),
                    "engine_support": sum(
                        1
                        for item in selected_evidence
                        if "engine_support" in item.metadata.get("selection_reasons", [])
                    ),
                },
                "selected_examples": [
                    {
                        "excerpt": item.excerpt,
                        "layers": item.layers,
                        "selection_weight": item.metadata.get("score_breakdown", {}).get("memory_score", 0.0),
                        "support_count": item.support_count,
                    }
                    for item in selected_evidence[:3]
                ],
                "weight_promoted_examples": [],
                "weight_demoted_examples": [],
            },
        )
        return ReasoningContext(
            governance_snapshot=snapshot,
            engine_hits=engine_hits,
            evidence_packages=evidence_packages,
            selected_evidence=selected_evidence,
            retrieval_plan=retrieval_plan,
            retrieval_evaluation=retrieval_evaluation,
            request_metadata=request_metadata,
            reasoning_mode=reasoning_mode,
        )


def _load_memory_payload(
    memory_root,
    *,
    query: str | None,
    session_id: str | None,
    top_k: int,
) -> dict[str, Any]:
    if not memory_root.exists():
        return {"available": False, "populated": False, "root": str(memory_root)}
    try:
        facade = build_file_backed_memory(memory_root)
        health = facade.health_check()
        memory_context = facade.context(
            ContextRequest(
                query=str(query or "").strip(),
                session_id=str(session_id or "").strip(),
                top_k=top_k,
            )
        )
    except Exception as exc:  # pragma: no cover
        return {
            "available": False,
            "populated": False,
            "root": str(memory_root),
            "error": str(exc).strip() or exc.__class__.__name__,
        }
    counts = dict(health.get("counts", {}))
    populated = any(int(value or 0) > 0 for value in counts.values())
    return {
        "available": True,
        "populated": populated,
        "root": str(memory_root),
        "health": health,
        "context_summary": memory_context.summary,
        "counts": {
            "facts": len(memory_context.facts),
            "rules": len(memory_context.rules),
            "artifacts": len(memory_context.artifacts),
            "recent_turns": len(memory_context.recent_turns),
            "evidence": len(memory_context.evidence),
        },
        "context": memory_context,
    }


class MemoryNativeGovernanceReader:
    """memory-first governance/query reader with legacy fallback."""

    def __init__(self, *, settings: OmmSettings, legacy_reader) -> None:
        self.settings = settings
        self.legacy_reader = legacy_reader

    def __getattr__(self, name: str):
        return getattr(self.legacy_reader, name)

    def read_plan_record(self, plan_id: str):
        return read_memory_plan_record(self.settings.runtime_root, plan_id) or self.legacy_reader.read_plan_record(plan_id)

    def read_active_plan_records(self, *, limit: int | None = None):
        records = read_memory_active_plan_records(self.settings.runtime_root)
        if not records:
            return self.legacy_reader.read_active_plan_records(limit=limit)
        records.sort(key=lambda item: item.plan_id)
        return records[:limit] if limit is not None else records

    def read_relevant_active_plan_records(self, *, query: str | None = None, limit: int = 2):
        records = read_memory_relevant_active_plan_records(self.settings.runtime_root, query=query, limit=limit)
        if records:
            return records
        return self.legacy_reader.read_relevant_active_plan_records(query=query, limit=limit)

    def read_work_unit_record(self, work_unit_id: str):
        return read_memory_work_unit_record(self.settings.runtime_root, work_unit_id) or self.legacy_reader.read_work_unit_record(work_unit_id)

    def read_session_manifest(self, session_id: str):
        return read_session_manifest(self.settings, session_id) or self.legacy_reader.read_session_manifest(session_id)

    def build_session_recovery_view(self, session_id: str | None):
        return build_session_recovery_view(self.settings, session_id) or self.legacy_reader.build_session_recovery_view(session_id)

    def read_relevant_active_rule_records(self, *, query: str | None = None, task_type: str | None = None, limit: int = 3, date_text: str | None = None):
        records = read_memory_relevant_active_rule_records(
            self.settings.runtime_root,
            query=query,
            task_type=task_type,
            limit=limit,
            date_text=date_text,
        )
        if records:
            return records
        return self.legacy_reader.read_relevant_active_rule_records(
            query=query,
            task_type=task_type,
            limit=limit,
            date_text=date_text,
        )

    def build_rule_review_view(self, *, limit: int = 5, date_text: str | None = None):
        view = build_memory_rule_review_view(self.settings.runtime_root, limit=limit, date_text=date_text)
        if any(int(value or 0) > 0 for value in view.get("summary", {}).values()):
            return view
        return self.legacy_reader.build_rule_review_view(limit=limit, date_text=date_text)

    def build_fact_view(self, *, query: str | None = None, limit: int = 5, date_text: str | None = None):
        view = build_memory_fact_view(self.settings.runtime_root, query=query, limit=limit, date_text=date_text)
        if int(view.get("summary", {}).get("fact_count", 0)) > 0:
            return view
        return self.legacy_reader.build_fact_view(query=query, limit=limit, date_text=date_text)


def _artifact_fragments(artifacts, *, artifact_types: set[str], limit: int = 3) -> list[str]:
    fragments: list[str] = []
    for item in artifacts:
        if item.artifact_type not in artifact_types:
            continue
        lead = item.title or item.body.splitlines()[0] if item.body else item.artifact_type
        text = f"[memory artifact:{item.artifact_type}] {str(lead).strip()}"
        if text.strip():
            fragments.append(text)
        if len(fragments) >= limit:
            break
    return fragments


def _recent_turn_fragments(turns, *, limit: int) -> list[str]:
    fragments: list[str] = []
    for turn in turns[:limit]:
        summary = f"user={turn.user_message} | assistant={turn.assistant_message}"
        fragments.append(f"[memory turn:{turn.turn_id}] {_clip(summary, limit=240)}")
    return fragments


def _clip(value: str, *, limit: int) -> str:
    text = " ".join(str(value).split()).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _governance_fragment_count(snapshot: GovernanceSnapshot) -> int:
    return sum(
        len(items)
        for items in (
            snapshot.active_rule_fragments,
            snapshot.rule_review_fragments,
            snapshot.active_plan_fragments,
            snapshot.fact_fragments,
            snapshot.durable_memory_fragments,
            snapshot.skill_fragments,
            snapshot.clarification_fragments,
            snapshot.experience_fragments,
            snapshot.academic_knowledge_fragments,
            snapshot.recent_daily_entries,
            snapshot.recent_weekly_summaries,
            snapshot.project_summaries,
        )
    )
