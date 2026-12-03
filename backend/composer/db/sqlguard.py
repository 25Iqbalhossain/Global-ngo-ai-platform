"""Defence in depth: structural read-only check on every SQL statement before it reaches the database.

The compiler only assembles SQL from semantic_layer.yaml expressions and binds user values as
`:pN`, so this guard should never fire in normal use. It exists so that a mistake in the YAML,
the compiler or a future change cannot turn into a write, a second statement or a slow/unsafe call.

Rules (fail closed: anything sqlglot cannot parse is rejected):
  * exactly one statement
  * the statement is a SELECT (WITH ... SELECT included) or UNION / INTERSECT / EXCEPT of SELECTs
  * no write / DDL / session / procedural node anywhere in the tree (INSERT, UPDATE, DELETE, DROP,
    CREATE, ALTER, SET, PRAGMA, CALL, ...), no SELECT ... INTO, no FOR UPDATE / LOCK IN SHARE MODE
  * no denied functions (sleep, file access, locks, extension loading)
"""
from __future__ import annotations

from functools import lru_cache

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

# sqlglot dialect names for Database.dialect
_DIALECT = {"mysql": "mysql", "sqlite": "sqlite"}

_ROOTS: tuple[type[exp.Expression], ...] = (exp.Select, exp.Union, exp.Intersect, exp.Except, exp.Subquery)

_DENIED_NODE_NAMES = (
    "Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "AlterTable", "TruncateTable",
    "Command", "Set", "Pragma", "Transaction", "Commit", "Rollback", "Use", "Grant", "Revoke",
    "Into", "Lock", "LoadData", "Copy", "Analyze", "Describe", "Kill",
)
_DENIED_NODES: tuple[type[exp.Expression], ...] = tuple(
    t for t in (getattr(exp, n, None) for n in _DENIED_NODE_NAMES) if isinstance(t, type)
)

_DENIED_FUNCS = frozenset({
    "SLEEP", "BENCHMARK", "LOAD_FILE", "GET_LOCK", "RELEASE_LOCK", "RELEASE_ALL_LOCKS", "IS_FREE_LOCK",
    "IS_USED_LOCK", "MASTER_POS_WAIT", "SOURCE_POS_WAIT", "SYS_EXEC", "SYS_EVAL", "SYS_GET", "SYS_SET",
    "LOAD_EXTENSION", "READFILE", "WRITEFILE", "EDIT", "FTS3_TOKENIZER", "RANDOMBLOB", "ZEROBLOB",
})


class UnsafeSQL(ValueError):
    """Raised when a statement is not a single read-only SELECT."""


def _func_name(node: exp.Func) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name).upper()
    try:
        return node.sql_name().upper()
    except Exception:  # pragma: no cover - defensive
        return type(node).__name__.upper()


def check(sql: str, dialect: str = "mysql") -> None:
    """Raise UnsafeSQL unless `sql` is exactly one read-only SELECT."""
    error = _verdict(sql, dialect)
    if error:
        raise UnsafeSQL(error)


@lru_cache(maxsize=1024)
def _verdict(sql: str, dialect: str) -> str | None:
    """None if safe, else the reason. Cached: user values are bound as :pN, so the same SQL text
    recurs across requests and the verdict depends only on the text."""
    try:
        _check(sql, dialect)
    except UnsafeSQL as exc:
        return str(exc)
    return None


def _check(sql: str, dialect: str) -> None:
    read = _DIALECT.get(dialect, dialect)
    try:
        statements = [s for s in sqlglot.parse(sql, read=read) if s is not None]
    except SqlglotError as exc:
        raise UnsafeSQL(f"SQL could not be verified as read-only: {exc}".splitlines()[0]) from exc
    if len(statements) != 1:
        raise UnsafeSQL(f"exactly one statement allowed, got {len(statements)}")
    root = statements[0]
    if not isinstance(root, _ROOTS):
        raise UnsafeSQL(f"only SELECT is allowed, got {type(root).__name__.upper()}")
    for node in root.walk():
        if isinstance(node, _DENIED_NODES):
            raise UnsafeSQL(f"{type(node).__name__.upper()} is not allowed in a read-only query")
        if isinstance(node, exp.Func) and _func_name(node) in _DENIED_FUNCS:
            raise UnsafeSQL(f"function {_func_name(node)} is not allowed")
