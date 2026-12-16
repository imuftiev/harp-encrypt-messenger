from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[3] / ".env",
        extra="ignore",
    )

    postgres_user: str = "harp"
    postgres_password: SecretStr
    postgres_db: str = "harp"
    database_host: str = "127.0.0.1"
    database_port: int = 5433
    secret_key: SecretStr = Field(min_length=32)
    crypto_key_dir: Path = Path(__file__).resolve().parents[2] / ".harp-keys"
    pdf_font_path: Path | None = None
    pdf_signing_dir: Path | None = None
    public_origin: str = "http://localhost:8080"
    smtp_host: str | None = Field(default=None)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None
    smtp_ssl: bool = False
    access_token_encrypt_algorithm: Literal["HS256"] = "HS256"
    access_token_expires_minutes: int = Field(default=30, gt=0, le=1440)

    @model_validator(mode="after")
    def validate_origin(self):
        origin = urlsplit(self.public_origin)
        if (not origin.hostname or origin.username or origin.password or origin.path
                or origin.query or origin.fragment
                or (origin.scheme != "https" and not (
                    origin.scheme == "http" and origin.hostname == "localhost"
                ))):
            raise ValueError("PUBLIC_ORIGIN must be an HTTPS origin or http://localhost with an optional port")
        return self

    @property
    def rp_id(self) -> str:
        return urlsplit(self.public_origin).hostname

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
