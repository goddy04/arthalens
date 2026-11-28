"""Application configuration.

All settings are read from environment variables or the `backend/.env` file.
Secrets (database password, JWT signing key, optional AI API keys) live ONLY in `.env`.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

BACKEND_DIR = Path(__file__).resolve().parents[2]
_DEV_JWT_FALLBACK = "dev-only-arthalens-jwt-secret-change-in-env-32bytes"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ArthaLens API"
    environment: Literal["development", "test", "production"] = "development"

    # PostgreSQL connection parts
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "arthalens"
    db_test_name: str = "arthalens_test"
    db_user: str = "arthalens_app"
    db_password: SecretStr = SecretStr("")

    # Authentication & session settings
    jwt_secret_key: SecretStr = SecretStr(_DEV_JWT_FALLBACK)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    # Hybrid ₹0 AI Provider configuration (all optional — Offline Fallback always works!)
    ai_provider: Literal["auto", "ollama", "gemini", "groq", "offline"] = "auto"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-2.5-flash"
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = "llama-3.3-70b-versatile"
    tavily_api_key: SecretStr = SecretStr("")

    # Comma-separated list of frontend URLs allowed to call this API.
    cors_origins: str = "http://localhost:3000"

    @model_validator(mode="after")
    def _validate_production_secrets(self) -> "Settings":
        if self.environment == "production":
            secret = self.jwt_secret_key.get_secret_value()
            if len(secret) < 32 or secret == _DEV_JWT_FALLBACK:
                raise ValueError("JWT_SECRET_KEY must be a strong 32+ character secret in production.")
        return self

    @property
    def cookie_secure(self) -> bool:
        return self.environment == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def database_url(self, *, test: bool = False) -> URL:
        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_test_name if test else self.db_name,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
