"""Knowledge Agent = the existing NGOAB Knowledge Assistant, unchanged, behind the Agent contract.

Everything that makes answers good stays inside ngoab.*: query expansion, hybrid BM25+vector retrieval
(OpenSearch), local sentence-transformers embeddings, grounded GPT-4o-mini generation, fixed FAQ/fee
answers, Redis conversation memory and language detection. This adapter only (1) maps the platform's
conversation id onto NGOAB's session id so memory follows the conversation, and (2) normalises the output.
"""
from __future__ import annotations

import asyncio
from typing import AsyncIterator

from gateway.agents.base import Agent, AgentContext, AgentResult
from gateway.errors import SubsystemUnavailable
from gateway.services import Services
from ngoab.utils.language_detector import _MESSAGES, get_fallback_message
from ngoab.utils.logger import logger
from ngoab.utils.response_sanitizer import sanitize_chat_response

_FALLBACK_KEYS = ("no_info", "no_context", "out_of_domain", "no_info_related")


def _fallback_prefixes() -> list[str]:
    out: list[str] = []
    for key in _FALLBACK_KEYS:
        for style in ("bangla", "english"):
            if style in _MESSAGES.get(key, {}):
                text = get_fallback_message(style, key).split("{related}")[0].strip()
                if text:
                    out.append(text[:60])
    return out


_PREFIXES = _fallback_prefixes()


def is_ungrounded_fallback(answer: str) -> bool:
    """True when NGOAB answered with one of its own "I don't have that / out of scope" messages."""
    a = (answer or "").strip()
    return any(a.startswith(p) for p in _PREFIXES)


def _sources(raw) -> list[dict]:
    return [{"type": "document", "title": str(s)} for s in (raw or []) if str(s).strip()]


class KnowledgeAgent(Agent):
    id = "knowledge"
    name = "Knowledge Agent"
    description = ("Answers from the NGOAB knowledge base (manuals, laws, forms, fees) with document citations. "
                   "Understands Bangla, English and Banglish and remembers the conversation.")
    permission = "knowledge:query"
    capabilities = ("Grounded RAG answers", "Hybrid BM25 + vector search", "Document citations",
                    "Conversation memory", "Bangla / English / Banglish")
    example_prompts = ("How do I renew my NGO registration?", "FD-6 ফরম কীভাবে পূরণ করব?", "NGO registration fee koto?")
    supports_stream = True

    def __init__(self, services: Services):
        self.s = services

    async def run(self, query: str, ctx: AgentContext) -> AgentResult:
        controller = await self.s.get_controller()
        raw = await controller.handle(query, session_id=ctx.conversation_id)
        answer = sanitize_chat_response(str(raw.get("answer", "")))
        sources = _sources(raw.get("sources"))
        chunks = int(raw.get("context_chunks", 0) or 0)
        return AgentResult(
            agent_id=self.id, answer=answer, sources=sources,
            grounded=not is_ungrounded_fallback(answer),
            meta={"context_chunks": chunks},
        )

    async def stream(self, query: str, ctx: AgentContext) -> AsyncIterator[dict]:
        """Yields NGOAB's own events: {"type":"chunk","text"} ... {"type":"done","sources","context_chunks"}."""
        controller = await self.s.get_controller()
        async for event in controller.handle_stream(query, session_id=ctx.conversation_id):
            yield event

    async def health(self) -> dict:
        if not self.s.settings.knowledge_enabled:
            return {"status": "disabled"}
        c = self.s.controller
        if c is None:
            return {"status": "down", "error": self.s.knowledge_error or "not started"}
        out: dict = {"status": "ok"}
        try:
            out["total_vectors"] = await asyncio.wait_for(asyncio.to_thread(lambda: c.total_vectors), 4)
        except Exception as exc:
            out.update(status="degraded", error=f"vector index: {type(exc).__name__}")
        return out
