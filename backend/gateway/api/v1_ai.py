"""POST /api/v1/ai/chat[/stream]: the unified assistant endpoint."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from gateway.api.deps import get_orchestrator
from gateway.orchestrator.orchestrator import AgentOrchestrator
from gateway.schemas import ChatRequest, ChatResponse
from gateway.security import Principal, require

router = APIRouter(tags=["AI Assistance"])


@router.post("/ai/chat", response_model=ChatResponse, summary="Chat with the NGO agent (auto-routing) or a chosen agent")
async def ai_chat(body: ChatRequest, principal: Principal = Depends(require("ai:chat")),
                  orch: AgentOrchestrator = Depends(get_orchestrator)):
    return await orch.run(body, principal)


@router.post("/ai/chat/stream", summary="Same as /ai/chat, streamed as newline-delimited JSON events")
async def ai_chat_stream(body: ChatRequest, principal: Principal = Depends(require("ai:chat")),
                         orch: AgentOrchestrator = Depends(get_orchestrator)):
    prep = orch.prepare(body, principal)         # validation errors surface as normal HTTP errors, before streaming starts

    async def events():
        async for ev in orch.stream(prep):
            yield json.dumps(ev, ensure_ascii=False, default=str) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
