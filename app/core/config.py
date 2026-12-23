from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "NGO Payment Webhook API"
    app_env: str = "development"
    database_url: str = "sqlite:///./ngo_payments.db"
    webhook_secret: str = ""
    api_auth_token: str = ""
    webhook_timestamp_tolerance_seconds: int = Field(default=300, gt=0, le=86400)

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()