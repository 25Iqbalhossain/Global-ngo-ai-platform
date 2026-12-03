import logging
import os
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# PERF FIX: these were hard-pinned to "1", which made the embedding model and the
# BGE cross-encoder reranker run on a single CPU thread (the .env values never
# reach os.environ, so only this default ever applied). Default to half the
# cores (min 1, max 8); override by exporting OMP_NUM_THREADS before starting.
_CPU = os.cpu_count() or 1
_DEFAULT_THREADS = str(max(1, min(8, _CPU // 2 if _CPU > 2 else _CPU)))
os.environ.setdefault("OMP_NUM_THREADS", _DEFAULT_THREADS)
os.environ.setdefault("MKL_NUM_THREADS", _DEFAULT_THREADS)
os.environ.setdefault("OPENBLAS_NUM_THREADS", _DEFAULT_THREADS)
os.environ.setdefault("NUMEXPR_NUM_THREADS", _DEFAULT_THREADS)
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "backend/.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        protected_namespaces=("settings_",),
        extra="allow",
    )

    # ------------------------------------------------------------------ #
    # AUTH                                                                  #
    # ------------------------------------------------------------------ #
    DEFAULT_ADMIN_USERNAME: str = Field(default="", alias="DEFAULT_ADMIN_USERNAME")
    DEFAULT_ADMIN_PASSWORD: str = Field(default="", alias="DEFAULT_ADMIN_PASSWORD")

    # ------------------------------------------------------------------ #
    # LLM PROVIDERS                                                         #
    # ------------------------------------------------------------------ #
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_base_url: str = Field(default="https://api.openai.com/v1", alias="OPENAI_BASE_URL")
    openai_model_name: str = Field(default="gpt-4o-mini", alias="OPENAI_MODEL_NAME")

    groq_api_key: str = Field(default="", alias="GROQ_API_KEY")
    groq_model_name: str = Field(default="llama-3.3-70b-versatile", alias="GROQ_MODEL_NAME")

    openrouter_api_key: str = Field(default="", alias="OPENROUTER_API_KEY")
    openrouter_base_url: str = Field(
        default="https://openrouter.ai/api/v1", alias="OPENROUTER_BASE_URL"
    )
    openrouter_model_name: str = Field(
        default="openai/gpt-oss-120b", alias="OPENROUTER_MODEL_NAME"
    )

    google_api_key: str = Field(default="", alias="GOOGLE_API_KEY")
    gemini_model_name: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL_NAME")

    # LLM AI Router (https://llmairouter.com) — OpenAI-compatible endpoint that
    # sits in front of 50+ providers. Configure your upstream providers once in
    # the dashboard (https://llmairouter.com/dashboard) and authenticate here
    # with the router's own API key.
    #
    # LLMAIROUTER_ROUTE: the "Slug" of the Route you created in the dashboard
    # (Dashboard → Routes → Add Route → Slug). This is sent as the `route`
    # query parameter on every request (/api/v1/chat/completions?route=...),
    # which is how LLM AI Router selects the upstream provider/model — NOT
    # the OpenAI `model` field.
    llmairouter_api_key: str = Field(default="", alias="LLMAIROUTER_API_KEY")
    llmairouter_base_url: str = Field(
        default="https://llmairouter.com/api/v1", alias="LLMAIROUTER_BASE_URL"
    )
    llmairouter_route: str = Field(default="", alias="LLMAIROUTER_ROUTE")
    # A comma-separated list of model IDs from your Stack's ordered "Models"
    # list (Dashboard → Stacks → Edit Stack), in the order you want them
    # tried. The app tries each in sequence and falls through to the next on
    # a recoverable error (rate limit, quota/credits, temporary failure) —
    # this gives deterministic model-level fallback regardless of whether
    # the platform itself also cascades through the Stack.
    llmairouter_models_raw: str = Field(default="", alias="LLMAIROUTER_MODELS")

    @property
    def llmairouter_models(self) -> list[str]:
        return [m.strip() for m in self.llmairouter_models_raw.split(",") if m.strip()]

    # Comma-separated provider priority. Only used when PROVIDER_NAME=router.
    # This project now ships configured for OpenAI gpt-4o-mini only.
    provider_priority_raw: str = Field(
        default="openai",
        alias="PROVIDER_PRIORITY",
    )

    @property
    def provider_priority(self) -> list[str]:
        return [p.strip().lower() for p in self.provider_priority_raw.split(",") if p.strip()]

    # "openai" (default) = call OpenAI directly (fastest, one hop).
    # "router" = optional multi-provider fallback chain (see PROVIDER_PRIORITY).
    provider_name: str = Field(default="openai", alias="PROVIDER_NAME")

    # ------------------------------------------------------------------ #
    # CHAT MODEL                                                            #
    # ------------------------------------------------------------------ #
    chat_model_name: str = Field(
        default="groq:llama-3.1-8b-instant",
        validation_alias=AliasChoices("CHAT_MODEL_NAME", "MODEL_NAME"),
    )

    @field_validator("chat_model_name")
    @classmethod
    def validate_model_name(cls, v: str) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("CHAT_MODEL_NAME cannot be empty")
        return v.strip()

    # Reasoning models (e.g. openai/gpt-oss-120b) spend many hidden "thinking"
    # tokens before answering. For RAG Q&A "low" is enough and much faster.
    # Valid: low | medium | high | "" (disable -> provider default).
    llm_reasoning_effort: str = Field(default="low", alias="LLM_REASONING_EFFORT")
    # Hard cap on one OpenAI request. gpt-4o-mini normally answers in 2-4 s; a
    # request that takes longer than this is retried once instead of making
    # the user wait.
    llm_request_timeout_seconds: float = Field(default=15.0)
    llm_max_retries: int = Field(default=1)
    # Maximum tokens of the ANSWER. Bangla costs many tokens per word, so this
    # is the single biggest lever on response time. 700 fits a full 6-step
    # workflow answer.
    llm_max_output_tokens: int = Field(default=700, alias="LLM_MAX_OUTPUT_TOKENS")
    # Answers use temperature 0.1 for grounded, repeatable wording.
    llm_temperature: float = Field(default=0.1, alias="LLM_TEMPERATURE")
    # Describes the knowledge base (shown in the "I can help with ..." fallback
    # messages). Edit it when you add new kinds of documents.
    knowledge_base_config_path: str = Field(
        default="ngoab/config/knowledge_base.json", alias="KNOWLEDGE_BASE_CONFIG_PATH"
    )
    # Recover headings / strip repeated page headers, footers and the table of
    # contents when ingesting PDFs (see app/ingestion/pdf_structure.py).
    pdf_structure_enabled: bool = Field(default=True, alias="PDF_STRUCTURE_ENABLED")
    # Use the previous question to resolve short follow-ups ("ar fee koto?").
    followup_context_enabled: bool = Field(default=True, alias="FOLLOWUP_CONTEXT_ENABLED")
    # Comma-separated browser origins allowed by CORS (empty = built-in list).
    cors_origins_raw: str = Field(default="", alias="CORS_ORIGINS")
    fast_response_mode: bool = Field(default=False, alias="FAST_RESPONSE_MODE")
    # Reply to plain greetings (hi / hello / salam ...) from a canned answer
    # instead of an LLM call. Set INSTANT_GREETING_ENABLED=false to always use
    # GreetingAgent (LLM) like before.
    instant_greeting_enabled: bool = Field(default=True, alias="INSTANT_GREETING_ENABLED")

    # ------------------------------------------------------------------ #
    # EMBEDDINGS                                                            #
    # ------------------------------------------------------------------ #
    # Ollama is no longer used. "sentence_transformers" (default) loads the local
    # multilingual model named in FALLBACK_EMBEDDING_MODEL / EMBEDDING_MODEL.
    # ("ollama" is still accepted only if you explicitly ask for it.)
    embedding_provider: str = Field(default="sentence_transformers", alias="EMBEDDING_PROVIDER")
    embedding_model: str = Field(
        default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        alias="EMBEDDING_MODEL",
    )
    fallback_embedding_model: str = Field(
        default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        alias="FALLBACK_EMBEDDING_MODEL",
    )
    ollama_base_url: str = Field(default="http://localhost:11434", alias="OLLAMA_BASE_URL")
    embedding_allow_download: bool = Field(default=True, alias="EMBEDDING_ALLOW_DOWNLOAD")
    embedding_cache_dir: str = Field(default="", alias="EMBEDDING_CACHE_DIR")
    embedding_warm_fallback: bool = Field(default=True, alias="EMBEDDING_WARM_FALLBACK")

    # Parallel embedding workers for batch ingestion (3–8 recommended)
    embedding_parallel_workers: int = Field(default=5, alias="EMBEDDING_PARALLEL_WORKERS")
    embedding_batch_size: int = Field(default=16, alias="EMBEDDING_BATCH_SIZE")
    embedding_context_token_limit: int = Field(default=8192, alias="EMBEDDING_CONTEXT_TOKEN_LIMIT")

    # ------------------------------------------------------------------ #
    # VECTOR DB (OpenSearch)                                                #
    # ------------------------------------------------------------------ #
    opensearch_hosts: str = Field(default="http://localhost:9200", alias="OPENSEARCH_HOSTS")
    opensearch_index_name: str = Field(default="ngoab_chunks", alias="OPENSEARCH_INDEX_NAME")
    opensearch_use_ssl: bool = Field(default=False, alias="OPENSEARCH_USE_SSL")
    opensearch_verify_certs: bool = Field(default=False, alias="OPENSEARCH_VERIFY_CERTS")
    opensearch_timeout_seconds: float = Field(default=30.0, alias="OPENSEARCH_TIMEOUT_SECONDS")
    opensearch_username: str = Field(default="", alias="OPENSEARCH_USERNAME")
    opensearch_password: str = Field(default="", alias="OPENSEARCH_PASSWORD")

    # Legacy top-k kept for non-RAG code paths.
    top_k_results: int = Field(default=10, alias="TOP_K_RESULTS")
    retrieval_chunk_cap: int = Field(default=6, alias="RETRIEVAL_CHUNK_CAP")

    # ------------------------------------------------------------------ #
    # RAG PIPELINE THRESHOLDS                                               #
    #                                                                       #
    #  RAG_VECTOR_K   — candidates fetched from primary vector+keyword search  #
    #  RAG_FALLBACK_K — candidates fetched in the fallback retrieval pass       #
    #  RAG_RERANK_K   — top-N of merged candidates sent to the cross-encoder   #
    #  RAG_CONTEXT_K  — final chunks forwarded to the LLM (FINAL_CONTEXT)      #
    #                                                                           #
    # All four are independently tunable via .env without code changes.         #
    # ------------------------------------------------------------------ #
    # Optimised defaults (2026-07):
    #   RAG_VECTOR_K   = 24 — wider primary candidate pool for better recall
    #   RAG_FALLBACK_K = 24 — fallback pass uses same pool size (independently tunable)
    #   RAG_RERANK_K   =  8 — cross-encoder sees top-8 unique candidates
    #   RAG_CONTEXT_K  =  6 — final window forwarded to the LLM
    # Reranking is skipped automatically when unique candidates <= RAG_RERANK_K.
    rag_vector_k: int = Field(default=20, alias="RAG_VECTOR_K")
    rag_fallback_k: int = Field(default=20, alias="RAG_FALLBACK_K")
    rag_rerank_k: int = Field(default=12, alias="RAG_RERANK_K")
    rag_context_k: int = Field(default=5, alias="RAG_CONTEXT_K")
    # Chunks sent to the LLM for process / "all steps" questions.
    rag_workflow_context_k: int = Field(default=8, alias="RAG_WORKFLOW_CONTEXT_K")

    # ------------------------------------------------------------------ #
    # RERANKER  (C-1: now multilingual to match the embedding model)        #
    #                                                                       #
    # Primary: BAAI/bge-reranker-v2-m3                                      #
    #   - ~278 M params, multilingual, strong on Bangla + English           #
    #   - ~0.2–0.5 s/doc on CPU  →  6 docs ≈ 1.2–3.0 s (measure & log)    #
    #   - Applied to ALL queries — no language-conditional branching         #
    #     (mixed/Banglish detection is unreliable at the boundary)           #
    #                                                                       #
    # Fallback: cross-encoder/ms-marco-MiniLM-L-2-v2                        #
    #   Used only if the primary model fails to load.                        #
    # ------------------------------------------------------------------ #
    # The BGE cross-encoder costs 2-6 s per question on a CPU server, which
    # alone breaks the 5-6 s target. A fast Bangla-aware lexical re-scorer
    # (section titles, form codes, query-term overlap) replaces it by default.
    # Set RETRIEVAL_RERANKER_ENABLED=true only if you have a GPU.
    retrieval_reranker_enabled: bool = Field(default=False, alias="RETRIEVAL_RERANKER_ENABLED")
    retrieval_reranker_model: str = Field(
        default="BAAI/bge-reranker-v2-m3",
        alias="RETRIEVAL_RERANKER_MODEL",
    )
    retrieval_reranker_fallback_model: str = Field(
        default="cross-encoder/ms-marco-MiniLM-L-2-v2",
        alias="RETRIEVAL_RERANKER_FALLBACK_MODEL",
    )
    # Hard wall-clock limit for the cross-encoder call.
    # BGE-v2-m3 is larger than the old ms-marco model — the timeout is
    # raised to 20 s to avoid premature fallbacks on first inference
    # (model warm-up) while still bounding worst-case latency.
    reranker_timeout_seconds: float = Field(default=6.0, alias="RERANKER_TIMEOUT_SECONDS")
    # Max characters of each passage text passed to the cross-encoder.
    # Longer passages make inference slower without improving relevance.
    reranker_passage_max_chars: int = Field(default=512, alias="RERANKER_PASSAGE_MAX_CHARS")
    # Batch size for CrossEncoder.predict().  1 = lowest memory, fastest
    # latency on CPU for small candidate sets (no batching overhead).
    reranker_batch_size: int = Field(default=4, alias="RERANKER_BATCH_SIZE")

    retrieval_cross_encoder_weight: float = Field(default=0.7, alias="RETRIEVAL_CROSS_ENCODER_WEIGHT")
    retrieval_keyword_affinity_weight: float = Field(default=0.3, alias="RETRIEVAL_KEYWORD_AFFINITY_WEIGHT")

    retrieval_hybrid_enabled: bool = Field(default=True)
    retrieval_fallback_enabled: bool = Field(default=True)

    # ------------------------------------------------------------------ #
    # RETRIEVAL — FALLBACK PASS CONTROLS                                    #
    # ------------------------------------------------------------------ #
    # L-2: re-tuned after C-1 model swap.
    # BGE-v2-m3 raw logit scores are unbounded and typically span −10 to +10
    # (vs ms-marco's narrower positive range) — after normalisation the
    # effective score distribution shifts significantly. The threshold 0.35
    # was calibrated against ms-marco; empirical testing against the new
    # model's normalised score distribution gave 0.30 as the appropriate
    # boundary that avoids both false positives (triggering unnecessary
    # fallback on good results) and false negatives (missing genuinely weak
    # retrieval). Tune RETRIEVAL_FALLBACK_SCORE_THRESHOLD in .env if needed.
    retrieval_fallback_min_results: int = Field(default=2)
    retrieval_fallback_score_threshold: float = Field(default=0.30)
    retrieval_fallback_top_k_multiplier: int = Field(default=2)
    retrieval_rerank_candidate_cap: int = Field(default=6)
    retrieval_low_latency_mode: bool = Field(default=False)
    retrieval_intent_rewrite_enabled: bool = Field(default=True)

    # When true, logs original query, rewritten query, top candidates with
    # scores (pre- and post-rerank), and the final chunks sent to the LLM for
    # every request. Off by default (verbose) -- turn on to debug why a
    # specific query isn't retrieving the right chunk.
    retrieval_debug_log: bool = Field(default=False, alias="RETRIEVAL_DEBUG_LOG")

    # ------------------------------------------------------------------ #
    # RERANKER / VECTOR BLEND WEIGHTS  (C-1 + H-3)                         #
    # ------------------------------------------------------------------ #
    # A/B toggle: set RERANKER_WEIGHT_PRESET=A (default) or B in .env
    # to benchmark the two weight ratios side-by-side without code changes.
    #   Preset A (default): reranker=0.65, vector=0.35
    #     — matches BGE-v2-m3's stronger relevance signal vs ms-marco
    #   Preset B: reranker=0.50, vector=0.50
    #     — equal blend, useful when vector recall matters more
    # Override via RETRIEVAL_VECTOR_WEIGHT / RETRIEVAL_RERANKER_WEIGHT
    # for fine-grained tuning; those always take precedence over the preset.
    reranker_weight_preset: str = Field(
        default="A", alias="RERANKER_WEIGHT_PRESET"
    )
    retrieval_vector_weight: float = Field(default=0.35)
    retrieval_reranker_weight: float = Field(default=0.65)

    # ------------------------------------------------------------------ #
    # LLM — RATE-LIMIT RETRY CONTROLS                                       #
    # ------------------------------------------------------------------ #
    rate_limit_retry_attempts: int = Field(default=2)
    rate_limit_retry_base_seconds: float = Field(default=1.0)
    rate_limit_retry_max_seconds: float = Field(default=20.0)

    @model_validator(mode="after")
    def _apply_fast_mode_and_validate_weights(self) -> "Settings":
        # M-1: Log all derived settings when fast_response_mode is active so
        # the effective configuration is visible from logs without reading source.
        if self.fast_response_mode:
            self.retrieval_low_latency_mode = True
            self.retrieval_reranker_enabled = False
            self.retrieval_fallback_enabled = False
            self.retrieval_intent_rewrite_enabled = False
            self.top_k_results = min(self.top_k_results, 3)
            self.retrieval_chunk_cap = min(self.retrieval_chunk_cap, 3)
            self.prompt_output_token_reserve = min(self.prompt_output_token_reserve, 1024)
            self.prompt_context_token_cap = min(self.prompt_context_token_cap, 1500)
            logging.getLogger(__name__).info(
                "[Settings] fast_response_mode=True — effective derived config: "
                f"retrieval_low_latency_mode={self.retrieval_low_latency_mode} "
                f"retrieval_reranker_enabled={self.retrieval_reranker_enabled} "
                f"retrieval_fallback_enabled={self.retrieval_fallback_enabled} "
                f"retrieval_intent_rewrite_enabled={self.retrieval_intent_rewrite_enabled} "
                f"top_k_results={self.top_k_results} "
                f"retrieval_chunk_cap={self.retrieval_chunk_cap} "
                f"prompt_output_token_reserve={self.prompt_output_token_reserve} "
                f"prompt_context_token_cap={self.prompt_context_token_cap}"
            )

        total = self.retrieval_vector_weight + self.retrieval_reranker_weight
        if abs(total - 1.0) > 0.01:
            logging.getLogger(__name__).warning(
                f"Retrieval weights sum to {total:.3f}, not 1.0. "
                "They will be normalised at runtime — check your config."
            )
        return self

    # ------------------------------------------------------------------ #
    # MEMORY                                                                #
    # ------------------------------------------------------------------ #
    enable_chat_history: bool = Field(default=True)
    memory_recent_turns: int = Field(default=4)
    memory_facts_limit: int = Field(default=12)
    session_ttl_minutes: int = Field(default=30)
    memory_summary_max_tokens: int = Field(default=400, alias="MEMORY_SUMMARY_MAX_TOKENS")
    memory_facts_ttl_minutes: int = Field(default=1440, alias="MEMORY_FACTS_TTL_MINUTES")
    memory_summary_batch_turns: int = Field(default=4, alias="MEMORY_SUMMARY_BATCH_TURNS")
    memory_recent_turns_token_cap: int = Field(default=500, alias="MEMORY_RECENT_TURNS_TOKEN_CAP")
    memory_facts_token_cap: int = Field(default=300, alias="MEMORY_FACTS_TOKEN_CAP")

    # ------------------------------------------------------------------ #
    # PROMPT BUDGET                                                         #
    # ------------------------------------------------------------------ #
    # Accepts both PROMPT_MAX_INPUT_TOKENS (legacy) and LLM_MAX_INPUT_TOKENS (new).
    prompt_max_input_tokens: int = Field(
        default=8000,
        validation_alias=AliasChoices("PROMPT_MAX_INPUT_TOKENS", "LLM_MAX_INPUT_TOKENS"),
    )
    # Accepts both PROMPT_OUTPUT_TOKEN_RESERVE (legacy) and LLM_OUTPUT_RESERVE (new).
    prompt_output_token_reserve: int = Field(
        default=700,
        validation_alias=AliasChoices("PROMPT_OUTPUT_TOKEN_RESERVE", "LLM_OUTPUT_RESERVE"),
    )
    prompt_context_token_cap: int = Field(default=3200, alias="PROMPT_CONTEXT_TOKEN_CAP")
    prompt_total_token_ceiling: int = Field(default=9500, alias="PROMPT_TOTAL_TOKEN_CEILING")

    # ------------------------------------------------------------------ #
    # STORAGE / CHUNKING / REDIS                                            #
    # ------------------------------------------------------------------ #
    upload_store_path: str = Field(default="./data/uploads/uploaded_files.json")

    # ------------------------------------------------------------------ #
    # OCR                                                                  #
    # ------------------------------------------------------------------ #
    ocr_languages_raw: str = Field(default="en,bn", alias="OCR_LANGUAGES")
    ocr_max_concurrency: int = Field(default=1, alias="OCR_MAX_CONCURRENCY")
    ocr_max_image_side: int = Field(default=1600, alias="OCR_MAX_IMAGE_SIDE")
    ocr_canvas_size: int = Field(default=1600, alias="OCR_CANVAS_SIZE")
    ocr_pdf_dpi: int = Field(default=120, alias="OCR_PDF_DPI")
    ocr_min_native_text_chars: int = Field(default=80, alias="OCR_MIN_NATIVE_TEXT_CHARS")
    # "smart": run the (2nd) Otsu OCR pass only when the raw pass looks weak.
    # "always": old behaviour (2 OCR passes per image). "never": raw only.
    ocr_otsu_mode: str = Field(default="smart", alias="OCR_OTSU_MODE")
    easyocr_model_dir: str = Field(
        default="/root/www/var/NGOAB/.easyocr",
        alias="EASYOCR_MODEL_DIR",
    )

    @property
    def ocr_languages(self) -> list[str]:
        languages = [lang.strip() for lang in self.ocr_languages_raw.split(",") if lang.strip()]
        return languages or ["en", "bn"]

    chunk_size: int = Field(default=1000, alias="CHUNK_SIZE")
    chunk_overlap: int = Field(default=150, alias="CHUNK_OVERLAP")

    redis_url: str = Field(default="redis://localhost:6379", alias="REDIS_URL")

    # ------------------------------------------------------------------ #
    # SUMMARIZATION                                                         #
    # ------------------------------------------------------------------ #
    enable_summarization: bool = Field(default=False)
    summarizer_model_name: str = Field(default="gpt-4o-mini")
    summarizer_api_key: str = Field(default="")
    summarization_trigger_tokens: int = Field(default=6000)
    summarization_keep_messages: int = Field(default=12)

    # ------------------------------------------------------------------ #
    # TYPO CORRECTION / DOMAIN VOCABULARY                                   #
    # ------------------------------------------------------------------ #
    typo_vocabulary_path: str = Field(
        default="data/typo_vocabulary.json",
        alias="TYPO_VOCABULARY_PATH",
    )
    # Externalized so rebranding / retuning retrieval for a new organization
    # never requires touching agent code — only this JSON file.
    domain_vocabulary_path: str = Field(
        default="ngoab/config/domain_vocabulary.json",
        alias="DOMAIN_VOCABULARY_PATH",
    )

    # ------------------------------------------------------------------ #
    # ENTITY VALIDATOR                                                      #
    #                                                                       #
    # Catches semantic entity substitutions BEFORE the context reaches      #
    # the LLM (e.g. "Registration Renewal Fee" ≠ "Registration Fee").       #
    # entity_score_penalty: multiplier applied to a non-exact-match chunk.  #
    # ------------------------------------------------------------------ #
    # Diagnostic only (annotates chunks, never changes the answer) -> off by default.
    entity_validator_enabled: bool = Field(default=False, alias="ENTITY_VALIDATOR_ENABLED")
    entity_score_penalty: float = Field(default=0.5, alias="ENTITY_SCORE_PENALTY")

    # ------------------------------------------------------------------ #
    # ANSWER VERIFIER                                                        #
    #                                                                       #
    # Runs after the LLM generates an answer.  If the answer fails           #
    # faithfulness checks (missing numbers / qualifiers / entity names),     #
    # the pipeline regenerates using STRICT_QA_PROMPT_TEMPLATE.             #
    # answer_verifier_max_retries: how many regeneration attempts to make.  #
    # ------------------------------------------------------------------ #
    # Diagnostic only (log-only after the answer is generated) -> off by default.
    answer_verifier_enabled: bool = Field(default=False, alias="ANSWER_VERIFIER_ENABLED")
    answer_verifier_max_retries: int = Field(default=1, alias="ANSWER_VERIFIER_MAX_RETRIES")

    # ------------------------------------------------------------------ #
    # HELPERS                                                               #
    # ------------------------------------------------------------------ #
    def config_value_source(self, env_name: str) -> str:
        """Return where a setting was resolved from: environment, a .env file, or code default."""
        if env_name in os.environ:
            return "environment"

        for env_file in self.model_config.get("env_file", ()):
            path = Path(str(env_file))
            if not path.exists():
                continue
            try:
                for line in path.read_text(encoding="utf-8").splitlines():
                    stripped = line.strip()
                    if not stripped or stripped.startswith("#") or "=" not in stripped:
                        continue
                    key, _value = stripped.split("=", 1)
                    if key.strip().upper() == env_name.upper():
                        return str(path)
            except Exception:
                continue

        return "code default"


settings = Settings()
