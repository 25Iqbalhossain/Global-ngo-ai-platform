"""Agent contract shared by the Knowledge, Analytics, Web and NGO agents.

Agents are thin, stateless adapters over the existing engines. The orchestrator owns routing,
persistence and response aggregation; an agent only knows how to answer one question.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from gateway.security import Principal


@dataclass
class AgentContext:
    principal: Principal
    conversation_id: str
    language: str = "english"            # bangla | english | banglish | mixed-bn | mixed-en
    report_lang: str = "en"              # bn | en  (analytics report language)
    history: list[dict] = field(default_factory=list)   # recent turns: {role, content, agent_id}
    allow_llm_fallback: bool = False     # analytics "System 2" (still passes the SQL guard)


@dataclass
class AgentResult:
    agent_id: str
    answer: str
    sources: list[dict] = field(default_factory=list)   # {type: document|web|database, title, url?, snippet?}
    grounded: bool = True                # False -> the agent had nothing real to say (fallback text)
    analytics: dict | None = None        # full Composer report (kpis, narrative, insights, body, sql ...)
    web: dict | None = None              # {query, provider, results:[{title,url,snippet}], mode}
    warnings: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


class Agent(ABC):
    id: str = ""
    name: str = ""
    description: str = ""
    permission: str = "ai:chat"          # permission needed to invoke this agent directly
    capabilities: tuple[str, ...] = ()
    example_prompts: tuple[str, ...] = ()
    card: bool = True                    # shown as a card on the AI Assistance page
    can_disable: bool = True

    @abstractmethod
    async def run(self, query: str, ctx: AgentContext) -> AgentResult:
        ...

    async def stream(self, query: str, ctx: AgentContext) -> AsyncIterator[dict]:
        """Default: no incremental output; the orchestrator emits the final result only."""
        if False:                         # pragma: no cover - makes this an async generator
            yield {}

    supports_stream: bool = False

    @abstractmethod
    async def health(self) -> dict:
        """{"status": "ok"|"degraded"|"down"|"disabled", ...}. Must be cheap and must not raise."""

    def describe(self) -> dict:
        return {
            "id": self.id, "name": self.name, "description": self.description,
            "capabilities": list(self.capabilities), "example_prompts": list(self.example_prompts),
            "permission": self.permission, "card": self.card, "can_disable": self.can_disable,
            "supports_stream": self.supports_stream,
        }
