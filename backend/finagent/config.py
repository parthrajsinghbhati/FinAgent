from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    database_url: str = "postgresql+psycopg://finagent:finagent_dev@localhost:5432/finagent"
    data_mode: Literal["fixture", "live"] = "fixture"
    sec_user_agent: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    groq_api_key: SecretStr | None = None
    typesafe_api_key: SecretStr | None = None
    jev_enabled: bool = True
    jev_model: str = "jev-1.16.0"
    jev_support_threshold: float = Field(default=0.85, ge=0, le=1)


settings = Settings()
