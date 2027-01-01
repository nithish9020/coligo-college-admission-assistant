from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Coligo College Admission Assistant API"
    VERSION: str = "0.1.0"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True

    # Docs / Swagger Settings
    DOCS_URL: str = "/docs"
    REDOC_URL: str = "/redoc"
    OPENAPI_URL: str = "/openapi.json"

    # Database Settings
    DATABASE_URL: str = "postgresql+asyncpg://dte:dte_secret@localhost:5432/dte_chatbot"

    # LLM Provider & Model Selection
    # Supported: "gemini" | "groq" | "openai" | "deepseek" | "nvidia" |
    # "ollama" | "custom"
    LLM_PROVIDER: str = "groq"
    LLM_MODEL: str = "openai/gpt-oss-20b"
    LLM_API_KEY: str | None = None
    LLM_BASE_URL: str | None = None
    GROQ_API_KEY: str | None = None
    DEEPSEEK_API_KEY: str | None = None
    # NVIDIA NIM (https://build.nvidia.com), used when LLM_PROVIDER=nvidia.
    NVIDIA_API_KEY: str | None = None
    NVIDIA_BASE_URL: str = "https://integrate.api.nvidia.com/v1"
    # Reasoning tokens count against this, so it is larger than for gpt-oss.
    NVIDIA_MAX_TOKENS: int = 8192

    # Google Gemini API Settings
    GEMINI_API_KEY: str | None = None
    GEMINI_MODEL: str = "gemini-2.5-flash-lite"
    GEMINI_EMBEDDING_MODEL: str = "models/gemini-embedding-001"
    EMBEDDING_DIMENSION: int = 768

    # OpenAI / Compatible API Settings — used for brochure extraction
    # and alternative LLM backend (Groq, DeepSeek, Ollama)
    OPENAI_API_KEY: str | None = None
    OPENAI_MODEL: str = "gpt-4o-mini"

    # RAG Settings
    CHUNK_SIZE: int = 512
    CHUNK_OVERLAP: int = 50
    # "word512" (512/50 word windows, default) | "record" (one chunk per
    # "SKCET <Branch> TNEA cutoff marks for the year <YYYY-YYYY>." paragraph;
    # other text still 512/50). Record-mode documents are stored with a
    # "#record" document_ref suffix and retrieval only reads documents of the
    # active mode, so both versions of a corpus can coexist.
    CHUNK_MODE: str = "word512"
    RAG_TOP_K: int = 6
    # Retrieved text given to the LLM is cut after this many characters.
    RAG_MAX_CONTEXT_CHARS: int = 7500

    # Conversation memory. TTL matches WhatsApp's own 24h service-conversation
    # window: a student returning the next day starts a fresh thread.
    # MAX_TURNS caps how much history reaches the prompt (12 = ~6 exchanges).
    CONVERSATION_TTL_HOURS: int = 24
    CONVERSATION_MAX_TURNS: int = 12
    # Condense follow-ups into standalone questions before embedding. Costs one
    # extra LLM call per message that has history; disable to save Gemini quota
    # at the cost of follow-up questions retrieving the wrong chunks.
    ENABLE_QUERY_REWRITING: bool = True
    # Legacy switch, kept for backward compatibility. PIPELINE wins when set.
    USE_LANGGRAPH: bool = True

    # ── Evaluation switches (defaults = production behaviour) ──
    # "langgraph" | "rag" | "zeroshot". Unset -> derived from USE_LANGGRAPH.
    PIPELINE: str | None = None
    # Skip the exact-match answer cache, the instant FAQ shortcut and WhatsApp
    # side effects (voice reply, quick-reply buttons) so every query is measured.
    EVAL_MODE: bool = False
    # When False a primary-provider failure is recorded as an error instead of
    # silently switching to the Gemini fallback model.
    LLM_FALLBACK_ENABLED: bool = True
    # What to do when an answer contains numbers not found in its grounding
    # (retrieved chunks / tool outputs / question): "disclaimer" (append a
    # warning — historical behaviour) | "retry" (regenerate once listing the
    # unsupported numbers, else reply that the figure could not be verified)
    # | "off".
    NUMERIC_VERIFIER_ACTION: str = "disclaimer"

    # Redis & Asynchronous Caching Settings
    REDIS_URL: str = "redis://localhost:6379/0"
    CUTOFF_CACHE_TTL_SECONDS: int = 86400  # 24 hours
    # Structured cutoff seed: one table per year, built by
    # scripts/build_cutoff_data.py; comma-separated
    # (carries academic_year and blank cells).
    CUTOFF_SEED_FILE: str = (
        "data/tnea_2025_table.csv,data/tnea_2024_table.csv,data/tnea_2023_table.csv"
    )
    # Semantic answer cache: "off" (default) | "plain" (cosine >= CACHE_THRESHOLD)
    # | "entity" (cosine >= threshold AND equal {college, branch, community,
    # year, metric} slots). Costs one query embedding per message when on.
    SEMANTIC_CACHE: str = "off"
    CACHE_THRESHOLD: float = 0.93

    # Speech & Voice Note Settings (Edge-TTS)
    ENABLE_VOICE_RESPONSES: bool = True
    DEFAULT_TAMIL_VOICE: str = "ta-IN-PallaviNeural"
    DEFAULT_ENGLISH_VOICE: str = "en-IN-NeerjaNeural"

    # Hybrid Search & Reranking Settings
    ENABLE_HYBRID_SEARCH: bool = True
    ENABLE_RERANKING: bool = True
    # Retrieval for the `rag` pipeline and /chat/stream: "dense" (pgvector
    # cosine, historical default) | "hybrid" (cosine + PostgreSQL full-text
    # search ranked by ts_rank_cd, fused with RRF; FlashRank rerank if
    # ENABLE_RERANKING). The LangGraph brochure tool always uses hybrid.
    RETRIEVAL_MODE: str = "dense"
    RERANKER_MODEL: str = "ms-marco-TinyBERT-L-2-v2"

    # WhatsApp Cloud API (Meta) — see README "WhatsApp Integration"
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_ACCESS_TOKEN: str = ""
    WHATSAPP_VERIFY_TOKEN: str = ""
    WHATSAPP_APP_SECRET: str = ""
    WHATSAPP_API_VERSION: str = "v21.0"
    ADMIN_NUMBERS: str = ""

    # Ingestion allowlist: /documents/process, /documents/scrape and the
    # WhatsApp /ingest command only fetch https URLs on these domains (and
    # their subdomains); local files must be inside data/.
    INGEST_ALLOWED_DOMAINS: str = (
        "tneaonline.org,skcet.ac.in,psgtech.edu,cit.edu.in,annauniv.edu"
    )
    # Comma-separated browser origins allowed by CORS. Empty = any origin but
    # WITHOUT credentials (the API uses bearer tokens, not cookies).
    CORS_ALLOWED_ORIGINS: str = ""

    # Administration Portal — Auth Settings
    JWT_SECRET_KEY: str = "change-this-secret-key-in-production"
    JWT_ALGORITHM: str = "HS256"
    # Service tokens (ingestion scripts, evaluation kit): 7 days.
    JWT_EXPIRE_MINUTES: int = 10080
    # Staff portal: a short access token, renewed by a rotating refresh token.
    ACCESS_TOKEN_MINUTES: int = 15
    REFRESH_TOKEN_DAYS: int = 7

    # Staff portal — the first super admin. Used once, to create the account
    # when there is none; afterwards the password is changed in the portal.
    ADMIN_EMAIL: str = "admin@coligo.com"
    ADMIN_PASSWORD: str = "coligo@123"

    # Administration Portal — File Uploads
    UPLOAD_DIR: str = "uploads"
    MAX_LOGO_SIZE_MB: int = 2
    MAX_DOCUMENT_SIZE_MB: int = 15

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    @property
    def active_pipeline(self) -> str:
        """Resolved pipeline name: PIPELINE if set, else from USE_LANGGRAPH."""
        if self.PIPELINE:
            value = self.PIPELINE.strip().lower()
            if value not in ("langgraph", "rag", "zeroshot"):
                raise ValueError(
                    f"PIPELINE must be langgraph|rag|zeroshot, got {self.PIPELINE!r}"
                )
            return value
        return "langgraph" if self.USE_LANGGRAPH else "rag"

    @property
    def admin_numbers_list(self) -> list[str]:
        return [n.strip() for n in self.ADMIN_NUMBERS.split(",") if n.strip()]


def production_config_problems(cfg: Settings) -> list[str]:
    """Settings that must not reach production. Names only, never values."""
    problems: list[str] = []
    fields = Settings.model_fields
    if cfg.JWT_SECRET_KEY == fields["JWT_SECRET_KEY"].default:
        problems.append("JWT_SECRET_KEY is still the built-in default")
    if cfg.ADMIN_PASSWORD == fields["ADMIN_PASSWORD"].default:
        problems.append("ADMIN_PASSWORD is still the built-in default")
    if not cfg.WHATSAPP_APP_SECRET:
        problems.append("WHATSAPP_APP_SECRET is empty (webhook signatures unchecked)")
    return problems


def enforce_production_settings(cfg: Settings) -> None:
    """Refuse to start with insecure settings when ENVIRONMENT=production."""
    if cfg.ENVIRONMENT.strip().lower() != "production":
        return
    problems = production_config_problems(cfg)
    if problems:
        raise RuntimeError(
            "Refusing to start in production: " + "; ".join(problems) + "."
        )


def cors_settings(cfg: Settings) -> dict[str, object]:
    """CORS kwargs: explicit origins with credentials, else '*' without them."""
    origins = [o.strip() for o in cfg.CORS_ALLOWED_ORIGINS.split(",") if o.strip()]
    if origins:
        return {"allow_origins": origins, "allow_credentials": True}
    return {"allow_origins": ["*"], "allow_credentials": False}


settings = Settings()
