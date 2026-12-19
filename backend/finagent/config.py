from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    database_url: str = "postgresql+psycopg://finagent:finagent_dev@localhost:5432/finagent"
    data_mode: Literal["fixture", "live"] = "fixture"
    sec_user_agent: str = ""
    groq_model: str = "openai/gpt-oss-20b"


settings = Settings()
