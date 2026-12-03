"""Centralised platform configuration (one .env for the whole platform).

Each subsystem keeps its own settings class (ngoab.config.settings, composer.config) so the original
projects still run standalone; they read the SAME backend/.env. This class only holds what the gateway
itself needs. Secrets come from the environment, never from code.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent

# Origins the NGOAB deployment already allowed (kept for backward compatibility) + local dev.
DEFAULT_CORS_ORIGINS = [
    "http://148.113.167.95:2011",
    "http://148.113.167.95:2012",
    "http://localhost:2011",
    "http://localhost:2012",
    "http://localhost:3000",
    "http://localhost:5173",
    "https://ngoab.orangebd.com",
]


class PlatformSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env", env_file_encoding="utf-8", extra="ignore", populate_by_name=True,
    )

    app_env: str = Field("development", validation_alias="APP_ENV")          # development | production
    platform_name: str = "Global NGO AI Assistance Platform"
    log_level: str = Field("INFO", validation_alias=AliasChoices("PLATFORM_LOG_LEVEL", "LOG_LEVEL"))

    # --- identity -------------------------------------------------------------------------
    default_admin_username: str = Field("", validation_alias="DEFAULT_ADMIN_USERNAME")
    default_admin_password: str = Field("", validation_alias="DEFAULT_ADMIN_PASSWORD")

    # --- platform database (conversations, agent settings, audit). Users stay in NGOAB's auth DB.
    platform_db_path: str = Field("data/platform/platform.db", validation_alias="PLATFORM_DB_PATH")
    # Tenant connection credentials are encrypted at rest.  A comma separated key ring
    # allows rotation: the first key encrypts, every key decrypts.
    secrets_key: str = Field("", validation_alias="SECRETS_KEY")
    allowed_private_db_hosts: str = Field("", validation_alias="ALLOWED_PRIVATE_DB_HOSTS")
    tenant_query_timeout_seconds: int = Field(10, ge=1, le=120, validation_alias="TENANT_QUERY_TIMEOUT_SECONDS")
    tenant_query_rows: int = Field(1000, ge=1, le=10000, validation_alias="TENANT_QUERY_ROWS")
    # SQLite demo sources must live in <this folder>/<tenant id>/ (relative paths are under backend/).
    tenant_sqlite_dir: str = Field("data/tenant_sources", validation_alias="TENANT_SQLITE_DIR")
    default_plan: str = Field("free", validation_alias="DEFAULT_PLAN")

    # --- HTTP -------------------------------------------------------------------------------
    cors_origins: str = Field("", validation_alias=AliasChoices("PLATFORM_CORS_ORIGINS", "CORS_ORIGINS"))
    # Original Composer endpoints (/api/report ...) had NO auth. Default: require sign-in. Set false
    # only if an existing internal integration cannot send a bearer token yet.
    legacy_composer_requires_auth: bool = Field(True, validation_alias="LEGACY_COMPOSER_REQUIRES_AUTH")

    # Anonymous legacy widget is development-only; production requires a separate public-data boundary.
    legacy_public_chat_enabled: bool = Field(True, validation_alias="LEGACY_PUBLIC_CHAT_ENABLED")

    @property
    def allow_legacy_public_chat(self) -> bool:
        return self.legacy_public_chat_enabled and not self.is_production

    # --- subsystem switches ----------------------------------------------------------------------
    knowledge_enabled: bool = Field(True, validation_alias="KNOWLEDGE_ENABLED")
    analytics_enabled: bool = Field(True, validation_alias="ANALYTICS_ENABLED")
    web_agent_enabled: bool = Field(True, validation_alias="WEB_AGENT_ENABLED")
    # Seconds before a failed subsystem start-up is retried lazily on the next request.
    subsystem_retry_seconds: int = Field(30, validation_alias="SUBSYSTEM_RETRY_SECONDS")

    # --- orchestrator -----------------------------------------------------------------------------
    # NGO agent may ask the Web agent when the knowledge base has no grounded answer.
    web_fallback_enabled: bool = Field(False, validation_alias="ORCHESTRATOR_WEB_FALLBACK")
    conversation_history_turns: int = Field(6, validation_alias="CONVERSATION_HISTORY_TURNS")
    max_message_chars: int = Field(2000, validation_alias="MAX_MESSAGE_CHARS")

    # --- web research ---------------------------------------------------------------------------
    # none | duckduckgo | brave | tavily | searxng.   "none" keeps the original "no outbound web access
    # unless an operator turns it on" posture.
    web_search_provider: str = Field("apify", validation_alias="WEB_SEARCH_PROVIDER")
    web_search_max_results: int = Field(5, validation_alias="WEB_SEARCH_MAX_RESULTS")
    web_search_timeout_seconds: float = Field(45.0, validation_alias="WEB_SEARCH_TIMEOUT_SECONDS")
    agent_builder_enabled: bool = Field(False, validation_alias="AGENT_BUILDER_ENABLED")
    apify_token: str = Field("", validation_alias=AliasChoices("APIFY_API_TOKEN", "APIFY_TOKEN"))
    apify_max_total_charge_usd: float = Field(0.50, ge=0.50, le=100.0, validation_alias="APIFY_MAX_TOTAL_CHARGE_USD")
    apify_timeout_seconds: float = Field(60.0, gt=0, le=300, validation_alias="APIFY_TIMEOUT_SECONDS")
    apify_max_search_results: int = Field(5, ge=1, le=10, validation_alias="APIFY_MAX_SEARCH_RESULTS")
    apify_cache_ttl_seconds: int = Field(3600, ge=0, le=86400, validation_alias="APIFY_CACHE_TTL_SECONDS")
    brave_api_key: str = Field("", validation_alias="BRAVE_API_KEY")
    tavily_api_key: str = Field("", validation_alias="TAVILY_API_KEY")
    searxng_url: str = Field("", validation_alias="SEARXNG_URL")
    # Summarise with the platform LLM (same provider as the Knowledge agent). Off -> extractive result list.
    web_llm_summary: bool = Field(True, validation_alias="WEB_LLM_SUMMARY")

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() in ("production", "prod")

    @property
    def allowed_origins(self) -> list[str]:
        extra = [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]
        out: list[str] = []
        for o in DEFAULT_CORS_ORIGINS + extra:
            if o != "*" and o not in out:       # credentials are enabled: a wildcard origin is never valid
                out.append(o)
        return out


@lru_cache
def get_platform_settings() -> PlatformSettings:
    return PlatformSettings()
