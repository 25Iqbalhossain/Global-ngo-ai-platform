"""Analytics endpoints: thin wrappers over the Report Composer service (deterministic, read-only)."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends

from gateway.adapters.banglish_bridge import bridge_banglish
from gateway.api.deps import get_services
from gateway.schemas import ReportRequest
from gateway.security import Principal, require
from gateway.services import Services

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.post("/report", summary="Question -> parsed spec -> read-only SQL -> KPIs, charts, tables, narrative")
async def analytics_report(body: ReportRequest, principal: Principal = Depends(require("analytics:report")),
                           services: Services = Depends(get_services)):
    engine = await services.get_engine()
    text = bridge_banglish(body.text)
    max_rows = getattr(services.composer_settings, "max_rows", 500)
    report = await asyncio.to_thread(engine.service.build, text, max_rows=max_rows, lang=body.lang, use_llm=body.use_llm)
    if text != body.text:
        report["interpreted_as"] = text
    return report


@router.post("/parse", summary="How the question is understood (no database access)")
async def analytics_parse(body: ReportRequest, principal: Principal = Depends(require("analytics:report")),
                          services: Services = Depends(get_services)):
    engine = await services.get_engine()
    return await asyncio.to_thread(engine.service.parse_only, bridge_banglish(body.text), body.lang)


@router.get("/examples", summary="Example questions (flat, or ?grouped=true for tabs)")
async def analytics_examples(grouped: bool = False, principal: Principal = Depends(require("analytics:report")),
                             services: Services = Depends(get_services)):
    e = await services.get_engine()
    if grouped:
        return [{"id": g["id"], "label": g["label"], "label_en": g["label_en"], "items": g["items"]}
                for g in e.sem.lang.get("example_groups", [])]
    return e.sem.lang.get("examples", [])


@router.get("/semantic", summary="Entities / fields / synonyms the parser understands")
async def analytics_semantic(principal: Principal = Depends(require("analytics:report")), services: Services = Depends(get_services)):
    return (await services.get_engine()).describe()


@router.post("/reload", summary="Reload YAML + gazetteer from the database (admin)")
async def analytics_reload(principal: Principal = Depends(require("agents:manage")), services: Services = Depends(get_services)):
    e = await services.get_engine()
    await asyncio.to_thread(e.reload)
    services.db.audit(principal.username, "analytics.reload")
    return {"status": "reloaded", "lexicon_phrases": len(e.lexicon)}
