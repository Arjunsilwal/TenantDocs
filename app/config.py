from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings read from environment variables (or a local .env file)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Owner connection: used ONLY by migrations, tests and maintenance. It is typically a
    # superuser/table owner, which bypasses row-level security.
    database_url: str = "postgresql+psycopg://tenantdocs:tenantdocs@localhost:5432/tenantdocs"
    # Connection the API uses: the restricted `tenantdocs_app` role (no superuser, no
    # BYPASSRLS). Its password is set by the migration from APP_DB_PASSWORD.
    app_db_password: str = "tenantdocs_app_dev"
    app_database_url: str = (
        "postgresql+psycopg://tenantdocs_app:tenantdocs_app_dev@localhost:5432/tenantdocs"
    )
    secret_key: str = "dev-only-secret-change-me-in-env-0123456789"
    anthropic_api_key: str = ""  # the platform default key (companies without their own)
    # Fernet key that encrypts companies' own API keys at rest. Empty = derived from
    # SECRET_KEY (fine for dev; set explicitly in production).
    encryption_key: str = ""
    access_token_expire_minutes: int = 60
    storage_dir: str = "storage"
    max_upload_bytes: int = 10 * 1024 * 1024  # 10 MB
    embedding_model: str = "BAAI/bge-small-en-v1.5"  # 384 dimensions
    llm_model: str = "claude-sonnet-5-5"
    llm_max_tokens: int = 1024
    # Retrieval: number of chunks given to the LLM, and the cosine similarity the best
    # vector match must reach, otherwise we answer with the fallback without calling the LLM.
    top_k: int = 6
    min_similarity: float = 0.55  # calibrated on bge-small: on-topic 0.62-0.87, off-topic 0.34-0.48


settings = Settings()
