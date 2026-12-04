from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        extra="ignore",
    )

    postgres_user: str = "harp"
    postgres_password: SecretStr
    postgres_db: str = "harp"
    database_host: str = "127.0.0.1"
    database_port: int = 5433
    secret_key: SecretStr = Field(min_length=32)
    crypto_key_dir: Path = Path(__file__).resolve().parents[2] / ".harp-keys"
    access_token_encrypt_algorithm: Literal["HS256"] = "HS256"
    access_token_expires_minutes: int = Field(default=30, gt=0, le=1440)

    @property
    def url(self) -> URL:
        return URL.create(
            "postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.database_host,
            port=self.database_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
