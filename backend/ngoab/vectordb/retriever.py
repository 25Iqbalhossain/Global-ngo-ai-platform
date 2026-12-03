from __future__ import annotations

import concurrent.futures
import hashlib
import os
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from typing import Any, List

from ngoab.config.settings import settings
from ngoab.embeddings.embedding_model import EmbeddingModel
from ngoab.utils.context_builder import build_context_text
from ngoab.utils.logger import logger
from ngoab.utils.text_utils import content_terms, extract_form_codes
from ngoab.vectordb.opensearch_store import OpenSearchStore


class Retriever:
    """
    Retrieval interface for dense/hybrid search plus optional cross-encoder reranking.

    Optimised pipeline (default thresholds, all configurable via env vars):
        RAG_VECTOR_K  = 24   – candidates from vector + keyword search
        RAG_RERANK_K  =  8   – top-N passed to the cross-encoder
        RAG_CONTEXT_K =  6   – final chunks forwarded to the LLM

    Reranking is skipped automatically when fewer than RAG_RERANK_K unique
    candidates are available, avoiding wasted cross-encoder calls.
    """

    VECTOR_ONLY_MODE = "vector_only"
    HYBRID_MODE = "hybrid"

    # Maximum number of query embeddings to keep in the LRU cache.
    _EMBED_CACHE_MAX: int = 128
    # Maximum number of (query, passage) cross-encoder score pairs to cache.
    # Each entry is a single float; 512 entries ~= negligible memory.
    _RERANKER_CACHE_MAX: int = 512

    # ------------------------------------------------------------------ #
    # M-4: Full-response FAQ cache                                          #
    # ------------------------------------------------------------------ #
    # Short-TTL cache keyed on normalized query text -> full reranked result
    # list. Only used for clearly generic (non-personalized, non-time-sensitive)
    # FAQ-style queries detected by an intent allow-list. Skipped entirely for
    # any query that touches session memory or conversation history.
    #
    # FAQ_CACHE_TTL_SECONDS: time-to-live (default 10 min). Override via env
    #   FAQ_CACHE_TTL_SECONDS in .env.
    # FAQ_CACHE_MAX: maximum cached entries (LRU eviction beyond this count).
    _FAQ_CACHE_TTL_SECONDS: float = float(
        os.environ.get("FAQ_CACHE_TTL_SECONDS", "600")
    )
    _FAQ_CACHE_MAX: int = 64

    # Allow-list of keyword patterns that identify cacheable FAQ intents.
    # Must be generic, non-personalized, and unlikely to be time-sensitive.
    # Keep this list small and conservative.
    _FAQ_CACHEABLE_PATTERNS = re.compile(
        r"\b(fd[- ]?1|payment|login|registration|certificate|otp|attach|upload|"
        r"ngoab|fee|portal|account|password|forgot|reset|submit|step|form)\b",
        re.IGNORECASE,
    )

    def __init__(self, vector_store: OpenSearchStore, embedding_model: EmbeddingModel):
        self.store = vector_store
        self.embedder = embedding_model
        self._reranker: Any | None = None
        self._reranker_attempted = False

        # Thread-safe LRU cache for query embeddings.
        self._embed_cache: OrderedDict[str, Any] = OrderedDict()
        self._embed_cache_lock = threading.Lock()

        # Thread-safe LRU cache for cross-encoder (query, passage) pair scores.
        # Avoids redundant model calls when overlapping candidates appear across
        # primary and fallback retrieval passes.
        self._reranker_cache: OrderedDict[str, float] = OrderedDict()
        self._reranker_cache_lock = threading.Lock()

        # M-4: Full-response FAQ cache: normalized_query -> (timestamp, results)
        self._faq_cache: OrderedDict[str, tuple[float, list[dict]]] = OrderedDict()
        self._faq_cache_lock = threading.Lock()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        retrieval_mode: str | None = None,
        allow_faq_cache: bool = True,
    ) -> List[dict]:
        """Retrieve chunks using vector-only or hybrid retrieval.

        Per-stage timing is emitted as structured INFO log lines:
            [Retriever][stage] name=<stage> elapsed_ms=<n>

        Parameters
        ----------
        allow_faq_cache:
            M-4: When True (default), the FAQ full-response cache is consulted
            before the expensive embedding+search path for generic, non-personalized
            queries. Pass False to bypass the cache (e.g., for session-specific or
            time-sensitive retrieval passes, or during benchmarking).
        """
        normalized_query = str(query or "").strip()
        if not normalized_query:
            return []

        k = top_k or settings.rag_vector_k
        mode = retrieval_mode or (
            self.HYBRID_MODE if settings.retrieval_hybrid_enabled else self.VECTOR_ONLY_MODE
        )
        use_hybrid = mode != self.VECTOR_ONLY_MODE

        # M-4: FAQ cache lookup --- only for generic, cacheable queries.
        faq_key: str | None = None
        if allow_faq_cache and self._is_faq_cacheable(normalized_query):
            faq_key = self._faq_cache_key(normalized_query, k)
            cached_results = self._faq_cache_get(faq_key)
            if cached_results is not None:
                logger.info(
                    "[Retriever] M-4: FAQ cache HIT. "
                    f"query='{normalized_query[:80]}' k={k} "
                    f"cached_results={len(cached_results)}"
                )
                return cached_results

        logger.info(
            "[Retriever] starting retrieve. "
            f"mode={mode} k={k} pid={os.getpid()} "
            f"store={self.store.index_name} total_vectors={self.store.total_vectors}"
        )

        # ── Stage 1: embedding ─────────────────────────────────────────
        t_embed_start = time.perf_counter()
        query_embedding = self._cached_embed(normalized_query)
        embed_ms = (time.perf_counter() - t_embed_start) * 1000
        logger.info(f"[Retriever][stage] name=embedding elapsed_ms={embed_ms:.1f}")

        # ── Stage 2: vector search (+ keyword search when hybrid) ──────
        t_search_start = time.perf_counter()
        results = self.store.search(
            query_embedding,
            top_k=k,
            query_text=normalized_query if use_hybrid else None,
        )
        search_ms = (time.perf_counter() - t_search_start) * 1000

        if use_hybrid:
            # OpenSearch hybrid search merges vector + BM25 internally.
            # We log it as a combined step; if the store exposes separate
            # timings we can split them here in a future iteration.
            logger.info(
                f"[Retriever][stage] name=vector_search elapsed_ms={search_ms:.1f}"
            )
            logger.info(
                f"[Retriever][stage] name=keyword_search elapsed_ms=0.0 "
                f"(merged with vector_search by OpenSearch hybrid query)"
            )
        else:
            logger.info(
                f"[Retriever][stage] name=vector_search elapsed_ms={search_ms:.1f}"
            )

        preview_sources = [r.get("source", "Unknown") for r in results[:3]]
        logger.info(
            f"[Retriever] retrieve complete. "
            f"mode={mode} k={k} returned={len(results)} "
            f"sources_preview={preview_sources} "
            f"embed_ms={embed_ms:.1f} search_ms={search_ms:.1f}"
        )

        # M-4: Populate FAQ cache for cacheable queries after a successful search.
        if faq_key is not None and results:
            self._faq_cache_set(faq_key, results)
            logger.info(
                "[Retriever] M-4: FAQ cache SET. "
                f"query='{normalized_query[:80]}' k={k} results={len(results)}"
            )

        return results

    def rerank(self, query: str, results: List[dict], top_k: int | None = None) -> List[dict]:
        """Rerank retrieved chunks by blending vector scores with cross-encoder
        (or heuristic fallback) scores.

        Optimisation guards
        -------------------
        * Deduplication: duplicate documents (same chunk_id / doc_id) are removed
          before any scoring.
        * Skip threshold: when the unique candidate count is below RAG_RERANK_K,
          reranking is skipped and results are returned ranked by their original
          vector score — avoiding a costly cross-encoder call on tiny candidate
          sets where it adds no value.

        Profiling output (always logged)
        ---------------------------------
            candidate_count        – raw input length before dedup
            unique_candidate_count – after dedup
            rerank_time            – wall-clock ms for the entire rerank call
            avg_time_per_document  – rerank_time / unique_candidate_count
        """
        if not results:
            return []
        if len(results) == 1:
            return results[: top_k or 1]

        normalized_query = str(query or "").strip()
        if not normalized_query:
            return results[: top_k or len(results)]

        t_rerank_start = time.perf_counter()

        candidate_count = len(results)

        # ── Stage 3: deduplication before reranking ───────────────────
        t_dedup_start = time.perf_counter()
        unique_results = self._deduplicate(results)
        dedup_ms = (time.perf_counter() - t_dedup_start) * 1000
        unique_candidate_count = len(unique_results)
        logger.info(
            f"[Retriever][stage] name=merge "
            f"candidate_count={candidate_count} unique_candidate_count={unique_candidate_count} "
            f"elapsed_ms={dedup_ms:.1f}"
        )

        # ── Skip-reranking guard ───────────────────────────────────────
        # The lexical re-scorer is essentially free (microseconds), so it now
        # always runs when there is something to compare. (It used to be
        # skipped below RAG_RERANK_K candidates, which silently disabled
        # section-title / form-code boosting on small result sets.)
        rerank_threshold = max(2, int(settings.rag_rerank_k))
        if unique_candidate_count < 2:
            sorted_results = sorted(unique_results, key=lambda x: float(x.get("score", 0.0)), reverse=True)
            limit = top_k or len(sorted_results)
            return sorted_results[:limit]

        # Clamp to rag_rerank_k — only score the best N candidates.
        candidates = unique_results[:rerank_threshold]
        actual_candidate_count = len(candidates)

        # ── Stage 4: cross-encoder scoring ────────────────────────────
        use_cross_encoder = (
            not settings.retrieval_low_latency_mode
            and settings.retrieval_reranker_enabled
        )
        t_ce_start = time.perf_counter()
        cross_encoder_scores = (
            self._cross_encoder_scores(normalized_query, candidates)
            if use_cross_encoder
            else []
        )
        ce_ms = (time.perf_counter() - t_ce_start) * 1000
        scorer_used = "cross_encoder_keyword_blend" if cross_encoder_scores else "keyword_affinity"
        logger.info(
            f"[Retriever][stage] name=cross_encoder "
            f"scorer={scorer_used} candidates={actual_candidate_count} "
            f"elapsed_ms={ce_ms:.1f}"
        )

        keyword_scores = self._keyword_affinity_scores(normalized_query, candidates)

        # ── Normalize and blend ────────────────────────────────────────
        v_weight, r_weight = self._blend_weights()
        ce_weight, kw_weight = self._reranker_blend_weights() if cross_encoder_scores else (0.0, 1.0)
        norm_vector = self._normalize_scores(
            [float(item.get("score", 0.0)) for item in candidates]
        )
        norm_cross_encoder = (
            self._normalize_scores(cross_encoder_scores)
            if cross_encoder_scores
            else [0.0] * len(candidates)
        )
        norm_keyword = self._normalize_scores(keyword_scores)

        ranked: list[dict[str, Any]] = []
        for item, v_score, ce_score, kw_score in zip(
            candidates, norm_vector, norm_cross_encoder, norm_keyword
        ):
            reranker_score = ce_weight * ce_score + kw_weight * kw_score
            merged = dict(item)
            merged["vector_score_norm"] = v_score
            merged["cross_encoder_score_norm"] = ce_score
            merged["keyword_affinity_score"] = kw_score
            merged["reranker_score"] = reranker_score
            merged["score"] = v_weight * v_score + r_weight * reranker_score
            ranked.append(merged)

        ranked.sort(key=lambda x: x["score"], reverse=True)
        limit = top_k or len(ranked)

        rerank_ms = (time.perf_counter() - t_rerank_start) * 1000
        avg_ms = rerank_ms / max(1, actual_candidate_count)
        logger.info(
            f"[Retriever][stage] name=rerank "
            f"scorer={scorer_used} "
            f"candidate_count={candidate_count} "
            f"unique_candidate_count={unique_candidate_count} "
            f"scored_count={actual_candidate_count} "
            f"returned={min(limit, len(ranked))} "
            f"rerank_time={rerank_ms:.1f}ms "
            f"avg_time_per_document={avg_ms:.2f}ms "
            f"v_weight={v_weight:.2f} r_weight={r_weight:.2f} "
            f"ce_weight={ce_weight:.2f} kw_weight={kw_weight:.2f} "
            f"skipped=False"
        )
        return ranked[:limit]

    # ------------------------------------------------------------------
    # Deduplication helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _dedupe_key(result: dict) -> str:
        """Stable identity key for a result document."""
        if result.get("_doc_id"):
            return f"doc::{result['_doc_id']}"
        if result.get("chunk_id"):
            return f"chunk::{result['chunk_id']}"
        source = str(result.get("source", ""))
        text = str(result.get("text", ""))[:220]
        return f"{source}::{text}"

    def _deduplicate(self, results: List[dict]) -> List[dict]:
        """Remove duplicate documents, keeping the first (highest-scored) occurrence."""
        seen: set[str] = set()
        unique: list[dict] = []
        for item in results:
            if not isinstance(item, dict):
                continue
            key = self._dedupe_key(item)
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)
        return unique

    # ------------------------------------------------------------------
    # Weight helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _reranker_blend_weights() -> tuple[float, float]:
        ce = max(0.0, min(1.0, float(settings.retrieval_cross_encoder_weight)))
        kw = max(0.0, min(1.0, float(settings.retrieval_keyword_affinity_weight)))
        total = ce + kw
        if total <= 0:
            return 0.7, 0.3
        return ce / total, kw / total

    @staticmethod
    def _blend_weights() -> tuple[float, float]:
        """Return normalized (vector_weight, reranker_weight) that always sum to 1.0."""
        vw = max(0.0, min(1.0, float(settings.retrieval_vector_weight)))
        rw = max(0.0, min(1.0, float(settings.retrieval_reranker_weight)))
        total = vw + rw
        if total <= 0:
            return 0.5, 0.5
        return vw / total, rw / total

    # ------------------------------------------------------------------
    # Cross-encoder scoring
    # ------------------------------------------------------------------

    def _cross_encoder_scores(self, query: str, results: List[dict]) -> list[float]:
        if not settings.retrieval_reranker_enabled:
            return []

        reranker = self._get_reranker()
        if reranker is None:
            return []

        passage_max = int(settings.reranker_passage_max_chars)
        batch_size  = int(settings.reranker_batch_size)
        timeout_sec = float(settings.reranker_timeout_seconds)

        scores: list[float] = [0.0] * len(results)

        # Separate cache hits from misses to avoid unnecessary model calls.
        pairs: list[list[str]] = []
        pair_indices: list[int] = []
        cache_key_prefix = hashlib.blake2b(query.encode("utf-8"), digest_size=8).hexdigest()

        for idx, item in enumerate(results):
            text = str(item.get("text", "")).strip()[:passage_max]
            if not text:
                continue
            cache_key = f"{cache_key_prefix}::{hashlib.blake2b(text.encode('utf-8'), digest_size=8).hexdigest()}"
            cached = self._reranker_cache_get(cache_key)
            if cached is not None:
                scores[idx] = cached
            else:
                pairs.append([query, text])
                pair_indices.append((idx, cache_key))

        if not pairs:
            return scores

        # Strip cache-key tuples for the actual model call.
        raw_indices = [t[0] for t in pair_indices]
        raw_keys    = [t[1] for t in pair_indices]

        def _predict() -> list[float]:
            raw = reranker.predict(
                pairs,
                batch_size=min(batch_size, len(pairs)),
                show_progress_bar=False,
            )
            return [float(s) for s in raw]

        try:
            # PERF FIX: use a long-lived executor and NEVER use `with` here.
            # `with ThreadPoolExecutor(...)` calls shutdown(wait=True) on exit, so
            # the request still blocked until the model finished even after the
            # timeout fired -- the timeout bounded nothing. With a shared
            # executor we return immediately on timeout and let the stray
            # inference finish in the background.
            future = self._get_rerank_executor().submit(_predict)
            try:
                raw_scores = future.result(timeout=timeout_sec)
            except concurrent.futures.TimeoutError:
                logger.warning(
                    f"[Retriever] Cross-encoder timed out after {timeout_sec}s; "
                    "falling back to keyword-affinity scores."
                )
                future.cancel()
                return []
        except Exception as exc:
            logger.warning(
                f"Cross-encoder reranking failed; using heuristic fallback. error={exc}"
            )
            return []

        # Populate scores array and fill cache.
        for i, (result_idx, cache_key) in enumerate(zip(raw_indices, raw_keys)):
            scores[result_idx] = raw_scores[i]
            self._reranker_cache_set(cache_key, raw_scores[i])

        return scores

    def _get_rerank_executor(self) -> concurrent.futures.ThreadPoolExecutor:
        """Single shared worker for cross-encoder inference (see PERF FIX above)."""
        executor = getattr(self, "_rerank_executor", None)
        if executor is None:
            executor = concurrent.futures.ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="reranker"
            )
            self._rerank_executor = executor
        return executor

    def _reranker_cache_get(self, key: str) -> float | None:
        """Return a cached cross-encoder score, or None on cache miss."""
        with self._reranker_cache_lock:
            if key in self._reranker_cache:
                self._reranker_cache.move_to_end(key)
                return self._reranker_cache[key]
        return None

    def _reranker_cache_set(self, key: str, score: float) -> None:
        """Insert a cross-encoder score into the LRU cache, evicting oldest if full."""
        with self._reranker_cache_lock:
            self._reranker_cache[key] = score
            self._reranker_cache.move_to_end(key)
            while len(self._reranker_cache) > self._RERANKER_CACHE_MAX:
                self._reranker_cache.popitem(last=False)


    def _get_reranker(self) -> Any | None:
        if self._reranker_attempted:
            return self._reranker

        self._reranker_attempted = True
        model_names = [
            str(settings.retrieval_reranker_model).strip(),
            str(getattr(settings, "retrieval_reranker_fallback_model", "")).strip(),
        ]
        model_names = [name for idx, name in enumerate(model_names) if name and name not in model_names[:idx]]
        if not model_names:
            return None

        try:
            from sentence_transformers import CrossEncoder  # type: ignore

            last_error: Exception | None = None
            for idx, model_name in enumerate(model_names):
                env_name = (
                    "RETRIEVAL_RERANKER_MODEL"
                    if idx == 0
                    else "RETRIEVAL_RERANKER_FALLBACK_MODEL"
                )
                model_source = (
                    settings.config_value_source(env_name)
                    if hasattr(settings, "config_value_source")
                    else "unknown"
                )
                logger.info(
                    "Resolved retrieval reranker model. "
                    f"model={model_name} source={model_source}"
                )
                try:
                    self._reranker = CrossEncoder(model_name)
                    logger.info(f"Loaded retrieval reranker model: {model_name}")
                    return self._reranker
                except Exception as exc:
                    last_error = exc
                    if idx < len(model_names) - 1:
                        logger.warning(
                            "Primary retrieval reranker failed to load; trying fallback. "
                            f"model={model_name} error={exc}"
                        )
                        continue
                    raise

        except Exception as exc:
            if "last_error" in locals() and last_error is not None:
                exc = last_error
            model_source = (
                settings.config_value_source("RETRIEVAL_RERANKER_MODEL")
                if hasattr(settings, "config_value_source")
                else "unknown"
            )
            logger.warning(
                "Failed to load retrieval reranker model. Falling back to heuristic reranking. "
                f"model={model_names[0]} source={model_source} error={exc}"
            )
            self._reranker = None

        return self._reranker

    # ------------------------------------------------------------------
    # Heuristic / utility helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _tokenize(text: str) -> set[str]:
        """Bangla-safe, stop-word-free, lightly stemmed term set.

        (The old ``\\w+`` tokenizer split every Bangla word into fragments, so
        lexical scoring on a Bangla manual was close to random.)
        """
        return content_terms(text, min_len=2)

    def _keyword_affinity_scores(self, query: str, results: List[dict]) -> list[float]:
        """Fast lexical relevance used instead of a (slow) cross-encoder.

        score = share of query terms found in the chunk
              + bonus for query terms found in the section title
              + form-code logic: a chunk from the FD-8 guide is boosted when the
                question is about FD-8 and demoted when it belongs to another
                form's guide.
        """
        query_terms = self._tokenize(query)
        if not query_terms:
            return [0.0 for _ in results]

        query_codes = extract_form_codes(query)
        scores: list[float] = []
        for item in results:
            text = str(item.get("text", ""))
            chunk_terms = self._tokenize(text)
            if not chunk_terms:
                scores.append(0.0)
                continue

            overlap = len(query_terms & chunk_terms) / max(1, len(query_terms))

            title = str(item.get("section_title") or item.get("section_heading") or "")
            title_terms = self._tokenize(title)
            title_hit = len(query_terms & title_terms) / max(1, len(query_terms)) if title_terms else 0.0

            score = overlap + 0.8 * title_hit

            if query_codes:
                guide = str(item.get("guide_title") or title)
                guide_codes = extract_form_codes(guide)
                if guide_codes:
                    if guide_codes & query_codes:
                        score += 0.6
                    else:
                        score -= 0.4
            scores.append(max(0.0, score))
        return scores

    @staticmethod
    def _normalize_scores(scores: list[float]) -> list[float]:
        if not scores:
            return []
        if len(scores) == 1:
            return [1.0]

        low = min(scores)
        high = max(scores)
        span = high - low
        if abs(span) < 1e-9:
            return [1.0 for _ in scores]
        return [(score - low) / span for score in scores]

    # ------------------------------------------------------------------
    # Embedding cache
    # ------------------------------------------------------------------

    def _cached_embed(self, text: str) -> Any:
        """Return the embedding for *text*, served from an LRU cache when possible."""
        cache_key = hashlib.blake2b(text.encode("utf-8"), digest_size=16).hexdigest()
        with self._embed_cache_lock:
            if cache_key in self._embed_cache:
                # Move to end (most-recently-used).
                self._embed_cache.move_to_end(cache_key)
                return self._embed_cache[cache_key]

        # Compute outside the lock to avoid blocking concurrent readers.
        embedding = self.embedder.embed_single(text)

        with self._embed_cache_lock:
            self._embed_cache[cache_key] = embedding
            # Evict the oldest entry if we exceed the cap.
            while len(self._embed_cache) > self._EMBED_CACHE_MAX:
                self._embed_cache.popitem(last=False)

        return embedding

    # ------------------------------------------------------------------
    # Context formatting
    # ------------------------------------------------------------------

    def format_context(self, results: List[dict]) -> str:
        """Format retrieved chunks into the LLM context (paragraph de-duplicated)."""
        if not results:
            return "No relevant information found in the knowledge base."
        return build_context_text(results)

    # ------------------------------------------------------------------
    # M-4: FAQ full-response cache helpers
    # ------------------------------------------------------------------

    def _is_faq_cacheable(self, query: str) -> bool:
        """Return True if query is a generic FAQ that is safe to cache.

        Conservative allow-list approach: only cache queries matching known
        NGOAB FAQ intent keywords AND NOT containing personal pronouns or
        session-specific markers. This avoids caching any query that might
        carry session state (e.g., 'my application', 'I submitted').
        """
        if not query:
            return False
        lower = query.lower()
        # Exclude session-specific / personalized queries
        session_markers = re.search(
            r"\b(my|i|me|mine|we|our|you|your|amar|amader|apnar)\b",
            lower,
        )
        if session_markers:
            return False
        # Must match at least one FAQ keyword
        return bool(self._FAQ_CACHEABLE_PATTERNS.search(query))

    @staticmethod
    def _faq_cache_key(query: str, k: int) -> str:
        """Stable cache key: NFC-normalized lower-case query + k."""
        normalized = unicodedata.normalize("NFC", query.lower().strip())
        raw = f"{k}::{normalized}"
        return hashlib.blake2b(raw.encode("utf-8"), digest_size=16).hexdigest()

    def _faq_cache_get(self, key: str) -> list[dict] | None:
        """Return cached results if present and within TTL, else None."""
        with self._faq_cache_lock:
            entry = self._faq_cache.get(key)
            if entry is None:
                return None
            ts, results = entry
            if (time.monotonic() - ts) > self._FAQ_CACHE_TTL_SECONDS:
                del self._faq_cache[key]
                return None
            self._faq_cache.move_to_end(key)
            return list(results)  # shallow copy to prevent mutation

    def _faq_cache_set(self, key: str, results: list[dict]) -> None:
        """Insert results into the FAQ cache with the current timestamp (LRU eviction)."""
        with self._faq_cache_lock:
            self._faq_cache[key] = (time.monotonic(), list(results))
            self._faq_cache.move_to_end(key)
            while len(self._faq_cache) > self._FAQ_CACHE_MAX:
                self._faq_cache.popitem(last=False)
