from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """All settings come from environment variables or `.env` (see .env.example).

    Unified-platform note: this service shares one process and one .env with the NGOAB Knowledge
    Assistant, so names that both projects use (DATABASE_URL, CORS_ORIGINS, LOG_LEVEL, ADMIN_TOKEN,
    LLM_MAX_RETRIES, ...) can be set for this subsystem as ANALYTICS_<NAME>. The ANALYTICS_ form wins;
    the original un-prefixed names keep working for standalone use.
    """
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore",
                                      populate_by_name=True)

    # SQLAlchemy URL. Demo default: bundled SQLite file created by `python -m scripts.composer.seed_demo`.
    # MySQL: mysql+pymysql://report_ro:secret@127.0.0.1:3306/ngoaborangebd_db?charset=utf8mb4
    database_url: str = Field(f"sqlite:///{ROOT / 'data' / 'demo.sqlite'}", validation_alias=AliasChoices("ANALYTICS_DATABASE_URL", "DATABASE_URL"))
    max_rows: int = Field(500, validation_alias=AliasChoices("ANALYTICS_MAX_ROWS", "MAX_ROWS"))                 # hard cap for list reports
    query_timeout_ms: int = Field(8000, validation_alias=AliasChoices("ANALYTICS_QUERY_TIMEOUT_MS", "QUERY_TIMEOUT_MS"))        # MySQL MAX_EXECUTION_TIME per statement
    cors_origins: str = Field("*", validation_alias=AliasChoices("ANALYTICS_CORS_ORIGINS", "CORS_ORIGINS"))             # comma-separated
    admin_token: str = Field("", validation_alias=AliasChoices("ANALYTICS_ADMIN_TOKEN", "ADMIN_TOKEN"))               # enables POST /api/admin/reload when set
    serve_frontend: bool = Field(True, validation_alias=AliasChoices("ANALYTICS_SERVE_FRONTEND", "SERVE_FRONTEND"))
    log_level: str = Field("INFO", validation_alias=AliasChoices("ANALYTICS_LOG_LEVEL", "LOG_LEVEL"))

    # --- Optional LLM fallback ("System 2", via aaizaql) -------------------------------------
    # Off by default. When on, a question the rule-based parser does not understand at all can be
    # sent to an LLM, which writes SQL. That SQL still goes through composer/db/sqlguard and the
    # read-only DB session; result rows are never sent to the LLM. Needs `pip install -r requirements-llm.txt`.
    llm_enabled: bool = False
    llm_provider: str = "ollama"        # ollama | groq | openai | claude | gemini | mistral | deepseek | perplexity
    llm_model: str = ""                 # empty = aaizaql's default for the provider
    llm_api_key: SecretStr = SecretStr("")   # cloud providers only
    llm_base_url: str = "http://localhost:11434"   # Ollama server
    llm_timeout_seconds: int = 30
    llm_max_retries: int = Field(2, validation_alias=AliasChoices("ANALYTICS_LLM_MAX_RETRIES", "LLM_MAX_RETRIES"))            # self-correction rounds after a DB error
    llm_max_rows: int = 200             # row cap applied around LLM SQL
    llm_examples: int = 3               # few-shot examples (compiled by the rule engine) per prompt

    @property
    def dialect(self) -> str:
        return "mysql" if self.database_url.startswith("mysql") else "sqlite"


@lru_cache
def get_settings() -> Settings:
    return Settings()
