"""Contract between the rule-based engine ("System 1") and an optional fallback ("System 2").

app/core never imports an LLM library. The engine is given an object with this shape (see
app/llm/system2.py), and ReportService decides when to call it: only when System 1 understood
nothing in the question and the caller allowed it (`use_llm`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class FallbackAnswer:
    sql: str                         # the SQL that was executed (after self-correction)
    columns: list[str]
    rows: list[tuple]
    source: str                      # e.g. "ollama/llama3.1"
    corrected: bool = False
    attempts: int = 0
    truncated: bool = False
    notes: list[str] = field(default_factory=list)


class FallbackError(Exception):
    """The fallback could not answer (LLM unreachable, refused, unsafe SQL, ...). Message is user-safe."""


class Fallback(Protocol):
    name: str

    def answer(self, question: str) -> FallbackAnswer:
        ...
