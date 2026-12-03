"""Wires semantic layer + database + lexicon + report service together."""
from __future__ import annotations

import logging
import threading
from typing import Callable

from composer.db.database import Database

from .dialects import DIALECTS, MYSQL
from .lexicon import Lexicon
from .report import ReportService
from .semantic import SemanticLayer


log = logging.getLogger(__name__)


class Engine:
    """`settings` is only needed for the optional LLM fallback (LLM_ENABLED); `fallback_factory`
    lets tests plug in a fake System 2."""

    def __init__(self, db: Database, settings=None, fallback_factory: Callable | None = None):
        self.db = db
        self.settings = settings
        self.fallback_factory = fallback_factory
        self.llm_error: str | None = None
        self._lock = threading.Lock()
        self.reload()

    def _build_fallback(self, sem: SemanticLayer, service: ReportService):
        if self.fallback_factory is not None:
            return self.fallback_factory(self.db, sem, service)
        if not (self.settings and getattr(self.settings, "llm_enabled", False)):
            return None
        try:
            from composer.llm.system2 import System2   # imported only when enabled: aaizaql is optional
            self.llm_error = None
            return System2(self.settings, self.db, sem, service)
        except Exception as exc:   # a broken LLM setup must not take the rule-based service down
            log.error("LLM fallback disabled: %s", exc)
            self.llm_error = str(exc).splitlines()[0][:200]
            return None

    def reload(self) -> None:
        sem = SemanticLayer.load()
        lex = Lexicon.build(sem, self.db.raw)
        service = ReportService(sem, lex, self.db.query, DIALECTS[self.db.dialect])
        service.fallback = self._build_fallback(sem, service)
        with self._lock:  # swap atomically so in-flight requests keep a consistent view
            self.sem, self.lexicon, self.service = sem, lex, service

    def llm_status(self) -> dict:
        fb = self.service.fallback
        enabled = bool(self.settings and getattr(self.settings, "llm_enabled", False)) or fb is not None
        return {"enabled": enabled, "ready": fb is not None, "provider": getattr(fb, "name", None), "error": self.llm_error}

    def describe(self) -> dict:
        sem = self.sem
        return {
            "entities": {k: {"label": e.label, "table": sem.tables[e.alias], "synonyms": e.synonyms} for k, e in sem.entities.items()},
            "fields": {
                k: {"entity": f.entity, "label": f.label, "type": f.type, "synonyms": f.synonyms,
                    "values": {v: f.value_labels.get(v, v) for v in f.values}, "sql_mysql": f.sql(MYSQL) if f.expr else None}
                for k, f in sem.fields.items()
            },
        }
