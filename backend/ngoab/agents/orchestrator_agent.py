"""
OrchestratorAgent - one fast, linear pipeline.

    question
      |-- 0. empty?                      -> localized prompt                  (0 LLM calls)
      |-- 1. small talk (hi / thanks)    -> instant localized reply           (0 LLM calls)
      |-- 1b. official FAQ question      -> fixed FAQ answer (prompts/faq.py)  (0 LLM calls)
      |-- 1c. Bidhimala 2026 lookup      -> fixed rule/fee/form text (prompts/bidhimala.py) (0 LLM calls)
      |-- 2. chat-memory question        -> answered from memory              (0 LLM calls)
      |-- 3. retrieval (expand -> hybrid search -> fast re-score)             (0 LLM calls, ~0.2-0.5 s)
      |-- 4. nothing found               -> polished localized fallback       (0 LLM calls)
      '-- 5. ONE streamed gpt-4o-mini call
             |-- real answer             -> streamed to the user
             '-- __NOT_IN_MANUAL__ / __OUT_OF_SCOPE__
                                         -> polished localized fallback       (0 extra LLM calls)

The previous pipeline could make up to FOUR sequential OpenAI calls for one
question (greeting check, answer, retry with the next chunk window, fallback
agent). Now it is at most ONE, which is what makes 5-6 s responses reliable.

The reply language is resolved once per request (session-aware) and used by
every branch, so a Banglish question always gets a Banglish answer, including
Banglish fallbacks and Banglish memory answers.
"""
from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from typing import Any, AsyncIterator

from ngoab.agents.fallback_agent import FallbackAgent, related_titles_from_chunks
from ngoab.agents.greeting_agent import smalltalk_reply
from ngoab.agents.reasoning_agent import ReasoningAgent
from ngoab.agents.retrieval_agent import RetrievalAgent
from ngoab.agents.web_agent import WebAgent
from ngoab.config.settings import settings
from ngoab.memory.models import MemorySnapshot
from ngoab.memory.query_router import is_memory_query
from ngoab.prompts.bidhimala import bidhimala_reply
from ngoab.prompts.faq import faq_reply
from ngoab.prompts.system_prompt import NOT_IN_MANUAL_TOKEN, OUT_OF_SCOPE_TOKEN
from ngoab.retrieval.answer_verifier import AnswerVerifier
from ngoab.retrieval.entity_validator import EntityValidator
from ngoab.utils.language_detector import detect_language, get_fallback_message
from ngoab.utils.logger import logger
from ngoab.utils.response_sanitizer import StreamingSanitizer, sanitize_chat_response
from ngoab.utils.text_utils import extract_form_codes, tokenize
from ngoab.vectordb.retriever import Retriever

_SESSION_LANG_MAX = 2000

# Words that signal "this refers to the previous question".
_FOLLOWUP_MARKERS = frozenset(
    """
    it its that this those these they them above previous same also more another next then again
    eta ota er tar tader tahole aro aar porer ager oi ei tarpor abar etar otar ota-ki eta-ki
    এটা এটি ওটা ওটি এর তার তাদের ওই ঐ এই তাহলে আরও আরো পরের আগের এরপর তারপর আবার ওটার এটার
    """.split()
)


class OrchestratorAgent:
    # Compatibility aliases (older tests / callers).
    FALLBACK_TOKEN = NOT_IN_MANUAL_TOKEN
    NOT_IN_MANUAL_TOKEN = NOT_IN_MANUAL_TOKEN
    OUT_OF_SCOPE_TOKEN = OUT_OF_SCOPE_TOKEN
    MAX_REASONING_ATTEMPTS = 1  # one LLM call per question, by design

    # Hard ceiling of chunks that may reach the LLM. Process questions get the
    # larger workflow window; everything else uses RAG_CONTEXT_K.
    MAX_RELEVANT_CHUNKS = max(1, int(settings.rag_context_k), int(settings.rag_workflow_context_k))

    def __init__(
        self,
        retrieval_agent: RetrievalAgent,
        web_agent: WebAgent,
        reasoning_agent: ReasoningAgent,
        retriever: Retriever,
        greeting_agent=None,
        fallback_agent=None,
    ):
        self.retrieval_agent = retrieval_agent
        self.web_agent = web_agent
        self.reasoning_agent = reasoning_agent
        self.retriever = retriever
        self.greeting_agent = greeting_agent
        self.fallback_agent = fallback_agent or FallbackAgent()

        # Optional, log-only diagnostics (off by default - see settings).
        self._entity_validator = EntityValidator(
            score_penalty=float(settings.entity_score_penalty), strict=True
        )
        self._answer_verifier = AnswerVerifier(strict=True)

        # session_id -> in-flight background record_turn task
        self._pending_records: dict[str, asyncio.Task] = {}
        # session_id -> language of the previous turn (for very short follow-ups)
        self._session_lang: "OrderedDict[str, str]" = OrderedDict()

        logger.info("OrchestratorAgent initialized.")

    # ------------------------------------------------------------------
    # small helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _normalize_answer(answer: Any) -> str:
        if isinstance(answer, str):
            return answer.strip()
        if answer is None:
            return ""
        return str(answer).strip()

    @staticmethod
    def _chunk_event(text: str) -> dict:
        return {"type": "chunk", "text": text}

    @staticmethod
    def _done_event(sources: list[str] | None = None, context_chunks: int = 0) -> dict:
        return {"type": "done", "sources": sources or [], "context_chunks": context_chunks}

    def _resolve_language(self, query: str, session_id: str | None) -> str:
        previous = self._session_lang.get(session_id) if session_id else None
        lang = detect_language(query, previous)
        if session_id:
            self._session_lang[session_id] = lang
            self._session_lang.move_to_end(session_id)
            while len(self._session_lang) > _SESSION_LANG_MAX:
                self._session_lang.popitem(last=False)
        return lang

    async def _load_snapshot(self, session_id: str | None) -> MemorySnapshot | None:
        loader = getattr(self.reasoning_agent, "_load_memory_snapshot", None)
        if loader is None or not session_id:
            return None
        try:
            return await loader(session_id)
        except Exception as exc:  # memory must never break a chat
            logger.warning(f"[Orchestrator] memory snapshot unavailable: {exc}")
            return None

    def _followup_context(self, query: str, snapshot: MemorySnapshot | None) -> str:
        """Previous user question, when the current one is a short follow-up."""
        if not settings.followup_context_enabled or snapshot is None or not snapshot.recent_turns:
            return ""
        if extract_form_codes(query):
            return ""  # the user named the form explicitly
        tokens = tokenize(query)
        has_marker = any(tok in _FOLLOWUP_MARKERS for tok in tokens)
        if not has_marker and len(tokens) > 3:
            return ""
        previous = (snapshot.recent_turns[-1].user or "").strip()
        return previous[:160]

    def _record_turn_background(self, query: str, answer: str, session_id: str | None) -> None:
        """Save the turn without making the user wait for it."""
        if not session_id:
            return

        async def _job() -> None:
            try:
                await self.reasoning_agent.record_turn(query, answer, session_id)
            except Exception as exc:
                logger.warning(f"[Orchestrator] background record_turn failed: {exc}")

        task = asyncio.create_task(_job())
        self._pending_records[session_id] = task

        def _cleanup(done: "asyncio.Task") -> None:
            if self._pending_records.get(session_id) is done:
                self._pending_records.pop(session_id, None)

        task.add_done_callback(_cleanup)

    async def _wait_pending_record(self, session_id: str | None) -> None:
        task = self._pending_records.get(session_id) if session_id else None
        if task is None or task.done():
            return
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=3.0)
        except Exception:
            pass

    @staticmethod
    def _token_state(probe: str) -> str:
        """'fallback_nim' | 'fallback_oos' | 'wait' | 'answer' for the text so far."""
        probe = probe.lstrip()
        if not probe:
            return "wait"
        if probe.startswith(NOT_IN_MANUAL_TOKEN):
            return "fallback_nim"
        if probe.startswith(OUT_OF_SCOPE_TOKEN):
            return "fallback_oos"
        if NOT_IN_MANUAL_TOKEN.startswith(probe) or OUT_OF_SCOPE_TOKEN.startswith(probe):
            return "wait"
        return "answer"

    @staticmethod
    def _is_strict_query(intent: str, expansion) -> bool:
        """Fee / number / duration questions use the verbatim-extraction prompt."""
        if intent == RetrievalAgent.INTENT_FEE:
            return True
        ids = set(getattr(expansion, "matched_ids", []) or [])
        return bool(ids & {"time_limit", "file_format", "taka", "vat"})

    def _fallback_message(
        self, kind: str, lang: str, chunks: list[dict], best_overlap: float, portal_term: bool = False
    ) -> str:
        """Related-section suggestions are only shown when the question contains a
        recognised portal term AND the retrieved sections really overlap with it,
        so an unrelated question never gets random-looking suggestions."""
        related: list[str] | None = None
        if kind == "no_info" and portal_term and best_overlap >= 0.2:
            ranked = sorted(chunks, key=lambda c: -float(c.get("score", 0.0)))
            related = related_titles_from_chunks(ranked, limit=3) or None
        return FallbackAgent.message(kind=kind, lang=lang, related_titles=related)

    # ------------------------------------------------------------------
    # retrieval (+ optional URL chunks)
    # ------------------------------------------------------------------
    async def _retrieve(self, query: str, extra_context: str) -> dict[str, Any]:
        top_k = int(settings.rag_vector_k)
        try:
            if hasattr(self.retrieval_agent, "run_with_diagnostics"):
                diag = await asyncio.to_thread(
                    self.retrieval_agent.run_with_diagnostics, query, top_k, extra_context
                )
            else:
                diag = {"results": await asyncio.to_thread(self.retrieval_agent.run, query, top_k) or []}
        except Exception as exc:
            logger.error(f"[Orchestrator] Retrieval failed: {exc}", exc_info=True)
            diag = {"results": [], "error": str(exc)}

        results = diag.get("results") or []
        if not isinstance(results, list):
            results = []
        diag["results"] = [c for c in results if isinstance(c, dict) and str(c.get("text", "")).strip()]
        return diag

    async def _web_chunks(self, query: str) -> tuple[list[dict], str | None]:
        """Chunks scraped from URLs in the query. Returns (chunks, plain_message)."""
        urls = self.web_agent.extract_urls(query)
        if not urls:
            return [], None
        logger.info(f"[Orchestrator] Detected {len(urls)} URL(s); invoking WebAgent.")
        scraped = await asyncio.to_thread(self.web_agent.run, urls, 3)
        if isinstance(scraped, str):
            return [], scraped
        return (
            [
                {"text": p.get("text", ""), "source": p.get("url", ""), "source_type": "web", "score": 1.0}
                for p in scraped
            ],
            None,
        )

    # ------------------------------------------------------------------
    # main streaming pipeline
    # ------------------------------------------------------------------
    async def run_stream(self, query: str, session_id: str | None = None) -> AsyncIterator[dict]:
        """Yields {"type": "chunk", "text"} events and one {"type": "done", ...} event."""
        t_start = time.perf_counter()
        query = (query or "").strip()
        logger.info(f"[Orchestrator] Received query: '{query[:200]}'")

        lang = self._resolve_language(query, session_id)

        # 0. empty
        if not query:
            yield self._chunk_event(get_fallback_message(lang, "empty_query"))
            yield self._done_event()
            return

        await self._wait_pending_record(session_id)

        # 1. small talk - instant, no LLM
        small = smalltalk_reply(query, lang)
        if small:
            small = sanitize_chat_response(small)
            self._record_turn_background(query, small, session_id)
            yield self._chunk_event(small)
            yield self._done_event()
            return

        # 1b. the 13 official FAQs - fixed answer, no retrieval, no LLM
        faq = faq_reply(query, lang)
        if faq:
            self._record_turn_background(query, faq, session_id)
            yield self._chunk_event(faq)
            yield self._done_event()
            return

        # 1c. Bidhimala 2026 (rule / schedule / fee / form / quick fact) - fixed Bangla text, no LLM.
        #     Returns None for anything else, so every other question continues below unchanged.
        bidhimala = bidhimala_reply(query, lang)
        if bidhimala:
            self._record_turn_background(query, bidhimala, session_id)
            yield self._chunk_event(bidhimala)
            yield self._done_event()
            return

        # 2. chat-memory questions - no LLM
        if is_memory_query(query):
            memory_answer = sanitize_chat_response(
                self._normalize_answer(
                    await self.reasoning_agent.answer_from_memory(query=query, session_id=session_id, lang=lang)
                )
            )
            self._record_turn_background(query, memory_answer, session_id)
            yield self._chunk_event(memory_answer)
            yield self._done_event()
            return

        # 3. retrieval
        snapshot = await self._load_snapshot(session_id)
        extra_context = self._followup_context(query, snapshot)

        t_ret = time.perf_counter()
        diag = await self._retrieve(query, extra_context)
        retrieval_ms = (time.perf_counter() - t_ret) * 1000
        relevant = diag["results"]
        expansion = diag.get("expansion")
        intent = diag.get("intent", "")
        best_overlap = float(diag.get("best_overlap", 0.0) or 0.0)
        is_workflow = bool(diag.get("is_workflow", False))

        if settings.entity_validator_enabled and relevant:
            relevant = self._entity_validator.validate(query=query, chunks=relevant)

        web_chunks, web_message = await self._web_chunks(query)
        if web_message is not None:
            msg = sanitize_chat_response(web_message) or get_fallback_message(lang, "web_disabled")
            self._record_turn_background(query, msg, session_id)
            yield self._chunk_event(msg)
            yield self._done_event()
            return

        cap = int(settings.rag_workflow_context_k) if is_workflow else int(settings.rag_context_k)
        used_chunks = (relevant + web_chunks)[: max(cap, 1)]

        # 4. nothing retrieved -> polished fallback, no LLM
        if not used_chunks:
            kind = "no_context" if (expansion is not None and getattr(expansion, "in_scope_hint", False)) else "out_of_scope"
            if expansion is None:
                kind = "no_context"
            answer = self._fallback_message(kind, lang, [], 0.0)
            self._record_turn_background(query, answer, session_id)
            yield self._chunk_event(answer)
            yield self._done_event()
            return

        # 5. ONE streamed LLM call
        context = self.retriever.format_context(used_chunks)
        strict = self._is_strict_query(intent, expansion)

        sanitizer = StreamingSanitizer()
        held = ""
        decided = False
        fallback_kind: str | None = None
        full_raw = ""
        emitted_any = False
        first_text_ms: float | None = None
        t_llm = time.perf_counter()

        stream = self.reasoning_agent.run_stream(
            query=query,
            context=context,
            session_id=session_id,
            retrieved_chunks=used_chunks,
            strict_mode=strict,
            lang=lang,
            snapshot=snapshot,
        )
        try:
            async for piece in stream:
                if not piece:
                    continue
                full_raw += piece
                if not decided:
                    held += piece
                    state = self._token_state(held)
                    if state == "wait":
                        continue
                    if state in ("fallback_nim", "fallback_oos"):
                        fallback_kind = "no_info" if state == "fallback_nim" else "out_of_scope"
                        break
                    decided = True
                    out = sanitizer.feed(held)
                    held = ""
                else:
                    out = sanitizer.feed(piece)
                if out:
                    if first_text_ms is None:
                        first_text_ms = (time.perf_counter() - t_llm) * 1000
                    emitted_any = True
                    yield self._chunk_event(out)
        except Exception as exc:
            if emitted_any:
                raise  # text already on screen; the API layer reports the cut
            logger.warning(f"[Orchestrator] LLM stream failed before first text: {exc}. One non-stream retry.")
            non_stream = self._normalize_answer(
                await self.reasoning_agent.run(
                    query=query,
                    context=context,
                    session_id=session_id,
                    retrieved_chunks=used_chunks,
                    strict_mode=strict,
                    lang=lang,
                    snapshot=snapshot,
                )
            )
            full_raw = non_stream
            state = self._token_state(non_stream)
            if not non_stream:
                fallback_kind = "no_info"
            elif state == "fallback_nim":
                fallback_kind = "no_info"
            elif state == "fallback_oos":
                fallback_kind = "out_of_scope"
            else:
                decided = True
                emitted_any = True
                yield self._chunk_event(sanitize_chat_response(non_stream))
        finally:
            aclose = getattr(stream, "aclose", None)
            if aclose is not None:
                try:
                    await aclose()
                except Exception:
                    pass

        # Very short answer that never left the "could be a token" hold state.
        if fallback_kind is None and not decided and held.strip():
            decided = True
            out = sanitizer.feed(held)
            if out:
                emitted_any = True
                yield self._chunk_event(out)

        # Always flush: a short, single-line answer (no newline, no sentence end
        # followed by whitespace) stays buffered inside the sanitizer and would
        # otherwise never be sent, giving answer == "" with sources populated.
        if fallback_kind is None:
            tail = sanitizer.flush()
            if tail:
                emitted_any = True
                yield self._chunk_event(tail)

        llm_ms = (time.perf_counter() - t_llm) * 1000

        # 6. sentinel token -> polished localized fallback (no extra LLM call)
        if fallback_kind is not None and not emitted_any:
            # The glossary says this IS a portal question: never call it off-topic.
            if fallback_kind == "out_of_scope" and expansion is not None and getattr(expansion, "in_scope_hint", False):
                fallback_kind = "no_info"
            answer = self._fallback_message(
                fallback_kind, lang, used_chunks, best_overlap,
                portal_term=bool(expansion is not None and getattr(expansion, "in_scope_hint", False)),
            )
            self._record_turn_background(query, answer, session_id)
            yield self._chunk_event(answer)
            yield self._done_event([], len(used_chunks))
            self._log_timing(t_start, retrieval_ms, first_text_ms, llm_ms, lang, intent, "fallback:" + fallback_kind)
            return

        final_answer = sanitize_chat_response(full_raw)
        if not final_answer.strip():
            answer = self._fallback_message("no_info", lang, used_chunks, best_overlap)
            self._record_turn_background(query, answer, session_id)
            yield self._chunk_event(answer)
            yield self._done_event([], len(used_chunks))
            return

        sources = list({c.get("source", "Unknown") for c in used_chunks if c.get("source")})
        self._record_turn_background(query, final_answer, session_id)
        yield self._done_event(sources, len(used_chunks))
        self._log_timing(t_start, retrieval_ms, first_text_ms, llm_ms, lang, intent, "answer")

        if settings.answer_verifier_enabled:
            passed, issues = self._answer_verifier.verify(
                query=query, answer=final_answer, context_chunks=used_chunks
            )
            logger.info(f"[Orchestrator][stage] name=answer_verification passed={passed} issues={len(issues)} (log only)")

    @staticmethod
    def _log_timing(t_start, retrieval_ms, first_text_ms, llm_ms, lang, intent, outcome) -> None:
        total_ms = (time.perf_counter() - t_start) * 1000
        logger.info(
            "[Orchestrator][timing] "
            f"outcome={outcome} lang={lang} intent={intent} "
            f"retrieval_ms={retrieval_ms:.0f} "
            f"llm_first_text_ms={'n/a' if first_text_ms is None else round(first_text_ms)} "
            f"llm_total_ms={llm_ms:.0f} total_ms={total_ms:.0f}"
        )

    # ------------------------------------------------------------------
    # non-streaming API (same pipeline, collected)
    # ------------------------------------------------------------------
    async def run(self, query: str, session_id: str | None = None) -> dict:
        parts: list[str] = []
        sources: list[str] = []
        context_chunks = 0
        async for event in self.run_stream(query, session_id=session_id):
            if event["type"] == "chunk":
                parts.append(event["text"])
            elif event["type"] == "done":
                sources = event.get("sources", [])
                context_chunks = event.get("context_chunks", 0)
        return {
            "answer": "".join(parts).strip(),
            "sources": sources,
            "context_chunks": context_chunks,
        }
