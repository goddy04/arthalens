"""Application configuration.

All settings are read from environment variables or the `backend/.env` file.
Secrets (like the database password) live ONLY in `.env`, never in code.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ArthaLens API"
    environment: Literal["development", "test", "production"] = "development"

    # PostgreSQL connection parts (combined safely into a URL below).
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "arthalens"
    db_test_name: str = "arthalens_test"
    db_user: str = "arthalens_app"
    db_password: SecretStr = SecretStr("")

    # Comma-separated list of frontend URLs allowed to call this API.
    cors_origins: str = "http://localhost:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def database_url(self, *, test: bool = False) -> URL:
        """Build the async PostgreSQL URL.

        Using URL.create means special characters in the password are handled safely
        (no manual URL-encoding needed).
        """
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
    """Return one shared Settings instance (read once, reused everywhere)."""
    return Settings()
