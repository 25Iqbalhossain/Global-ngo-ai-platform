"""
PromptBudgetManager — enforces token budgets before every LLM call.

Trimming priority (highest-quality content preserved first):
  1. Remove lowest-ranked retrieved chunks one at a time.
  2. Character-trim the remaining context block.
  3. Trim recent_turns.
  4. Trim conversation summary.
  5. Trim persistent facts.

If the prompt STILL cannot be trimmed under the configured budget after all
pruning steps, a diagnostic error string is returned instead of calling the
LLM.  This prevents Groq (and any other provider) from receiving an
oversized request.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from ngoab.memory.models import MemorySnapshot
from ngoab.prompts.qa_prompt import build_qa_prompt, build_strict_qa_prompt
from ngoab.prompts.system_prompt import SYSTEM_PROMPT
from ngoab.utils.context_builder import build_context_text
from ngoab.utils.token_counter import (
    estimate_messages_tokens,
    estimate_text_tokens,
    trim_text_to_token_limit,
)

_log = logging.getLogger(__name__)


@dataclass
class PromptBudgetResult:
    messages: list[dict[str, str]]
    max_output_tokens: int
    component_tokens: dict[str, int]
    # True when the prompt was trimmed under budget successfully.
    # False means the caller should surface `budget_error` instead of
    # calling the LLM.
    within_budget: bool = True
    budget_error: str | None = None


class PromptBudgetManager:
    """Builds a bounded prompt before every provider call.

    Invariant:
    - Always apply token budgeting before the provider call.
    - Never place transient retrieval context into persisted memory.
    - Never send a prompt that exceeds max_input_tokens to any provider.
    """

    def __init__(
        self,
        max_input_tokens: int,
        output_token_reserve: int,
        context_token_cap: int,
        summary_token_cap: int,
        recent_turns_token_cap: int,
        facts_token_cap: int,
        total_token_ceiling: int | None = None,
    ) -> None:
        self.output_token_reserve = max(128, int(output_token_reserve))
        self.context_token_cap = max(256, int(context_token_cap))
        self.summary_token_cap = max(64, int(summary_token_cap))
        self.recent_turns_token_cap = max(96, int(recent_turns_token_cap))
        self.facts_token_cap = max(64, int(facts_token_cap))

        configured_max_input = max(512, int(max_input_tokens))

        if total_token_ceiling:
            # Hard combined ceiling (prompt tokens + completion tokens together),
            # matched to the tightest provider's own per-minute token limit
            # (see settings.PROMPT_TOTAL_TOKEN_CEILING). Previously max_input_tokens
            # and output_token_reserve were only ever checked independently, so
            # their SUM could exceed a provider's real cap even when each looked
            # fine on its own — this is what caused Groq's 413 "request too large"
            # error. The effective input budget below is whatever's left after
            # reserving room for the completion itself.
            self.max_input_tokens = max(
                512,
                min(configured_max_input, int(total_token_ceiling) - self.output_token_reserve),
            )
        else:
            self.max_input_tokens = configured_max_input

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _recent_turns_text(snapshot: MemorySnapshot) -> str:
        if not snapshot.recent_turns:
            return "None"
        return "\n\n".join(turn.to_prompt_text() for turn in snapshot.recent_turns)

    @staticmethod
    def _facts_text(snapshot: MemorySnapshot) -> str:
        if not snapshot.facts:
            return "None"
        return "\n".join(f"- {fact}" for fact in snapshot.facts)

    def build_memory_context(self, snapshot: MemorySnapshot, max_tokens: int) -> str:
        summary_text = trim_text_to_token_limit(snapshot.summary or "None", self.summary_token_cap)
        facts_text = trim_text_to_token_limit(self._facts_text(snapshot), self.facts_token_cap)
        recent_text = trim_text_to_token_limit(self._recent_turns_text(snapshot), self.recent_turns_token_cap)

        memory_block = (
            "Conversation summary:\n"
            f"{summary_text}\n\n"
            "Persistent user facts:\n"
            f"{facts_text}\n\n"
            "Recent turns:\n"
            f"{recent_text}"
        )
        return trim_text_to_token_limit(memory_block, max_tokens)

    # ------------------------------------------------------------------
    # Main public API
    # ------------------------------------------------------------------

    def build_prompt(
        self,
        query: str,
        context: str,
        snapshot: MemorySnapshot,
        fallback_token: str,
        # Ordered list of retrieved chunks (highest-ranked first).
        # When provided, trimming removes the lowest-ranked chunks first
        # instead of blindly character-truncating the concatenated context.
        retrieved_chunks: list[dict] | None = None,
        # When True, selects STRICT_QA_PROMPT_TEMPLATE instead of the
        # default QA_PROMPT_TEMPLATE.  Kept for backward-compat; currently
        # always passed as False by OrchestratorAgent (strict_mode disabled).
        strict_mode: bool = False,
        # Pre-resolved locale-aware "no information" message.
        # Callers detect language once and pass the right string here so the
        # LLM receives its instruction in the user's language, not English.
        # The empty-string default is a safety net; in practice ReasoningAgent
        # always passes a topic-specific message via get_no_info_message().
        no_info_message: str = "",
        # Human-readable label for the detected query language (e.g.
        # "English", "Bangla"), passed through to the QA prompt template's
        # {detected_language} placeholder. BUG FIX: this used to be computed
        # by ReasoningAgent.run() via detect_language() but never actually
        # reached build_prompt()/_build_messages(), so the per-request
        # language reminder silently defaulted to a generic string on every
        # single request. That's the direct cause of answers drifting into
        # the context's language (Bangla) even when the user asked in
        # English — the one instruction designed to fight that was never
        # wired through.
        detected_language: str = "the same language as the question",
    ) -> PromptBudgetResult:
        """Build a token-bounded prompt.

        Parameters
        ----------
        query:
            The user's question (not trimmed — always kept intact).
        context:
            Pre-formatted context string (used when retrieved_chunks is None).
        snapshot:
            Conversation memory snapshot.
        fallback_token:
            String the model should emit when it has no grounded answer.
        retrieved_chunks:
            Optional list of chunk dicts with a ``text`` key, ordered from
            highest- to lowest-ranked.  When supplied, the budget manager
            drops trailing (lowest-ranked) chunks one at a time before
            falling back to character-level trimming.
        """
        system_prompt = SYSTEM_PROMPT.strip()
        system_tokens = estimate_text_tokens(system_prompt)

        # --- Initial memory component trimming ---------------------------
        summary_text = trim_text_to_token_limit(
            snapshot.summary or "None", self.summary_token_cap
        )
        facts_text = trim_text_to_token_limit(
            self._facts_text(snapshot), self.facts_token_cap
        )
        recent_text = trim_text_to_token_limit(
            self._recent_turns_text(snapshot), self.recent_turns_token_cap
        )

        # --- Prepare working chunk list ----------------------------------
        # We use a mutable list so we can pop the lowest-ranked chunk when
        # the prompt is over budget.
        working_chunks: list[dict] | None = (
            list(retrieved_chunks) if retrieved_chunks else None
        )

        # If working_chunks is available, rebuild context from them;
        # otherwise use the pre-formatted string (capped at context_token_cap).
        def _build_context() -> str:
            if working_chunks is not None:
                if not working_chunks:
                    return "None"
                # Paragraph-level de-duplication: small-to-big expansion makes
                # neighbouring hits overlap, and repeated text only slows the LLM.
                raw = build_context_text(working_chunks)
            else:
                raw = context or "None"
            return trim_text_to_token_limit(raw, self.context_token_cap)

        def _build_messages(ctx: str) -> list[dict[str, str]]:
            prompt_builder = build_strict_qa_prompt if strict_mode else build_qa_prompt
            user_message = prompt_builder(
                context=ctx,
                question=query,
                conversation_summary=summary_text,
                user_facts=facts_text,
                recent_turns=recent_text,
                fallback_token=fallback_token,
                no_info_message=no_info_message,
                detected_language=detected_language,
            )
            return [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ]

        context_text = _build_context()
        messages = _build_messages(context_text)
        total_tokens = estimate_messages_tokens(messages)

        history_tokens = (
            estimate_text_tokens(summary_text)
            + estimate_text_tokens(facts_text)
            + estimate_text_tokens(recent_text)
        )
        question_tokens = estimate_text_tokens(query)

        chunks_retrieved = len(retrieved_chunks) if retrieved_chunks else None
        chunks_kept = len(working_chunks) if working_chunks is not None else None
        chunks_removed = 0

        # =================================================================
        # PHASE 1: chunk-level trimming
        # Remove the lowest-ranked chunk (last in list) until under budget
        # or no chunks remain.
        # =================================================================
        if working_chunks is not None:
            while total_tokens > self.max_input_tokens and len(working_chunks) > 1:
                working_chunks.pop()  # drop lowest-ranked chunk
                chunks_removed += 1
                context_text = _build_context()
                messages = _build_messages(context_text)
                total_tokens = estimate_messages_tokens(messages)

        # =================================================================
        # PHASE 2: character-level trimming of remaining context
        # =================================================================
        while total_tokens > self.max_input_tokens:
            overflow = total_tokens - self.max_input_tokens + 16
            shrunk = False

            if estimate_text_tokens(context_text) > 96:
                context_text = trim_text_to_token_limit(
                    context_text,
                    max(64, estimate_text_tokens(context_text) - overflow),
                )
                shrunk = True
            elif estimate_text_tokens(recent_text) > 64:
                recent_text = trim_text_to_token_limit(
                    recent_text,
                    max(48, estimate_text_tokens(recent_text) - overflow),
                )
                shrunk = True
            elif estimate_text_tokens(summary_text) > 48:
                summary_text = trim_text_to_token_limit(
                    summary_text,
                    max(32, estimate_text_tokens(summary_text) - overflow),
                )
                shrunk = True
            elif estimate_text_tokens(facts_text) > 32:
                facts_text = trim_text_to_token_limit(
                    facts_text,
                    max(24, estimate_text_tokens(facts_text) - overflow),
                )
                shrunk = True

            messages = _build_messages(context_text)
            total_tokens = estimate_messages_tokens(messages)
            if not shrunk:
                break

        # =================================================================
        # Diagnostic budget log
        # =================================================================
        context_tokens_final = estimate_text_tokens(context_text)
        chunks_kept_final = len(working_chunks) if working_chunks is not None else None

        _log.info(
            "[PromptBudget] ─────────────────────────────────────\n"
            f"  System tokens    : {system_tokens}\n"
            f"  History tokens   : {history_tokens}  "
            f"(summary={estimate_text_tokens(summary_text)} "
            f"facts={estimate_text_tokens(facts_text)} "
            f"turns={estimate_text_tokens(recent_text)})\n"
            f"  Context tokens   : {context_tokens_final}  "
            f"(cap={self.context_token_cap})\n"
            f"  Question tokens  : {question_tokens}\n"
            f"  Total estimated  : {total_tokens}  "
            f"(budget={self.max_input_tokens})\n"
            f"  Output reserve   : {self.output_token_reserve}\n"
            + (
                f"  Chunks retrieved : {chunks_retrieved}\n"
                f"  Chunks kept      : {chunks_kept_final}\n"
                f"  Chunks removed   : {chunks_removed}\n"
                if chunks_retrieved is not None
                else ""
            )
            + "─────────────────────────────────────"
        )

        # =================================================================
        # HARD GUARD — never call the LLM when still over budget
        # =================================================================
        within_budget = total_tokens <= self.max_input_tokens
        budget_error: str | None = None

        if not within_budget:
            budget_error = (
                f"[PromptBudget] Prompt budget exceeded after all trimming steps. "
                f"estimated_tokens={total_tokens} max_input_tokens={self.max_input_tokens}. "
                "Refusing to call the LLM to avoid provider rate-limit errors."
            )
            _log.error(budget_error)

        component_tokens = {
            "system": system_tokens,
            "summary": estimate_text_tokens(summary_text),
            "facts": estimate_text_tokens(facts_text),
            "recent_turns": estimate_text_tokens(recent_text),
            "context": context_tokens_final,
            "question": question_tokens,
            "total_input": total_tokens,
        }

        return PromptBudgetResult(
            messages=messages,
            max_output_tokens=self.output_token_reserve,
            component_tokens=component_tokens,
            within_budget=within_budget,
            budget_error=budget_error,
        )
