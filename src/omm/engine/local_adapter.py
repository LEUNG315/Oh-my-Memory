from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

from .base import BaseEngineAdapter
from .models import (
    EngineConsolidationResult,
    EngineHealthReport,
    EngineProfileResult,
    EngineRetrievalHit,
    EngineRetrievalRequest,
    EngineRetrievalResult,
    EngineWriteRequest,
    EngineWriteResult,
)

PROFILE_FACT_MARKERS = (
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
    "my favorite ",
    "my preferred ",
)

ASSISTANT_FACT_MARKERS = (
    "i can ",
    "i cannot ",
    "i can't ",
    "i support ",
    "i implement ",
    "i implemented ",
    "i built ",
    "i remember ",
    "i maintain ",
    "we finished ",
    "we completed ",
    "we shipped ",
)

MILESTONE_MARKERS = (
    "finished",
    "completed",
    "implemented",
    "shipped",
    "released",
    "done",
    "closed",
    "merged",
    "wrapped up",
)

PROFILE_QUERY_MARKERS = (
    "remember about me",
    "know about me",
    "my profile",
    "about me",
    "who am i",
    "what do you remember",
)

ASSISTANT_QUERY_MARKERS = (
    "assistant",
    "can you",
    "what can you do",
    "capability",
    "abilities",
)

HISTORY_QUERY_MARKERS = (
    "what have we done",
    "previously",
    "earlier",
    "before",
    "history",
    "past",
)

STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "been",
    "but",
    "by",
    "for",
    "from",
    "have",
    "i",
    "in",
    "is",
    "it",
    "me",
    "my",
    "of",
    "on",
    "or",
    "our",
    "so",
    "that",
    "the",
    "their",
    "them",
    "there",
    "this",
    "to",
    "us",
    "was",
    "we",
    "were",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "will",
    "with",
    "you",
    "your",
}

GENERIC_RETRIEVAL_TOKENS = {
    "abilities",
    "assistant",
    "before",
    "capability",
    "capabilities",
    "done",
    "doing",
    "earlier",
    "history",
    "know",
    "memory",
    "past",
    "previous",
    "previously",
    "profile",
    "recall",
    "remember",
    "task",
    "tasks",
    "work",
    "worked",
    "works",
}

ANCHOR_PHRASE_NOISE_TOKENS = {
    "about",
    "change",
    "changed",
    "changes",
    "status",
    "update",
    "updates",
}

SEMANTIC_GRAM_SIZE = 3
MIN_SEMANTIC_RECALL_SCORE = 0.22


class LocalEngineAdapter(BaseEngineAdapter):
    def __init__(
        self,
        *,
        runtime_root: str | Path,
        storage_dir: str | Path | None = None,
        retrieval_mode: str = "lexical",
        semantic_recall_limit: int = 8,
    ) -> None:
        self.runtime_root = Path(runtime_root).expanduser()
        self.storage_dir = Path(storage_dir).expanduser() if storage_dir is not None else self.runtime_root / "engine"
        self.store_path = self.storage_dir / "memory.json"
        normalized_mode = retrieval_mode.strip().casefold()
        if normalized_mode not in {"lexical", "hybrid"}:
            raise ValueError("retrieval_mode must be 'lexical' or 'hybrid'")
        if semantic_recall_limit < 1:
            raise ValueError("semantic_recall_limit must be at least 1")
        self.retrieval_mode = normalized_mode
        self.semantic_recall_limit = int(semantic_recall_limit)

    def add_memory(self, request: EngineWriteRequest) -> EngineWriteResult:
        store = self._load_store()
        user = self._ensure_user(store, request.user_id)
        session = self._ensure_session(user, request.session_id)
        timestamp = self._timestamp()
        event = {
            "id": self._next_id(session, prefix="event"),
            "user_message": request.user_message,
            "assistant_message": request.assistant_message,
            "created_at": timestamp,
        }
        session["events"].append(event)

        created_pages: list[dict[str, Any]] = []
        profile_payload: dict[str, Any] | None = None
        maintenance = self._decide_maintenance(
            user=user,
            session=session,
            user_message=request.user_message,
            assistant_message=request.assistant_message,
            force_consolidate=request.auto_consolidate,
            force_profile=request.auto_profile,
        )
        if maintenance["run_consolidation"]:
            created_pages = self._consolidate_session(user, request.session_id)
        if maintenance["refresh_profile"]:
            profile_payload = self._refresh_profile(user, request.user_id)

        self._save_store(store)
        return EngineWriteResult(
            events_count=1,
            consolidated_pages_count=len(created_pages),
            profile=profile_payload,
            raw={
                "events": [dict(event)],
                "consolidated_pages": [dict(page) for page in created_pages],
                "profile": profile_payload,
                "maintenance": maintenance,
            },
        )

    def retrieve_memory(self, request: EngineRetrievalRequest) -> EngineRetrievalResult:
        store = self._load_store()
        query_intent = self._query_intent(request.query)
        user = self._find_user(store, request.user_id)
        if user is None:
            return EngineRetrievalResult(
                query_intent=query_intent,
                profile=None,
                hits=[],
                raw={
                    "query_intent": query_intent,
                    "candidate_recall": self._candidate_recall_report(selected_candidates=0),
                },
            )

        query_plan = self._build_query_plan(request.query, query_intent=query_intent)
        candidate_rows = [
            {
                "index": index,
                "source": source,
                "content": content,
                "metadata": dict(metadata),
                "semantic_recall_score": self._semantic_candidate_score(
                    query_plan=query_plan,
                    content=content,
                    metadata=metadata,
                ),
            }
            for index, (source, content, metadata) in enumerate(self._iter_candidates(user))
        ]
        semantic_candidates = self._select_semantic_candidates(query_plan=query_plan, rows=candidate_rows)
        scored_hits: list[tuple[float, int, str, str, dict[str, Any]]] = []

        for counter, candidate in enumerate(candidate_rows):
            source = str(candidate["source"])
            content = str(candidate["content"])
            metadata = dict(candidate["metadata"])
            semantic_recall_score = float(candidate["semantic_recall_score"])
            recalled_by_semantic = int(candidate["index"]) in semantic_candidates
            score = self._score_candidate(
                query=request.query,
                query_plan=query_plan,
                query_intent=query_intent,
                source=source,
                content=content,
                metadata=metadata,
                session_id=request.session_id,
                semantic_recall_score=semantic_recall_score,
                recalled_by_semantic=recalled_by_semantic,
            )
            if score <= 0:
                continue
            item_metadata = dict(metadata)
            item_metadata["score"] = round(score, 4)
            item_metadata["match_details"] = self._match_details(
                query_plan=query_plan,
                content=content,
                metadata=metadata,
                semantic_recall_score=semantic_recall_score,
                recalled_by_semantic=recalled_by_semantic,
            )
            if recalled_by_semantic:
                item_metadata["semantic_recall_score"] = round(semantic_recall_score, 4)
            scored_hits.append((score, counter, source, content, item_metadata))

        top_hits = self._rerank_hits_with_session_diversity(
            scored_hits,
            session_id=request.session_id,
            limit=12,
        )

        grouped_pages: list[dict[str, Any]] = []
        grouped_user_knowledge: list[dict[str, Any]] = []
        grouped_assistant_knowledge: list[dict[str, Any]] = []
        hits: list[EngineRetrievalHit] = []

        for score, _, source, content, metadata in top_hits:
            hits.append(
                EngineRetrievalHit(
                    source=source,
                    content=content,
                    metadata=metadata,
                )
            )
            if source == "pages":
                grouped_pages.append(
                    {
                        "id": metadata.get("id"),
                        "session_id": metadata.get("session_id"),
                        "summary": metadata.get("summary") or self._clip_text(content, limit=120),
                        "content": content,
                        "created_at": metadata.get("created_at"),
                        "kind": metadata.get("kind", "page"),
                        "score": round(score, 4),
                    }
                )
            elif source == "user_knowledge":
                grouped_user_knowledge.append(
                    {
                        "fact": metadata.get("fact", content),
                        "updated_at": metadata.get("updated_at"),
                        "score": round(score, 4),
                    }
                )
            elif source == "assistant_knowledge":
                grouped_assistant_knowledge.append(
                    {
                        "fact": metadata.get("fact", content),
                        "updated_at": metadata.get("updated_at"),
                        "score": round(score, 4),
                    }
                )

        profile = user.get("profile")
        raw = {
            "query_intent": query_intent,
            "query_plan": {
                "queries": query_plan["queries"],
                "tokens": sorted(query_plan["tokens"]),
                "anchor_tokens": sorted(query_plan["anchor_tokens"]),
                "anchor_phrases": query_plan["anchor_phrases"],
                "normalized_tokens": sorted(query_plan["normalized_tokens"]),
                "normalized_anchor_tokens": sorted(query_plan["normalized_anchor_tokens"]),
                "expanded_tokens": sorted(query_plan["expanded_tokens"]),
                "phrases": query_plan["phrases"],
                "intent_flags": query_plan["intent_flags"],
            },
            "candidate_recall": self._candidate_recall_report(selected_candidates=len(semantic_candidates)),
            "profile": profile,
            "pages": grouped_pages,
            "user_knowledge": grouped_user_knowledge,
            "assistant_knowledge": grouped_assistant_knowledge,
        }
        return EngineRetrievalResult(
            query_intent=query_intent,
            profile=profile,
            hits=hits,
            raw=raw,
        )

    def refresh_profile(self, *, user_id: str) -> EngineProfileResult:
        store = self._load_store()
        user = self._ensure_user(store, user_id)
        profile = self._refresh_profile(user, user_id)
        self._save_store(store)
        return EngineProfileResult(user_id=user_id, profile=profile)

    def consolidate(self, *, user_id: str, session_id: str) -> EngineConsolidationResult:
        store = self._load_store()
        user = self._find_user(store, user_id)
        if user is None:
            return EngineConsolidationResult(page_count=0, raw=[])
        created_pages = self._consolidate_session(user, session_id)
        self._save_store(store)
        return EngineConsolidationResult(page_count=len(created_pages), raw=created_pages)

    def get_stats(self, *, user_id: str | None = None, session_id: str | None = None) -> dict[str, int]:
        store = self._load_store()
        users = store.get("users", {})
        user_items: Iterable[tuple[str, dict[str, Any]]]
        if user_id is not None:
            user = users.get(user_id)
            user_items = [(user_id, user)] if isinstance(user, dict) else []
        else:
            user_items = [(key, value) for key, value in users.items() if isinstance(value, dict)]
        user_items = list(user_items)

        session_count = 0
        event_count = 0
        pending_event_count = 0
        page_count = 0
        user_knowledge_count = 0
        assistant_knowledge_count = 0

        for _, user in user_items:
            sessions = user.get("sessions", {})
            for current_session_id, session in sessions.items():
                if session_id is not None and current_session_id != session_id:
                    continue
                events = session.get("events", [])
                consolidated_event_count = int(session.get("consolidated_event_count", 0))
                pages = session.get("pages", [])
                session_count += 1
                event_count += len(events)
                pending_event_count += max(0, len(events) - consolidated_event_count)
                page_count += len(pages)
            user_knowledge_count += len(user.get("user_knowledge", []))
            assistant_knowledge_count += len(user.get("assistant_knowledge", []))

        return {
            "user_count": len(user_items),
            "session_count": session_count,
            "short_term_events": event_count,
            "pending_events": pending_event_count,
            "consolidated_pages": page_count,
            "user_knowledge_count": user_knowledge_count,
            "assistant_knowledge_count": assistant_knowledge_count,
            "vector_count": 0,
        }

    def doctor(self) -> EngineHealthReport:
        ok = True
        error: str | None = None
        storage_status = "ready"
        try:
            self.storage_dir.mkdir(parents=True, exist_ok=True)
            if not self.store_path.exists():
                self._save_store({"version": 1, "users": {}})
                storage_status = "initialized"
            else:
                self._load_store()
        except Exception as exc:
            ok = False
            error = str(exc)
            storage_status = "corrupted"
        raw = {
            "runtime": {"ok": ok},
            "storage": {
                "ok": ok,
                "path": str(self.store_path),
                "status": storage_status,
                "error": error,
            },
            "llm": {"ok": True, "provider": "local_heuristic"},
            "embedding": {"ok": True, "provider": "lexical"},
            "vector": {
                "ok": True,
                "provider": "char_ngram_candidate_recall" if self.retrieval_mode == "hybrid" else "disabled",
                "mode": self.retrieval_mode,
                "semantic_recall_limit": self.semantic_recall_limit,
            },
        }
        return EngineHealthReport(ok=ok, provider="local", raw=raw)

    def _iter_candidates(self, user: dict[str, Any]) -> Iterable[tuple[str, str, dict[str, Any]]]:
        for session_id, session in user.get("sessions", {}).items():
            for page in session.get("pages", []):
                content = str(page.get("content", "")).strip()
                if not content:
                    continue
                metadata = dict(page)
                metadata.setdefault("session_id", session_id)
                metadata.setdefault("kind", "page")
                yield "pages", content, metadata

            consolidated_event_count = int(session.get("consolidated_event_count", 0))
            for event in session.get("events", [])[consolidated_event_count:]:
                content = self._render_event(event)
                metadata = {
                    "id": event.get("id"),
                    "session_id": session_id,
                    "created_at": event.get("created_at"),
                    "kind": "event",
                    "summary": self._clip_text(content, limit=120),
                    "keywords": self._extract_keywords(content, limit=6),
                }
                yield "pages", content, metadata

        for item in user.get("user_knowledge", []):
            fact = str(item.get("fact", "")).strip()
            if fact:
                yield "user_knowledge", fact, dict(item)

        for item in user.get("assistant_knowledge", []):
            fact = str(item.get("fact", "")).strip()
            if fact:
                yield "assistant_knowledge", fact, dict(item)

    def _refresh_profile(self, user: dict[str, Any], user_id: str) -> dict[str, Any]:
        user_facts: list[str] = []
        assistant_facts: list[str] = []
        user_messages: list[str] = []
        assistant_messages: list[str] = []
        total_event_count = 0
        session_event_counts: dict[str, int] = {}

        for session_id, session in user.get("sessions", {}).items():
            session_count = 0
            for event in session.get("events", []):
                total_event_count += 1
                session_count += 1
                user_message = str(event.get("user_message", "")).strip()
                assistant_message = str(event.get("assistant_message", "")).strip()
                if user_message:
                    user_messages.append(user_message)
                    user_facts.extend(self._extract_fact_candidates(user_message, PROFILE_FACT_MARKERS))
                if assistant_message:
                    assistant_messages.append(assistant_message)
                    assistant_facts.extend(self._extract_fact_candidates(assistant_message, ASSISTANT_FACT_MARKERS))
            session_event_counts[str(session_id)] = session_count

        deduped_user_facts = self._dedupe_strings(user_facts)
        deduped_assistant_facts = self._dedupe_strings(assistant_facts)
        updated_at = self._timestamp()

        if deduped_user_facts:
            summary = "; ".join(self._clip_text(item, limit=120) for item in deduped_user_facts[:4])
        else:
            keywords = self._extract_keywords(" ".join(user_messages), limit=5)
            if keywords:
                summary = f"Recent topics: {', '.join(keywords)}"
            else:
                summary = "No detailed profile available yet."

        profile = {
            "user_id": user_id,
            "summary": summary,
            "facts": deduped_user_facts[:12],
            "event_count": total_event_count,
            "session_event_counts": session_event_counts,
            "updated_at": updated_at,
        }
        user["profile"] = profile
        user["user_knowledge"] = [
            {"fact": fact, "updated_at": updated_at}
            for fact in deduped_user_facts
        ]
        user["assistant_knowledge"] = [
            {"fact": fact, "updated_at": updated_at}
            for fact in deduped_assistant_facts
        ]
        return profile

    def _consolidate_session(self, user: dict[str, Any], session_id: str) -> list[dict[str, Any]]:
        session = user.get("sessions", {}).get(session_id)
        if not isinstance(session, dict):
            return []
        events = session.get("events", [])
        start = int(session.get("consolidated_event_count", 0))
        pending = events[start:]
        if not pending:
            return []

        created_pages: list[dict[str, Any]] = []
        for batch in self._chunked(pending, size=4):
            content = "\n".join(self._render_event(event) for event in batch)
            keywords = self._extract_keywords(content, limit=6)
            summary = (
                f"Session summary: {', '.join(keywords)}"
                if keywords
                else self._clip_text(content, limit=120)
            )
            page = {
                "id": self._next_id(session, prefix="page"),
                "session_id": session_id,
                "summary": summary,
                "content": content,
                "created_at": batch[-1].get("created_at", self._timestamp()),
                "event_ids": [event.get("id") for event in batch],
                "keywords": keywords,
                "summary_tokens": self._extract_keywords(summary, limit=6),
            }
            session["pages"].append(page)
            created_pages.append(page)

        session["consolidated_event_count"] = len(events)
        return created_pages

    def _load_store(self) -> dict[str, Any]:
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        if not self.store_path.exists():
            return {"version": 1, "users": {}}
        try:
            payload = json.loads(self.store_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise RuntimeError("corrupted local engine store") from exc
        if not isinstance(payload, dict):
            raise RuntimeError("corrupted local engine store")
        payload.setdefault("version", 1)
        payload.setdefault("users", {})
        return payload

    def _save_store(self, payload: dict[str, Any]) -> None:
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.store_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def _find_user(self, store: dict[str, Any], user_id: str) -> dict[str, Any] | None:
        user = store.get("users", {}).get(user_id)
        return user if isinstance(user, dict) else None

    def _ensure_user(self, store: dict[str, Any], user_id: str) -> dict[str, Any]:
        users = store.setdefault("users", {})
        user = users.get(user_id)
        if not isinstance(user, dict):
            user = {
                "sessions": {},
                "profile": None,
                "user_knowledge": [],
                "assistant_knowledge": [],
            }
            users[user_id] = user
        user.setdefault("sessions", {})
        user.setdefault("profile", None)
        user.setdefault("user_knowledge", [])
        user.setdefault("assistant_knowledge", [])
        return user

    def _ensure_session(self, user: dict[str, Any], session_id: str) -> dict[str, Any]:
        sessions = user.setdefault("sessions", {})
        session = sessions.get(session_id)
        if not isinstance(session, dict):
            session = {
                "events": [],
                "pages": [],
                "consolidated_event_count": 0,
                "next_event_id": 1,
                "next_page_id": 1,
            }
            sessions[session_id] = session
        session.setdefault("events", [])
        session.setdefault("pages", [])
        session.setdefault("consolidated_event_count", 0)
        session.setdefault("next_event_id", 1)
        session.setdefault("next_page_id", 1)
        return session

    def _next_id(self, session: dict[str, Any], *, prefix: str) -> str:
        key = "next_event_id" if prefix == "event" else "next_page_id"
        value = int(session.get(key, 1))
        session[key] = value + 1
        return f"{prefix}-{value}"

    def _score_candidate(
        self,
        *,
        query: str,
        query_plan: dict[str, Any],
        query_intent: str,
        source: str,
        content: str,
        metadata: dict[str, Any],
        session_id: str | None,
        semantic_recall_score: float = 0.0,
        recalled_by_semantic: bool = False,
    ) -> float:
        query_tokens = set(query_plan["tokens"])
        anchor_tokens = set(query_plan.get("anchor_tokens", []))
        normalized_query_tokens = set(query_plan.get("normalized_tokens", query_tokens))
        normalized_anchor_tokens = set(query_plan.get("normalized_anchor_tokens", anchor_tokens))
        expanded_tokens = set(query_plan.get("expanded_tokens", []))
        intent_flags = set(query_plan.get("intent_flags", []))
        content_tokens = self._tokenize(content)
        normalized_content_tokens = self._tokenize_normalized(content)
        summary_tokens = set(metadata.get("summary_tokens", [])) | set(metadata.get("keywords", []))
        normalized_summary_tokens = self._normalize_token_set(summary_tokens)
        overlap = len(query_tokens & content_tokens)
        anchor_overlap = len(anchor_tokens & content_tokens)
        keyword_overlap = len(query_tokens & summary_tokens)
        anchor_keyword_overlap = len(anchor_tokens & summary_tokens)
        normalized_overlap = len(normalized_query_tokens & normalized_content_tokens)
        normalized_anchor_overlap = len(normalized_anchor_tokens & normalized_content_tokens)
        normalized_keyword_overlap = len(normalized_query_tokens & normalized_summary_tokens)
        normalized_anchor_keyword_overlap = len(normalized_anchor_tokens & normalized_summary_tokens)
        hybrid_soft_matching = self.retrieval_mode == "hybrid"
        soft_overlap = max(0, normalized_overlap - overlap) if hybrid_soft_matching else 0
        soft_anchor_overlap = max(0, normalized_anchor_overlap - anchor_overlap) if hybrid_soft_matching else 0
        soft_keyword_overlap = max(0, normalized_keyword_overlap - keyword_overlap) if hybrid_soft_matching else 0
        soft_anchor_keyword_overlap = (
            max(0, normalized_anchor_keyword_overlap - anchor_keyword_overlap) if hybrid_soft_matching else 0
        )
        coverage = overlap / max(len(query_tokens), 1) if query_tokens else 0.0
        anchor_coverage = anchor_overlap / max(len(anchor_tokens), 1) if anchor_tokens else 0.0
        soft_coverage = soft_overlap / max(len(normalized_query_tokens), 1) if normalized_query_tokens else 0.0
        soft_anchor_coverage = soft_anchor_overlap / max(len(normalized_anchor_tokens), 1) if normalized_anchor_tokens else 0.0
        score = 0.0

        lowered_query = query.casefold().strip()
        lowered_content = content.casefold()
        summary_text = str(metadata.get("summary", "")).casefold()
        direct_query_match = bool(lowered_query and lowered_query in lowered_content)
        partial_query_match = bool(
            not direct_query_match
            and lowered_query
            and any(part in lowered_content for part in lowered_query.split() if len(part) > 3)
        )
        phrase_content_matches = sum(1 for phrase in query_plan["phrases"] if phrase and phrase in lowered_content)
        phrase_summary_matches = sum(1 for phrase in query_plan["phrases"] if phrase and phrase in summary_text)
        anchor_phrase_content_matches = sum(
            1 for phrase in query_plan.get("anchor_phrases", []) if phrase and phrase in lowered_content
        )
        anchor_phrase_summary_matches = sum(
            1 for phrase in query_plan.get("anchor_phrases", []) if phrase and phrase in summary_text
        )
        normalized_content_sequence = self._normalize_token_sequence(content)
        normalized_summary_sequence = self._normalize_token_sequence(summary_text)
        normalized_anchor_phrase_content_matches = self._normalized_anchor_phrase_matches(
            query_plan.get("anchor_phrases", []),
            normalized_content_sequence,
        )
        normalized_anchor_phrase_summary_matches = self._normalized_anchor_phrase_matches(
            query_plan.get("anchor_phrases", []),
            normalized_summary_sequence,
        )
        normalized_anchor_phrase_rescues = [
            phrase
            for phrase in normalized_anchor_phrase_content_matches + normalized_anchor_phrase_summary_matches
            if phrase not in query_plan.get("anchor_phrases", []) or (
                phrase not in lowered_content and phrase not in summary_text
            )
        ]
        normalized_anchor_phrase_rescue_tokens = sum(
            len(self._normalized_phrase_sequence(phrase)) for phrase in self._dedupe_strings(normalized_anchor_phrase_rescues)
        )
        expanded_query_matches = sum(
            1
            for expanded_query in query_plan["queries"][1:]
            if expanded_query.casefold() and expanded_query.casefold() in lowered_content
        )
        semantic_signal = recalled_by_semantic and semantic_recall_score >= MIN_SEMANTIC_RECALL_SCORE
        profile_query = "profile" in intent_flags
        assistant_query = "assistant" in intent_flags
        history_query = "history" in intent_flags
        intent_only_signal = (
            source == "user_knowledge" and profile_query and not history_query
        ) or (
            source == "assistant_knowledge" and assistant_query and not history_query
        )
        has_textual_signal = any(
            (
                overlap,
                anchor_overlap,
                keyword_overlap,
                anchor_keyword_overlap,
                soft_overlap,
                soft_anchor_overlap,
                soft_keyword_overlap,
                soft_anchor_keyword_overlap,
                direct_query_match,
                partial_query_match,
                phrase_content_matches,
                phrase_summary_matches,
                anchor_phrase_content_matches,
                anchor_phrase_summary_matches,
                expanded_query_matches,
            )
        )
        if not has_textual_signal and not semantic_signal and not intent_only_signal:
            return 0.0

        if semantic_signal:
            score += 0.14 + semantic_recall_score * 0.18
        if intent_only_signal:
            score += 0.24

        if query_tokens:
            score += coverage
            score += keyword_overlap * 0.18
        if soft_overlap:
            score += soft_coverage * 0.55
        if soft_keyword_overlap:
            score += soft_keyword_overlap * 0.14
        if anchor_tokens:
            score += anchor_coverage * 0.65
            score += anchor_keyword_overlap * 0.22
            if soft_anchor_overlap:
                score += soft_anchor_coverage * 0.34
            if soft_anchor_keyword_overlap:
                score += soft_anchor_keyword_overlap * 0.12
            if (
                anchor_overlap == 0
                and anchor_keyword_overlap == 0
                and soft_anchor_overlap == 0
                and soft_anchor_keyword_overlap == 0
                and overlap > 0
            ):
                score -= 0.18
        if expanded_tokens:
            score += min(len(expanded_tokens & (content_tokens | summary_tokens)), 3) * 0.05

        if direct_query_match:
            score += 0.75
        elif partial_query_match:
            score += 0.15

        if lowered_query and summary_text and lowered_query in summary_text:
            score += 0.35

        score += phrase_content_matches * 0.22
        score += phrase_summary_matches * 0.12
        score += min(anchor_phrase_content_matches, 3) * 0.12
        score += min(anchor_phrase_summary_matches, 3) * 0.06
        if self.retrieval_mode == "hybrid" and (semantic_signal or soft_anchor_overlap > 0):
            score += min(normalized_anchor_phrase_rescue_tokens, 8) * 0.16

        score += expanded_query_matches * 0.08

        if source == "pages":
            score += 0.1
            if metadata.get("kind") == "event":
                score += 0.15
            else:
                score += 0.08
                if history_query:
                    score += 0.12
                event_ids = metadata.get("event_ids")
                if isinstance(event_ids, list) and event_ids:
                    score += min(len(event_ids), 4) * 0.02
                if anchor_keyword_overlap:
                    score += min(anchor_keyword_overlap, 2) * 0.06
            if anchor_tokens and anchor_coverage >= 0.75:
                score += 0.4
            if session_id is not None and metadata.get("session_id") == session_id:
                score += 0.2
                if anchor_overlap or anchor_keyword_overlap:
                    score += 0.08
            if history_query:
                score += 0.35
            if coverage >= 0.5:
                score += 0.1
        elif source == "user_knowledge":
            if profile_query and history_query:
                score += 0.38
            elif profile_query:
                score += 0.7
            elif query_intent == "general":
                score += 0.1
            if (
                anchor_tokens
                and anchor_overlap == 0
                and anchor_keyword_overlap == 0
                and soft_anchor_overlap == 0
                and soft_anchor_keyword_overlap == 0
            ):
                score -= 0.12
            if history_query and coverage < 0.34 and keyword_overlap == 0:
                score -= 0.12
        elif source == "assistant_knowledge":
            if assistant_query and history_query:
                score += 0.38
            elif assistant_query:
                score += 0.7
            elif query_intent == "general":
                score += 0.05
            if (
                anchor_tokens
                and anchor_overlap == 0
                and anchor_keyword_overlap == 0
                and soft_anchor_overlap == 0
                and soft_anchor_keyword_overlap == 0
            ):
                score -= 0.12
            if history_query and coverage < 0.34 and keyword_overlap == 0:
                score -= 0.12

        score += self._recency_bonus(metadata.get("created_at") or metadata.get("updated_at"))

        return score

    def _candidate_recall_report(self, *, selected_candidates: int) -> dict[str, Any]:
        return {
            "mode": self.retrieval_mode,
            "provider": "char_ngram_candidate_recall" if self.retrieval_mode == "hybrid" else "disabled",
            "semantic_recall_limit": self.semantic_recall_limit,
            "selected_candidates": selected_candidates,
        }

    def _rerank_hits_with_session_diversity(
        self,
        scored_hits: list[tuple[float, int, str, str, dict[str, Any]]],
        *,
        session_id: str | None,
        limit: int,
    ) -> list[tuple[float, int, str, str, dict[str, Any]]]:
        remaining = sorted(scored_hits, key=lambda item: (-item[0], item[1]))
        if not remaining:
            return []

        selected: list[tuple[float, int, str, str, dict[str, Any]]] = []
        session_counts: dict[str, int] = {}

        while remaining and len(selected) < limit:
            best_index = 0
            best_key: tuple[float, float, int] | None = None
            best_payload: tuple[float, int, str, str, dict[str, Any]] | None = None

            for index, candidate in enumerate(remaining):
                base_score, counter, source, content, metadata = candidate
                diversity_penalty = self._session_diversity_penalty(
                    source=source,
                    metadata=metadata,
                    prior_session_hits=session_counts,
                    request_session_id=session_id,
                )
                topical_redundancy_penalty, redundancy_session_key = self._topical_redundancy_penalty(
                    metadata=metadata,
                    selected_hits=selected,
                    request_session_id=session_id,
                )
                adjusted_score = max(0.0, base_score - diversity_penalty - topical_redundancy_penalty)
                ordering_key = (adjusted_score, base_score, -counter)
                if best_key is not None and ordering_key <= best_key:
                    continue
                best_index = index
                best_key = ordering_key
                best_payload = (
                    adjusted_score,
                    counter,
                    source,
                    content,
                    self._with_ranking_details(
                        metadata,
                        base_score=base_score,
                        adjusted_score=adjusted_score,
                        diversity_penalty=diversity_penalty,
                        topical_redundancy_penalty=topical_redundancy_penalty,
                        topical_redundancy_with_session=redundancy_session_key,
                        prior_session_hits=session_counts,
                    ),
                )

            if best_payload is None:
                break

            selected.append(best_payload)
            _, _, _, _, selected_metadata = best_payload
            selected_session_id = str(selected_metadata.get("session_id", "")).strip()
            if selected_session_id:
                session_counts[selected_session_id] = session_counts.get(selected_session_id, 0) + 1
            remaining.pop(best_index)

        return selected

    def _session_diversity_penalty(
        self,
        *,
        source: str,
        metadata: dict[str, Any],
        prior_session_hits: dict[str, int],
        request_session_id: str | None,
    ) -> float:
        session_key = str(metadata.get("session_id", "")).strip()
        if not session_key:
            return 0.0

        repeat_count = prior_session_hits.get(session_key, 0)
        if repeat_count <= 0:
            return 0.0

        penalty = 0.1 + max(0, repeat_count - 1) * 0.06
        if source != "pages":
            penalty *= 0.7

        match_details = metadata.get("match_details")
        if isinstance(match_details, dict) and self._has_anchor_evidence(match_details):
            penalty = max(0.03, penalty - 0.03)

        if request_session_id and session_key == request_session_id:
            penalty = max(0.0, penalty - 0.05)

        return penalty

    def _topical_redundancy_penalty(
        self,
        *,
        metadata: dict[str, Any],
        selected_hits: list[tuple[float, int, str, str, dict[str, Any]]],
        request_session_id: str | None,
    ) -> tuple[float, str]:
        session_key = str(metadata.get("session_id", "")).strip()
        if not session_key:
            return 0.0, ""
        if request_session_id and session_key == request_session_id:
            return 0.0, ""

        candidate_match_details = metadata.get("match_details")
        if not isinstance(candidate_match_details, dict):
            return 0.0, ""

        candidate_anchor_tokens = self._matched_redundancy_tokens(
            candidate_match_details,
            primary_key="matched_normalized_anchor_tokens",
            fallback_key="matched_anchor_tokens",
        )
        candidate_anchor_phrases = self._matched_redundancy_values(
            candidate_match_details,
            key="matched_anchor_phrases",
        )
        candidate_query_tokens = self._matched_redundancy_tokens(
            candidate_match_details,
            primary_key="matched_normalized_tokens",
            fallback_key="matched_tokens",
        )
        if not candidate_anchor_tokens and not candidate_anchor_phrases and not candidate_query_tokens:
            return 0.0, ""

        candidate_kind = str(metadata.get("kind", "")).strip()
        best_penalty = 0.0

        for _, _, _, _, selected_metadata in selected_hits:
            if str(selected_metadata.get("session_id", "")).strip() != session_key:
                continue
            selected_match_details = selected_metadata.get("match_details")
            if not isinstance(selected_match_details, dict):
                continue

            selected_anchor_tokens = self._matched_redundancy_tokens(
                selected_match_details,
                primary_key="matched_normalized_anchor_tokens",
                fallback_key="matched_anchor_tokens",
            )
            selected_anchor_phrases = self._matched_redundancy_values(
                selected_match_details,
                key="matched_anchor_phrases",
            )
            selected_query_tokens = self._matched_redundancy_tokens(
                selected_match_details,
                primary_key="matched_normalized_tokens",
                fallback_key="matched_tokens",
            )
            shared_anchor_ratio = self._shared_token_ratio(candidate_anchor_tokens, selected_anchor_tokens)
            shared_anchor_phrase_ratio = self._shared_token_ratio(candidate_anchor_phrases, selected_anchor_phrases)
            shared_query_ratio = self._shared_token_ratio(candidate_query_tokens, selected_query_tokens)
            if shared_anchor_ratio <= 0.0 and shared_anchor_phrase_ratio <= 0.0 and shared_query_ratio <= 0.0:
                continue

            penalty = (
                shared_anchor_ratio * 0.24
                + shared_anchor_phrase_ratio * 0.24
                + shared_query_ratio * 0.1
            )
            selected_kind = str(selected_metadata.get("kind", "")).strip()
            if candidate_kind and selected_kind and candidate_kind == selected_kind:
                penalty += 0.03
            best_penalty = max(best_penalty, min(penalty, 0.5))

        return best_penalty, session_key if best_penalty > 0.0 else ""

    def _with_ranking_details(
        self,
        metadata: dict[str, Any],
        *,
        base_score: float,
        adjusted_score: float,
        diversity_penalty: float,
        topical_redundancy_penalty: float,
        topical_redundancy_with_session: str,
        prior_session_hits: dict[str, int],
    ) -> dict[str, Any]:
        enriched = dict(metadata)
        session_key = str(enriched.get("session_id", "")).strip()
        ranking_details = dict(enriched.get("ranking_details", {}))
        ranking_details["base_score"] = round(base_score, 4)
        ranking_details["adjusted_score"] = round(adjusted_score, 4)
        ranking_details["session_diversity_penalty"] = round(diversity_penalty, 4)
        ranking_details["topical_redundancy_penalty"] = round(topical_redundancy_penalty, 4)
        ranking_details["topical_redundancy_with_session"] = topical_redundancy_with_session
        ranking_details["prior_session_hits"] = int(prior_session_hits.get(session_key, 0)) if session_key else 0
        enriched["ranking_details"] = ranking_details
        enriched["score"] = round(adjusted_score, 4)
        return enriched

    def _has_anchor_evidence(self, match_details: dict[str, Any]) -> bool:
        keys = (
            "anchor_overlap",
            "anchor_keyword_overlap",
            "normalized_anchor_overlap",
            "normalized_anchor_keyword_overlap",
        )
        for key in keys:
            try:
                if float(match_details.get(key, 0)) > 0:
                    return True
            except (TypeError, ValueError):
                continue
        return False

    def _matched_redundancy_tokens(
        self,
        match_details: dict[str, Any],
        *,
        primary_key: str,
        fallback_key: str,
    ) -> set[str]:
        primary_values = match_details.get(primary_key)
        if isinstance(primary_values, list):
            values = {str(item).strip().casefold() for item in primary_values if str(item).strip()}
            if values:
                return values
        fallback_values = match_details.get(fallback_key)
        if isinstance(fallback_values, list):
            return {str(item).strip().casefold() for item in fallback_values if str(item).strip()}
        return set()

    def _matched_redundancy_values(
        self,
        match_details: dict[str, Any],
        *,
        key: str,
    ) -> set[str]:
        values = match_details.get(key)
        if isinstance(values, list):
            return {str(item).strip().casefold() for item in values if str(item).strip()}
        return set()

    def _shared_token_ratio(self, left: set[str], right: set[str]) -> float:
        if not left or not right:
            return 0.0
        return len(left & right) / max(len(left), 1)

    def _query_intent(self, query: str) -> str:
        intent_flags = self._query_intent_flags(query)
        if "profile" in intent_flags:
            return "profile"
        if "assistant" in intent_flags:
            return "assistant"
        if "history" in intent_flags:
            return "history"
        return "general"

    def _query_intent_flags(self, query: str) -> set[str]:
        lowered = query.casefold()
        flags: set[str] = set()
        if any(marker in lowered for marker in PROFILE_QUERY_MARKERS):
            flags.add("profile")
        if any(marker in lowered for marker in ASSISTANT_QUERY_MARKERS):
            flags.add("assistant")
        if any(marker in lowered for marker in HISTORY_QUERY_MARKERS):
            flags.add("history")
        return flags or {"general"}

    def _extract_fact_candidates(self, text: str, markers: tuple[str, ...]) -> list[str]:
        candidates: list[str] = []
        for sentence in self._split_sentences(text):
            lowered = sentence.casefold()
            if any(marker in lowered for marker in markers):
                candidates.append(sentence.strip())
        return candidates

    def _split_sentences(self, text: str) -> list[str]:
        collapsed = " ".join(text.split()).strip()
        if not collapsed:
            return []
        return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", collapsed) if part.strip()]

    def _build_query_plan(self, query: str, *, query_intent: str) -> dict[str, Any]:
        normalized = " ".join(query.split()).strip()
        intent_flags = self._query_intent_flags(normalized)
        queries = [normalized] if normalized else []
        if "profile" in intent_flags and normalized:
            queries.append(f"user profile {normalized}")
        if "assistant" in intent_flags and normalized:
            queries.append(f"assistant capability {normalized}")
        if "history" in intent_flags and normalized:
            queries.append(f"task history {normalized}")

        tokens = self._tokenize(normalized)
        anchor_tokens = set(tokens) - GENERIC_RETRIEVAL_TOKENS
        if not anchor_tokens:
            anchor_tokens = set(tokens)
        anchor_phrases = self._extract_anchor_phrases(normalized)
        normalized_tokens = self._normalize_token_set(tokens)
        normalized_anchor_tokens = self._normalize_token_set(anchor_tokens)
        expanded_tokens: set[str] = set()
        phrases: list[str] = []
        for index, item in enumerate(queries):
            if index > 0:
                expanded_tokens |= self._tokenize(item)
            lowered = item.casefold()
            if len(lowered.split()) >= 2:
                phrases.append(lowered)
        return {
            "queries": self._dedupe_strings(queries),
            "tokens": tokens,
            "anchor_tokens": anchor_tokens,
            "anchor_phrases": anchor_phrases,
            "normalized_tokens": normalized_tokens,
            "normalized_anchor_tokens": normalized_anchor_tokens,
            "expanded_tokens": expanded_tokens - tokens,
            "phrases": self._dedupe_strings(phrases),
            "intent_flags": sorted(intent_flags if intent_flags != {"general"} else {query_intent}),
        }

    def _match_details(
        self,
        *,
        query_plan: dict[str, Any],
        content: str,
        metadata: dict[str, Any],
        semantic_recall_score: float = 0.0,
        recalled_by_semantic: bool = False,
    ) -> dict[str, Any]:
        content_tokens = self._tokenize(content)
        normalized_content_tokens = self._tokenize_normalized(content)
        summary_tokens = set(metadata.get("summary_tokens", [])) | set(metadata.get("keywords", []))
        normalized_summary_tokens = self._normalize_token_set(summary_tokens)
        query_tokens = set(query_plan.get("tokens", []))
        anchor_tokens = set(query_plan.get("anchor_tokens", []))
        normalized_query_tokens = set(query_plan.get("normalized_tokens", query_tokens))
        normalized_anchor_tokens = set(query_plan.get("normalized_anchor_tokens", anchor_tokens))
        matched_tokens = query_tokens & content_tokens
        matched_anchor_tokens = anchor_tokens & (content_tokens | summary_tokens)
        matched_normalized_tokens = normalized_query_tokens & (normalized_content_tokens | normalized_summary_tokens)
        matched_normalized_anchor_tokens = normalized_anchor_tokens & (normalized_content_tokens | normalized_summary_tokens)
        lowered_content = content.casefold()
        summary_text = str(metadata.get("summary", "")).casefold()
        anchor_phrases = list(query_plan.get("anchor_phrases", []))
        matched_anchor_phrases = sorted(
            phrase for phrase in anchor_phrases if phrase and phrase in lowered_content
        )
        matched_summary_anchor_phrases = sorted(
            phrase for phrase in anchor_phrases if phrase and phrase in summary_text
        )
        normalized_content_sequence = self._normalize_token_sequence(content)
        normalized_summary_sequence = self._normalize_token_sequence(summary_text)
        matched_normalized_anchor_phrases = self._normalized_anchor_phrase_matches(
            anchor_phrases,
            normalized_content_sequence,
        )
        matched_normalized_summary_anchor_phrases = self._normalized_anchor_phrase_matches(
            anchor_phrases,
            normalized_summary_sequence,
        )
        return {
            "matched_tokens": sorted(matched_tokens),
            "matched_anchor_tokens": sorted(matched_anchor_tokens),
            "matched_anchor_phrases": matched_anchor_phrases,
            "matched_summary_anchor_phrases": matched_summary_anchor_phrases,
            "matched_normalized_anchor_phrases": matched_normalized_anchor_phrases,
            "matched_normalized_summary_anchor_phrases": matched_normalized_summary_anchor_phrases,
            "matched_normalized_tokens": sorted(matched_normalized_tokens),
            "matched_normalized_anchor_tokens": sorted(matched_normalized_anchor_tokens),
            "query_overlap": len(matched_tokens),
            "anchor_overlap": len(anchor_tokens & content_tokens),
            "anchor_keyword_overlap": len(anchor_tokens & summary_tokens),
            "normalized_query_overlap": len(matched_normalized_tokens),
            "normalized_anchor_overlap": len(normalized_anchor_tokens & normalized_content_tokens),
            "normalized_anchor_keyword_overlap": len(normalized_anchor_tokens & normalized_summary_tokens),
            "semantic_recall_score": round(float(semantic_recall_score), 4),
            "recalled_by_semantic": bool(recalled_by_semantic),
        }

    def _semantic_candidate_score(
        self,
        *,
        query_plan: dict[str, Any],
        content: str,
        metadata: dict[str, Any],
    ) -> float:
        if self.retrieval_mode != "hybrid":
            return 0.0
        haystack_parts = [
            str(metadata.get("summary", "")).strip(),
            " ".join(str(item).strip() for item in metadata.get("keywords", []) if str(item).strip()),
            content,
        ]
        haystack = "\n".join(part for part in haystack_parts if part).strip()
        haystack_grams = self._semantic_grams(haystack)
        if not haystack_grams:
            return 0.0

        best_score = 0.0
        for query in query_plan.get("queries", []):
            query_grams = self._semantic_grams(query)
            if not query_grams:
                continue
            overlap = len(query_grams & haystack_grams)
            if overlap <= 0:
                continue
            best_score = max(best_score, overlap / len(query_grams))
        return best_score

    def _select_semantic_candidates(self, *, query_plan: dict[str, Any], rows: list[dict[str, Any]]) -> set[int]:
        if self.retrieval_mode != "hybrid":
            return set()
        ranked = sorted(
            (
                (
                    self._semantic_candidate_rank_score(query_plan=query_plan, row=row),
                    self._semantic_anchor_rescue_score(
                        query_plan=query_plan,
                        content=str(row["content"]),
                        metadata=dict(row["metadata"]),
                    ),
                    float(row.get("semantic_recall_score", 0.0)),
                    int(row["index"]),
                )
                for row in rows
                if self._semantic_candidate_is_eligible(query_plan=query_plan, row=row)
            ),
            key=lambda item: (-item[0], -item[1], -item[2], item[3]),
        )
        return {index for _, _, _, index in ranked[: self.semantic_recall_limit]}

    def _semantic_grams(self, text: str) -> set[str]:
        grams: set[str] = set()
        for token in re.findall(r"[a-z0-9]+", text.casefold()):
            if len(token) <= SEMANTIC_GRAM_SIZE or token in STOP_WORDS:
                continue
            for index in range(0, len(token) - SEMANTIC_GRAM_SIZE + 1):
                grams.add(token[index : index + SEMANTIC_GRAM_SIZE])
        return grams

    def _extract_anchor_phrases(self, query: str) -> list[str]:
        ordered_tokens = [
            token
            for token in re.findall(r"[a-z0-9]+", query.casefold())
            if len(token) > 1
        ]
        if not ordered_tokens:
            return []

        phrases: list[str] = []
        current_run: list[str] = []
        for token in ordered_tokens:
            if (
                token in STOP_WORDS
                or token in GENERIC_RETRIEVAL_TOKENS
                or token in ANCHOR_PHRASE_NOISE_TOKENS
            ):
                phrases.extend(self._anchor_phrase_windows(current_run))
                current_run = []
                continue
            current_run.append(token)
        phrases.extend(self._anchor_phrase_windows(current_run))
        return self._dedupe_strings(phrases)

    def _anchor_phrase_windows(self, tokens: list[str]) -> list[str]:
        if len(tokens) < 2:
            return []
        phrases: list[str] = []
        max_window = min(3, len(tokens))
        for window_size in range(2, max_window + 1):
            for index in range(0, len(tokens) - window_size + 1):
                phrase_tokens = tokens[index : index + window_size]
                phrases.append(" ".join(phrase_tokens))
        return phrases

    def _tokenize(self, text: str) -> set[str]:
        return {
            token
            for token in re.findall(r"[a-z0-9]+", text.casefold())
            if len(token) > 1 and token not in STOP_WORDS
        }

    def _tokenize_normalized(self, text: str) -> set[str]:
        return self._normalize_token_set(self._tokenize(text))

    def _normalize_token_set(self, tokens: Iterable[str]) -> set[str]:
        normalized: set[str] = set()
        for token in tokens:
            normalized |= self._token_forms(token)
        return normalized

    def _normalize_token_sequence(self, text: str) -> list[str]:
        sequence: list[str] = []
        for token in re.findall(r"[a-z0-9]+", text.casefold()):
            if len(token) <= 1 or token in STOP_WORDS:
                continue
            sequence.append(self._canonical_token(token))
        return sequence

    def _canonical_token(self, token: str) -> str:
        forms = sorted(self._token_forms(token), key=lambda item: (len(item), item))
        return forms[0] if forms else str(token).strip().casefold()

    def _token_forms(self, token: str) -> set[str]:
        cleaned = str(token).strip().casefold()
        if len(cleaned) <= 1 or cleaned in STOP_WORDS:
            return set()
        forms = {cleaned}
        for candidate in self._reduced_token_candidates(cleaned):
            if len(candidate) > 1 and candidate not in STOP_WORDS:
                forms.add(candidate)
        return forms

    def _reduced_token_candidates(self, token: str) -> set[str]:
        candidates: set[str] = set()
        if len(token) >= 5 and token.endswith("ies"):
            candidates.add(token[:-3] + "y")
        if len(token) >= 5 and token.endswith("ing"):
            base = self._trim_doubled_suffix(token[:-3])
            if len(base) >= 3:
                candidates.add(base)
        if len(token) >= 4 and token.endswith("ed"):
            base = self._trim_doubled_suffix(token[:-2])
            if len(base) >= 3:
                candidates.add(base)
        if len(token) >= 5 and token.endswith("es"):
            base = token[:-2]
            if len(base) >= 3:
                candidates.add(base)
        if len(token) >= 4 and token.endswith("s") and not token.endswith("ss"):
            base = token[:-1]
            if len(base) >= 3:
                candidates.add(base)
        return candidates

    def _trim_doubled_suffix(self, token: str) -> str:
        if len(token) >= 2 and token[-1] == token[-2] and token[-1] != "l":
            return token[:-1]
        return token

    def _semantic_candidate_is_eligible(self, *, query_plan: dict[str, Any], row: dict[str, Any]) -> bool:
        semantic_score = float(row.get("semantic_recall_score", 0.0))
        if semantic_score >= MIN_SEMANTIC_RECALL_SCORE:
            return True
        if semantic_score < MIN_SEMANTIC_RECALL_SCORE * 0.75:
            return False
        rescue_score = self._semantic_anchor_rescue_score(
            query_plan=query_plan,
            content=str(row["content"]),
            metadata=dict(row["metadata"]),
        )
        return rescue_score > 0.0

    def _semantic_candidate_rank_score(self, *, query_plan: dict[str, Any], row: dict[str, Any]) -> float:
        semantic_score = float(row.get("semantic_recall_score", 0.0))
        rescue_score = self._semantic_anchor_rescue_score(
            query_plan=query_plan,
            content=str(row["content"]),
            metadata=dict(row["metadata"]),
        )
        return semantic_score + rescue_score * 0.36

    def _semantic_anchor_rescue_score(
        self,
        *,
        query_plan: dict[str, Any],
        content: str,
        metadata: dict[str, Any],
    ) -> float:
        normalized_query_tokens = set(query_plan.get("normalized_tokens", []))
        normalized_anchor_tokens = set(query_plan.get("normalized_anchor_tokens", []))
        if not normalized_query_tokens and not normalized_anchor_tokens:
            return 0.0
        normalized_content_tokens = self._tokenize_normalized(content)
        normalized_summary_tokens = self._normalize_token_set(
            set(metadata.get("summary_tokens", [])) | set(metadata.get("keywords", []))
        )
        combined_tokens = normalized_content_tokens | normalized_summary_tokens
        if not combined_tokens:
            return 0.0
        query_coverage = len(normalized_query_tokens & combined_tokens) / max(len(normalized_query_tokens), 1)
        anchor_coverage = len(normalized_anchor_tokens & combined_tokens) / max(len(normalized_anchor_tokens), 1)
        return anchor_coverage * 0.7 + query_coverage * 0.3

    def _normalized_phrase_sequence(self, phrase: str) -> list[str]:
        return [self._canonical_token(token) for token in re.findall(r"[a-z0-9]+", phrase.casefold()) if len(token) > 1]

    def _normalized_anchor_phrase_matches(self, phrases: Iterable[str], sequence: list[str]) -> list[str]:
        matches: list[str] = []
        for phrase in phrases:
            normalized_phrase = self._normalized_phrase_sequence(str(phrase))
            if self._contains_phrase_sequence(sequence, normalized_phrase):
                matches.append(str(phrase))
        return self._dedupe_strings(matches)

    def _contains_phrase_sequence(self, sequence: list[str], phrase_tokens: list[str]) -> bool:
        if not sequence or not phrase_tokens or len(sequence) < len(phrase_tokens):
            return False
        window = len(phrase_tokens)
        for index in range(0, len(sequence) - window + 1):
            if sequence[index : index + window] == phrase_tokens:
                return True
        return False

    def _extract_keywords(self, text: str, *, limit: int) -> list[str]:
        counts: dict[str, int] = {}
        for token in re.findall(r"[a-z0-9]+", text.casefold()):
            if len(token) <= 2 or token in STOP_WORDS:
                continue
            counts[token] = counts.get(token, 0) + 1
        ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        return [token for token, _ in ranked[:limit]]

    def _decide_maintenance(
        self,
        *,
        user: dict[str, Any],
        session: dict[str, Any],
        user_message: str,
        assistant_message: str,
        force_consolidate: bool,
        force_profile: bool,
    ) -> dict[str, bool | list[str]]:
        reasons: list[str] = []
        consolidation_reasons: list[str] = []
        profile_refresh_reasons: list[str] = []
        profile_refresh_blockers: list[str] = []
        consolidated_event_count = int(session.get("consolidated_event_count", 0))
        pending = session.get("events", [])[consolidated_event_count:]
        pending_events = max(0, len(pending))
        existing_pages = len(session.get("pages", []))
        pending_character_count = sum(len(self._render_event(event)) for event in pending)
        substantial_pending_events = sum(1 for event in pending if len(self._render_event(event)) >= 220)
        lowered_user = user_message.casefold()
        lowered_assistant = assistant_message.casefold()
        milestone_detected = any(marker in lowered_user or marker in lowered_assistant for marker in MILESTONE_MARKERS)
        substantial_pending_batch = pending_events >= 3 and (
            pending_character_count >= 720 or substantial_pending_events >= 2
        )
        ongoing_session_followup = existing_pages > 0 and pending_events >= 3

        run_consolidation = force_consolidate
        if run_consolidation:
            consolidation_reasons.append("requested_consolidation")
        elif pending_events >= 4:
            run_consolidation = True
            consolidation_reasons.append("pending_event_threshold")
        elif pending_events >= 2 and milestone_detected:
            run_consolidation = True
            consolidation_reasons.append("milestone_signal")
        elif substantial_pending_batch:
            run_consolidation = True
            consolidation_reasons.append("substantial_pending_batch")
        elif ongoing_session_followup:
            run_consolidation = True
            consolidation_reasons.append("ongoing_session_followup")

        refresh_profile = force_profile
        profile = user.get("profile")
        profile_updated_at = ""
        profile_event_count = 0
        profile_session_event_counts: dict[str, int] = {}
        if isinstance(profile, dict):
            profile_updated_at = str(profile.get("updated_at", "")).strip()
            profile_event_count = int(profile.get("event_count", 0))
            raw_profile_session_counts = profile.get("session_event_counts", {})
            if isinstance(raw_profile_session_counts, dict):
                profile_session_event_counts = {
                    str(key): int(value)
                    for key, value in raw_profile_session_counts.items()
                    if isinstance(value, int)
                }
        latest_pending_timestamp = ""
        if pending:
            latest_pending_timestamp = str(pending[-1].get("created_at", "")).strip()
        current_event_count = len(session.get("events", []))
        total_event_count = self._user_event_count(user)
        profile_event_growth = max(0, total_event_count - profile_event_count)
        current_session_post_profile_events = 0
        other_session_post_profile_events = 0
        if profile_session_event_counts:
            for session_id, candidate_session in user.get("sessions", {}).items():
                if not isinstance(candidate_session, dict):
                    continue
                previous_event_count = int(profile_session_event_counts.get(str(session_id), 0))
                post_profile_events = max(0, len(candidate_session.get("events", [])) - previous_event_count)
                if candidate_session is session:
                    current_session_post_profile_events += post_profile_events
                else:
                    other_session_post_profile_events += post_profile_events
        elif profile_updated_at:
            for candidate_session in user.get("sessions", {}).values():
                if not isinstance(candidate_session, dict):
                    continue
                post_profile_events = sum(
                    1
                    for event in candidate_session.get("events", [])
                    if str(event.get("created_at", "")).strip() > profile_updated_at
                )
                if candidate_session is session:
                    current_session_post_profile_events += post_profile_events
                else:
                    other_session_post_profile_events += post_profile_events
        material_profile_drift = (
            profile_event_growth >= 4
            or pending_character_count >= 720
            or substantial_pending_events >= 2
        )
        milestone_profile_drift = milestone_detected and profile_event_growth >= 2
        profile_stale = bool(latest_pending_timestamp) and (
            not profile_updated_at
            or latest_pending_timestamp > profile_updated_at
            or total_event_count > profile_event_count
        )
        if refresh_profile:
            profile_refresh_reasons.append("requested_profile_refresh")
        else:
            profile_signal_detected = bool(self._extract_fact_candidates(user_message, PROFILE_FACT_MARKERS))
            assistant_signal_detected = bool(self._extract_fact_candidates(assistant_message, ASSISTANT_FACT_MARKERS))
            if profile_signal_detected:
                refresh_profile = True
                profile_refresh_reasons.append("profile_signal")
            elif assistant_signal_detected:
                refresh_profile = True
                profile_refresh_reasons.append("assistant_capability_signal")
            elif run_consolidation and profile_stale:
                if not profile_updated_at or material_profile_drift or milestone_profile_drift:
                    refresh_profile = True
                    if profile_updated_at:
                        profile_refresh_reasons.append("stale_profile_after_consolidation")
                    else:
                        profile_refresh_reasons.append("initial_profile_after_consolidation")
                else:
                    profile_refresh_blockers.append("stale_after_consolidation_without_material_drift")
            elif (
                profile_stale
                and material_profile_drift
                and pending_events > 0
                and other_session_post_profile_events > 0
            ):
                refresh_profile = True
                profile_refresh_reasons.append("accumulated_profile_drift")
            elif profile_stale and pending_events >= 3:
                if pending_character_count >= 480:
                    refresh_profile = True
                    profile_refresh_reasons.append("long_session_profile_drift")
                else:
                    profile_refresh_blockers.append("long_session_profile_drift_below_threshold")
            elif profile_stale and pending_events > 0:
                profile_refresh_blockers.append("pending_batch_below_profile_refresh_threshold")

        reasons.extend(consolidation_reasons)
        reasons.extend(profile_refresh_reasons)

        return {
            "run_consolidation": run_consolidation,
            "refresh_profile": refresh_profile,
            "reasons": self._dedupe_strings(reasons),
            "consolidation_reasons": self._dedupe_strings(consolidation_reasons),
            "profile_refresh_reasons": self._dedupe_strings(profile_refresh_reasons),
            "profile_refresh_blockers": self._dedupe_strings(profile_refresh_blockers),
            "pending_event_count": pending_events,
            "pending_character_count": pending_character_count,
            "substantial_pending_events": substantial_pending_events,
            "existing_page_count": existing_pages,
            "milestone_detected": milestone_detected,
            "substantial_pending_batch": substantial_pending_batch,
            "ongoing_session_followup": ongoing_session_followup,
            "session_event_count": current_event_count,
            "total_event_count": total_event_count,
            "profile_event_count": profile_event_count,
            "profile_event_growth": profile_event_growth,
            "current_session_post_profile_events": current_session_post_profile_events,
            "other_session_post_profile_events": other_session_post_profile_events,
            "profile_updated_at": profile_updated_at,
            "latest_pending_timestamp": latest_pending_timestamp,
            "profile_stale": profile_stale,
            "material_profile_drift": material_profile_drift,
            "milestone_profile_drift": milestone_profile_drift,
        }

    def _render_event(self, event: dict[str, Any]) -> str:
        user_message = str(event.get("user_message", "")).strip()
        assistant_message = str(event.get("assistant_message", "")).strip()
        created_at = str(event.get("created_at", "")).strip()
        parts = []
        if user_message:
            parts.append(f"User: {user_message}")
        if assistant_message:
            parts.append(f"Assistant: {assistant_message}")
        if created_at:
            parts.append(f"Time: {created_at}")
        return "\n".join(parts)

    def _chunked(self, values: list[dict[str, Any]], *, size: int) -> Iterable[list[dict[str, Any]]]:
        for index in range(0, len(values), size):
            yield values[index : index + size]

    def _dedupe_strings(self, values: list[str]) -> list[str]:
        deduped: list[str] = []
        seen: set[str] = set()
        for value in values:
            normalized = " ".join(value.split()).strip().casefold()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            deduped.append(" ".join(value.split()).strip())
        return deduped

    def _user_event_count(self, user: dict[str, Any]) -> int:
        total = 0
        for session in user.get("sessions", {}).values():
            if isinstance(session, dict):
                total += len(session.get("events", []))
        return total

    def _clip_text(self, value: str, *, limit: int) -> str:
        text = " ".join(value.split()).strip()
        if len(text) <= limit:
            return text
        return text[: limit - 3].rstrip() + "..."

    def _recency_bonus(self, timestamp: object) -> float:
        if not isinstance(timestamp, str) or not timestamp.strip():
            return 0.0
        try:
            parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError:
            return 0.0
        age_seconds = max((datetime.now(UTC) - parsed.astimezone(UTC)).total_seconds(), 0.0)
        if age_seconds <= 3600:
            return 0.08
        if age_seconds <= 86400:
            return 0.05
        if age_seconds <= 7 * 86400:
            return 0.02
        return 0.0

    def _timestamp(self) -> str:
        return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
