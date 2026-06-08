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
    access_token_expire_minutes: int = 30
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
    # Judge model for Groq: llama-3.1-8b-instant (free, fast)
    # Judge model for Anthropic: claude-haiku-4-5-20251001
    llm_judge_model: str = "llama-3.1-8b-instant"

    # ── Embedding ─────────────────────────────────────────────────────────────
    embedding_provider: str = "sentence_transformers"
    embedding_model: str = "all-MiniLM-L6-v2"

    # ── Cost tracking ─────────────────────────────────────────────────────────
    cost_tracking_enabled: bool = True

    @field_validator("debug", mode="before")
    @classmethod
    def parse_debug(cls, value):
        if isinstance(value, str) and value.lower() in {"release", "prod", "production"}:
            return False
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
