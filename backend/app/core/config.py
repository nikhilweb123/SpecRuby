"""Application settings, loaded from environment variables (and an optional .env file).

Nothing secret has a default: SECRET_KEY and DATABASE_URL must be provided.
"""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "SpecRuby"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    log_json: bool = True

    secret_key: str = Field(min_length=32)
    database_url: str
    redis_url: str = "redis://localhost:6379/0"

    # NoDecode: accept "a,b" from the environment instead of requiring a JSON list
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    storage_backend: Literal["local"] = "local"
    storage_local_path: str = "./storage"
    max_upload_mb: int = Field(default=50, ge=1, le=500)
    max_documents_per_rfq: int = Field(default=20, ge=1, le=200)
    # Drawing analysis: credits charged per analysed document (platform pricing policy, refunded on failure)
    analysis_credits_per_document: int = Field(default=10, ge=0)
    # A job still queued or running after this long is treated as lost: it fails and its credits are refunded.
    analysis_job_timeout_minutes: int = Field(default=30, ge=5, le=240)
    # Run Celery tasks inline (tests / single-process dev). Never in production.
    celery_task_always_eager: bool = False
    # base64 of 32 random bytes (AES-256-GCM). Losing it makes stored files unreadable: back it up with the DB.
    storage_encryption_key: str = Field(min_length=40)

    # Authentication
    access_token_minutes: int = Field(default=15, ge=1, le=120)
    refresh_token_days: int = Field(default=7, ge=1, le=90)
    login_max_failures: int = Field(default=5, ge=1)
    login_lockout_minutes: int = Field(default=15, ge=1)
    auth_rate_limit_per_minute: int = Field(default=20, ge=1)
    password_reset_minutes: int = Field(default=30, ge=5)
    invitation_days: int = Field(default=7, ge=1)
    public_app_url: str = "http://localhost:5173"

    # Platform policy (not per-organisation business rates)
    referral_credits: int = Field(default=50, ge=0)
    # Days after a subscription period ends before new RFQs, analyses and invitations are blocked.
    subscription_grace_days: int = Field(default=7, ge=0, le=90)
    subscription_period_days: int = Field(default=30, ge=1, le=366)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip().startswith("["):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def safe_in_production(self) -> "Settings":
        if self.environment != "production":
            return self
        problems = []
        if "change-me" in self.secret_key.lower() or len(set(self.secret_key)) < 10:
            problems.append("SECRET_KEY is a placeholder or too repetitive")
        if "change-me" in self.database_url.lower():
            problems.append("DATABASE_URL still has the placeholder password")
        if self.celery_task_always_eager:
            problems.append("CELERY_TASK_ALWAYS_EAGER must be false")
        if "*" in self.cors_origins:
            problems.append("CORS_ORIGINS must list exact origins")
        if not self.public_app_url.startswith("https://"):
            problems.append("PUBLIC_APP_URL must use https")
        if problems:
            raise ValueError("Unsafe production settings: " + "; ".join(problems))
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
