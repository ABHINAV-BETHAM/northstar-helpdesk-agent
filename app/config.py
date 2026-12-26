from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    postgres_host: str = "postgres"
    postgres_port: int = 5432
    postgres_db: str = "northstar"
    postgres_user: str = "northstar"
    postgres_password: str = "northstar"
    chroma_host: str | None = None
    chroma_port: int | None = None
    chroma_collection: str = "northstar_policies"
    chroma_collection_gemini: str = "northstar_policies_gemini"
    monday_api_key: str | None = None
    monday_board_id: str | None = None

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def postgres_dsn(self) -> str:
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()

