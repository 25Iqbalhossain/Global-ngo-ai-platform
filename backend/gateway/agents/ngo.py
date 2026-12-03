"""NGO Agent: the general-purpose coordinator.

It owns no engine. It understands the user's intent and delegates to the specialist agents through the
orchestrator (knowledge questions -> Knowledge, statistics/reports -> Analytics, external research -> Web),
and combines them only when one agent cannot answer by itself (see AgentOrchestrator._run_auto).
"""
from __future__ import annotations

from typing import Awaitable, Callable

from gateway.agents.base import Agent, AgentContext, AgentResult


class NgoAgent(Agent):
    id = "ngo"
    name = "NGO Agent"
    description = ("Your general NGO assistant. Ask anything: it understands your intention and uses the Knowledge, "
                   "Analytics and Web agents as needed, so you don't have to choose.")
    permission = "ai:chat"
    capabilities = ("Intent detection", "Delegates to specialist agents", "Knowledge + statistics + web in one chat",
                    "Source attribution", "Bangla / English / Banglish")
    example_prompts = ("How many NGOs are registered by division?", "What documents does FD-8 renewal need?",
                       "Latest news about NGO law in Bangladesh")
    def __init__(self):
        self.delegate: Callable[[str, AgentContext], Awaitable[AgentResult]] | None = None   # set by the orchestrator

    async def run(self, query: str, ctx: AgentContext) -> AgentResult:
        if self.delegate is None:
            raise RuntimeError("NgoAgent is not attached to an orchestrator")
        return await self.delegate(query, ctx)

    async def health(self) -> dict:
        return {"status": "ok" if self.delegate is not None else "down"}
