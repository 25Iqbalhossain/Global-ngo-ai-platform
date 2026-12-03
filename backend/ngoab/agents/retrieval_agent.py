from __future__ import annotations

import re
import time
from typing import Any, List

from ngoab.config.settings import settings
from ngoab.utils.banglish import strip_banglish_question_words
from ngoab.utils.logger import logger
from ngoab.utils.query_expander import Expansion, get_query_expander
from ngoab.utils.text_utils import content_terms, document_label
from ngoab.vectordb.retriever import Retriever


class RetrievalAgent:
    """
    Retrieval intelligence layer (no LLM calls, everything here is ~ms):

      1. query expansion  - maps English / Banglish / Bangla wording to the
                            Bangla terms used in the manual (QueryExpander)
      2. intent detection - fee / workflow / form / admin / general
      3. primary retrieval (hybrid BM25 + vector)
      4. fallback pass    - ONLY when the primary pass looks weak
      5. fast lexical re-scoring (section titles, form codes, term overlap)
      6. small-to-big     - top hits are widened to their neighbouring chunks

    Per-stage timing is emitted as INFO lines:
        [RetrievalAgent][stage] name=<stage> elapsed_ms=<n>
    """

    INTENT_FEE = "fee_lookup"
    INTENT_WORKFLOW = "workflow_lookup"
    INTENT_FORM = "form_lookup"
    INTENT_ADMIN = "admin_lookup"
    INTENT_ACCOUNT = "account_lookup"
    INTENT_GENERAL = "general_lookup"

    # Document diversity (see _ensure_document_diversity)
    DIVERSITY_MIN_RATIO = 0.45
    DIVERSITY_MAX_SWAPS = 2

    # Raw-wording pass (see _inject_raw_hits). The glossary can only help with words it
    # knows, and an over-eager glossary entry can pull retrieval away from the words the
    # user really typed. So whenever the query was rewritten we ALSO search with the
    # user's own words, and keep the best hits of that search. Any word that is in the
    # documents can then be found, whether or not it is in domain_vocabulary.json.
    RAW_PASS_ENABLED = True
    RAW_PASS_TOP_N = 3          # look at the best N raw hits ...
    RAW_PASS_MAX_INJECT = 2     # ... and add at most this many that the main pass missed

    # Process / "how do I ..." questions in English, Bangla and Banglish.
    _WORKFLOW_PATTERNS = re.compile(
        r"\bhow\s+(to|do|can|should)\b|\bsteps?\b|\bprocess\b|\bprocedure\b|\bworkflow\b|\bcomplete\b|"
        r"\bentire\b|\bfull\b|\bguide\b|\bstage\b|"
        r"\bkiv?h?abe\b|\bkibhabe\b|\bkemne\b|\bkemon\s+kore\b|\bdhap\b|\bdhaap\b|\bprokriya\b|\bporom\b|"
        r"কিভাবে|কীভাবে|কিভাবে|ধাপ|প্রক্রিয়া|পদ্ধতি|সম্পূর্ণ|নির্দেশিকা|কেমন করে",
        re.IGNORECASE,
    )

    # Rule / requirement phrasing in three languages.
    _CONDITIONAL_PATTERNS = re.compile(
        r"\bcan\s+i\b|\bwithout\b|\bmandatory\b|\brequired\b|\bmust\b|\bdo\s+i\s+need\b|\bis\s+it\s+required\b|"
        r"\bwhat\s+happens\s+if\b|\boptional\b|"
        r"\blagbe\b|\bchara\b|\bbaddhotamulok\b|\bjoruri\b|\bnah?\s+korle\b|\bna\s+korle\b|\bnoyto\b|"
        r"ছাড়া|বাধ্যতামূলক|আবশ্যিক|আবশ্যক|প্রয়োজন|না\s+করলে|না\s+হলে|লাগবে",
        re.IGNORECASE,
    )

    # "What is X?" style questions in English, Banglish and Bangla. The answer is
    # usually the definitions section of the Act ("NGO" means ...), whose wording
    # ("means", "defined", "সংজ্ঞা") never appears in a bare "ngo ki?" query.
    _DEFINITION_PATTERNS = re.compile(
        r"\bwhat\s+(?:is|are)\b|\bwhat\s+does\b.*\bmean\b|\bmeaning\s+of\b|\bdefine\b|\bdefinitions?\b|"
        r"\bsh?ongj?na\b|\bsangj?na\b|"
        r"\S+\s+kii?\s*\??\s*$|\bkake\s+bole\b|\bmane\s+ki\b|"
        r"সংজ্ঞা|কাকে\s+বলে|বলতে\s+(?:কী|কি)|মানে\s+(?:কী|কি)|\S+\s+(?:কী|কি)\s*\??\s*$",
        re.IGNORECASE,
    )
    _DEFINITION_TERMS = "means defined definition definitions interpretation সংজ্ঞা অর্থ বলতে"
    _DEFINITION_MAX_CONTENT_TERMS = 4   # "what is the NGO registration fee" is NOT a definition question

    def __init__(self, retriever: Retriever):
        self.retriever = retriever
        self.expander = get_query_expander()

    @staticmethod
    def _debug_dump(stage_name: str, results: list[dict], limit: int = 24) -> None:
        """Print rank, every score component (vector/cross-encoder/keyword/
        blended), chunk_id, section_title, and a text preview for each
        candidate at a pipeline stage.

        Enable with RETRIEVAL_DEBUG_LOG=true to see exactly where a query
        loses the right chunk:
          - Not in `primary_retrieval` or `fallback_retrieval` dump at all
            -> the retriever itself never found it (embedding/BM25 miss).
          - Present in retrieval dumps but not in `rerank_output`
            -> reranker discarded it (check its score components there).
          - Present in `rerank_output` but not `final_llm_context`
            -> it lost out to RAG_CONTEXT_K competition after reranking.
        """
        if not results:
            logger.info(f"[RetrievalAgent][debug][{stage_name}] (empty)")
            return

        def _f(item: dict, key: str) -> str:
            val = item.get(key)
            if val is None:
                return "n/a"
            try:
                return f"{float(val):.4f}"
            except (TypeError, ValueError):
                return str(val)

        for i, item in enumerate(results[:limit], start=1):
            chunk_id = item.get("chunk_id") or item.get("_doc_id") or "?"
            section = item.get("section_title") or "?"
            preview = str(item.get("text", "")).replace("\n", " ").strip()[:150]
            logger.info(
                f"[RetrievalAgent][debug][{stage_name}] "
                f"rank={i} "
                f"final_score={_f(item, 'score')} "
                f"cross_encoder={_f(item, 'cross_encoder_score_norm')} "
                f"vector={_f(item, 'vector_score_norm')} "
                f"keyword={_f(item, 'keyword_affinity_score')} "
                f"chunk_id={chunk_id} "
                f"section='{section}' "
                f"text='{preview}...'"
            )

    # ------------------------------------------------------------------ run
    def run(self, query: str, top_k: int | None = None, extra_context: str = "") -> List[dict]:
        """Main retrieval API used by orchestration paths."""
        return self.run_with_diagnostics(query=query, top_k=top_k, extra_context=extra_context)["results"]

    def run_with_diagnostics(
        self,
        query: str,
        top_k: int | None = None,
        extra_context: str = "",
    ) -> dict[str, Any]:
        """
        extra_context: text of the previous user question. When the current
        message is a short follow-up ("ar fee koto?", "এটার ধাপ কী?") it is
        appended so retrieval still knows what "it" refers to.
        """
        normalized_query = str(query or "").strip()
        if not normalized_query:
            return self._empty_result()

        t0 = time.perf_counter()

        retrieval_text = f"{normalized_query} {extra_context}".strip() if extra_context else normalized_query

        # ── Stage: query expansion (glossary, ~1 ms) ──────────────────
        t_rw = time.perf_counter()
        expansion: Expansion = self.expander.expand(retrieval_text)
        is_workflow_query = bool(self._WORKFLOW_PATTERNS.search(normalized_query)) or bool(
            {"step", "user_manual", "approval_flow"} & set(expansion.matched_ids)
        )
        intent = self._classify_intent(expansion, is_workflow_query)
        # Banglish question words ("ki", "koto" ...) are noise for retrieval: drop them
        # from the user's own wording (the glossary terms appended by the expander stay).
        expanded_text = expansion.expanded
        core_query = strip_banglish_question_words(normalized_query)
        if core_query != normalized_query and expanded_text.startswith(normalized_query):
            expanded_text = core_query + expanded_text[len(normalized_query):]
        base_rewritten = self._rewrite_query(expanded_text, normalized_query)
        rewritten_query = self._add_definition_terms(base_rewritten, normalized_query, intent)
        logger.info(
            f"[RetrievalAgent][stage] name=query_expand elapsed_ms={(time.perf_counter() - t_rw) * 1000:.1f} "
            f"intent={intent} matched={expansion.matched_ids} forms={sorted(expansion.form_codes)} "
            f"rewritten='{rewritten_query[:140]}'"
        )

        # ── RAG pipeline sizes ─────────────────────────────────────────
        vector_k = int(settings.rag_vector_k)
        fallback_k = int(settings.rag_fallback_k)
        rerank_k = int(settings.rag_rerank_k)
        context_k = int(settings.rag_context_k)
        if is_workflow_query:
            context_k = max(context_k, int(settings.rag_workflow_context_k))
            vector_k = max(vector_k, context_k * 2)
        if top_k is not None:
            context_k = top_k

        # ── Stage: primary retrieval ───────────────────────────────────
        t_primary = time.perf_counter()
        primary_results = self.retriever.retrieve(rewritten_query, top_k=vector_k)
        primary_ms = (time.perf_counter() - t_primary) * 1000
        logger.info(
            f"[RetrievalAgent][stage] name=primary_retrieval returned={len(primary_results)} elapsed_ms={primary_ms:.1f}"
        )
        if settings.retrieval_debug_log:
            self._debug_dump("primary_retrieval", primary_results)

        # ── Stage: fallback retrieval (only when primary is weak) ─────
        query_terms = content_terms(base_rewritten)
        weak_primary = self._is_weak_result(primary_results, query_terms)
        fallback_query = ""
        fallback_results: list[dict] = []
        fallback_used = False
        if weak_primary and settings.retrieval_fallback_enabled:
            fallback_query = self._fallback_query(normalized_query, expansion)
            if fallback_query and fallback_query != rewritten_query:
                t_fb = time.perf_counter()
                fallback_results = self.retriever.retrieve(fallback_query, top_k=fallback_k)
                fallback_used = True
                logger.info(
                    f"[RetrievalAgent][stage] name=fallback_retrieval primary_count={len(primary_results)} "
                    f"fallback_count={len(fallback_results)} elapsed_ms={(time.perf_counter() - t_fb) * 1000:.1f}"
                )

        # ── Stage: raw-wording pass (user's own words, no glossary terms) ─
        raw_query = ""
        raw_results: list[dict] = []
        if self.RAW_PASS_ENABLED:
            raw_query = strip_banglish_question_words(retrieval_text).strip() or retrieval_text
            if raw_query and raw_query != rewritten_query.strip():
                t_raw = time.perf_counter()
                try:
                    raw_results = self.retriever.retrieve(raw_query, top_k=fallback_k)
                except Exception as exc:  # the extra pass must never break a chat
                    logger.warning(f"[RetrievalAgent] raw-wording pass failed: {exc}")
                    raw_results = []
                logger.info(
                    f"[RetrievalAgent][stage] name=raw_pass returned={len(raw_results)} "
                    f"elapsed_ms={(time.perf_counter() - t_raw) * 1000:.1f} raw='{raw_query[:100]}'"
                )

        # ── Stage: merge + dedup ───────────────────────────────────────
        merged = self._merge_results(primary_results, fallback_results)
        candidates_for_rerank = merged[:rerank_k]

        # ── Stage: rerank (fast lexical by default) ───────────────────
        t_rr = time.perf_counter()
        rerank_scored = self.retriever.rerank(rewritten_query, candidates_for_rerank, top_k=rerank_k)
        reranked = self._ensure_document_diversity(rerank_scored, context_k)
        reranked = self._inject_raw_hits(reranked, raw_results, context_k)
        logger.info(
            f"[RetrievalAgent][stage] name=rerank candidates={len(candidates_for_rerank)} "
            f"returned_to_llm={len(reranked)} elapsed_ms={(time.perf_counter() - t_rr) * 1000:.1f}"
        )
        if settings.retrieval_debug_log:
            self._debug_dump("rerank_output", rerank_scored)
            self._debug_dump(f"final_llm_context (top {context_k})", reranked)

        # Document order for process questions, so steps arrive 1,2,3...
        if is_workflow_query:
            reranked.sort(key=lambda c: (str(c.get("source", "")), int(c.get("chunk_index") or 0)))

        # Small-to-big: widen only the two best hits to their neighbouring
        # chunks. Widening every hit made prompts 3-5x longer (= slower).
        for rank, chunk in enumerate(reranked):
            chunk["_rank_for_context"] = rank
        best_two = {id(c) for c in sorted(reranked, key=lambda c: -float(c.get("score", 0.0)))[:2]}
        for chunk in reranked:
            title = str(chunk.get("section_title") or "").strip()
            if id(chunk) in best_two and chunk.get("parent_section_text"):
                body = str(chunk["parent_section_text"])
            else:
                body = str(chunk.get("text", ""))
            if title and not body.lstrip().startswith("[Section:"):
                body = f"[Section: {title}]\n{body}"
            # Tell the LLM WHICH document each excerpt comes from (manual / law / SRS ...).
            label = document_label(str(chunk.get("source", "")))
            if label and not body.lstrip().startswith("[Document:"):
                body = f"[Document: {label}]\n{body}"
            chunk["text"] = body

        best_overlap = self._best_overlap(reranked, query_terms)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        logger.info(
            "[RetrievalAgent] retrieval complete. "
            f"intent={intent} primary={len(primary_results)} fallback={len(fallback_results)} "
            f"merged={len(merged)} returned={len(reranked)} fallback_used={fallback_used} "
            f"best_overlap={best_overlap:.2f} elapsed_ms={elapsed_ms:.1f}"
        )

        return {
            "results": reranked,
            "intent": intent,
            "rewritten_query": rewritten_query,
            "fallback_query": fallback_query,
            "fallback_used": fallback_used,
            "primary_count": len(primary_results),
            "fallback_count": len(fallback_results),
            "raw_query": raw_query,
            "raw_count": len(raw_results),
            "expansion": expansion,
            "is_workflow": is_workflow_query,
            "best_overlap": best_overlap,
        }

    @staticmethod
    def _empty_result() -> dict[str, Any]:
        return {
            "results": [],
            "intent": RetrievalAgent.INTENT_GENERAL,
            "rewritten_query": "",
            "fallback_query": "",
            "fallback_used": False,
            "primary_count": 0,
            "fallback_count": 0,
            "expansion": None,
            "is_workflow": False,
            "best_overlap": 0.0,
        }

    # ----------------------------------------------------------- helpers
    @staticmethod
    def _ensure_document_diversity(ranked: list[dict], k: int) -> list[dict]:
        """Top-k, but never let one document crowd out another relevant one.

        The knowledge base mixes several documents (portal manual, law/gazette,
        SRS ...). A question such as "how long is the registration certificate
        valid?" matches the manual's certificate pages strongly, while the
        answer lives in the Act. If the best chunk of a document that is not
        represented in the top-k scores at least DIVERSITY_MIN_RATIO of the top
        score, it replaces the weakest chunk of the most over-represented
        document (the first two results are never evicted). At most
        DIVERSITY_MAX_SWAPS swaps, so a clearly single-document question is
        left alone.
        """
        top = list(ranked[:k])
        if len(ranked) <= k or k < 3:
            return top

        def doc_of(item: dict) -> str:
            return str(item.get("source", ""))

        best_score = float(top[0].get("score", 0.0)) if top else 0.0
        if best_score <= 0:
            return top

        swaps = 0
        for candidate in ranked[k:]:
            if swaps >= RetrievalAgent.DIVERSITY_MAX_SWAPS:
                break
            doc = doc_of(candidate)
            if not doc or any(doc_of(t) == doc for t in top):
                continue
            if float(candidate.get("score", 0.0)) < RetrievalAgent.DIVERSITY_MIN_RATIO * best_score:
                continue
            counts: dict[str, int] = {}
            for item in top:
                counts[doc_of(item)] = counts.get(doc_of(item), 0) + 1
            crowded = [d for d, n in counts.items() if n >= 2]
            if not crowded:
                continue
            victim_index = None
            for index in range(len(top) - 1, 1, -1):          # never evict ranks 1-2
                if doc_of(top[index]) in crowded:
                    victim_index = index
                    break
            if victim_index is None:
                continue
            top[victim_index] = candidate
            swaps += 1
        return top

    def _inject_raw_hits(self, ranked: list[dict], raw_results: list[dict], k: int) -> list[dict]:
        """Make sure the best hits for the user's own wording reach the LLM.

        Takes the top RAW_PASS_TOP_N results of the raw-wording search; up to
        RAW_PASS_MAX_INJECT of them that are not already in ``ranked`` are added
        (appended while there is room, otherwise they replace the weakest chunks).
        The first two chunks are never evicted.
        """
        if not raw_results:
            return ranked
        have = {self._dedupe_key(c) for c in ranked}
        picks: list[dict] = []
        for item in raw_results[: self.RAW_PASS_TOP_N]:
            if not isinstance(item, dict) or not str(item.get("text", "")).strip():
                continue
            key = self._dedupe_key(item)
            if key in have:
                continue
            have.add(key)
            picks.append(item)
            if len(picks) >= self.RAW_PASS_MAX_INJECT:
                break
        if not picks:
            return ranked

        out = list(ranked)
        victim = len(out) - 1
        for item in picks:
            if len(out) < k:
                out.append(item)
            elif victim >= 2:
                out[victim] = item
                victim -= 1
            else:
                break
        logger.info(f"[RetrievalAgent] raw pass added {len(picks)} chunk(s) the expanded query missed.")
        return out

    def _classify_intent(self, expansion: Expansion, is_workflow: bool) -> str:
        ids = set(expansion.matched_ids)
        if ids & {"fee", "vat", "payment", "challan", "sonali", "bkash", "manual_payment"}:
            return self.INTENT_FEE
        if ids & {"admin_panel", "super_admin", "desks", "user_management", "designation", "exchange_rate", "ministry"}:
            return self.INTENT_ADMIN
        if ids & {"login", "password", "forgot_password", "otp", "captcha", "account", "email", "verification", "registration_id"}:
            return self.INTENT_ACCOUNT
        if is_workflow:
            return self.INTENT_WORKFLOW
        if expansion.form_codes or ids & {"form", "fd1", "fd2", "fd6", "fd7", "fd8", "fd9", "fd91"}:
            return self.INTENT_FORM
        return self.INTENT_GENERAL

    def _rewrite_query(self, expanded: str, original: str) -> str:
        """Expanded query + rule-question augmentation."""
        if self._CONDITIONAL_PATTERNS.search(original):
            return f"{expanded} বাধ্যতামূলক আবশ্যিক প্রয়োজনীয় requirement"
        return expanded

    def _add_definition_terms(self, rewritten: str, original: str, intent: str) -> str:
        """Append definition wording for short "what is X?" / "X ki?" questions.

        Only for general lookups (fee / form / admin / account / workflow
        questions keep their own intent) and short queries, so "what is the
        registration fee?" is untouched.
        """
        if intent != self.INTENT_GENERAL or not self._DEFINITION_PATTERNS.search(original):
            return rewritten
        if len(content_terms(original)) > self._DEFINITION_MAX_CONTENT_TERMS:
            return rewritten
        return f"{rewritten} {self._DEFINITION_TERMS}"

    def _fallback_query(self, query: str, expansion: Expansion) -> str:
        """Broader second attempt: original words + portal name + intent terms."""
        base = expansion.expanded or query
        return f"{base} NGOAB এনজিও বিষয়ক ব্যুরো পোর্টাল ব্যবহারের নির্দেশিকা".strip()

    @staticmethod
    def _best_overlap(results: list[dict], query_terms: set[str]) -> float:
        if not results or not query_terms:
            return 0.0
        best = 0.0
        for item in results[:5]:
            text_terms = content_terms(str(item.get("text", "")))
            if text_terms:
                best = max(best, len(query_terms & text_terms) / len(query_terms))
        return best

    def _is_weak_result(self, results: list[dict], query_terms: set[str]) -> bool:
        """Weak = nothing returned, or none of the top hits shares any query term.

        (The old rule compared an RRF score (~0.03 max) to a 0.30 threshold, so
        EVERY query was judged "weak" and paid for a second retrieval pass.)
        """
        if not results:
            return True
        if not query_terms:
            return False
        for item in results[:3]:
            if query_terms & content_terms(str(item.get("text", ""))):
                return False
        return True

    @staticmethod
    def _dedupe_key(result: dict[str, Any]) -> str:
        if result.get("_doc_id"):
            return f"doc::{result['_doc_id']}"
        if result.get("chunk_id"):
            return f"chunk::{result['chunk_id']}"
        source = str(result.get("source", ""))
        text = str(result.get("text", ""))[:220]
        return f"{source}::{text}"

    def _merge_results(self, primary: list[dict], fallback: list[dict]) -> list[dict]:
        merged: list[dict] = []
        seen: set[str] = set()
        for item in [*primary, *fallback]:
            if not isinstance(item, dict):
                continue
            key = self._dedupe_key(item)
            if key in seen:
                continue
            seen.add(key)
            merged.append(item)
        return merged

    # Kept so existing admin/reload hooks keep working.
    def reload_vocabulary(self):
        logger.info("[RetrievalAgent] typo vocabulary is no longer used (glossary expansion replaced it).")

    def reload_domain_vocabulary(self):
        from ngoab.utils import query_expander as qe

        qe._expander = None
        self.expander = get_query_expander()
        logger.info("[RetrievalAgent] domain vocabulary reloaded.")
