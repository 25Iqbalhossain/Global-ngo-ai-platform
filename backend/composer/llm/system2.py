"""System 2: optional LLM fallback built from aaizaql's parts.

Only used when LLM_ENABLED=true and the rule-based parser (System 1) understood nothing.

aaizaql's own QueryEngine is NOT used, on purpose:
  * it executes SQL through its own DB connector, bypassing app/db/sqlguard, the read-only
    session and the statement timeout;
  * its summarizer sends result rows to the LLM (this DB holds passport numbers);
  * it requires ChromaDB, which downloads an embedding model at first use.
Instead we reuse its LLM providers, SQLGenerator, SQLValidator and SelfCorrector, and give them
  * a connector that runs everything through our Database (guard + read-only + timeout + row cap),
  * a static "vector store" holding a schema written from semantic_layer.yaml and few-shot
    examples that the rule engine compiled itself (no embeddings, no network),
  * documentation (value conventions) from the YAML as well.
The LLM sees: the question, that schema/documentation, and example SQL. Never result rows.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from composer.core.dialects import DIALECTS
from composer.core.fallback import FallbackAnswer, FallbackError
from composer.core.semantic import SemanticLayer
from composer.db.database import Database
from composer.db.sqlguard import UnsafeSQL

log = logging.getLogger(__name__)

# provider -> aaizaql Settings field for the API key (claude uses Anthropic's key name)
_KEY_FIELD = {"claude": "anthropic_api_key"}
_LONG_EXPR = 300          # longer YAML expressions are described, not copied, into the prompt
_MAX_EXAMPLE_SQL = 1500   # skip compiled examples longer than this (keeps small local models focused)


@dataclass
class _Hit:
    """Duck-typed aaizaql SearchHit: generator/corrector only read `.text`."""
    text: str
    score: float = 1.0
    id: str = ""
    metadata: dict | None = None


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"\w+", s.lower()) if len(w) > 1}


class StaticContext:
    """Replaces aaizaql's VectorStoreAdapter and SemanticStore with fixed, YAML-derived context.

    `search(filter_type="ddl")` returns the whole (small) schema; `search(filter_type="qa_pair")`
    ranks example questions by word overlap. Deterministic and offline.
    """

    def __init__(self, schema: list[str], docs: str, examples: list[tuple[str, str]]):
        self.schema, self.docs, self.examples = schema, docs, examples

    # VectorStoreAdapter API
    def search(self, query: str, filter_type: str | None = None, top_k: int = 5, **_: Any) -> list[_Hit]:
        if filter_type == "ddl":
            return [_Hit(t) for t in self.schema]
        if filter_type == "qa_pair":
            q = _words(query)
            ranked = sorted(self.examples, key=lambda e: -len(q & _words(e[0])))
            return [_Hit(f"Question: {qq}\nSQL: {sql}") for qq, sql in ranked[:top_k]]
        return []

    # SemanticStore API
    def has_enums(self) -> bool:
        return False

    def get_enum_block(self) -> str:
        return ""

    def search_documentation(self, question: str, top_k: int = 3) -> str:
        return self.docs


def describe_schema(sem: SemanticLayer, dialect: str) -> tuple[list[str], str]:
    """Schema chunks (one per table, only columns the semantic layer uses) and documentation."""
    d = DIALECTS[dialect]
    plain = {a: t for a, t in sem.tables.items() if not t.lstrip().startswith("(")}
    cols: dict[str, set[str]] = {a: set() for a in plain}
    texts = [f.expr for f in sem.fields.values()] + [f.filter_expr or "" for f in sem.fields.values()]
    texts += [e.on for e in sem.edges] + [s["expr"] for E in sem.entities.values() for s in E.summary]
    texts += [E.pk for E in sem.entities.values()]
    for t in texts:
        for a, c in re.findall(r"\b([a-z]{1,2})\.([A-Za-z_]\w*)", t or ""):
            if a in cols:
                cols[a].add(c)
    schema = []
    for a, table in plain.items():
        lines = [f"TABLE {table} (alias {a}): " + ", ".join(sorted(cols[a]))]
        for e in sem.edges:
            if e.a == a and e.b in plain:
                lines.append(f"  JOIN {plain[e.b]} {e.b} ON {e.on}")
        schema.append("\n".join(lines))
    for a, table in sem.tables.items():   # derived tables: give the LLM the exact join to copy
        if a in plain:
            continue
        for e in sem.edges:
            if e.b == a and e.a in plain:
                schema.append(f"DERIVED TABLE {a} (from {plain[e.a]} {e.a}): LEFT JOIN {table.strip()} {a} ON {e.on}")

    docs =["Always alias tables exactly as listed (e.g. FROM fd9_forms e). Report columns mean:"]
    for k, f in sem.fields.items():
        if f.type == "grain" or not f.expr:
            continue
        expr = f.sql(d) if not f.vmap else d.render(f.expr)
        how = expr if len(expr) <= _LONG_EXPR else f"derived from {', '.join(sorted(set(re.findall(r'[a-z]{1,2}\.[A-Za-z_]\w*', f.expr))))}"
        vals = f" values: {', '.join(f.values)}" if f.values else ""
        mapped = " (free text with mixed spellings; match with LIKE)" if f.vmap else ""
        docs.append(f"- {f.label_en} / {f.label} = {how}{mapped}{vals}")
    docs.append("Text dates in fd6_forms are mostly M/D/YYYY strings. Bangla digits ০-৯ in a question are 0-9.")
    docs.append("Only SELECT. Prefer COUNT(DISTINCT <alias>.id) when counting entities across joins.")
    return schema, "\n".join(docs)


def compiled_examples(service, dialect: str) -> list[tuple[str, str]]:
    """Few-shot Q->SQL pairs written by the rule engine itself (display SQL with literals inlined;
    it is shown to the LLM as an example and never executed)."""
    d = DIALECTS[dialect]
    out = []
    for text in service.sem.lang.get("examples", []):
        try:
            spec = service.parser.parse(text)
            sql = service.compiler.compile(spec, spec.mode, d, max_rows=50).inline()
        except Exception:   # an example that does not compile simply is not used
            continue
        if len(sql) <= _MAX_EXAMPLE_SQL:
            out.append((text, sql))
    return out


def _llm_failure_reason(exc: BaseException) -> str:
    """Short, user-safe reason for a failed LLM call. Never echoes the provider's message, which can
    contain part of the API key."""
    cause = exc.__cause__ or exc
    status = getattr(cause, "status_code", None)
    text = f"{type(cause).__name__} {exc}".lower()
    if status == 401 or "invalid_api_key" in text or "authentication" in text:
        return "API key rejected (401): check LLM_API_KEY"
    if "insufficient_quota" in text:
        return "quota exhausted: check billing for this API key"
    if status == 429 or "ratelimit" in text:
        return "rate limited (429): try again shortly"
    if status == 404 or "model_not_found" in text:
        return "model not found: check LLM_MODEL"
    if type(exc).__name__ == "LLMTimeoutError":
        return "timed out: raise LLM_TIMEOUT_SECONDS or check the network"
    if "connect" in text or "cannot reach" in text:
        return "cannot connect: check the network / LLM_BASE_URL"
    if "timeout" in text or "timed out" in text:
        return "timed out: raise LLM_TIMEOUT_SECONDS or check the network"
    return f"error {status}" if status else type(cause).__name__


def _route_structlog_to_logging() -> None:
    """aaizaql logs with structlog, which prints to stdout at DEBUG by default. Send it through the
    standard logging module instead so LOG_LEVEL applies (logger names start with "aaizaql")."""
    import structlog
    if structlog.is_configured():
        return
    structlog.configure(
        processors=[structlog.processors.add_log_level, structlog.processors.KeyValueRenderer(key_order=["event"])],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )


class System2:
    """Fallback that answers with LLM-written SQL. Construct only when LLM_ENABLED=true."""

    def __init__(self, settings, db: Database, sem: SemanticLayer, service, llm: Any = None):
        try:
            from aaizaql.connectors.base import DatabaseConnector
            from aaizaql.core.config import make_settings
            from aaizaql.core.exceptions import DatabaseError, SecurityException
            from aaizaql.llm import build_llm_provider
            from aaizaql.nlp.generator import SQLGenerator
            from aaizaql.security.validator import SQLValidator
        except ImportError as exc:  # pragma: no cover - depends on optional install
            raise RuntimeError("LLM_ENABLED=true but aaizaql is not installed: pip install -r requirements-llm.txt") from exc

        _route_structlog_to_logging()
        provider = settings.llm_provider.lower()
        overrides: dict[str, Any] = {
            "llm_provider": provider,
            "llm_timeout_seconds": settings.llm_timeout_seconds,
            "llm_temperature": 0.0,
            "max_self_correction_retries": settings.llm_max_retries,
            "examples_top_k": settings.llm_examples,
            "ollama_base_url": settings.llm_base_url,
            "enable_injection_detection": True,
        }
        if settings.llm_model:
            overrides[f"{provider}_model"] = settings.llm_model
        key = settings.llm_api_key.get_secret_value()
        if key:
            overrides[_KEY_FIELD.get(provider, f"{provider}_api_key")] = key
        self.ai_settings = make_settings(**overrides)
        self.max_rows = settings.llm_max_rows
        self.db = db
        self._DatabaseError, self._SecurityException = DatabaseError, SecurityException

        guard = self

        class GuardedConnector(DatabaseConnector):
            """aaizaql connector that executes only through our Database (sqlguard + read-only)."""
            name = db.dialect
            requires_sql_validation = True

            def connect(self, dsn: str) -> None:   # connection is owned by our Database
                pass

            def execute(self, sql: str):
                import pandas as pd
                cols, rows, _ = guard._run(sql)
                return pd.DataFrame.from_records(rows, columns=cols)

            def get_schema(self) -> str:
                return "\n\n".join(guard.context.schema)

        schema, docs = describe_schema(sem, db.dialect)
        self.context = StaticContext(schema, docs, compiled_examples(service, db.dialect))
        self.connector = GuardedConnector()
        self.llm = llm or build_llm_provider(provider, self.ai_settings)
        self.name = getattr(self.llm, "name", provider)
        self.validator = SQLValidator(self.ai_settings)
        self.generator = SQLGenerator(self.llm, self.context, self.ai_settings, self.context, connector=self.connector)
        self._last: tuple[list[str], list[tuple], bool] | None = None

    # ------------------------------------------------------------------
    def _run(self, sql: str) -> tuple[list[str], list[tuple], bool]:
        """Execute LLM SQL with a row cap. UnsafeSQL is a security stop (never retried);
        any other DB error is handed back to aaizaql's corrector for another attempt."""
        body = sql.strip().rstrip(";").strip()
        capped = f"SELECT * FROM ({body}) AS ai_result LIMIT {int(self.max_rows) + 1}"
        try:
            try:
                cols, rows = self.db.query_with_columns(capped)
            except UnsafeSQL:
                raise
            except Exception:
                # some valid SELECTs cannot be wrapped (e.g. ORDER BY inside on old engines): run as is
                cols, rows = self.db.query_with_columns(body)
        except UnsafeSQL as exc:
            raise self._SecurityException(str(exc), sql=sql) from exc
        except Exception as exc:
            raise self._DatabaseError(str(exc).splitlines()[0][:300], sql=sql, connector=self.db.dialect) from exc
        truncated = len(rows) > self.max_rows
        self._last = (cols, rows[: self.max_rows], truncated)
        return cols, rows[: self.max_rows], truncated

    def answer(self, question: str) -> FallbackAnswer:
        from aaizaql.core.exceptions import (AAIZAQLError, LLMError, MaxRetriesExceeded,
                                             PromptInjectionDetected, SecurityException,
                                             UnsupportedQueryError)
        from aaizaql.nlp.corrector import SelfCorrector

        try:
            self.validator.check_question(question)
            sql = self.generator.generate(question, history=[])
            if sql.strip().upper() == "UNSUPPORTED":
                raise UnsupportedQueryError(question)
            self.validator.validate(sql)
            # a fresh corrector per call: it keeps per-call state (last_sql)
            corrector = SelfCorrector(self.llm, self.ai_settings, validator=self.validator,
                                      vector_store=self.context, semantic_store=self.context, dialect=self.db.dialect)
            self._last = None
            _, corrected, attempts = corrector.execute_with_correction(sql=sql, executor=self.connector, question=question)
            cols, rows, truncated = self._last or ([], [], False)
            return FallbackAnswer(sql=corrector.last_sql, columns=cols, rows=rows, source=self.name,
                                  corrected=corrected, attempts=attempts, truncated=truncated)
        except PromptInjectionDetected as exc:
            raise FallbackError("prompt-injection pattern in the question") from exc
        except UnsupportedQueryError as exc:
            raise FallbackError("the model says this cannot be answered with a SELECT") from exc
        except SecurityException as exc:
            log.warning("LLM SQL refused: %s", exc)
            raise FallbackError("the generated SQL was refused by the read-only guard") from exc
        except MaxRetriesExceeded as exc:
            raise FallbackError("the generated SQL kept failing on the database, even after self-correction") from exc
        except LLMError as exc:
            reason = _llm_failure_reason(exc)
            log.warning("LLM call failed (%s): %s", self.name, reason)
            raise FallbackError(f"LLM unavailable ({self.name}: {reason})") from exc
        except AAIZAQLError as exc:
            raise FallbackError(str(exc).splitlines()[0][:200]) from exc
