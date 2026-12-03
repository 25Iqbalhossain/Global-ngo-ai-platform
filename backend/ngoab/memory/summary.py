import re

from ngoab.llm.llm_provider import LLMProvider
from ngoab.memory.models import MemoryTurn
from ngoab.utils.logger import logger
from ngoab.utils.token_counter import estimate_text_tokens, trim_text_to_token_limit


class MemorySummaryService:
    """Compact older turns into a bounded summary.

    Invariant:
    - Never persist retrieval context into memory.
    - Summaries must only reflect prior user/assistant turns.
    """

    FACT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
        (re.compile(r"\bmy name is ([^.,\n]{2,80})", re.IGNORECASE), "User name: {value}"),
        (re.compile(r"\bi am from ([^.,\n]{2,80})", re.IGNORECASE), "User location: {value}"),
        (re.compile(r"\bi live in ([^.,\n]{2,80})", re.IGNORECASE), "User location: {value}"),
        (re.compile(r"\bi work at ([^.,\n]{2,80})", re.IGNORECASE), "User company: {value}"),
        (re.compile(r"\bmy email is ([^\s,;]+@[^\s,;]+)", re.IGNORECASE), "User email: {value}"),
        (re.compile(r"\bmy phone number is ([+\d][\d\s\-()]{6,30})", re.IGNORECASE), "User phone: {value}"),
        (re.compile(r"\bi prefer ([^.,\n]{2,80})", re.IGNORECASE), "User preference: {value}"),
    )

    def __init__(self, llm: LLMProvider, max_summary_tokens: int):
        self.llm = llm
        self.max_summary_tokens = max(64, int(max_summary_tokens))
        # Upper bound on the tokens we'll feed into a single summarization call.
        # Leaves room for the model's summary output on top of the input.
        self.max_input_budget = max(512, self.max_summary_tokens * 6)

    @staticmethod
    def dedupe_facts(facts: list[str], limit: int) -> list[str]:
        normalized: set[str] = set()
        deduped: list[str] = []
        for fact in facts:
            clean = " ".join(str(fact).split()).strip()
            if not clean:
                continue
            key = clean.casefold()
            if key in normalized:
                continue
            normalized.add(key)
            deduped.append(clean)
            if len(deduped) >= limit:
                break
        return deduped

    @classmethod
    def extract_persistent_facts(cls, text: str) -> list[str]:
        collapsed = " ".join(text.split())
        matches: list[str] = []
        for pattern, template in cls.FACT_PATTERNS:
            for match in pattern.finditer(collapsed):
                value = match.group(1).strip(" .,;:!?")
                if value:
                    matches.append(template.format(value=value))
        return cls.dedupe_facts(matches, limit=12)

    def _build_prompt(self, existing_summary: str, transcript: str) -> str:
        existing = existing_summary.strip() or "None"
        return (
            "Update the running summary of this conversation so it stays concise "
            "and captures only durable facts, decisions, topics, and user intent. "
            "Do not include any retrieval context, system prompts, or quoted documents. "
            "Merge the new turns into the existing summary; do not simply append.\n\n"
            f"Existing summary:\n{existing}\n\n"
            f"New turns:\n{transcript}\n\n"
            "Updated summary:"
        )

    async def summarize(self, existing_summary: str, turns: list[MemoryTurn]) -> str:
        if not turns:
            return trim_text_to_token_limit(existing_summary, self.max_summary_tokens)

        existing_summary = existing_summary or ""

        # Keep a working copy of turns (we may trim it)
        working_turns = turns[:]

        while working_turns:
            transcript = "\n\n".join(t.to_prompt_text() for t in working_turns)

            prompt = self._build_prompt(existing_summary, transcript)

            input_tokens = estimate_text_tokens(prompt)

            logger.info(
                f"[MemorySummary] preparing summary "
                f"turns={len(working_turns)} input_tokens~={input_tokens} "
                f"existing_tokens~={estimate_text_tokens(existing_summary)}"
            )

            # If over budget → drop oldest turn and retry
            if input_tokens > self.max_input_budget:
                working_turns.pop(0)
                continue

            try:
                summary = await self.llm.simple_chat(
                    system_prompt=(
                        "You maintain bounded conversation memory for a RAG system. "
                        "Never include retrieval context or raw prompts in memory. "
                        "Return only the updated summary."
                    ),
                    user_message=prompt,
                    temperature=0.1,
                    max_tokens=self.max_summary_tokens,
                    session_id=None,
                )

                trimmed = trim_text_to_token_limit(
                    summary.strip(),
                    self.max_summary_tokens,
                )

                logger.info(
                    f"[MemorySummary] summary updated "
                    f"output_tokens~={estimate_text_tokens(trimmed)} "
                    f"chars={len(trimmed)}"
                )

                return trimmed

            except Exception as exc:
                logger.warning(f"[MemorySummary] summarization failed: {exc}")
                return trim_text_to_token_limit(existing_summary, self.max_summary_tokens)

        # If everything got trimmed away
        return trim_text_to_token_limit(existing_summary, self.max_summary_tokens)