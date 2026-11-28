"""Application settings, loaded from environment variables (and an optional .env file).

Nothing secret has a default: SECRET_KEY and DATABASE_URL must be provided.
"""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator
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

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip().startswith("["):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
