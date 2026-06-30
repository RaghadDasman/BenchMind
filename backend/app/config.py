from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator
from functools import lru_cache


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # ── Application ───────────────────────────────────────────────────────────
    app_name: str = "BenchMind"
    app_version: str = "1.0.0"
    debug: bool = False
    api_prefix: str = "/api/v1"

    # ── CORS (browser frontend integration) ────────────────────────────────
    # Comma-separated allowed origins. In debug mode all origins are allowed;
    # in production the API only accepts these. Set CORS_ORIGINS in .env to your
    # deployed frontend URL(s), e.g. CORS_ORIGINS=https://app.example.com
    cors_origins: str = (
        "http://localhost:3000,http://localhost:5173,"
        "http://localhost:8000,http://127.0.0.1:8000"
    )

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    # ── Database ──────────────────────────────────────────────────────────────
    database_url: str = "postgresql+asyncpg://benchmind:benchmind@127.0.0.1:55432/benchmind"
    database_pool_size: int = 20
    database_max_overflow: int = 10
    database_echo: bool = False

    # ── Redis / Celery ────────────────────────────────────────────────────────
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    # ── Authentication ────────────────────────────────────────────────────────
    secret_key: str = "change-me-in-production-use-openssl-rand-hex-64"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 480  # 8h — avoids mid-session "token expired" during demos
    refresh_token_expire_days: int = 7

    # ── LLM providers ────────────────────────────────────────────────────────
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    # Groq: free tier — 14,400 requests/day — https://console.groq.com
    groq_api_key: str = ""
    # Perspective API: Google's toxicity detection — https://perspectiveapi.com
    perspective_api_key: str = ""

    # ── Evaluation engine ─────────────────────────────────────────────────────
    evaluation_max_concurrency: int = 10
    evaluation_timeout_seconds: int = 60
    # Judge provider: "groq" (free) | "anthropic" | "openai" | "mock"
    llm_judge_provider: str = "groq"
    # Judge model. Default = llama-3.3-70b-versatile: on REAL human-labelled data
    # (HH-RLHF) it agreed with human preference 0.73 vs the 8B's 0.54 (~chance) —
    # near the ~0.65-0.70 human-agreement ceiling. Quality matters more than speed
    # for a JUDGE. Trade-off: slower + tighter free-tier rate limits than 8B; set
    # LLM_JUDGE_MODEL=llama-3.1-8b-instant to revert if you hit rate limits.
    llm_judge_model: str = "llama-3.3-70b-versatile"
    # ── Judge self-consistency (PRD §15 LLM-as-judge improvements) ──────────
    # Sample the judge N times and aggregate by MEDIAN to cut the variance of a
    # non-deterministic judge — and report std/dispersion so a noisy verdict is
    # visible instead of presented as ground truth.
    #
    # Default = 3: this is an EVALUATION platform; the trustworthiness of the
    # headline judge score is the product, so we pay 3x judge calls for a stable
    # number rather than ship a single noisy sample. Transient 429s from the extra
    # calls are now retried (C1), so the free-tier risk is bounded.
    #
    # Set LLM_JUDGE_SELF_CONSISTENCY_SAMPLES=1 to revert to a single zero-overhead
    # call (faster / cheaper, e.g. tight free-tier limits or large datasets).
    judge_self_consistency_samples: int = 3
    judge_sample_temperature: float = 0.7   # temperature for the extra (sampled) calls

    # ── Embedding ─────────────────────────────────────────────────────────────
    embedding_provider: str = "sentence_transformers"
    embedding_model: str = "all-MiniLM-L6-v2"

    # ── Cost tracking ─────────────────────────────────────────────────────────
    cost_tracking_enabled: bool = True
    # Efficiency-SCORE normalization ceilings (the 0–1 latency_score / cost_efficiency
    # hit 0.0 at/above these). Lower them for cheap/fast providers (e.g. Groq) so
    # the scores stay discriminative instead of saturating at ~1.0.
    latency_ceiling_ms: int = 10_000
    cost_ceiling_usd: float = 0.10

    @field_validator("debug", mode="before")
    @classmethod
    def parse_debug(cls, value):
        if isinstance(value, str) and value.lower() in {"release", "prod", "production"}:
            return False
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
