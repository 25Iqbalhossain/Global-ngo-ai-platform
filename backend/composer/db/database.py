"""Thin read-only query layer over SQLAlchemy Core. Every statement passes composer.db.sqlguard first."""
from __future__ import annotations

import logging
from typing import Iterable

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine

from .sqlguard import check as check_read_only

log = logging.getLogger(__name__)


class Database:
    def __init__(self, url: str, timeout_ms: int = 8000):
        self.url = url
        self.dialect = "mysql" if url.startswith("mysql") else "sqlite"
        kwargs = {"pool_pre_ping": True}
        if self.dialect == "sqlite":
            kwargs["connect_args"] = {"check_same_thread": False}
        self.engine: Engine = create_engine(url, **kwargs)
        if self.dialect == "mysql":
            @event.listens_for(self.engine, "connect")
            def _session_setup(dbapi_conn, _):  # pragma: no cover - needs MySQL
                cur = dbapi_conn.cursor()
                cur.execute(f"SET SESSION MAX_EXECUTION_TIME = {int(timeout_ms)}")
                cur.execute("SET SESSION TRANSACTION READ ONLY")
                cur.close()

    def query(self, sql: str, params: dict | None = None) -> list[tuple]:
        check_read_only(sql, self.dialect)   # raises UnsafeSQL; nothing unverified reaches the DB
        with self.engine.connect() as conn:
            return [tuple(r) for r in conn.execute(text(sql), params or {})]

    def query_with_columns(self, sql: str, params: dict | None = None) -> tuple[list[str], list[tuple]]:
        """Like query(), plus the result column names (used for LLM-generated SQL, whose shape is unknown)."""
        check_read_only(sql, self.dialect)
        with self.engine.connect() as conn:
            res = conn.execute(text(sql), params or {})
            return list(res.keys()), [tuple(r) for r in res]

    def raw(self, sql: str) -> Iterable[tuple]:
        return self.query(sql)

    def ping(self) -> bool:
        try:
            self.query("SELECT 1")
            return True
        except Exception as exc:
            log.warning("db ping failed: %s", exc)
            return False
