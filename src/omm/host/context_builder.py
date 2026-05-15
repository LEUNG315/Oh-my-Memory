from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from difflib import SequenceMatcher
from typing import Any

from omm.contracts import (
    ConstraintRuleDelta,
    EngineHit,
    EvidencePackage,
    EvidenceSelection,
    ReasoningContext,
    RetrievalPlan,
    RetrievalEvaluation,
)
from omm.engine import BaseEngineAdapter, EngineRetrievalRequest
from omm.governance import GovernanceReader


class ContextBuilder:
    def __init__(
        self,
        *,
        governance_reader: GovernanceReader,
        engine_adapter: BaseEngineAdapter | None = None,
    ) -> None:
        self.governance_reader = governance_reader
        self.engine_adapter = engine_adapter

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
        normalized_task_type = reasoning_mode if reasoning_mode and reasoning_mode != "default" else None
        snapshot = self.governance_reader.build_snapshot(
            plan_limit=plan_limit,
            durable_limit=durable_limit,
            skill_limit=skill_limit,
            clarification_limit=clarification_limit,
            experience_limit=experience_limit,
            academic_limit=academic_limit,
            daily_limit=daily_limit,
            weekly_limit=weekly_limit,
            project_limit=project_limit,
            query=query,
            task_type=normalized_task_type,
        )
        active_queries = self._normalize_queries(query=query, retrieval_queries=retrieval_queries)
        active_rule_records = self.governance_reader.read_relevant_active_rule_records(
            query=query,
            task_type=normalized_task_type,
            limit=max(len(snapshot.active_rule_fragments), 3),
        )
        rule_review_view = self.governance_reader.build_rule_review_view(limit=5)
        session_recovery = self.governance_reader.build_session_recovery_view(session_id)
        engine_hits: list[EngineHit] = []
        pre_execution_rule_check = self._build_pre_execution_rule_check(
            active_rule_records=active_rule_records,
            rule_review_view=rule_review_view,
            active_rule_fragments=snapshot.active_rule_fragments,
            rule_review_fragments=snapshot.rule_review_fragments,
            acknowledge_rules=acknowledge_rules,
        )
        request_metadata = {
            "user_id": user_id,
            "session_id": session_id,
            "query": query,
            "retrieval_queries": active_queries,
            "include_engine": include_engine,
            "acknowledge_rules": acknowledge_rules,
            "retrieval_profile": retrieval_profile,
            "governance_read_config": dict(governance_read_config or {}),
            "retrieval_decision_reasons": [
                str(item).strip()
                for item in (retrieval_decision_reasons or [])
                if str(item).strip()
            ],
            "active_rule_fragments": list(snapshot.active_rule_fragments),
            "rule_review_fragments": list(snapshot.rule_review_fragments),
            "pre_execution_rule_check": pre_execution_rule_check,
            "session_recovery": dict(session_recovery) if isinstance(session_recovery, dict) else None,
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
        evidence_packages = self._build_evidence_packages(snapshot=snapshot, engine_hits=engine_hits)
        selection_hints = self._build_selection_hints(
            retrieval_profile=retrieval_profile,
            include_engine=include_engine,
            retrieval_queries=active_queries,
            retrieval_decision_reasons=retrieval_decision_reasons,
        )
        selection_candidates = self._build_selection_candidates(
            snapshot=snapshot,
            engine_hits=engine_hits,
            selection_hints=selection_hints,
            retrieval_queries=active_queries,
        )
        selected_evidence = self._build_selected_evidence(
            selection_candidates=selection_candidates,
        )
        retrieval_plan = self._build_retrieval_plan(
            query=query,
            retrieval_queries=active_queries,
            include_engine=include_engine,
            max_engine_hits=max_engine_hits,
            retrieval_profile=retrieval_profile,
            governance_read_config=governance_read_config,
            retrieval_decision_reasons=retrieval_decision_reasons,
            selection_hints=selection_hints,
        )
        retrieval_evaluation = self._build_retrieval_evaluation(
            snapshot=snapshot,
            engine_hits=engine_hits,
            evidence_packages=evidence_packages,
            selection_candidates=selection_candidates,
            selected_evidence=selected_evidence,
            include_engine=include_engine,
            engine_degraded=bool(request_metadata.get("engine_degraded", False)),
            selection_hints=selection_hints,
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

    def _normalize_queries(
        self,
        *,
        query: str | None,
        retrieval_queries: list[str] | tuple[str, ...] | None,
    ) -> list[str]:
        candidates = list(retrieval_queries or [])
        if query:
            candidates.insert(0, query)

        normalized: list[str] = []
        seen: set[str] = set()
        for item in candidates:
            text = str(item).strip()
            if not text:
                continue
            key = text.casefold()
            if key in seen:
                continue
            seen.add(key)
            normalized.append(text)
        return normalized

    def _retrieve_engine_hits(
        self,
        *,
        user_id: str,
        session_id: str | None,
        retrieval_queries: list[str],
        max_engine_hits: int,
    ) -> list[EngineHit]:
        aggregated: dict[tuple[str, str, str], dict[str, Any]] = {}
        insertion_order = 0

        for retrieval_query in retrieval_queries:
            result = self.engine_adapter.retrieve_memory(
                EngineRetrievalRequest(
                    user_id=user_id,
                    query=retrieval_query,
                    session_id=session_id,
                )
            )
            for hit in result.hits:
                key = self._engine_hit_key(hit.source, hit.content, hit.metadata)
                score = self._engine_hit_score(hit.metadata)
                existing = aggregated.get(key)
                if existing is None:
                    metadata = dict(hit.metadata)
                    metadata["matched_queries"] = [retrieval_query]
                    aggregated[key] = {
                        "source": hit.source,
                        "content": hit.content,
                        "score": score,
                        "order": insertion_order,
                        "metadata": metadata,
                    }
                    insertion_order += 1
                    continue

                existing["score"] = max(float(existing["score"]), score)
                metadata = existing["metadata"]
                matched_queries = list(metadata.get("matched_queries", []))
                if retrieval_query not in matched_queries:
                    matched_queries.append(retrieval_query)
                metadata["matched_queries"] = matched_queries
                metadata["score"] = max(self._engine_hit_score(metadata), score)

        hits = [
            (
                int(item["order"]),
                EngineHit(
                    source=str(item["source"]),
                    content=str(item["content"]),
                    score=float(item["score"]) + 0.05 * (len(item["metadata"].get("matched_queries", [])) - 1),
                    metadata=dict(item["metadata"]),
                ),
            )
            for item in aggregated.values()
        ]
        hits.sort(
            key=lambda pair: (
                -pair[1].score,
                -len(pair[1].metadata.get("matched_queries", [])),
                pair[0],
            )
        )
        ordered_hits = [hit for _, hit in hits]
        return ordered_hits[:max_engine_hits]

    def _engine_hit_key(self, source: str, content: str, metadata: dict[str, Any]) -> tuple[str, str, str]:
        identifier = str(metadata.get("id", "")).strip()
        return (
            source.strip(),
            identifier.casefold(),
            " ".join(content.split()).strip().casefold(),
        )

    def _engine_hit_score(self, metadata: dict[str, Any]) -> float:
        value = metadata.get("score")
        if isinstance(value, (int, float)):
            return float(value)
        try:
            return float(value)
        except (TypeError, ValueError):
            return 1.0

    def _build_evidence_packages(self, *, snapshot: Any, engine_hits: list[EngineHit]) -> list[EvidencePackage]:
        packages: list[EvidencePackage] = []
        governance_sources = [
            ("soul", [snapshot.soul_excerpt] if getattr(snapshot, "soul_excerpt", "").strip() else []),
            ("user", [snapshot.user_excerpt] if getattr(snapshot, "user_excerpt", "").strip() else []),
            (
                "state",
                [json.dumps(snapshot.state, ensure_ascii=False, sort_keys=True)] if getattr(snapshot, "state", {}) else [],
            ),
            ("active_rules", getattr(snapshot, "active_rule_fragments", [])),
            ("rule_review", getattr(snapshot, "rule_review_fragments", [])),
            ("plans", getattr(snapshot, "active_plan_fragments", [])),
            ("facts", getattr(snapshot, "fact_fragments", [])),
            ("durable_memory", getattr(snapshot, "durable_memory_fragments", [])),
            ("skills", getattr(snapshot, "skill_fragments", [])),
            ("clarifications", getattr(snapshot, "clarification_fragments", [])),
            ("experience", getattr(snapshot, "experience_fragments", [])),
            ("academic", getattr(snapshot, "academic_knowledge_fragments", [])),
            ("daily", getattr(snapshot, "recent_daily_entries", [])),
            ("weekly", getattr(snapshot, "recent_weekly_summaries", [])),
            ("projects", getattr(snapshot, "project_summaries", [])),
        ]
        for layer, values in governance_sources:
            excerpts = self._bounded_excerpts(values)
            if not excerpts:
                continue
            packages.append(
                EvidencePackage(
                    source_type="governance",
                    layer=layer,
                    item_count=len([str(item).strip() for item in values if str(item).strip()]),
                    excerpts=excerpts,
                )
            )

        engine_groups: dict[str, list[EngineHit]] = {}
        for hit in engine_hits:
            engine_groups.setdefault(hit.source, []).append(hit)
        for layer, hits in engine_groups.items():
            excerpts = self._bounded_excerpts([hit.content for hit in hits])
            if not excerpts:
                continue
            scores = [hit.score for hit in hits]
            matched_queries = {
                str(query).strip()
                for hit in hits
                for query in hit.metadata.get("matched_queries", [])
                if str(query).strip()
            }
            packages.append(
                EvidencePackage(
                    source_type="engine",
                    layer=layer,
                    item_count=len(hits),
                    excerpts=excerpts,
                    metadata={
                        "max_score": round(max(scores), 4) if scores else 0.0,
                        "matched_query_count": len(matched_queries),
                    },
                )
            )
        return packages

    def _build_selection_candidates(
        self,
        *,
        snapshot: Any,
        engine_hits: list[EngineHit],
        selection_hints: dict[str, Any],
        retrieval_queries: list[str],
    ) -> list[dict[str, Any]]:
        grouped: dict[str, dict[str, Any]] = {}
        order = 0
        layer_weights = {
            str(key).strip(): float(value)
            for key, value in dict(selection_hints.get("layer_weights", {})).items()
            if str(key).strip()
        }
        preferred_layers = {
            str(item).strip()
            for item in self._bounded_string_values(selection_hints.get("preferred_layers", []))
        }
        cross_source_bonus = float(selection_hints.get("cross_source_bonus", 0.0) or 0.0)
        engine_source_bonus = float(selection_hints.get("engine_source_bonus", 0.0) or 0.0)
        multi_query_bonus = float(selection_hints.get("multi_query_bonus", 0.0) or 0.0)
        query_overlap_bonus = float(selection_hints.get("query_overlap_bonus", 0.0) or 0.0)
        query_sequence_bonus = float(selection_hints.get("query_sequence_bonus", 0.0) or 0.0)
        query_phrase_bonus = float(selection_hints.get("query_phrase_bonus", 0.0) or 0.0)
        local_engine_score_bonus = float(selection_hints.get("local_engine_score_bonus", 0.0) or 0.0)
        local_engine_score_floor = float(selection_hints.get("local_engine_score_floor", 0.0) or 0.0)

        for layer, text in self._governance_fragment_entries(snapshot):
            normalized = self._normalize_fragment_text(text)
            if not normalized:
                continue
            query_match = self._build_query_match(text=text, retrieval_queries=retrieval_queries)
            candidate_key, merge_kind = self._find_matching_candidate_key(
                grouped,
                normalized,
                incoming_source_type="governance",
                incoming_layer=layer,
            )
            group = grouped.get(candidate_key) if candidate_key else None
            if group is None:
                grouped[normalized] = {
                    "candidate_key": normalized,
                    "excerpt": self._clip_evidence_excerpt(text),
                    "source_types": {"governance"},
                    "layers": {layer},
                    "support_count": 1,
                    "order": order,
                    "engine_max_score": None,
                    "matched_query_count": 0,
                    "near_duplicate_support_count": 0,
                    "token_overlap_support_count": 0,
                    "summary_overlap_support_count": 0,
                    "merge_kinds": set(),
                    "query_match_best_coverage": float(query_match["best_query_coverage"]),
                    "query_match_best_sequence_coverage": float(query_match["best_query_sequence_coverage"]),
                    "query_match_best_sequence_run_coverage": float(query_match["best_query_sequence_run_coverage"]),
                    "query_match_best_phrase_coverage": float(query_match["best_query_phrase_coverage"]),
                    "query_match_best_phrase_span_coverage": float(query_match["best_query_phrase_span_coverage"]),
                    "query_token_total": int(query_match["query_token_total"]),
                    "query_count": int(query_match["query_count"]),
                    "matched_query_tokens": set(query_match["matched_tokens"]),
                    "matched_query_sequence_tokens": set(query_match["matched_query_sequence_tokens"]),
                    "matched_query_phrases": set(query_match["matched_query_phrases"]),
                    "matched_query_positions": set(query_match["matched_query_positions"]),
                    "representative_query_coverage": float(query_match["best_query_coverage"]),
                    "representative_query_sequence_coverage": float(query_match["best_query_sequence_coverage"]),
                    "representative_query_sequence_run_coverage": float(
                        query_match["best_query_sequence_run_coverage"]
                    ),
                    "representative_query_phrase_coverage": float(query_match["best_query_phrase_coverage"]),
                    "representative_query_phrase_span_coverage": float(
                        query_match["best_query_phrase_span_coverage"]
                    ),
                }
                order += 1
                continue
            group["source_types"].add("governance")
            group["layers"].add(layer)
            group["support_count"] += 1
            group["query_match_best_coverage"] = max(
                float(group.get("query_match_best_coverage", 0.0)),
                float(query_match["best_query_coverage"]),
            )
            group["query_match_best_sequence_coverage"] = max(
                float(group.get("query_match_best_sequence_coverage", 0.0)),
                float(query_match["best_query_sequence_coverage"]),
            )
            group["query_match_best_sequence_run_coverage"] = max(
                float(group.get("query_match_best_sequence_run_coverage", 0.0)),
                float(query_match["best_query_sequence_run_coverage"]),
            )
            group["query_match_best_phrase_coverage"] = max(
                float(group.get("query_match_best_phrase_coverage", 0.0)),
                float(query_match["best_query_phrase_coverage"]),
            )
            group["query_match_best_phrase_span_coverage"] = max(
                float(group.get("query_match_best_phrase_span_coverage", 0.0)),
                float(query_match["best_query_phrase_span_coverage"]),
            )
            group["query_token_total"] = max(int(group.get("query_token_total", 0)), int(query_match["query_token_total"]))
            group["query_count"] = max(int(group.get("query_count", 0)), int(query_match["query_count"]))
            group.setdefault("matched_query_tokens", set()).update(query_match["matched_tokens"])
            group.setdefault("matched_query_sequence_tokens", set()).update(query_match["matched_query_sequence_tokens"])
            group.setdefault("matched_query_phrases", set()).update(query_match["matched_query_phrases"])
            group.setdefault("matched_query_positions", set()).update(query_match["matched_query_positions"])
            self._maybe_update_representative_excerpt(
                group=group,
                normalized=normalized,
                text=text,
                query_match=query_match,
            )
            if merge_kind == "near_duplicate":
                group["near_duplicate_support_count"] += 1
                group["merge_kinds"].add("near_duplicate")
            elif merge_kind == "token_overlap":
                group["token_overlap_support_count"] += 1
                group["merge_kinds"].add("token_overlap")
            elif merge_kind == "summary_overlap":
                group["summary_overlap_support_count"] += 1
                group["merge_kinds"].add("summary_overlap")

        for hit in engine_hits:
            normalized = self._normalize_fragment_text(hit.content)
            if not normalized:
                continue
            matched_query_count = len(self._bounded_string_values(hit.metadata.get("matched_queries", [])))
            query_match = self._build_query_match(text=hit.content, retrieval_queries=retrieval_queries)
            candidate_key, merge_kind = self._find_matching_candidate_key(
                grouped,
                normalized,
                incoming_source_type="engine",
                incoming_layer=hit.source,
            )
            group = grouped.get(candidate_key) if candidate_key else None
            if group is None:
                grouped[normalized] = {
                    "candidate_key": normalized,
                    "excerpt": self._clip_evidence_excerpt(hit.content),
                    "source_types": {"engine"},
                    "layers": {hit.source},
                    "support_count": 1,
                    "order": order,
                    "engine_max_score": hit.score,
                    "matched_query_count": matched_query_count,
                    "near_duplicate_support_count": 0,
                    "token_overlap_support_count": 0,
                    "summary_overlap_support_count": 0,
                    "merge_kinds": set(),
                    "query_match_best_coverage": float(query_match["best_query_coverage"]),
                    "query_match_best_sequence_coverage": float(query_match["best_query_sequence_coverage"]),
                    "query_match_best_sequence_run_coverage": float(query_match["best_query_sequence_run_coverage"]),
                    "query_match_best_phrase_coverage": float(query_match["best_query_phrase_coverage"]),
                    "query_match_best_phrase_span_coverage": float(query_match["best_query_phrase_span_coverage"]),
                    "query_token_total": int(query_match["query_token_total"]),
                    "query_count": int(query_match["query_count"]),
                    "matched_query_tokens": set(query_match["matched_tokens"]),
                    "matched_query_sequence_tokens": set(query_match["matched_query_sequence_tokens"]),
                    "matched_query_phrases": set(query_match["matched_query_phrases"]),
                    "matched_query_positions": set(query_match["matched_query_positions"]),
                    "representative_query_coverage": float(query_match["best_query_coverage"]),
                    "representative_query_sequence_coverage": float(query_match["best_query_sequence_coverage"]),
                    "representative_query_sequence_run_coverage": float(
                        query_match["best_query_sequence_run_coverage"]
                    ),
                    "representative_query_phrase_coverage": float(query_match["best_query_phrase_coverage"]),
                    "representative_query_phrase_span_coverage": float(
                        query_match["best_query_phrase_span_coverage"]
                    ),
                }
                order += 1
                continue
            group["source_types"].add("engine")
            group["layers"].add(hit.source)
            group["support_count"] += 1
            current_score = group.get("engine_max_score")
            group["engine_max_score"] = hit.score if current_score is None else max(float(current_score), hit.score)
            group["matched_query_count"] = max(int(group.get("matched_query_count", 0)), matched_query_count)
            group["query_match_best_coverage"] = max(
                float(group.get("query_match_best_coverage", 0.0)),
                float(query_match["best_query_coverage"]),
            )
            group["query_match_best_sequence_coverage"] = max(
                float(group.get("query_match_best_sequence_coverage", 0.0)),
                float(query_match["best_query_sequence_coverage"]),
            )
            group["query_match_best_sequence_run_coverage"] = max(
                float(group.get("query_match_best_sequence_run_coverage", 0.0)),
                float(query_match["best_query_sequence_run_coverage"]),
            )
            group["query_match_best_phrase_coverage"] = max(
                float(group.get("query_match_best_phrase_coverage", 0.0)),
                float(query_match["best_query_phrase_coverage"]),
            )
            group["query_match_best_phrase_span_coverage"] = max(
                float(group.get("query_match_best_phrase_span_coverage", 0.0)),
                float(query_match["best_query_phrase_span_coverage"]),
            )
            group["query_token_total"] = max(int(group.get("query_token_total", 0)), int(query_match["query_token_total"]))
            group["query_count"] = max(int(group.get("query_count", 0)), int(query_match["query_count"]))
            group.setdefault("matched_query_tokens", set()).update(query_match["matched_tokens"])
            group.setdefault("matched_query_sequence_tokens", set()).update(query_match["matched_query_sequence_tokens"])
            group.setdefault("matched_query_phrases", set()).update(query_match["matched_query_phrases"])
            group.setdefault("matched_query_positions", set()).update(query_match["matched_query_positions"])
            self._maybe_update_representative_excerpt(
                group=group,
                normalized=normalized,
                text=hit.content,
                query_match=query_match,
            )
            if merge_kind == "near_duplicate":
                group["near_duplicate_support_count"] += 1
                group["merge_kinds"].add("near_duplicate")
            elif merge_kind == "token_overlap":
                group["token_overlap_support_count"] += 1
                group["merge_kinds"].add("token_overlap")
            elif merge_kind == "summary_overlap":
                group["summary_overlap_support_count"] += 1
                group["merge_kinds"].add("summary_overlap")

        for item in grouped.values():
            self._finalize_query_match_metrics(item)
            layers = {str(layer).strip() for layer in item["layers"] if str(layer).strip()}
            source_types = {str(source).strip() for source in item["source_types"] if str(source).strip()}
            matched_preferred_layers = sorted(layer for layer in layers if layer in preferred_layers)
            max_layer_weight = max((float(layer_weights.get(layer, 0.0)) for layer in layers), default=0.0)
            weight = max_layer_weight
            selection_reasons: list[str] = []
            query_match_score = float(item.get("query_match_score", 0.0))
            query_sequence_score = float(item.get("query_sequence_score", 0.0))
            query_phrase_score = float(item.get("query_phrase_score", 0.0))
            query_overlap_contribution = 0.0
            query_sequence_contribution = 0.0
            query_phrase_contribution = 0.0
            cross_source_contribution = 0.0
            engine_support_contribution = 0.0
            multi_query_contribution = 0.0
            score_breakdown = {"layer_weight": round(max_layer_weight, 4)}
            if matched_preferred_layers:
                selection_reasons.append("profile_layer_priority")
            if query_match_score > 0.0 and query_overlap_bonus > 0.0:
                query_overlap_contribution = round(query_overlap_bonus * query_match_score, 4)
                weight += query_overlap_contribution
                selection_reasons.append("query_token_overlap")
            if query_sequence_score > 0.0 and query_sequence_bonus > 0.0:
                query_sequence_contribution = round(query_sequence_bonus * query_sequence_score, 4)
                weight += query_sequence_contribution
                selection_reasons.append("query_sequence_match")
            if query_phrase_score > 0.0 and query_phrase_bonus > 0.0:
                query_phrase_contribution = round(query_phrase_bonus * query_phrase_score, 4)
                weight += query_phrase_contribution
                selection_reasons.append("query_phrase_match")
            if len(source_types) > 1 and cross_source_bonus > 0.0:
                cross_source_contribution = round(cross_source_bonus, 4)
                weight += cross_source_contribution
                selection_reasons.append("cross_source_overlap")
            if "engine" in source_types and engine_source_bonus > 0.0:
                engine_support_contribution = round(engine_source_bonus, 4)
                weight += engine_support_contribution
                selection_reasons.append("engine_support")
            local_engine_confidence_bonus = 0.0
            local_engine_alignment_score = 0.0
            engine_max_score = item.get("engine_max_score")
            if (
                "engine" in source_types
                and engine_max_score is not None
                and local_engine_score_bonus > 0.0
                and query_match_score > 0.0
            ):
                confidence_above_floor = max(0.0, float(engine_max_score) - local_engine_score_floor)
                local_engine_alignment_score = round(
                    max(query_phrase_score, query_sequence_score, min(query_match_score, 0.45)),
                    4,
                )
                if confidence_above_floor > 0.0 and local_engine_alignment_score > 0.0:
                    local_engine_confidence_bonus = round(
                        min(0.65, local_engine_score_bonus * confidence_above_floor * local_engine_alignment_score),
                        4,
                    )
                    weight += local_engine_confidence_bonus
                    selection_reasons.append("local_engine_confidence")
            if int(item.get("matched_query_count", 0)) > 1 and multi_query_bonus > 0.0:
                multi_query_contribution = round(multi_query_bonus, 4)
                weight += multi_query_contribution
                selection_reasons.append("multi_query_support")
            score_breakdown.update(
                {
                    "query_overlap": query_overlap_contribution,
                    "query_sequence": query_sequence_contribution,
                    "query_phrase": query_phrase_contribution,
                    "cross_source": cross_source_contribution,
                    "engine_support": engine_support_contribution,
                    "local_engine_confidence": local_engine_confidence_bonus,
                    "multi_query_support": multi_query_contribution,
                    "local_engine_alignment": local_engine_alignment_score,
                }
            )
            item["selection_weight"] = round(weight, 4)
            item["selection_reasons"] = selection_reasons
            item["matched_preferred_layers"] = matched_preferred_layers
            item["local_engine_confidence_bonus"] = local_engine_confidence_bonus
            item["local_engine_alignment_score"] = local_engine_alignment_score
            item["score_breakdown"] = score_breakdown
            item["merge_kinds"] = sorted(str(kind).strip() for kind in item.get("merge_kinds", set()) if str(kind).strip())

        return list(grouped.values())

    def _build_selected_evidence(
        self,
        *,
        selection_candidates: list[dict[str, Any]],
    ) -> list[EvidenceSelection]:
        selections: list[EvidenceSelection] = []
        for item in sorted(
            selection_candidates,
            key=self._selection_sort_key,
        )[:6]:
            metadata: dict[str, Any] = {}
            if item.get("engine_max_score") is not None:
                metadata["engine_max_score"] = round(float(item["engine_max_score"]), 4)
            if int(item.get("matched_query_count", 0)) > 0:
                metadata["matched_query_count"] = int(item["matched_query_count"])
            metadata["selection_weight"] = round(float(item["selection_weight"]), 4)
            metadata["selection_reasons"] = list(item["selection_reasons"])
            if isinstance(item.get("score_breakdown"), dict):
                metadata["score_breakdown"] = {
                    str(key): round(float(value), 4)
                    for key, value in item["score_breakdown"].items()
                    if isinstance(value, (int, float))
                }
            if float(item.get("local_engine_confidence_bonus", 0.0)) > 0.0:
                metadata["local_engine_confidence_bonus"] = round(float(item["local_engine_confidence_bonus"]), 4)
                metadata["local_engine_alignment_score"] = round(float(item.get("local_engine_alignment_score", 0.0)), 4)
            if float(item.get("query_match_score", 0.0)) > 0.0:
                metadata["query_match_score"] = round(float(item["query_match_score"]), 4)
                metadata["query_match_token_count"] = int(item.get("query_match_token_count", 0))
                metadata["query_match_query_count"] = int(item.get("query_match_query_count", 0))
                metadata["matched_query_tokens"] = list(item.get("matched_query_tokens", []))
            if float(item.get("query_sequence_score", 0.0)) > 0.0:
                metadata["query_sequence_score"] = round(float(item["query_sequence_score"]), 4)
                metadata["query_sequence_token_count"] = int(item.get("query_sequence_token_count", 0))
                metadata["matched_query_sequence_tokens"] = list(item.get("matched_query_sequence_tokens", []))
            if float(item.get("query_phrase_score", 0.0)) > 0.0:
                metadata["query_phrase_score"] = round(float(item["query_phrase_score"]), 4)
                metadata["query_phrase_count"] = int(item.get("query_phrase_count", 0))
                metadata["matched_query_phrases"] = list(item.get("matched_query_phrases", []))
            if int(item.get("near_duplicate_support_count", 0)) > 0:
                metadata["near_duplicate_support_count"] = int(item["near_duplicate_support_count"])
            if int(item.get("token_overlap_support_count", 0)) > 0:
                metadata["token_overlap_support_count"] = int(item["token_overlap_support_count"])
            if int(item.get("summary_overlap_support_count", 0)) > 0:
                metadata["summary_overlap_support_count"] = int(item["summary_overlap_support_count"])
            if item.get("merge_kinds"):
                metadata["merge_kinds"] = list(item["merge_kinds"])
            if item["matched_preferred_layers"]:
                metadata["matched_preferred_layers"] = list(item["matched_preferred_layers"])
            selections.append(
                EvidenceSelection(
                    excerpt=str(item["excerpt"]),
                    source_types=sorted(str(value) for value in item["source_types"]),
                    layers=sorted(str(value) for value in item["layers"]),
                    support_count=int(item["support_count"]),
                    metadata=metadata,
                )
            )
        return selections

    def _build_retrieval_plan(
        self,
        *,
        query: str | None,
        retrieval_queries: list[str],
        include_engine: bool,
        max_engine_hits: int,
        retrieval_profile: str,
        governance_read_config: dict[str, Any] | None,
        retrieval_decision_reasons: list[str] | tuple[str, ...] | None,
        selection_hints: dict[str, Any],
    ) -> RetrievalPlan:
        config = dict(governance_read_config or {})
        decision_reasons = [
            str(item).strip()
            for item in (retrieval_decision_reasons or [])
            if str(item).strip()
        ]
        selection_strategy = [
            "query_normalization",
            "profile_shaped_governance_reads",
            "query_overlap_ranking",
            "query_sequence_ranking",
            "query_phrase_ranking",
            "source_aware_text_overlap_merge",
            "profile_weighted_layer_priority",
            "support_count_priority",
            "engine_supported_tiebreak",
        ]
        if include_engine and len(retrieval_queries) > 1:
            selection_strategy.insert(2, "engine_query_expansion")
        if include_engine:
            selection_strategy.insert(3, "engine_hit_dedupe")
            selection_strategy.insert(4, "local_engine_confidence_ranking")
        return RetrievalPlan(
            profile=retrieval_profile,
            query=str(query or "").strip(),
            retrieval_queries=list(retrieval_queries),
            decision_reasons=decision_reasons,
            governance_read_config=config,
            governance_focus_layers=self._build_governance_focus_layers(config),
            engine_requested=include_engine,
            engine_available=self.engine_adapter is not None,
            max_engine_hits=max_engine_hits,
            selected_evidence_limit=6,
            selection_strategy=selection_strategy,
            metadata={
                "always_included_layers": ["soul", "user", "state", "active_rules", "rule_review", "facts"],
                "selection_hints": selection_hints,
            },
        )

    def _build_retrieval_evaluation(
        self,
        *,
        snapshot: Any,
        engine_hits: list[EngineHit],
        evidence_packages: list[EvidencePackage],
        selection_candidates: list[dict[str, Any]],
        selected_evidence: list[EvidenceSelection],
        include_engine: bool,
        engine_degraded: bool,
        selection_hints: dict[str, Any],
    ) -> RetrievalEvaluation:
        governance_entries = self._governance_fragment_entries(snapshot)
        normalized_governance: dict[str, set[str]] = {}
        duplicate_governance_fragment_count = 0
        for layer, text in governance_entries:
            normalized = self._normalize_fragment_text(text)
            if not normalized:
                continue
            layers = normalized_governance.setdefault(normalized, set())
            if layers:
                duplicate_governance_fragment_count += 1
            layers.add(layer)
        duplicate_governance_layers = sorted(
            {
                layer
                for layers in normalized_governance.values()
                if len(layers) > 1
                for layer in layers
            }
        )
        multi_query_engine_hit_count = sum(
            1 for hit in engine_hits if len(self._bounded_string_values(hit.metadata.get("matched_queries", []))) > 1
        )
        stale_engine_hit_count = sum(1 for hit in engine_hits if self._is_stale_timestamp(hit.metadata))
        low_confidence_engine_hit_count = sum(1 for hit in engine_hits if hit.score < 0.85)
        warning_codes: list[str] = []
        if duplicate_governance_fragment_count:
            warning_codes.append("duplicate_governance_fragments")
        if include_engine and not engine_hits and not engine_degraded:
            warning_codes.append("cold_engine_path")
        if stale_engine_hit_count:
            warning_codes.append("stale_engine_hits")
        if low_confidence_engine_hit_count:
            warning_codes.append("low_confidence_engine_hits")
        preferred_layers = {
            str(item).strip()
            for item in self._bounded_string_values(selection_hints.get("preferred_layers", []))
        }
        preferred_layer_available_count = sum(1 for layer, _ in governance_entries if layer in preferred_layers)
        preferred_layer_selected_count = sum(1 for item in selected_evidence if preferred_layers.intersection(item.layers))
        preferred_candidates = [
            item
            for item in selection_candidates
            if preferred_layers.intersection(str(layer).strip() for layer in item.get("layers", []))
        ]
        selected_candidates = sorted(
            selection_candidates,
            key=self._selection_sort_key,
        )[: len(selected_evidence)]
        selected_order_keys = [
            str(item.get("candidate_key", "")).strip()
            for item in selected_candidates
            if str(item.get("candidate_key", "")).strip()
        ]
        selected_keys = set(selected_order_keys)
        preferred_layer_candidate_count = len(preferred_candidates)
        missed_preferred_candidates = [
            item for item in preferred_candidates if str(item.get("candidate_key", "")).strip() not in selected_keys
        ]
        preferred_layer_missed_candidate_count = len(missed_preferred_candidates)
        preferred_layer_selection_precision = round(
            preferred_layer_selected_count / len(selected_evidence),
            4,
        ) if selected_evidence else 0.0
        preferred_layer_selection_recall = round(
            preferred_layer_selected_count / preferred_layer_candidate_count,
            4,
        ) if preferred_layer_candidate_count else 0.0
        selection_limit = min(6, len(selection_candidates))
        legacy_candidates = sorted(selection_candidates, key=self._legacy_support_first_sort_key)[:selection_limit]
        legacy_order_keys = [
            str(item.get("candidate_key", "")).strip()
            for item in legacy_candidates
            if str(item.get("candidate_key", "")).strip()
        ]
        legacy_selected_keys = {
            key for key in legacy_order_keys
        }
        actual_positions = {key: index for index, key in enumerate(selected_order_keys)}
        legacy_positions = {key: index for index, key in enumerate(legacy_order_keys)}
        weight_promoted_candidates = [
            item
            for item in selection_candidates
            if str(item.get("candidate_key", "")).strip() in selected_keys
            and str(item.get("candidate_key", "")).strip() not in legacy_selected_keys
        ]
        weight_reordered_candidates = [
            item
            for item in selection_candidates
            if str(item.get("candidate_key", "")).strip() in actual_positions
            and str(item.get("candidate_key", "")).strip() in legacy_positions
            and actual_positions[str(item.get("candidate_key", "")).strip()]
            < legacy_positions[str(item.get("candidate_key", "")).strip()]
        ]
        weight_demoted_candidate_count = sum(1 for key in legacy_selected_keys if key not in selected_keys)
        weight_promoted_preferred_count = sum(
            1
            for item in weight_promoted_candidates
            if preferred_layers.intersection(str(layer).strip() for layer in item.get("layers", []))
        )
        weight_reordered_preferred_count = sum(
            1
            for item in weight_reordered_candidates
            if preferred_layers.intersection(str(layer).strip() for layer in item.get("layers", []))
        )
        weight_demoted_candidates = [
            item
            for item in selection_candidates
            if str(item.get("candidate_key", "")).strip() in legacy_selected_keys
            and str(item.get("candidate_key", "")).strip() not in selected_keys
        ]
        selected_reason_counts: dict[str, int] = {}
        for item in selected_evidence:
            for reason in item.metadata.get("selection_reasons", []) if isinstance(item.metadata, dict) else []:
                reason_key = str(reason).strip()
                if reason_key:
                    selected_reason_counts[reason_key] = selected_reason_counts.get(reason_key, 0) + 1
        near_duplicate_merged_group_count = sum(
            1 for item in selection_candidates if int(item.get("near_duplicate_support_count", 0)) > 0
        )
        token_overlap_merged_group_count = sum(
            1 for item in selection_candidates if int(item.get("token_overlap_support_count", 0)) > 0
        )
        summary_overlap_merged_group_count = sum(
            1 for item in selection_candidates if int(item.get("summary_overlap_support_count", 0)) > 0
        )
        legacy_support_topk_overlap_count = sum(1 for key in selected_keys if key in legacy_selected_keys)
        legacy_support_order_displacement_count = sum(
            1
            for index in range(min(len(selected_order_keys), len(legacy_order_keys)))
            if selected_order_keys[index] != legacy_order_keys[index]
        )
        selected_weights = [
            float(item.metadata.get("selection_weight", 0.0))
            for item in selected_evidence
            if isinstance(item.metadata, dict)
        ]
        highest_missed_preferred_weight = max(
            (float(item.get("selection_weight", 0.0)) for item in missed_preferred_candidates),
            default=0.0,
        )
        lowest_selected_weight = min(selected_weights, default=0.0)
        if preferred_layer_available_count and preferred_layer_selected_count == 0:
            warning_codes.append("preferred_layer_selection_gap")
        if preferred_layer_missed_candidate_count and highest_missed_preferred_weight > lowest_selected_weight:
            warning_codes.append("preferred_layer_ranking_gap")
        query_sequence_candidate_count = sum(
            1 for item in selection_candidates if float(item.get("query_sequence_score", 0.0)) > 0.0
        )
        query_sequence_selected_count = sum(
            1
            for item in selected_evidence
            if float(item.metadata.get("query_sequence_score", 0.0)) > 0.0
        )
        if query_sequence_candidate_count and query_sequence_selected_count == 0:
            warning_codes.append("query_sequence_ranking_gap")
        query_phrase_candidate_count = sum(
            1 for item in selection_candidates if float(item.get("query_phrase_score", 0.0)) > 0.0
        )
        query_phrase_selected_count = sum(
            1
            for item in selected_evidence
            if float(item.metadata.get("query_phrase_score", 0.0)) > 0.0
        )
        if query_phrase_candidate_count and query_phrase_selected_count == 0:
            warning_codes.append("query_phrase_ranking_gap")
        merged_evidence_group_count = sum(1 for item in selected_evidence if item.support_count > 1)
        cross_source_overlap_count = sum(1 for item in selected_evidence if len(set(item.source_types)) > 1)
        return RetrievalEvaluation(
            governance_fragment_count=len(governance_entries),
            evidence_package_count=len(evidence_packages),
            selected_evidence_count=len(selected_evidence),
            merged_evidence_group_count=merged_evidence_group_count,
            cross_source_overlap_count=cross_source_overlap_count,
            duplicate_governance_fragment_count=duplicate_governance_fragment_count,
            duplicate_governance_layers=duplicate_governance_layers,
            engine_hit_count=len(engine_hits),
            multi_query_engine_hit_count=multi_query_engine_hit_count,
            stale_engine_hit_count=stale_engine_hit_count,
            low_confidence_engine_hit_count=low_confidence_engine_hit_count,
            warning_codes=warning_codes,
            metadata={
                "governance_layer_counts": self._governance_layer_counts(governance_entries),
                "engine_layer_counts": self._engine_layer_counts(engine_hits),
                "selected_evidence_layers": [item.layers for item in selected_evidence[:3]],
                "preferred_layers": sorted(preferred_layers),
                "preferred_layer_available_count": preferred_layer_available_count,
                "preferred_layer_candidate_count": preferred_layer_candidate_count,
                "preferred_layer_selected_count": preferred_layer_selected_count,
                "preferred_layer_missed_candidate_count": preferred_layer_missed_candidate_count,
                "preferred_layer_selection_precision": preferred_layer_selection_precision,
                "preferred_layer_selection_recall": preferred_layer_selection_recall,
                "near_duplicate_merged_group_count": near_duplicate_merged_group_count,
                "token_overlap_merged_group_count": token_overlap_merged_group_count,
                "summary_overlap_merged_group_count": summary_overlap_merged_group_count,
                "legacy_support_topk_overlap_count": legacy_support_topk_overlap_count,
                "legacy_support_order_displacement_count": legacy_support_order_displacement_count,
                "legacy_top_candidate_changed": bool(selected_order_keys and legacy_order_keys)
                and selected_order_keys[0] != legacy_order_keys[0],
                "weight_promoted_candidate_count": len(weight_promoted_candidates),
                "weight_demoted_candidate_count": weight_demoted_candidate_count,
                "weight_promoted_preferred_count": weight_promoted_preferred_count,
                "weight_reordered_candidate_count": len(weight_reordered_candidates),
                "weight_reordered_preferred_count": weight_reordered_preferred_count,
                "selected_reason_counts": dict(sorted(selected_reason_counts.items())),
                "selected_examples": [
                    {
                        "excerpt": item.excerpt,
                        "layers": list(item.layers),
                        "selection_reasons": list(item.metadata.get("selection_reasons", [])),
                        "score_breakdown": dict(item.metadata.get("score_breakdown", {})),
                    }
                    for item in selected_evidence[:3]
                ],
                "weight_promoted_examples": [
                    {
                        "excerpt": str(item.get("excerpt", "")).strip(),
                        "layers": sorted(str(layer).strip() for layer in item.get("layers", []) if str(layer).strip()),
                        "selection_weight": round(float(item.get("selection_weight", 0.0)), 4),
                        "support_count": int(item.get("support_count", 0)),
                    }
                    for item in weight_promoted_candidates[:3]
                ],
                "weight_reordered_examples": [
                    {
                        "excerpt": str(item.get("excerpt", "")).strip(),
                        "layers": sorted(str(layer).strip() for layer in item.get("layers", []) if str(layer).strip()),
                        "selection_weight": round(float(item.get("selection_weight", 0.0)), 4),
                        "support_count": int(item.get("support_count", 0)),
                        "selection_reasons": list(item.get("selection_reasons", [])),
                        "score_breakdown": dict(item.get("score_breakdown", {})),
                    }
                    for item in weight_reordered_candidates[:3]
                ],
                "weight_demoted_examples": [
                    {
                        "excerpt": str(item.get("excerpt", "")).strip(),
                        "layers": sorted(str(layer).strip() for layer in item.get("layers", []) if str(layer).strip()),
                        "selection_weight": round(float(item.get("selection_weight", 0.0)), 4),
                        "support_count": int(item.get("support_count", 0)),
                        "selection_reasons": list(item.get("selection_reasons", [])),
                        "score_breakdown": dict(item.get("score_breakdown", {})),
                    }
                    for item in weight_demoted_candidates[:3]
                ],
                "highest_missed_preferred_weight": round(highest_missed_preferred_weight, 4),
                "lowest_selected_weight": round(lowest_selected_weight, 4),
                "query_overlap_candidate_count": sum(
                    1 for item in selection_candidates if float(item.get("query_match_score", 0.0)) > 0.0
                ),
                "query_overlap_selected_count": sum(
                    1
                    for item in selected_evidence
                    if float(item.metadata.get("query_match_score", 0.0)) > 0.0
                ),
                "query_overlap_selected_precision": round(
                    sum(
                        1
                        for item in selected_evidence
                        if float(item.metadata.get("query_match_score", 0.0)) > 0.0
                    )
                    / len(selected_evidence),
                    4,
                )
                if selected_evidence
                else 0.0,
                "query_overlap_selected_recall": round(
                    sum(
                        1
                        for item in selected_evidence
                        if float(item.metadata.get("query_match_score", 0.0)) > 0.0
                    )
                    / max(
                        1,
                        sum(1 for item in selection_candidates if float(item.get("query_match_score", 0.0)) > 0.0),
                    ),
                    4,
                )
                if any(float(item.get("query_match_score", 0.0)) > 0.0 for item in selection_candidates)
                else 0.0,
                "query_overlap_promoted_candidate_count": sum(
                    1
                    for item in selection_candidates
                    if float(item.get("query_match_score", 0.0)) > 0.0
                    and str(item.get("candidate_key", "")).strip() in selected_keys
                    and str(item.get("candidate_key", "")).strip() not in legacy_selected_keys
                ),
                "query_sequence_candidate_count": query_sequence_candidate_count,
                "query_sequence_selected_count": query_sequence_selected_count,
                "query_sequence_selected_precision": round(
                    query_sequence_selected_count / len(selected_evidence),
                    4,
                )
                if selected_evidence
                else 0.0,
                "query_sequence_selected_recall": round(
                    query_sequence_selected_count / query_sequence_candidate_count,
                    4,
                )
                if query_sequence_candidate_count
                else 0.0,
                "query_sequence_promoted_candidate_count": sum(
                    1
                    for item in selection_candidates
                    if float(item.get("query_sequence_score", 0.0)) > 0.0
                    and str(item.get("candidate_key", "")).strip() in selected_keys
                    and str(item.get("candidate_key", "")).strip() not in legacy_selected_keys
                ),
                "query_phrase_candidate_count": query_phrase_candidate_count,
                "query_phrase_selected_count": query_phrase_selected_count,
                "query_phrase_selected_precision": round(
                    query_phrase_selected_count / len(selected_evidence),
                    4,
                )
                if selected_evidence
                else 0.0,
                "query_phrase_selected_recall": round(
                    query_phrase_selected_count / query_phrase_candidate_count,
                    4,
                )
                if query_phrase_candidate_count
                else 0.0,
                "query_phrase_promoted_candidate_count": sum(
                    1
                    for item in selection_candidates
                    if float(item.get("query_phrase_score", 0.0)) > 0.0
                    and str(item.get("candidate_key", "")).strip() in selected_keys
                    and str(item.get("candidate_key", "")).strip() not in legacy_selected_keys
                ),
                "local_engine_confident_candidate_count": sum(
                    1 for item in selection_candidates if float(item.get("local_engine_confidence_bonus", 0.0)) > 0.0
                ),
                "local_engine_selected_count": sum(
                    1
                    for item in selected_evidence
                    if float(item.metadata.get("local_engine_confidence_bonus", 0.0)) > 0.0
                ),
            },
        )

    def _build_selection_hints(
        self,
        *,
        retrieval_profile: str,
        include_engine: bool,
        retrieval_queries: list[str],
        retrieval_decision_reasons: list[str] | tuple[str, ...] | None,
    ) -> dict[str, Any]:
        layer_weights = {
            "active_rules": 1.3,
            "facts": 1.1,
            "plans": 0.9,
            "durable_memory": 0.8,
            "skills": 0.7,
            "clarifications": 0.6,
            "experience": 0.6,
            "academic": 0.6,
            "daily": 0.5,
            "weekly": 0.5,
            "projects": 0.5,
            "state": 0.2,
            "rule_review": 0.2,
            "soul": 0.1,
            "user": 0.1,
        }
        profile_boosts: dict[str, dict[str, float]] = {
            "plan_continuation": {
                "plans": 0.9,
                "clarifications": 0.7,
                "projects": 0.4,
                "weekly": 0.3,
            },
            "clarification_resolution": {
                "clarifications": 0.9,
                "plans": 0.6,
                "facts": 0.4,
            },
            "experience_debug": {
                "experience": 1.0,
                "daily": 0.6,
                "weekly": 0.4,
                "facts": 0.3,
            },
            "academic_lookup": {
                "academic": 1.0,
                "facts": 0.4,
                "projects": 0.2,
            },
            "memory_recall": {
                "facts": 0.7,
                "durable_memory": 0.6,
                "daily": 0.4,
                "weekly": 0.3,
                "projects": 0.2,
            },
            "history_recall": {
                "weekly": 0.9,
                "projects": 0.8,
                "daily": 0.7,
                "plans": 0.5,
                "experience": 0.3,
            },
        }
        reason_boosts: dict[str, dict[str, float]] = {
            "plan_marker": {"plans": 0.4, "clarifications": 0.2},
            "clarification_marker": {"clarifications": 0.4, "plans": 0.2},
            "experience_marker": {"experience": 0.5, "daily": 0.2},
            "academic_marker": {"academic": 0.5},
            "memory_marker": {"facts": 0.3, "durable_memory": 0.2},
            "history_marker": {"weekly": 0.4, "projects": 0.3, "daily": 0.2},
        }
        for layer, boost in profile_boosts.get(retrieval_profile, {}).items():
            layer_weights[layer] = layer_weights.get(layer, 0.0) + boost
        for reason in (
            str(item).strip()
            for item in (retrieval_decision_reasons or [])
            if str(item).strip()
        ):
            for layer, boost in reason_boosts.get(reason, {}).items():
                layer_weights[layer] = layer_weights.get(layer, 0.0) + boost
        preferred_layers = [
            layer
            for layer, weight in sorted(layer_weights.items(), key=lambda item: (-item[1], item[0]))
            if weight >= 1.0
        ]
        return {
            "preferred_layers": preferred_layers[:6],
            "layer_weights": {key: round(value, 4) for key, value in sorted(layer_weights.items())},
            "cross_source_bonus": 0.35,
            "engine_source_bonus": 0.15 if include_engine else 0.0,
            "multi_query_bonus": 0.1 if len(retrieval_queries) > 1 else 0.0,
            "query_overlap_bonus": 0.38 if retrieval_queries else 0.0,
            "query_sequence_bonus": 0.42 if retrieval_queries else 0.0,
            "query_phrase_bonus": 0.48 if retrieval_queries else 0.0,
            "local_engine_score_bonus": 0.6 if include_engine else 0.0,
            "local_engine_score_floor": 0.85 if include_engine else 0.0,
        }

    def _governance_fragment_entries(self, snapshot: Any) -> list[tuple[str, str]]:
        entries: list[tuple[str, str]] = []
        if getattr(snapshot, "soul_excerpt", "").strip():
            entries.append(("soul", snapshot.soul_excerpt))
        if getattr(snapshot, "user_excerpt", "").strip():
            entries.append(("user", snapshot.user_excerpt))
        if getattr(snapshot, "state", {}):
            entries.append(("state", json.dumps(snapshot.state, ensure_ascii=False, sort_keys=True)))
        fragment_groups = [
            ("active_rules", getattr(snapshot, "active_rule_fragments", [])),
            ("rule_review", getattr(snapshot, "rule_review_fragments", [])),
            ("plans", getattr(snapshot, "active_plan_fragments", [])),
            ("facts", getattr(snapshot, "fact_fragments", [])),
            ("durable_memory", getattr(snapshot, "durable_memory_fragments", [])),
            ("skills", getattr(snapshot, "skill_fragments", [])),
            ("clarifications", getattr(snapshot, "clarification_fragments", [])),
            ("experience", getattr(snapshot, "experience_fragments", [])),
            ("academic", getattr(snapshot, "academic_knowledge_fragments", [])),
            ("daily", getattr(snapshot, "recent_daily_entries", [])),
            ("weekly", getattr(snapshot, "recent_weekly_summaries", [])),
            ("projects", getattr(snapshot, "project_summaries", [])),
        ]
        for layer, values in fragment_groups:
            for value in values:
                text = str(value).strip()
                if text:
                    entries.append((layer, text))
        return entries

    def _governance_layer_counts(self, entries: list[tuple[str, str]]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for layer, _ in entries:
            counts[layer] = counts.get(layer, 0) + 1
        return counts

    def _engine_layer_counts(self, engine_hits: list[EngineHit]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for hit in engine_hits:
            counts[hit.source] = counts.get(hit.source, 0) + 1
        return counts

    def _selection_sort_key(self, item: dict[str, Any]) -> tuple[float, int, int, float, int]:
        return (
            -float(item.get("selection_weight", 0.0)),
            -int(item.get("support_count", 0)),
            -len(item.get("source_types", [])),
            -float(item.get("engine_max_score") or 0.0),
            int(item.get("order", 0)),
        )

    def _maybe_update_representative_excerpt(
        self,
        *,
        group: dict[str, Any],
        normalized: str,
        text: str,
        query_match: dict[str, Any],
    ) -> None:
        current_rank = (
            float(group.get("representative_query_phrase_span_coverage", 0.0)),
            float(group.get("representative_query_phrase_coverage", 0.0)),
            float(group.get("representative_query_sequence_coverage", 0.0)),
            float(group.get("representative_query_sequence_run_coverage", 0.0)),
            float(group.get("representative_query_coverage", 0.0)),
            len(str(group.get("excerpt", "")).strip()),
        )
        incoming_rank = (
            float(query_match.get("best_query_phrase_span_coverage", 0.0)),
            float(query_match.get("best_query_phrase_coverage", 0.0)),
            float(query_match.get("best_query_sequence_coverage", 0.0)),
            float(query_match.get("best_query_sequence_run_coverage", 0.0)),
            float(query_match.get("best_query_coverage", 0.0)),
            len(str(text).strip()),
        )
        if incoming_rank <= current_rank:
            return
        group["excerpt"] = self._clip_evidence_excerpt(text)
        group["candidate_key"] = normalized
        group["representative_query_coverage"] = float(query_match.get("best_query_coverage", 0.0))
        group["representative_query_phrase_coverage"] = float(query_match.get("best_query_phrase_coverage", 0.0))
        group["representative_query_phrase_span_coverage"] = float(
            query_match.get("best_query_phrase_span_coverage", 0.0)
        )
        group["representative_query_sequence_coverage"] = float(
            query_match.get("best_query_sequence_coverage", 0.0)
        )
        group["representative_query_sequence_run_coverage"] = float(
            query_match.get("best_query_sequence_run_coverage", 0.0)
        )

    def _legacy_support_first_sort_key(self, item: dict[str, Any]) -> tuple[int, float, int, float, int]:
        return (
            -int(item.get("support_count", 0)),
            -float(item.get("selection_weight", 0.0)),
            -len(item.get("source_types", [])),
            -float(item.get("engine_max_score") or 0.0),
            int(item.get("order", 0)),
        )

    def _build_governance_focus_layers(self, config: dict[str, Any]) -> list[str]:
        layers = [
            "soul",
            "user",
            "state",
            "active_rules",
            "rule_review",
            "plans",
            "facts",
            "durable_memory",
            "skills",
        ]
        optional_limits = (
            ("clarification_limit", "clarifications"),
            ("experience_limit", "experience"),
            ("academic_limit", "academic"),
            ("daily_limit", "daily"),
            ("weekly_limit", "weekly"),
            ("project_limit", "projects"),
        )
        for key, layer in optional_limits:
            try:
                enabled = int(config.get(key, 0)) > 0
            except (TypeError, ValueError):
                enabled = False
            if enabled and layer not in layers:
                layers.append(layer)
        return layers

    def _bounded_excerpts(
        self,
        values: list[str] | tuple[str, ...] | None,
        *,
        limit: int = 3,
        max_chars: int = 180,
    ) -> list[str]:
        excerpts: list[str] = []
        for value in values or []:
            text = " ".join(str(value).split()).strip()
            if not text or text in excerpts:
                continue
            if len(text) > max_chars:
                text = text[: max_chars - 3].rstrip() + "..."
            excerpts.append(text)
            if len(excerpts) >= limit:
                break
        return excerpts

    def _bounded_string_values(self, values: Any) -> list[str]:
        if not isinstance(values, (list, tuple)):
            return []
        return [str(item).strip() for item in values if str(item).strip()]

    def _build_query_match(self, *, text: str, retrieval_queries: list[str]) -> dict[str, Any]:
        compact_text = self._compact_fragment_text(text)
        candidate_token_sequence = self._salient_fragment_token_sequence(compact_text)
        candidate_tokens = set(candidate_token_sequence)
        if not candidate_tokens or not retrieval_queries:
            return {
                "best_query_coverage": 0.0,
                "best_query_sequence_coverage": 0.0,
                "best_query_sequence_run_coverage": 0.0,
                "best_query_phrase_coverage": 0.0,
                "best_query_phrase_span_coverage": 0.0,
                "query_token_total": 0,
                "query_count": 0,
                "matched_tokens": set(),
                "matched_query_sequence_tokens": set(),
                "matched_query_phrases": set(),
                "matched_query_positions": set(),
            }

        query_token_total = 0
        query_count = 0
        best_query_coverage = 0.0
        best_query_sequence_coverage = 0.0
        best_query_sequence_run_coverage = 0.0
        best_query_phrase_coverage = 0.0
        best_query_phrase_span_coverage = 0.0
        matched_tokens: set[str] = set()
        matched_query_sequence_tokens: set[str] = set()
        matched_query_phrases: set[str] = set()
        matched_query_positions: set[int] = set()
        all_query_tokens: set[str] = set()
        for index, query in enumerate(retrieval_queries):
            query_token_sequence = self._salient_fragment_token_sequence(self._compact_fragment_text(query))
            if not query_token_sequence:
                continue
            query_tokens = set(query_token_sequence)
            query_count += 1
            all_query_tokens.update(query_tokens)
            shared_tokens = candidate_tokens.intersection(query_tokens)
            if not shared_tokens:
                continue
            matched_tokens.update(shared_tokens)
            matched_query_positions.add(index)
            best_query_coverage = max(best_query_coverage, len(shared_tokens) / len(query_tokens))
            ordered_tokens = self._ordered_query_tokens(
                query_tokens=query_token_sequence,
                candidate_tokens=candidate_token_sequence,
            )
            best_query_sequence_coverage = max(
                best_query_sequence_coverage,
                len(ordered_tokens) / len(query_token_sequence),
            )
            best_query_sequence_run_coverage = max(
                best_query_sequence_run_coverage,
                self._longest_query_run_coverage(
                    query_tokens=query_token_sequence,
                    candidate_tokens=candidate_token_sequence,
                ),
            )
            query_phrases = self._query_phrase_windows(query_token_sequence)
            matched_phrases = self._matched_query_phrases(
                query_tokens=query_token_sequence,
                candidate_tokens=candidate_token_sequence,
            )
            if query_phrases:
                best_query_phrase_coverage = max(
                    best_query_phrase_coverage,
                    len(matched_phrases) / len(query_phrases),
                )
            if matched_phrases:
                best_query_phrase_span_coverage = max(
                    best_query_phrase_span_coverage,
                    max(len(phrase.split()) for phrase in matched_phrases) / len(query_token_sequence),
                )
                matched_query_phrases.update(matched_phrases)
            if ordered_tokens:
                matched_query_sequence_tokens.update(ordered_tokens)
        query_token_total = len(all_query_tokens)
        return {
            "best_query_coverage": round(best_query_coverage, 4),
            "best_query_sequence_coverage": round(best_query_sequence_coverage, 4),
            "best_query_sequence_run_coverage": round(best_query_sequence_run_coverage, 4),
            "best_query_phrase_coverage": round(best_query_phrase_coverage, 4),
            "best_query_phrase_span_coverage": round(best_query_phrase_span_coverage, 4),
            "query_token_total": query_token_total,
            "query_count": query_count,
            "matched_tokens": matched_tokens,
            "matched_query_sequence_tokens": matched_query_sequence_tokens,
            "matched_query_phrases": matched_query_phrases,
            "matched_query_positions": matched_query_positions,
        }

    def _finalize_query_match_metrics(self, item: dict[str, Any]) -> None:
        matched_query_tokens = {
            str(token).strip()
            for token in item.get("matched_query_tokens", set())
            if str(token).strip()
        }
        matched_query_positions = {
            int(index)
            for index in item.get("matched_query_positions", set())
            if isinstance(index, int)
        }
        query_token_total = int(item.get("query_token_total", 0))
        query_count = int(item.get("query_count", 0))
        best_query_coverage = float(item.get("query_match_best_coverage", 0.0))
        best_query_sequence_coverage = float(item.get("query_match_best_sequence_coverage", 0.0))
        best_query_sequence_run_coverage = float(item.get("query_match_best_sequence_run_coverage", 0.0))
        best_query_phrase_coverage = float(item.get("query_match_best_phrase_coverage", 0.0))
        best_query_phrase_span_coverage = float(item.get("query_match_best_phrase_span_coverage", 0.0))
        overall_coverage = (
            len(matched_query_tokens) / query_token_total
            if query_token_total > 0
            else 0.0
        )
        matched_query_ratio = (
            len(matched_query_positions) / query_count
            if query_count > 0
            else 0.0
        )
        query_match_score = 0.0
        if matched_query_tokens and (best_query_coverage >= 0.34 or overall_coverage >= 0.34):
            query_match_score = round(
                (0.55 * best_query_coverage)
                + (0.35 * overall_coverage)
                + (0.10 * matched_query_ratio),
                4,
            )
        matched_query_sequence_tokens = {
            str(token).strip()
            for token in item.get("matched_query_sequence_tokens", set())
            if str(token).strip()
        }
        query_sequence_score = 0.0
        if matched_query_sequence_tokens and (
            best_query_sequence_coverage >= 0.45 or best_query_sequence_run_coverage >= 0.34
        ):
            query_sequence_score = round(
                (0.7 * best_query_sequence_coverage)
                + (0.3 * best_query_sequence_run_coverage),
                4,
            )
        matched_query_phrases = {
            str(phrase).strip()
            for phrase in item.get("matched_query_phrases", set())
            if str(phrase).strip()
        }
        query_phrase_score = 0.0
        if matched_query_phrases and (
            best_query_phrase_span_coverage >= 0.34 or best_query_phrase_coverage >= 0.2
        ):
            query_phrase_score = round(
                (0.7 * best_query_phrase_span_coverage)
                + (0.3 * best_query_phrase_coverage),
                4,
            )
        item["query_match_score"] = query_match_score
        item["query_match_token_count"] = len(matched_query_tokens) if query_match_score > 0.0 else 0
        item["query_match_query_count"] = len(matched_query_positions) if query_match_score > 0.0 else 0
        item["matched_query_tokens"] = (
            sorted(matched_query_tokens)[:6]
            if query_match_score > 0.0
            else []
        )
        item["query_sequence_score"] = query_sequence_score
        item["query_sequence_token_count"] = len(matched_query_sequence_tokens) if query_sequence_score > 0.0 else 0
        item["matched_query_sequence_tokens"] = (
            sorted(matched_query_sequence_tokens)[:6]
            if query_sequence_score > 0.0
            else []
        )
        item["query_phrase_score"] = query_phrase_score
        item["query_phrase_count"] = len(matched_query_phrases) if query_phrase_score > 0.0 else 0
        item["matched_query_phrases"] = (
            sorted(matched_query_phrases)[:6]
            if query_phrase_score > 0.0
            else []
        )
        item["matched_query_positions"] = matched_query_positions

    def _normalize_fragment_text(self, value: str) -> str:
        return " ".join(value.casefold().split()).strip()

    def _find_matching_candidate_key(
        self,
        grouped: dict[str, dict[str, Any]],
        normalized: str,
        *,
        incoming_source_type: str,
        incoming_layer: str,
    ) -> tuple[str | None, str]:
        if normalized in grouped:
            return normalized, "exact"

        best_key: str | None = None
        best_score = 0.0
        for candidate_key in grouped:
            score = self._near_duplicate_score(normalized, candidate_key)
            if score > best_score:
                best_key = candidate_key
                best_score = score
        if best_key is not None:
            return best_key, "near_duplicate"

        best_key = None
        best_score = 0.0
        for candidate_key, group in grouped.items():
            score = self._token_overlap_score(
                normalized,
                candidate_key,
                existing_group=group,
                incoming_source_type=incoming_source_type,
                incoming_layer=incoming_layer,
            )
            if score > best_score:
                best_key = candidate_key
                best_score = score
        if best_key is not None:
            return best_key, "token_overlap"

        best_key = None
        best_score = 0.0
        for candidate_key, group in grouped.items():
            score = self._summary_overlap_score(
                normalized,
                candidate_key,
                existing_group=group,
                incoming_source_type=incoming_source_type,
                incoming_layer=incoming_layer,
            )
            if score > best_score:
                best_key = candidate_key
                best_score = score
        if best_key is not None:
            return best_key, "summary_overlap"
        return None, "new"

    def _near_duplicate_score(self, left: str, right: str) -> float:
        if not left or not right or left == right:
            return 0.0
        left_compact = self._compact_fragment_text(left)
        right_compact = self._compact_fragment_text(right)
        if not left_compact or not right_compact:
            return 0.0
        if self._has_merge_conflict(left_compact, right_compact):
            return 0.0
        shorter = min(len(left_compact), len(right_compact))
        longer = max(len(left_compact), len(right_compact))
        if longer == 0:
            return 0.0
        length_ratio = shorter / longer
        if length_ratio < 0.72:
            return 0.0

        left_features = self._fragment_feature_set(left_compact)
        right_features = self._fragment_feature_set(right_compact)
        shared = left_features.intersection(right_features)
        feature_union = left_features.union(right_features)
        if not feature_union:
            return 0.0
        feature_overlap = len(shared) / len(feature_union)
        feature_coverage = max(
            len(shared) / len(left_features) if left_features else 0.0,
            len(shared) / len(right_features) if right_features else 0.0,
        )
        sequence_ratio = SequenceMatcher(None, left_compact, right_compact).ratio()
        if sequence_ratio >= 0.88:
            return round(sequence_ratio, 4)
        if feature_overlap >= 0.72 and feature_coverage >= 0.85:
            return round((feature_overlap + feature_coverage) / 2.0, 4)
        return 0.0

    def _token_overlap_score(
        self,
        left: str,
        right: str,
        *,
        existing_group: dict[str, Any],
        incoming_source_type: str,
        incoming_layer: str,
    ) -> float:
        if not left or not right or left == right:
            return 0.0
        if not self._source_overlap_is_compatible(
            existing_group=existing_group,
            incoming_source_type=incoming_source_type,
            incoming_layer=incoming_layer,
        ):
            return 0.0

        left_compact = self._compact_fragment_text(left)
        right_compact = self._compact_fragment_text(right)
        if not left_compact or not right_compact:
            return 0.0
        if self._has_merge_conflict(left_compact, right_compact):
            return 0.0
        shorter = min(len(left_compact), len(right_compact))
        longer = max(len(left_compact), len(right_compact))
        if longer == 0:
            return 0.0
        length_ratio = shorter / longer
        if length_ratio < 0.52:
            return 0.0

        left_token_sequence = self._salient_fragment_token_sequence(left_compact)
        right_token_sequence = self._salient_fragment_token_sequence(right_compact)
        left_tokens = set(left_token_sequence)
        right_tokens = set(right_token_sequence)
        if not left_tokens or not right_tokens:
            return 0.0
        shared_tokens = left_tokens.intersection(right_tokens)
        if len(shared_tokens) < 2:
            return 0.0
        shared_phrase_window_count = self._shared_phrase_window_count(left_token_sequence, right_token_sequence)
        if shared_phrase_window_count == 0:
            return 0.0
        token_union = left_tokens.union(right_tokens)
        token_overlap = len(shared_tokens) / len(token_union)
        token_coverage = max(
            len(shared_tokens) / len(left_tokens) if left_tokens else 0.0,
            len(shared_tokens) / len(right_tokens) if right_tokens else 0.0,
        )
        sequence_ratio = SequenceMatcher(None, left_compact, right_compact).ratio()
        if token_overlap >= 0.34 and token_coverage >= 0.58 and sequence_ratio >= 0.42:
            if shared_phrase_window_count == 1 and sequence_ratio < 0.55:
                return 0.0
            return round((token_overlap + token_coverage + sequence_ratio) / 3.0, 4)
        return 0.0

    def _summary_overlap_score(
        self,
        left: str,
        right: str,
        *,
        existing_group: dict[str, Any],
        incoming_source_type: str,
        incoming_layer: str,
    ) -> float:
        if not left or not right or left == right:
            return 0.0
        if not self._source_overlap_is_compatible(
            existing_group=existing_group,
            incoming_source_type=incoming_source_type,
            incoming_layer=incoming_layer,
        ):
            return 0.0

        left_compact = self._compact_fragment_text(left)
        right_compact = self._compact_fragment_text(right)
        if not left_compact or not right_compact:
            return 0.0
        if self._has_merge_conflict(left_compact, right_compact):
            return 0.0
        left_tokens = self._salient_fragment_tokens(left_compact)
        right_tokens = self._salient_fragment_tokens(right_compact)
        if not left_tokens or not right_tokens:
            return 0.0

        if len(left_tokens) <= len(right_tokens):
            short_tokens = left_tokens
            long_tokens = right_tokens
            short_text = left_compact
            long_text = right_compact
        else:
            short_tokens = right_tokens
            long_tokens = left_tokens
            short_text = right_compact
            long_text = left_compact

        if len(short_tokens) < 2 or len(short_tokens) > 6:
            return 0.0
        coverage = len(short_tokens.intersection(long_tokens)) / len(short_tokens)
        if coverage < 0.8:
            return 0.0
        shorter = min(len(short_text), len(long_text))
        longer = max(len(short_text), len(long_text))
        if longer == 0:
            return 0.0
        length_ratio = shorter / longer
        if length_ratio < 0.28:
            return 0.0
        sequence_ratio = SequenceMatcher(None, short_text, long_text).ratio()
        if sequence_ratio < 0.26:
            return 0.0
        return round((coverage + length_ratio + sequence_ratio) / 3.0, 4)

    def _compact_fragment_text(self, value: str) -> str:
        compact = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", value.casefold())
        return " ".join(compact.split()).strip()

    def _fragment_feature_set(self, value: str) -> set[str]:
        words = re.findall(r"[a-z0-9]+", value)
        cjk_chars = re.findall(r"[\u4e00-\u9fff]", value)
        features = set(words)
        if len(cjk_chars) >= 2:
            features.update("".join(cjk_chars[index : index + 2]) for index in range(len(cjk_chars) - 1))
        compact = value.replace(" ", "")
        if len(compact) >= 6:
            features.update(compact[index : index + 4] for index in range(len(compact) - 3))
        elif compact:
            features.add(compact)
        return {feature for feature in features if feature}

    def _salient_fragment_tokens(self, value: str) -> set[str]:
        return set(self._salient_fragment_token_sequence(value))

    def _salient_fragment_token_sequence(self, value: str) -> list[str]:
        latin_words = re.findall(r"[a-z0-9]+", value)
        cjk_chars = re.findall(r"[\u4e00-\u9fff]", value)
        stopwords = {
            "the",
            "and",
            "for",
            "with",
            "that",
            "this",
            "from",
            "into",
            "then",
            "than",
            "what",
            "have",
            "been",
            "were",
            "will",
            "about",
            "during",
            "should",
            "would",
            "could",
            "continue",
            "against",
            "current",
            "active",
            "flow",
            "note",
            "notes",
            "summary",
            "record",
            "checked",
            "check",
            "read",
        }
        ordered_tokens = [
            word
            for word in latin_words
            if len(word) >= 4 and word not in stopwords
        ]
        if len(cjk_chars) >= 2:
            ordered_tokens.extend("".join(cjk_chars[index : index + 2]) for index in range(len(cjk_chars) - 1))
        return [token for token in ordered_tokens if token]

    def _ordered_query_tokens(self, *, query_tokens: list[str], candidate_tokens: list[str]) -> list[str]:
        if not query_tokens or not candidate_tokens:
            return []
        candidate_positions: dict[str, list[int]] = {}
        for index, token in enumerate(candidate_tokens):
            candidate_positions.setdefault(token, []).append(index)
        ordered: list[str] = []
        last_index = -1
        for token in query_tokens:
            positions = candidate_positions.get(token, [])
            next_index = next((position for position in positions if position > last_index), None)
            if next_index is None:
                continue
            ordered.append(token)
            last_index = next_index
        return ordered

    def _longest_query_run_coverage(self, *, query_tokens: list[str], candidate_tokens: list[str]) -> float:
        if not query_tokens or not candidate_tokens:
            return 0.0
        best_run = 0
        candidate_window = " ".join(candidate_tokens)
        query_length = len(query_tokens)
        for start in range(query_length):
            for end in range(query_length, start, -1):
                run_length = end - start
                if run_length <= best_run:
                    break
                fragment = " ".join(query_tokens[start:end])
                if fragment and fragment in candidate_window:
                    best_run = run_length
                    break
        return round(best_run / query_length, 4) if query_length > 0 else 0.0

    def _query_phrase_windows(self, query_tokens: list[str]) -> list[str]:
        return self._phrase_windows(query_tokens, min_window=2, max_window=3)

    def _phrase_windows(
        self,
        tokens: list[str],
        *,
        min_window: int = 2,
        max_window: int = 3,
    ) -> list[str]:
        if len(tokens) < min_window:
            return []
        phrases: list[str] = []
        max_window = min(max_window, len(tokens))
        for window_size in range(min_window, max_window + 1):
            for index in range(0, len(tokens) - window_size + 1):
                phrases.append(" ".join(tokens[index : index + window_size]))
        return phrases

    def _shared_phrase_window_count(self, left_tokens: list[str], right_tokens: list[str]) -> int:
        if len(left_tokens) < 2 or len(right_tokens) < 2:
            return 0
        left_windows = set(self._phrase_windows(left_tokens, min_window=2, max_window=2))
        right_windows = set(self._phrase_windows(right_tokens, min_window=2, max_window=2))
        return len(left_windows.intersection(right_windows))

    def _matched_query_phrases(self, *, query_tokens: list[str], candidate_tokens: list[str]) -> list[str]:
        if len(query_tokens) < 2 or not candidate_tokens:
            return []
        return [
            phrase
            for phrase in self._query_phrase_windows(query_tokens)
            if self._contains_query_phrase(candidate_tokens=candidate_tokens, phrase=phrase)
        ]

    def _contains_query_phrase(self, *, candidate_tokens: list[str], phrase: str) -> bool:
        phrase_tokens = [str(token).strip() for token in str(phrase).split() if str(token).strip()]
        if not phrase_tokens or len(candidate_tokens) < len(phrase_tokens):
            return False
        window = len(phrase_tokens)
        for index in range(0, len(candidate_tokens) - window + 1):
            if candidate_tokens[index : index + window] == phrase_tokens:
                return True
        return False

    def _has_merge_conflict(self, left: str, right: str) -> bool:
        return (
            self._has_order_conflict(left, right)
            or self._has_polarity_conflict(left, right)
            or self._has_status_conflict(left, right)
        )

    def _has_order_conflict(self, left: str, right: str) -> bool:
        left_constraints = self._extract_order_constraints(left)
        right_constraints = self._extract_order_constraints(right)
        if not left_constraints or not right_constraints:
            return False
        for left_marker, left_before, left_after in left_constraints:
            for right_marker, right_before, right_after in right_constraints:
                same_orientation = self._token_sets_overlap(left_before, right_before) and self._token_sets_overlap(
                    left_after, right_after
                )
                swapped_orientation = self._token_sets_overlap(left_before, right_after) and self._token_sets_overlap(
                    left_after, right_before
                )
                if same_orientation and left_marker != right_marker:
                    return True
                if swapped_orientation:
                    return True
        return False

    def _extract_order_constraints(self, text: str) -> list[tuple[str, set[str], set[str]]]:
        tokens = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", text)
        if not tokens:
            return []
        constraints: list[tuple[str, set[str], set[str]]] = []
        markers = {"before", "after", "之前", "之后", "前", "后"}
        for index, token in enumerate(tokens):
            if token not in markers:
                continue
            before_tokens = self._salient_fragment_tokens(" ".join(tokens[max(0, index - 5) : index]))
            after_tokens = self._salient_fragment_tokens(" ".join(tokens[index + 1 : index + 6]))
            if before_tokens and after_tokens:
                constraints.append((token, before_tokens, after_tokens))
        return constraints

    def _has_polarity_conflict(self, left: str, right: str) -> bool:
        left_tokens = self._salient_fragment_tokens(left)
        right_tokens = self._salient_fragment_tokens(right)
        if len(left_tokens.intersection(right_tokens)) < 2:
            return False
        positive_markers = {"prioritize", "prefer", "keep", "allow", "include", "use", "enable"}
        negative_markers = {
            "avoid",
            "skip",
            "deny",
            "block",
            "exclude",
            "without",
            "stop",
            "not",
            "never",
            "no",
            "cannot",
        }
        left_marker_tokens = self._marker_tokens(left)
        right_marker_tokens = self._marker_tokens(right)
        left_positive = positive_markers.intersection(left_marker_tokens)
        right_positive = positive_markers.intersection(right_marker_tokens)
        left_negative = negative_markers.intersection(left_marker_tokens)
        right_negative = negative_markers.intersection(right_marker_tokens)
        return bool((left_positive and right_negative) or (left_negative and right_positive))

    def _has_status_conflict(self, left: str, right: str) -> bool:
        left_tokens = self._marker_tokens(left)
        right_tokens = self._marker_tokens(right)
        status_groups = (
            ({"active", "enabled", "valid", "effective", "current", "live"}, {"expired", "inactive", "invalid", "invalidated", "superseded", "revoked", "closed"}),
            ({"启用", "有效", "当前"}, {"过", "期", "失", "效", "停", "用", "失效", "过期"}),
        )
        for active_markers, inactive_markers in status_groups:
            left_active = bool(active_markers.intersection(left_tokens))
            right_active = bool(active_markers.intersection(right_tokens))
            left_inactive = bool(inactive_markers.intersection(left_tokens))
            right_inactive = bool(inactive_markers.intersection(right_tokens))
            if (left_active and right_inactive) or (left_inactive and right_active):
                return True
        return False

    def _marker_tokens(self, text: str) -> set[str]:
        return {str(token).strip() for token in re.findall(r"[a-z0-9]+|[一-鿿]", text) if str(token).strip()}

    def _token_sets_overlap(self, left: set[str], right: set[str]) -> bool:
        return bool(left.intersection(right))

    def _source_overlap_is_compatible(
        self,
        *,
        existing_group: dict[str, Any],
        incoming_source_type: str,
        incoming_layer: str,
    ) -> bool:
        existing_source_types = {
            str(value).strip() for value in existing_group.get("source_types", set()) if str(value).strip()
        }
        existing_layers = {
            str(value).strip() for value in existing_group.get("layers", set()) if str(value).strip()
        }
        incoming_family = self._layer_family(incoming_layer)
        existing_families = {self._layer_family(layer) for layer in existing_layers if self._layer_family(layer)}
        if incoming_source_type not in existing_source_types:
            return True
        if incoming_layer in existing_layers:
            return True
        return bool(incoming_family and incoming_family in existing_families)

    def _layer_family(self, layer: str) -> str:
        normalized = str(layer).strip()
        families = {
            "plans": "planning",
            "clarifications": "planning",
            "weekly": "history",
            "projects": "history",
            "daily": "history",
            "pages": "history",
            "mid_term_pages": "history",
            "durable_memory": "durable",
            "skills": "durable",
            "facts": "facts",
            "user_knowledge": "profile",
            "experience": "experience",
            "academic": "academic",
        }
        return families.get(normalized, normalized)

    def _clip_evidence_excerpt(self, value: str, *, limit: int = 180) -> str:
        text = " ".join(value.split()).strip()
        if len(text) > limit:
            text = text[: limit - 3].rstrip() + "..."
        return text

    def _is_stale_timestamp(self, metadata: dict[str, Any], *, threshold_days: int = 30) -> bool:
        timestamp = str(metadata.get("updated_at") or metadata.get("created_at") or "").strip()
        if not timestamp:
            return False
        try:
            parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError:
            return False
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return (datetime.now(UTC) - parsed.astimezone(UTC)).days > threshold_days

    def _build_pre_execution_rule_check(
        self,
        *,
        active_rule_records: list[ConstraintRuleDelta],
        rule_review_view: dict[str, Any],
        active_rule_fragments: list[str],
        rule_review_fragments: list[str],
        acknowledge_rules: bool,
    ) -> dict[str, Any]:
        warnings: list[str] = []
        summary = rule_review_fragments[0] if rule_review_fragments else ""
        matched_rule_ids: list[str] = []
        hard_rule_ids: list[str] = []
        soft_rule_ids: list[str] = []
        acknowledgement_rule_ids: list[str] = []
        blocking_rule_ids: list[str] = []
        for record in active_rule_records:
            matched_rule_ids.append(record.rule_id)
            if record.strength == "hard":
                hard_rule_ids.append(record.rule_id)
            else:
                soft_rule_ids.append(record.rule_id)
            if record.enforcement_mode == "acknowledge":
                acknowledgement_rule_ids.append(record.rule_id)
            elif record.enforcement_mode == "block":
                blocking_rule_ids.append(record.rule_id)

        pending_confirmation_candidates = rule_review_view.get("pending_confirmation_candidates", [])
        review_ready_candidates = rule_review_view.get("review_ready_candidates", [])
        conflicting_candidates = rule_review_view.get("conflicting_candidates", [])
        ignored_candidate_rule_ids = self._bounded_rule_ids(
            [*pending_confirmation_candidates, *review_ready_candidates]
        )
        conflicts = [
            {
                "rule_id": str(item.get("rule_id", "")).strip(),
                "conflicts_with": [str(value).strip() for value in item.get("conflicts_with", []) if str(value).strip()],
                "statement": str(item.get("statement", "")).strip(),
                "strength": str(item.get("strength", "")).strip(),
                "requires_confirmation": bool(item.get("requires_confirmation", False)),
            }
            for item in conflicting_candidates[:3]
            if str(item.get("rule_id", "")).strip()
        ]
        conflicting_rule_ids = [str(item.get("rule_id", "")).strip() for item in conflicts if str(item.get("rule_id", "")).strip()]
        if self._rule_review_count(summary, "pending-confirmation") > 0:
            warnings.append("pending_confirmation_rules")
        if self._rule_review_count(summary, "conflicting-candidates") > 0:
            warnings.append("conflicting_rule_candidates")
        if self._rule_review_count(summary, "expired-active") > 0:
            warnings.append("expired_active_rules_present")
        if acknowledgement_rule_ids and not acknowledge_rules:
            warnings.append("acknowledgement_required")
        if blocking_rule_ids:
            warnings.append("blocking_rules_matched")
        conflict_acknowledgement_required = bool(conflicting_rule_ids) and not acknowledge_rules
        if conflict_acknowledgement_required:
            warnings.append("conflict_acknowledgement_required")
        return {
            "active_rule_count": len(active_rule_records) or len(active_rule_fragments),
            "rule_review_count": len(rule_review_fragments),
            "matched_rule_ids": matched_rule_ids,
            "hard_rule_ids": hard_rule_ids,
            "soft_rule_ids": soft_rule_ids,
            "acknowledgement_rule_ids": acknowledgement_rule_ids,
            "blocking_rule_ids": blocking_rule_ids,
            "ignored_candidate_rule_ids": ignored_candidate_rule_ids,
            "conflicting_rule_ids": conflicting_rule_ids,
            "conflicts": conflicts,
            "warning_codes": warnings,
            "acknowledgement_required": bool(acknowledgement_rule_ids) and not acknowledge_rules,
            "acknowledged": bool(acknowledgement_rule_ids) and acknowledge_rules,
            "conflict_acknowledgement_required": conflict_acknowledgement_required,
            "conflicts_acknowledged": bool(conflicting_rule_ids) and acknowledge_rules,
            "blocked": bool(blocking_rule_ids),
        }

    def _rule_review_count(self, summary_fragment: str, label: str) -> int:
        if not summary_fragment:
            return 0
        match = re.search(rf"{re.escape(label)} (\d+)", summary_fragment)
        if match is None:
            return 0
        return int(match.group(1))

    def _bounded_rule_ids(self, items: list[dict[str, Any]]) -> list[str]:
        bounded: list[str] = []
        for item in items:
            rule_id = str(item.get("rule_id", "")).strip()
            if rule_id and rule_id not in bounded:
                bounded.append(rule_id)
        return bounded[:5]
