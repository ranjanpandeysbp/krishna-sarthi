"""Settings, read from environment variables or the .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_ignore_empty=True, extra="ignore",
                                      hide_input_in_errors=True)  # keeps the token out of logs

    # The Chat Platform API
    chat_api_base_url: str
    chat_api_token: SecretStr
    chat_model: str = "sonnet"
    chat_timeout_s: float = Field(120, gt=0)
    chat_max_budget_usd: float | None = Field(None, gt=0)

    # Signs the sign-in cookie. If empty, a new one is made at each start and everyone signs in again.
    session_secret: SecretStr | None = Field(None, min_length=32)

    # Limits that protect your API bill
    rate_per_minute: int = Field(6, ge=1)
    daily_limit: int = Field(500, ge=1)
    max_concurrent: int = Field(4, ge=1)

    @field_validator("chat_api_base_url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = v.strip().rstrip("/")
        if not v.startswith(("http://", "https://")):
            raise ValueError("must start with http:// or https://")
        return v.removesuffix("/v1")


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as e:
        problems = "; ".join(f"{str(x['loc'][0]).upper()}: {x['msg']}" for x in e.errors())
        raise SystemExit(f"Check your .env file. {problems}") from None
