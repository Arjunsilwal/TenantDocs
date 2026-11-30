from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings read from environment variables (or a local .env file)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://tenantdocs:tenantdocs@localhost:5432/tenantdocs"
    secret_key: str = "dev-only-change-me"
    anthropic_api_key: str = ""


settings = Settings()
