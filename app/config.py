from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings read from environment variables (or a local .env file)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://tenantdocs:tenantdocs@localhost:5432/tenantdocs"
    secret_key: str = "dev-only-secret-change-me-in-env-0123456789"
    anthropic_api_key: str = ""
    access_token_expire_minutes: int = 60


settings = Settings()
