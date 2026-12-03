from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from gateway.api.deps import get_orchestrator, get_services
from gateway.errors import AgentNotFound
from gateway.orchestrator.orchestrator import AgentOrchestrator
from gateway.schemas import AgentChatRequest, AgentPatch, ChatRequest, ChatResponse
from gateway.security import Principal, get_principal, require
from gateway.services import Services

router = APIRouter(tags=["Agents"])


async def _describe(orch: AgentOrchestrator, agent_id: str, principal: Principal) -> dict:
    agent = orch.agents[agent_id]
    try:
        health = await asyncio.wait_for(agent.health(), 5)
    except Exception as exc:                                  # a broken health check must not break the listing
        health = {"status": "down", "error": type(exc).__name__}
    enabled = orch._enabled(agent_id)
    d = agent.describe()
    d.update(enabled=enabled, health=health, permitted=principal.can(agent.permission),
             status="disabled" if not enabled else health.get("status", "down"))
    return d


def _get(orch: AgentOrchestrator, agent_id: str):
    if agent_id not in orch.agents:
        raise AgentNotFound(f"unknown agent '{agent_id}'")
    return orch.agents[agent_id]


@router.get("/agents", summary="List agents with live status")
async def list_agents(principal: Principal = Depends(get_principal), orch: AgentOrchestrator = Depends(get_orchestrator)):
    order = ["ngo", "knowledge", "web", "analytics"]
    ids = [a for a in order if a in orch.agents] + [a for a in orch.agents if a not in order]
    return {"agents": await asyncio.gather(*[_describe(orch, a, principal) for a in ids])}


@router.get("/agents/{agent_id}", summary="One agent: description, capabilities, status")
async def get_agent(agent_id: str, principal: Principal = Depends(get_principal), orch: AgentOrchestrator = Depends(get_orchestrator)):
    _get(orch, agent_id)
    return await _describe(orch, agent_id, principal)


@router.patch("/agents/{agent_id}", summary="Enable / disable an agent (admin)")
async def patch_agent(agent_id: str, body: AgentPatch, principal: Principal = Depends(require("agents:manage")),
                      orch: AgentOrchestrator = Depends(get_orchestrator), services: Services = Depends(get_services)):
    agent = _get(orch, agent_id)
    services.db.set_agent_enabled(agent_id, body.enabled, principal.username)
    services.db.audit(principal.username, "agent.enable" if body.enabled else "agent.disable", {"agent": agent_id})
    return await _describe(orch, agent_id, principal)


def _to_chat(agent_id: str, body: AgentChatRequest) -> ChatRequest:
    return ChatRequest(message=body.message, conversation_id=body.conversation_id, agent_id=agent_id,
                       report_lang=body.report_lang, allow_llm_fallback=body.allow_llm_fallback)


@router.post("/agents/{agent_id}/chat", response_model=ChatResponse, summary="Chat with one specific agent")
async def agent_chat(agent_id: str, body: AgentChatRequest, principal: Principal = Depends(require("ai:chat")),
                     orch: AgentOrchestrator = Depends(get_orchestrator)):
    _get(orch, agent_id)
    return await orch.run(_to_chat(agent_id, body), principal)


@router.post("/agents/{agent_id}/chat/stream", summary="Streamed variant of /agents/{id}/chat")
async def agent_chat_stream(agent_id: str, body: AgentChatRequest, principal: Principal = Depends(require("ai:chat")),
                            orch: AgentOrchestrator = Depends(get_orchestrator)):
    _get(orch, agent_id)
    prep = orch.prepare(_to_chat(agent_id, body), principal)

    async def events():
        async for ev in orch.stream(prep):
            yield json.dumps(ev, ensure_ascii=False, default=str) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
