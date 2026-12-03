"""Central agent orchestrator.

    request -> validate/permission -> (explicit agent | intent classification)
            -> agent call (timeout, error isolation) -> optional chained agent -> aggregation
            -> persist conversation -> unified response

Principles
  * Explicit selection wins: if the user picked Knowledge / Analytics / Web, exactly that agent runs.
  * "NGO agent" (auto) runs ONE specialist chosen by the intent classifier. A second agent runs only when the
    first has nothing grounded to say:
        knowledge  -> (no grounded answer)  -> web        [if enabled, permitted and configured]
        analytics  -> (question not understood) -> knowledge
  * Permissions are enforced per agent, per call. Auto-routing never lets a user reach an agent they could not
    call directly.
  * A failing subsystem degrades the chat instead of crashing it; /health says which one.
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass
from typing import Any, AsyncIterator, Awaitable, Callable

from gateway.agents.base import Agent, AgentContext, AgentResult
from gateway.agents.ngo import NgoAgent
from gateway.errors import (AgentDisabled, AgentNotFound, BadRequest, ConversationNotFound, GatewayError, PermissionDenied,
                            SubsystemUnavailable)
from gateway.orchestrator.intent import (INTENT_ANALYTICS, INTENT_KNOWLEDGE, INTENT_SMALLTALK, INTENT_WEB, INTENT_WEATHER,
                                         IntentClassifier, IntentDecision)
from gateway.schemas import ChatRequest
from gateway.security import Principal
from gateway.services import Services
from ngoab.agents.greeting_agent import smalltalk_reply
from ngoab.utils.language_detector import detect_language
from ngoab.utils.logger import logger

SPECIALISTS = ("knowledge", "analytics", "web", "weather")
_INTENT_TO_AGENT = {INTENT_KNOWLEDGE: "knowledge", INTENT_SMALLTALK: "knowledge", INTENT_ANALYTICS: "analytics", INTENT_WEB: "web", INTENT_WEATHER: "weather"}
_AGENT_TO_INTENT = {"knowledge": INTENT_KNOWLEDGE, "analytics": INTENT_ANALYTICS, "web": INTENT_WEB, "weather": INTENT_WEATHER}
_LEAD = re.compile(r"^\s*(and|also|now|then|what about|ar|ebong|এবং|আর|আবার)\b[\s,]*", re.I)
_AGENT_TIMEOUT_S = {"knowledge": 120, "analytics": 60, "web": 60}

_MSG = {
    "en": {
        "denied": "Your role ({role}) doesn't have access to {what}. Please ask an administrator if you need it.",
        "error": "Sorry, the {agent} agent couldn't answer right now ({why}). Please try again shortly.",
        "web_note": "The NGOAB knowledge base has no grounded answer for this, so I searched the web:",
        "know_note": "I couldn't turn that into a database report, so I checked the knowledge base:",
    },
    "bn": {
        "denied": "আপনার ভূমিকা ({role}) দিয়ে {what} ব্যবহার করা যাবে না। প্রয়োজনে অ্যাডমিনের সাথে যোগাযোগ করুন।",
        "error": "দুঃখিত, {agent} এজেন্ট এখন উত্তর দিতে পারছে না ({why})। একটু পরে আবার চেষ্টা করুন।",
        "web_note": "NGOAB নলেজ বেসে এর নির্ভরযোগ্য উত্তর পাইনি, তাই ওয়েবে খুঁজেছি:",
        "know_note": "এটিকে ডাটাবেস রিপোর্টে রূপ দিতে পারিনি, তাই নলেজ বেস দেখেছি:",
    },
}
_WHAT = {"analytics": "database analytics and reports", "knowledge": "the knowledge base", "web": "web research", "weather": "weather intelligence"}


def _k(language: str) -> str:
    return "bn" if language in ("bangla", "banglish", "mixed-bn") else "en"


@dataclass
class Prepared:
    req: ChatRequest
    principal: Principal
    conversation_id: str
    ctx: AgentContext
    requested: str
    is_new: bool


Emit = Callable[[dict], Awaitable[None]]


class AgentOrchestrator:
    def __init__(self, services: Services, agents: dict[str, Agent], classifier: IntentClassifier):
        self.s = services
        self.agents = agents
        self.classifier = classifier
        ngo = agents.get("ngo")
        if isinstance(ngo, NgoAgent):
            ngo.delegate = self._run_auto_for_ngo
        self._current: dict[int, tuple[AgentContext, Emit | None]] = {}

    # ================================================================== availability helpers
    def _enabled(self, agent_id: str) -> bool:
        agent = self.agents.get(agent_id)
        if agent is None:
            return False
        return self.s.db.agent_enabled_map().get(agent_id, False)

    async def _usable(self, agent_id: str, principal: Principal) -> tuple[bool, str]:
        agent = self.agents.get(agent_id)
        if agent is None:
            return False, "unknown"
        if not principal.can(agent.permission):
            return False, "denied"
        if not self._enabled(agent_id):
            return False, "disabled"
        return True, ""

    # ================================================================== prepare
    def prepare(self, req: ChatRequest, principal: Principal) -> Prepared:
        message = req.message.strip()
        if not message:
            raise BadRequest("message must not be empty")
        if len(message) > self.s.settings.max_message_chars:
            raise BadRequest(f"message is longer than {self.s.settings.max_message_chars} characters")
        requested = "ngo" if req.agent_id == "auto" else req.agent_id
        agent = self.agents.get(requested)
        if agent is None:
            raise AgentNotFound(f"unknown agent '{requested}'")
        if not principal.can("ai:chat"):
            raise PermissionDenied("not allowed to use the AI assistant")
        if requested in SPECIALISTS:                      # explicit choice: fail loudly with a clear status
            if not principal.can(agent.permission):
                raise PermissionDenied(f"Your role '{principal.role}' is not allowed to use the {agent.name}")
            if not self._enabled(requested):
                raise AgentDisabled(f"The {agent.name} is disabled by an administrator")
        elif not self._enabled(requested):
            raise AgentDisabled(f"The {agent.name} is disabled")

        db = self.s.db
        is_new = False
        if req.conversation_id:
            conv = db.get_conversation(req.conversation_id, principal.tenant_id)
            if conv is None or (conv["username"] != principal.username and principal.role != "admin"):
                raise ConversationNotFound("conversation not found")
            if conv["username"] != principal.username:                # an admin may read, never write, someone else's chat
                raise PermissionDenied("you cannot post into another user's conversation")
            conv_id = conv["id"]
            history = db.get_messages(conv_id, limit=self.s.settings.conversation_history_turns * 2, tenant_id=principal.tenant_id)
        else:
            conv_id = db.create_conversation(principal.username, title=message[:60], agent_id=requested, tenant_id=principal.tenant_id)
            history = []
            is_new = True

        prev_lang = next((m["language"] for m in reversed(history) if m["role"] == "user" and m.get("language")), None)
        language = detect_language(message, prev_lang)
        report_lang = req.report_lang or _k(language)
        ctx = AgentContext(principal=principal, conversation_id=conv_id, language=language, report_lang=report_lang,
                           history=history, allow_llm_fallback=req.allow_llm_fallback)
        return Prepared(req=req, principal=principal, conversation_id=conv_id, ctx=ctx, requested=requested, is_new=is_new)

    # ================================================================== execute
    async def execute(self, prep: Prepared, emit: Emit | None = None) -> dict:
        t0 = time.perf_counter()
        message = prep.req.message.strip()
        ctx = prep.ctx
        self._current[id(ctx)] = (ctx, emit)
        try:
            if prep.requested in SPECIALISTS:
                routing = {"strategy": "explicit", "intent": _AGENT_TO_INTENT[prep.requested], "confidence": 1.0,
                           "reasons": ["agent selected by the user"], "agents_invoked": [prep.requested], "chain": None, "denied": False}
                if emit:
                    await emit({"type": "routing", **routing})
                timings: dict[str, Any] = {"agents": {}}
                result = await self._call(prep.requested, message, ctx, emit, timings)
            else:
                result, routing, timings = await self._route_auto(message, ctx, emit)
        finally:
            self._current.pop(id(ctx), None)
        timings["total"] = round((time.perf_counter() - t0) * 1000)
        return self._finalize(prep, result, routing, timings)

    async def run(self, req: ChatRequest, principal: Principal) -> dict:
        prep = self.prepare(req, principal)
        return await self.execute(prep)

    async def stream(self, prep: Prepared) -> AsyncIterator[dict]:
        """NDJSON-ready events: start, routing, chunk*, done{response}.  `done.response.answer` is authoritative."""
        queue: asyncio.Queue = asyncio.Queue()

        async def emit(ev: dict) -> None:
            await queue.put(ev)

        async def producer() -> None:
            try:
                response = await self.execute(prep, emit)
                await queue.put({"type": "done", "response": response})
            except Exception as exc:                      # pragma: no cover - execute() already isolates agent errors
                logger.opt(exception=True).error(f"[Orchestrator] stream failure: {exc}")
                await queue.put({"type": "error", "message": "internal error"})
            finally:
                await queue.put(None)

        yield {"type": "start", "conversation_id": prep.conversation_id}
        task = asyncio.create_task(producer())
        try:
            while True:
                ev = await queue.get()
                if ev is None:
                    break
                yield ev
        finally:
            if not task.done():
                task.cancel()

    # ================================================================== auto routing (NGO agent)
    async def _run_auto_for_ngo(self, query: str, ctx: AgentContext) -> AgentResult:
        """Entry used when something calls agents['ngo'].run() directly."""
        _, emit = self._current.get(id(ctx), (ctx, None))
        result, routing, timings = await self._route_auto(query, ctx, emit)
        result.meta["routing"] = routing
        return result

    def _previous_agent(self, ctx: AgentContext) -> str | None:
        for m in reversed(ctx.history):
            if m["role"] == "assistant" and m.get("agent_id"):
                return m["agent_id"]
        return None

    def _contextualize_analytics(self, query: str, ctx: AgentContext) -> str:
        """'... by year' after a report -> 'previous question + by year' (only if the new text names no subject)."""
        parse = self.classifier.parse_fn
        if parse is None:
            return query
        try:
            if not (parse(query).get("spec") or {}).get("subject_inferred"):
                return query
        except Exception:
            return query
        hist = ctx.history
        for i in range(len(hist) - 1, 0, -1):
            if hist[i]["role"] == "assistant" and hist[i].get("agent_id") == "analytics" and hist[i - 1]["role"] == "user":
                base = hist[i - 1]["content"]
                return f"{base} {_LEAD.sub('', query)}".strip()[:500]
        return query

    async def _route_auto(self, query: str, ctx: AgentContext, emit: Emit | None) -> tuple[AgentResult, dict, dict]:
        timings: dict[str, Any] = {"agents": {}}
        decision = self.classifier.classify(query)
        prev = self._previous_agent(ctx)
        if (decision.intent == INTENT_KNOWLEDGE and decision.confidence <= 0.5 and prev in ("analytics", "web")
                and len(query.split()) <= 5):
            decision = IntentDecision(_AGENT_TO_INTENT[prev], 0.6, [f"short follow-up: continuing with the {prev} agent"])
        target = _INTENT_TO_AGENT[decision.intent]
        routing: dict[str, Any] = {"strategy": "auto", **decision.as_dict(), "agents_invoked": [], "chain": None, "denied": False}
        k = _k(ctx.language)

        # --- permission / availability of the chosen specialist
        ok, why = await self._usable(target, ctx.principal)
        if not ok and why == "denied":
            routing["denied"] = True
            routing["agents_invoked"] = []
            if emit:
                await emit({"type": "routing", **routing})
            msg = _MSG[k]["denied"].format(role=ctx.principal.role, what=_WHAT[target])
            return AgentResult(agent_id="ngo", answer=msg, grounded=False, meta={"denied": target}), routing, timings
        if not ok:                                            # disabled -> quietly use the knowledge agent
            routing["reasons"] = routing["reasons"] + [f"{target} agent is {why}; using knowledge agent"]
            target = "knowledge"
        if target == "analytics":
            query = self._contextualize_analytics(query, ctx)

        routing["agents_invoked"].append(target)
        if emit:
            await emit({"type": "routing", **routing})

        # --- smalltalk must work even when the knowledge stack is down (it needs no retrieval)
        if decision.intent == INTENT_SMALLTALK and self.s.controller is None:
            text = smalltalk_reply(query, ctx.language)
            if text:
                return AgentResult(agent_id="knowledge", answer=text, grounded=True, meta={"smalltalk": True}), routing, timings

        result = await self._call(target, query, ctx, emit, timings)

        # --- chains: a second agent only when the first has nothing grounded
        if decision.intent != INTENT_SMALLTALK and not result.meta.get("error"):
            if target == "knowledge" and not result.grounded and self.s.settings.web_fallback_enabled:
                ok_w, _ = await self._usable("web", ctx.principal)
                web_agent = self.agents.get("web")
                if ok_w and web_agent is not None and (getattr(web_agent, "configured", False)):
                    routing["agents_invoked"].append("web")
                    routing["chain"] = "knowledge→web: no grounded answer in the knowledge base"
                    w = await self._call("web", query, ctx, None, timings)
                    if w.grounded:
                        w.answer = f"{_MSG[k]['web_note']}\n\n{w.answer}"
                        w.warnings = result.warnings + w.warnings
                        result = w
            elif target == "analytics" and not result.grounded and result.meta.get("understood") is False:
                ok_k, _ = await self._usable("knowledge", ctx.principal)
                if ok_k:
                    routing["agents_invoked"].append("knowledge")
                    routing["chain"] = "analytics→knowledge: the question is not a database report"
                    kr = await self._call("knowledge", query, ctx, emit, timings)
                    if not kr.meta.get("error"):
                        kr.answer = f"{_MSG[k]['know_note']}\n\n{kr.answer}" if kr.grounded else kr.answer
                        result = kr
        return result, routing, timings

    # ================================================================== single agent call
    async def _call(self, agent_id: str, query: str, ctx: AgentContext, emit: Emit | None, timings: dict) -> AgentResult:
        agent = self.agents[agent_id]
        t0 = time.perf_counter()
        try:
            async def go() -> AgentResult:
                if emit is not None and agent.supports_stream:
                    chunks: list[str] = []
                    done: dict = {}
                    async for ev in agent.stream(query, ctx):
                        if ev.get("type") == "chunk":
                            chunks.append(ev.get("text", ""))
                            await emit({"type": "chunk", "text": ev.get("text", ""), "agent_id": agent_id})
                        elif ev.get("type") == "done":
                            done = ev
                        elif ev.get("type") == "error":
                            raise GatewayError(ev.get("text", "agent error"))
                    return await self._result_from_stream(agent, "".join(chunks), done)
                return await agent.run(query, ctx)

            result = await asyncio.wait_for(go(), timeout=_AGENT_TIMEOUT_S.get(agent_id, 60))
        except SubsystemUnavailable as exc:
            result = self._error_result(agent_id, ctx, exc.message, exc.code)
        except asyncio.TimeoutError:
            result = self._error_result(agent_id, ctx, "timed out", "timeout")
        except Exception as exc:
            logger.opt(exception=True).error(f"[Orchestrator] agent '{agent_id}' failed: {exc}")
            result = self._error_result(agent_id, ctx, type(exc).__name__, "agent_error")
        timings["agents"][agent_id] = round((time.perf_counter() - t0) * 1000)
        return result

    async def _result_from_stream(self, agent: Agent, text: str, done: dict) -> AgentResult:
        from gateway.agents.knowledge import _sources, is_ungrounded_fallback
        from ngoab.utils.response_sanitizer import sanitize_chat_response
        answer = sanitize_chat_response(text)
        return AgentResult(agent_id=agent.id, answer=answer, sources=_sources(done.get("sources")),
                           grounded=not is_ungrounded_fallback(answer),
                           meta={"context_chunks": int(done.get("context_chunks", 0) or 0)})

    def _error_result(self, agent_id: str, ctx: AgentContext, why: str, code: str) -> AgentResult:
        name = self.agents[agent_id].name
        return AgentResult(agent_id=agent_id, answer=_MSG[_k(ctx.language)]["error"].format(agent=name, why=why),
                           grounded=False, warnings=[f"{name}: {why}"], meta={"error": code})

    # ================================================================== aggregation + persistence
    def _finalize(self, prep: Prepared, result: AgentResult, routing: dict, timings: dict) -> dict:
        ctx = prep.ctx
        seen: set = set()
        sources: list[dict] = []
        for src in result.sources:
            key = (src.get("type"), src.get("title"), src.get("url"))
            if key in seen:
                continue
            seen.add(key)
            sources.append({**src, "agent": src.get("agent") or result.agent_id})
        final_agent = result.agent_id
        status = "error" if result.meta.get("error") else "ok"
        db = self.s.db
        db.add_message(prep.conversation_id, "user", prep.req.message.strip(), language=ctx.language, tenant_id=ctx.principal.tenant_id)
        response = {
            "conversation_id": prep.conversation_id, "message_id": "", "status": status,
            "agent_id": final_agent, "requested_agent": prep.req.agent_id, "routing": routing,
            "answer": result.answer, "language": ctx.language, "sources": sources,
            "analytics": result.analytics, "web": result.web, "warnings": result.warnings, "timings_ms": timings,
        }
        payload = {k: response[k] for k in ("routing", "sources", "analytics", "web", "warnings", "timings_ms", "status")}
        response["message_id"] = db.add_message(prep.conversation_id, "assistant", result.answer, agent_id=final_agent,
                                                language=ctx.language, payload=payload, tenant_id=ctx.principal.tenant_id)
        return response
