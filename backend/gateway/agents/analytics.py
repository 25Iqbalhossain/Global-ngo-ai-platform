"""Analytics Agent = the existing NGO Report Composer, unchanged, behind the Agent contract.

The deterministic pipeline is untouched: rule-based parse -> YAML semantic layer -> SQL compiler ->
sqlglot read-only guard -> read-only DB session -> KPI / narrative / insight / chart-table payload.
The platform never writes SQL. The only LLM involvement is Composer's own OPTIONAL "System 2" fallback,
which stays off unless LLM_ENABLED=true AND the request opts in, and whose SQL still goes through the guard.
"""
from __future__ import annotations

import asyncio
import re

from gateway.adapters.banglish_bridge import bridge_banglish
from gateway.agents.base import Agent, AgentContext, AgentResult
from gateway.services import Services

_B_TAG = re.compile(r"</?b>", re.I)
_TAGS = re.compile(r"<[^>]+>")


def html_to_markdown(html: str) -> str:
    """Composer narratives are plain text with <b> tags (dynamic values already escaped server-side)."""
    text = re.sub(r"<b>(.*?)</b>", r"**\1**", html or "", flags=re.I | re.S)
    text = _TAGS.sub("", text)
    return (text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').strip())


def build_answer_text(report: dict) -> str:
    """Chat-friendly summary of a report: title, headline KPIs, narrative."""
    parts: list[str] = []
    if report.get("title"):
        parts.append(f"**{report['title']}**")
    kpis = [k for k in report.get("kpis", [])[:4]]
    if kpis:
        parts.append(" · ".join(f"{k['label']}: **{k['value']}{(' ' + k['unit']) if k.get('unit') else ''}**" for k in kpis))
    if report.get("narrative"):
        parts.append(html_to_markdown(report["narrative"]))
    return "\n\n".join(parts)


class AnalyticsAgent(Agent):
    id = "analytics"
    name = "Analytics Agent"
    description = ("Turns statistical questions into verified, read-only database reports: KPIs, charts, tables "
                   "and a written narrative, in Bangla or English. Deterministic: no LLM-written SQL.")
    permission = "analytics:report"
    capabilities = ("Natural-language to SQL (rule based)", "Read-only SQL guard", "KPIs, charts, tables",
                    "Automatic narrative", "Bangla / English reports")
    example_prompts = ("How many foreign experts by country?", "দেশ অনুসারে বিদেশী বিশেষজ্ঞ কতজন", "Management summary")
    card = False                     # reached through the NGO agent or the Analytics & Reports page

    def __init__(self, services: Services):
        self.s = services

    async def run(self, query: str, ctx: AgentContext) -> AgentResult:
        engine = await self.s.get_engine()
        text = query
        warnings: list[str] = []
        bridged = bridge_banglish(query)          # no-op unless the text really is romanised Bangla
        if bridged != query:
            text = bridged
            warnings.append(f"Banglish statistical terms were mapped to the analytics vocabulary: \u201c{bridged}\u201d")
        max_rows = getattr(self.s.composer_settings, "max_rows", 500)
        report = await asyncio.to_thread(
            engine.service.build, text, max_rows=max_rows, lang=ctx.report_lang, use_llm=ctx.allow_llm_fallback)
        notice = report.get("notice")
        error = report.get("error")
        if notice:
            # Composer understood nothing in the question: not a real analytics answer.
            return AgentResult(agent_id=self.id, answer=notice, grounded=False, analytics=report,
                               warnings=warnings, meta={"understood": False})
        if error:
            return AgentResult(agent_id=self.id, answer=f"{report.get('title', '')}\n\n{error}".strip(), grounded=False,
                               analytics=report, warnings=warnings + ["The database query failed."], meta={"understood": True, "error": True})
        sources = [{"type": "database", "title": s["label"], "snippet": s["sql"][:400]}
                   for s in (report.get("sql", {}).get("executed") or [])[:3]]
        return AgentResult(agent_id=self.id, answer=build_answer_text(report), sources=sources, analytics=report,
                           warnings=warnings, meta={"understood": True, "engine": report.get("engine", "rules"),
                                                    "interpreted_as": text if text != query else None})

    async def parse(self, query: str, lang: str = "en") -> dict:
        engine = await self.s.get_engine()
        return await asyncio.to_thread(engine.service.parse_only, bridge_banglish(query), lang)

    async def health(self) -> dict:
        if not self.s.settings.analytics_enabled:
            return {"status": "disabled"}
        e = self.s.engine
        if e is None:
            return {"status": "down", "error": self.s.analytics_error or "not started"}
        ok = await asyncio.to_thread(e.db.ping)
        return {"status": "ok" if ok else "down", "dialect": e.db.dialect, "lexicon_phrases": len(e.lexicon),
                "llm_fallback": e.llm_status()}
