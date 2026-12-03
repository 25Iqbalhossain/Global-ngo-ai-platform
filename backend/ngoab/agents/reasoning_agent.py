import time

from ngoab.config.settings import settings
from ngoab.llm.llm_provider import LLMProvider
from ngoab.memory.budget import PromptBudgetManager
from ngoab.memory.models import MemorySnapshot, MemoryTurn
from ngoab.memory.query_router import MemoryQueryIntent, classify_memory_query
from ngoab.memory.store import BoundedMemoryStore
from ngoab.memory.summary import MemorySummaryService
from ngoab.utils.language_detector import (
    detect_language,
    get_fallback_message,
    get_language_label,
    reply_style,
)
from ngoab.prompts.system_prompt import NOT_IN_MANUAL_TOKEN, OUT_OF_SCOPE_TOKEN
from ngoab.utils.logger import logger
from ngoab.utils.response_sanitizer import strip_truncation_notice


# Localized labels for answers built purely from chat memory (no LLM call).
_MEM = {
    "first_msg": {
        "bangla": "এই চ্যাটে আপনার প্রথম বার্তা ছিল: ",
        "english": "Your first message in this chat was: ",
        "banglish": "Ei chat-e apnar prothom barta chilo: ",
    },
    "prev_q": {
        "bangla": "আপনার আগের প্রশ্ন ছিল: ",
        "english": "Your previous question was: ",
        "banglish": "Apnar ager proshno chilo: ",
    },
    "last_a": {
        "bangla": "আমার আগের উত্তর ছিল: ",
        "english": "My last answer was: ",
        "banglish": "Amar ager uttor chilo: ",
    },
    "remember": {
        "bangla": "আপনার সম্পর্কে যা মনে আছে:",
        "english": "What I remember about you:",
        "banglish": "Apnar shomporke ja mone ache:",
    },
    "summary": {
        "bangla": "কথোপকথনের সারসংক্ষেপ:",
        "english": "Conversation summary:",
        "banglish": "Kothopokothoner sharshongkhep:",
    },
    "recent": {
        "bangla": "সাম্প্রতিক কথোপকথন:",
        "english": "Recent conversation:",
        "banglish": "Shamprotik kothopokothon:",
    },
    "approx": {
        "bangla": "হুবহু আগের বার্তাটি এখন আর পাওয়া যাচ্ছে না। তবে যা মনে আছে:",
        "english": "I no longer have that exact message, but here is what I remember:",
        "banglish": "Hubohu ager bartata ekhon ar pawa jachche na. Tobe ja mone ache:",
    },
    "no_facts_but_summary": {
        "bangla": "আপনার সম্পর্কে আলাদা করে কিছু সংরক্ষিত নেই, তবে কথোপকথনের সারসংক্ষেপ:",
        "english": "I haven't saved specific facts about you, but here is the conversation summary:",
        "banglish": "Apnar shomporke alada kore kichu shongrokkhito nei, tobe kothopokothoner sharshongkhep:",
    },
    "no_facts_first": {
        "bangla": "আপনার সম্পর্কে আলাদা করে কিছু সংরক্ষিত নেই। এই চ্যাটে আপনার প্রথম বার্তা ছিল: ",
        "english": "I haven't saved specific facts about you yet. Your first message in this chat was: ",
        "banglish": "Apnar shomporke alada kore kichu shongrokkhito nei. Ei chat-e apnar prothom barta chilo: ",
    },
}


class ReasoningAgent:
    # Sentinel tokens the model returns instead of an answer (see system_prompt.py).
    NOT_IN_MANUAL_TOKEN = NOT_IN_MANUAL_TOKEN
    OUT_OF_SCOPE_TOKEN = OUT_OF_SCOPE_TOKEN
    # Backward-compatible alias used by older callers/tests.
    FALLBACK_TOKEN = NOT_IN_MANUAL_TOKEN

    def __init__(
        self,
        llm: LLMProvider,
        memory_store: BoundedMemoryStore | None = None,
    ):
        self.llm = llm
        self.memory_store = memory_store
        self.memory_summary = MemorySummaryService(
            llm=self.llm,
            max_summary_tokens=settings.memory_summary_max_tokens,
        )
        self.prompt_budget = PromptBudgetManager(
            max_input_tokens=settings.prompt_max_input_tokens,
            output_token_reserve=settings.prompt_output_token_reserve,
            context_token_cap=settings.prompt_context_token_cap,
            summary_token_cap=settings.memory_summary_max_tokens,
            recent_turns_token_cap=settings.memory_recent_turns_token_cap,
            facts_token_cap=settings.memory_facts_token_cap,
            total_token_ceiling=settings.prompt_total_token_ceiling,
        )

        logger.info(
            "ReasoningAgent initialized "
            f"(memory={'on' if self.memory_store and settings.enable_chat_history else 'off'}, "
            f"recent_turns={settings.memory_recent_turns}, "
            f"summary_max_tokens={settings.memory_summary_max_tokens}, "
            f"prompt_max_input_tokens={settings.prompt_max_input_tokens}, "
            f"output_reserve={settings.prompt_output_token_reserve})"
        )

    async def _load_memory_snapshot(self, session_id: str | None) -> MemorySnapshot:
        if not settings.enable_chat_history or self.memory_store is None or not session_id:
            return MemorySnapshot()
        return await self.memory_store.load_snapshot(session_id)

    async def get_memory_context(self, session_id: str | None, max_tokens: int = 320) -> str:
        snapshot = await self._load_memory_snapshot(session_id)
        if not (snapshot.summary or snapshot.recent_turns or snapshot.facts):
            return ""
        return self.prompt_budget.build_memory_context(snapshot, max_tokens=max_tokens)

    @staticmethod
    def _has_memory(snapshot: MemorySnapshot) -> bool:
        return bool(
            snapshot.summary
            or snapshot.recent_turns
            or snapshot.facts
            or snapshot.first_user_message
        )

    @staticmethod
    def _format_turns(turns: list[MemoryTurn]) -> str:
        if not turns:
            return ""
        lines: list[str] = []
        for turn in turns:
            lines.append(f"- {turn.user}")
        return "\n".join(lines)

    def _build_memory_summary_answer(self, snapshot: MemorySnapshot, style: str) -> str:
        parts: list[str] = []
        if snapshot.summary:
            parts.append(f"{_MEM['summary'][style]}\n{snapshot.summary.strip()}")
        if snapshot.recent_turns:
            parts.append(f"{_MEM['recent'][style]}\n{self._format_turns(snapshot.recent_turns)}")
        if not parts and snapshot.first_user_message:
            parts.append(f"{_MEM['first_msg'][style]}\"{snapshot.first_user_message}\"")
        return "\n\n".join(parts) if parts else get_fallback_message(style, "no_history")

    def _build_user_memory_answer(self, snapshot: MemorySnapshot, style: str) -> str:
        if snapshot.facts:
            facts_text = "\n".join(f"- {fact}" for fact in snapshot.facts)
            if snapshot.summary:
                return f"{_MEM['remember'][style]}\n{facts_text}\n\n{_MEM['summary'][style]}\n{snapshot.summary}"
            return f"{_MEM['remember'][style]}\n{facts_text}"
        if snapshot.summary:
            return f"{_MEM['no_facts_but_summary'][style]}\n{snapshot.summary}"
        if snapshot.first_user_message:
            return f"{_MEM['no_facts_first'][style]}\"{snapshot.first_user_message}\""
        return get_fallback_message(style, "no_history")

    def _best_available_recap(self, snapshot: MemorySnapshot, style: str) -> str:
        summary_answer = self._build_memory_summary_answer(snapshot, style)
        if summary_answer == get_fallback_message(style, "no_history"):
            return summary_answer
        return f"{_MEM['approx'][style]}\n\n{summary_answer}"

    async def answer_from_memory(
        self,
        query: str,
        session_id: str | None = None,
        lang: str | None = None,
    ) -> str:
        style = reply_style(lang or detect_language(query))
        intent = classify_memory_query(query)
        snapshot = await self._load_memory_snapshot(session_id)

        logger.info(
            "[ReasoningAgent] Memory-only answer path "
            f"session_id={session_id or '-'} intent={intent or 'unknown'} "
            f"recent_turns={len(snapshot.recent_turns)} facts={len(snapshot.facts)} "
            f"summary_chars={len(snapshot.summary)}"
        )

        if not self._has_memory(snapshot):
            return get_fallback_message(style, "no_history")

        if intent == MemoryQueryIntent.FIRST_USER_MESSAGE:
            if snapshot.first_user_message:
                return f"{_MEM['first_msg'][style]}\"{snapshot.first_user_message}\""
            if snapshot.recent_turns:
                return f"{_MEM['first_msg'][style]}\"{snapshot.recent_turns[0].user}\""
            return self._best_available_recap(snapshot, style)

        if intent == MemoryQueryIntent.PREVIOUS_USER_MESSAGE:
            if snapshot.recent_turns:
                return f"{_MEM['prev_q'][style]}\"{snapshot.recent_turns[-1].user}\""
            return self._best_available_recap(snapshot, style)

        if intent == MemoryQueryIntent.LAST_ASSISTANT_MESSAGE:
            if snapshot.recent_turns:
                return f"{_MEM['last_a'][style]}\"{snapshot.recent_turns[-1].assistant}\""
            return self._best_available_recap(snapshot, style)

        if intent == MemoryQueryIntent.USER_MEMORY:
            return self._build_user_memory_answer(snapshot, style)

        return self._build_memory_summary_answer(snapshot, style)

    async def record_turn(
        self,
        user_query: str,
        assistant_answer: str,
        session_id: str | None,
    ) -> None:
        if not settings.enable_chat_history or self.memory_store is None or not session_id:
            return

        clean_query = user_query.strip()
        # Keep the system truncation notice out of memory: if it's stored, it
        # gets replayed into later prompts and the model learns to parrot it
        # (sometimes twice). Strip it before persisting.
        clean_answer = strip_truncation_notice(assistant_answer).strip()
        if not clean_query or not clean_answer:
            return

        snapshot = await self.memory_store.load_snapshot(session_id)
        if not snapshot.first_user_message:
            snapshot.first_user_message = clean_query
        new_facts = self.memory_summary.extract_persistent_facts(clean_query)
        snapshot.facts = self.memory_summary.dedupe_facts(
            snapshot.facts + new_facts,
            limit=settings.memory_facts_limit,
        )
        snapshot.recent_turns.append(
            MemoryTurn(
                user=clean_query,
                assistant=clean_answer,
            )
        )

        recent_turn_limit = max(1, settings.memory_recent_turns)
        summary_batch_turns = max(1, settings.memory_summary_batch_turns)

        while len(snapshot.recent_turns) > recent_turn_limit:
            overflow = len(snapshot.recent_turns) - recent_turn_limit
            summarize_count = min(
                len(snapshot.recent_turns),
                max(summary_batch_turns, overflow),
            )
            turns_to_summarize = snapshot.recent_turns[:summarize_count]
            if settings.enable_summarization:
                snapshot.summary = await self.memory_summary.summarize(
                    snapshot.summary,
                    turns_to_summarize,
                )
            else:
                logger.info(
                    "[ReasoningAgent] memory summarization disabled; "
                    f"dropping {len(turns_to_summarize)} overflow turn(s)."
                )
            snapshot.recent_turns = snapshot.recent_turns[summarize_count:]

        await self.memory_store.save_snapshot(session_id, snapshot)
        logger.info(
            "[ReasoningAgent] memory recorded "
            f"session_id={session_id} recent_turns={len(snapshot.recent_turns)} "
            f"facts={len(snapshot.facts)} summary_chars={len(snapshot.summary)}"
        )

    def _prepare(
        self,
        query: str,
        context: str,
        snapshot: MemorySnapshot,
        retrieved_chunks: list[dict] | None,
        strict_mode: bool,
        lang: str,
    ):
        return self.prompt_budget.build_prompt(
            query=query,
            context=context,
            snapshot=snapshot,
            fallback_token=self.NOT_IN_MANUAL_TOKEN,
            retrieved_chunks=retrieved_chunks,
            strict_mode=strict_mode,
            no_info_message="",
            detected_language=get_language_label(lang),
        )

    @staticmethod
    def _max_output_tokens(budget_value: int) -> int:
        return max(128, min(int(budget_value), int(settings.llm_max_output_tokens)))

    async def run(
        self,
        query: str,
        context: str,
        session_id: str | None = None,
        # Ordered list of retrieved chunk dicts (highest-ranked first). Budget
        # trimming drops the lowest-ranked chunks first.
        retrieved_chunks: list[dict] | None = None,
        # True -> verbatim extraction prompt (fees / dates / numbers).
        strict_mode: bool = False,
        # Language resolved by the orchestrator (session-aware). Falls back to
        # detecting it from the query.
        lang: str | None = None,
        snapshot: MemorySnapshot | None = None,
    ) -> str:
        logger.info(f"[ReasoningAgent] Generating answer for query: '{query[:80]}'")
        lang = lang or detect_language(query)
        if snapshot is None:
            snapshot = await self._load_memory_snapshot(session_id)

        budget = self._prepare(query, context, snapshot, retrieved_chunks, strict_mode, lang)
        logger.info(
            "[ReasoningAgent] prompt budget "
            f"lang={lang} strict={strict_mode} "
            f"system~={budget.component_tokens['system']} "
            f"history~={budget.component_tokens['summary'] + budget.component_tokens['facts'] + budget.component_tokens['recent_turns']} "
            f"context~={budget.component_tokens['context']} "
            f"total_input~={budget.component_tokens['total_input']} "
            f"within_budget={budget.within_budget}"
        )

        if not budget.within_budget:
            logger.error("[ReasoningAgent] Prompt budget exceeded - not calling the LLM.")
            return get_fallback_message(lang, "budget_exceeded")

        t0 = time.perf_counter()
        answer = await self.llm.chat(
            budget.messages,
            temperature=settings.llm_temperature,
            max_tokens=self._max_output_tokens(budget.max_output_tokens),
            session_id=session_id,
        )
        cleaned = (answer or "").strip()
        logger.info(
            f"[ReasoningAgent][stage] name=llm elapsed_ms={(time.perf_counter() - t0) * 1000:.1f} "
            f"answer_chars={len(cleaned)} context_chars={len(context)}"
        )
        return cleaned

    async def run_stream(
        self,
        query: str,
        context: str,
        session_id: str | None = None,
        retrieved_chunks: list[dict] | None = None,
        strict_mode: bool = False,
        lang: str | None = None,
        snapshot: MemorySnapshot | None = None,
    ):
        """Streaming version of run()."""
        logger.info(f"[ReasoningAgent] Streaming answer for query: '{query[:80]}'")
        lang = lang or detect_language(query)
        if snapshot is None:
            snapshot = await self._load_memory_snapshot(session_id)

        budget = self._prepare(query, context, snapshot, retrieved_chunks, strict_mode, lang)

        if not budget.within_budget:
            logger.error("[ReasoningAgent] Prompt budget exceeded (stream) - aborting.")
            yield get_fallback_message(lang, "budget_exceeded")
            return

        t0 = time.perf_counter()
        n = 0
        async for chunk in self.llm.chat_stream(
            budget.messages,
            temperature=settings.llm_temperature,
            max_tokens=self._max_output_tokens(budget.max_output_tokens),
            session_id=session_id,
        ):
            n += 1
            yield chunk
        logger.info(
            f"[ReasoningAgent][stage] name=llm_stream elapsed_ms={(time.perf_counter() - t0) * 1000:.1f} "
            f"stream_chunks={n} total_input~={budget.component_tokens['total_input']}"
        )
