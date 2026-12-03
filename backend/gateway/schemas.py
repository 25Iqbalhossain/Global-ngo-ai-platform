"""Request / response models of the unified API (/api/v1)."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

AgentChoice = Literal["auto", "ngo", "knowledge", "analytics", "web", "weather"]


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000, examples=["How many foreign experts by country?"])
    conversation_id: str | None = Field(default=None, max_length=64, description="Omit to start a new conversation")
    agent_id: AgentChoice = Field(default="auto", description="auto/ngo = let the NGO agent route; or pick one agent")
    report_lang: Literal["bn", "en"] | None = Field(default=None, description="Analytics report language; default follows the question")
    allow_llm_fallback: bool = Field(default=False, description="Allow Composer's optional LLM fallback (still SQL-guarded)")


class AgentChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    conversation_id: str | None = Field(default=None, max_length=64)
    report_lang: Literal["bn", "en"] | None = None
    allow_llm_fallback: bool = False


class Source(BaseModel):
    type: Literal["document", "web", "database"]
    title: str
    url: str | None = None
    snippet: str | None = None
    agent: str | None = None


class Routing(BaseModel):
    strategy: Literal["explicit", "auto"]
    intent: str
    confidence: float
    reasons: list[str] = []
    agents_invoked: list[str] = []
    chain: str | None = None
    denied: bool = False


class ChatResponse(BaseModel):
    conversation_id: str
    message_id: str
    status: Literal["ok", "error"] = "ok"
    agent_id: str = Field(description="Agent that produced the final answer")
    requested_agent: str
    routing: Routing
    answer: str
    language: str
    sources: list[Source] = []
    analytics: dict[str, Any] | None = None
    web: dict[str, Any] | None = None
    warnings: list[str] = []
    timings_ms: dict[str, Any] = {}


class KnowledgeQuery(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=128)


class KnowledgeAnswer(BaseModel):
    answer: str
    sources: list[Source]
    context_chunks: int
    session_id: str
    language: str


class ReportRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=500, examples=["দেশ অনুসারে বিদেশী বিশেষজ্ঞ কতজন"])
    lang: Literal["bn", "en"] = "bn"
    use_llm: bool = False


class AgentPatch(BaseModel):
    enabled: bool


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.@-]+$")
    password: str = Field(..., min_length=10, max_length=128)
    role: Literal["admin", "analyst", "user"] = "user"


class UserPatch(BaseModel):
    role: Literal["admin", "analyst", "user"] | None = None
    password: str | None = Field(default=None, min_length=10, max_length=128)


class ConversationPatch(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
