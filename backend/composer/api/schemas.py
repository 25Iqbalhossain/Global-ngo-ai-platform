from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class TextIn(BaseModel):
    text: str = Field(..., max_length=500, examples=["দেশ অনুসারে বিদেশী বিশেষজ্ঞ কতজন"])
    # report language only; the question itself may be Bangla, English or Banglish either way
    lang: Literal["bn", "en"] = Field("bn", description="Report language: bn (Bangla) or en (English)")
    # allow the LLM fallback for this request (only matters when LLM_ENABLED and the rules understood nothing)
    use_llm: bool = Field(False, description="Allow the optional LLM fallback for this request")


class EchoToken(BaseModel):
    start: int
    end: int
    kind: str
    text: str


class Chip(BaseModel):
    kind: str
    label: str
    value: str
    spans: list[list[int]]


class ParseOut(BaseModel):
    text: str
    lang: str = "bn"
    spec: dict[str, Any]
    echo: list[EchoToken]
    chips: list[Chip]


class Kpi(BaseModel):
    label: str
    value: str
    unit: str = ""
    hero: bool = False


class Insight(BaseModel):
    severity: str
    html: str
    add: str | None = None


class SqlBlock(BaseModel):
    label: str
    sql: str


class SqlOut(BaseModel):
    executed_dialect: str
    mysql: list[SqlBlock]
    executed: list[SqlBlock]


class ReportOut(ParseOut):
    title: str
    meta: str
    kpis: list[Kpi]
    narrative: str
    insights: list[Insight]
    body: dict[str, Any]
    sql: SqlOut
    error: str | None = None
    notice: str | None = None      # set when no word was understood; body is then {"type": "none"}
    engine: str = "rules"          # "rules" (System 1) or "llm" (System 2 fallback)
    llm_available: bool = False    # LLM fallback configured on the server
