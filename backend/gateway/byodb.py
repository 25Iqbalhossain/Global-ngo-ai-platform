"""BYODB validation and guarded execution.

Network connections are not made by this build. SQLite demo sources are confined to a per-tenant folder
and executed read-only with table authorization, a wall-clock deadline and a row cap.
"""
from __future__ import annotations

import ipaddress
import socket
import sqlite3
import time
from pathlib import Path
from typing import Iterable, Mapping

from composer.db.sqlguard import check

_BACKEND_ROOT = Path(__file__).resolve().parent.parent
_MAX_VALUE_BYTES = 1_000_000


class TableNotAuthorized(PermissionError):
    """The statement touched something outside the agent's selected tables."""


def validate_host(host: str, allowed_private: str = "") -> None:
    allowed = {x.strip().lower() for x in allowed_private.split(",") if x.strip()}
    if host.lower() in allowed:
        return
    try:
        addresses = {x[4][0] for x in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    except (socket.gaierror, UnicodeError) as exc:
        raise ValueError("database host could not be resolved") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if (not ip.is_global or ip.is_multicast) and address.lower() not in allowed:
            raise ValueError("private, loopback, link-local and metadata database hosts are blocked")


def safe_query(sql: str, dialect: str, max_rows: int) -> str:
    check(sql, "postgres" if dialect == "postgres" else dialect)
    # Convenience only; the enforced cap is fetchmany() in run_sqlite_query. Existing LIMIT is retained.
    if " limit " not in f" {sql.lower()} ":
        return sql.rstrip().rstrip(";") + f" LIMIT {max_rows}"
    return sql


def tenant_sqlite_path(base_dir: str, tenant_id: int, database_name: str) -> Path:
    """Resolve a SQLite source strictly inside <base_dir>/<tenant_id>/ (symlinks and '..' resolved first)."""
    base = Path(base_dir)
    if not base.is_absolute():
        base = _BACKEND_ROOT / base
    root = (base / str(int(tenant_id))).resolve()
    try:
        path = (root / database_name).resolve()
        usable = path.is_relative_to(root) and path.is_file()
    except (OSError, ValueError, RuntimeError):
        usable = False
    if not usable:
        # One message for "missing" and "outside", so the API cannot be used to probe the filesystem.
        raise ValueError("SQLite database must be an existing file inside this organization's data folder")
    return path


def open_readonly(path: Path, timeout: float) -> sqlite3.Connection:
    db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=timeout)
    db.execute("PRAGMA query_only=ON")
    return db


def run_sqlite_query(path: Path, sql: str, allowed_tables: Iterable[str], timeout: float, max_rows: int, allowed_columns: Mapping[str, Iterable[str]] | None = None) -> tuple[list[str], list[dict]]:
    """Run one guarded SELECT. Every base table (and view) SQLite reads must be in `allowed_tables`."""
    statement = safe_query(sql, "sqlite", max_rows)
    allowed = {t.lower() for t in allowed_tables}
    columns_policy = None if allowed_columns is None else {t.lower(): {c.lower() for c in cols} for t, cols in allowed_columns.items()}
    denied: list[str] = []

    def authorize(action, arg1, arg2, _database, _source):
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, 33):      # 33 = SQLITE_RECURSIVE
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ and (arg1 or "").lower() in allowed and not (arg1 or "").lower().startswith("sqlite_"):
            # SQLite authorizes base-column reads even inside aliases, filters and expressions.
            if columns_policy is None or ((arg2 or "").lower() in columns_policy.get((arg1 or "").lower(), set())):
                return sqlite3.SQLITE_OK
        denied.append(str(arg1))
        return sqlite3.SQLITE_DENY

    db = open_readonly(path, timeout)
    try:
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, _MAX_VALUE_BYTES)
        db.set_authorizer(authorize)
        deadline = time.monotonic() + timeout
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        try:
            cursor = db.execute(statement)
            columns = [x[0] for x in cursor.description or []]
            rows = [dict(zip(columns, item)) for item in cursor.fetchmany(max_rows)]
        except sqlite3.Error:
            if denied:
                raise TableNotAuthorized("the query reads a table or column that is not authorized for this agent") from None
            raise
        return columns, rows
    finally:
        db.close()
