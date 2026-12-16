from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Bank Statement AI"
    environment: str = "development"

    database_url: str = "postgresql+psycopg://bsa:bsa@localhost:5432/bsa"
    redis_url: str = "redis://localhost:6379/0"

    # Secrets: no defaults on purpose; the app refuses to start without them.
    secret_key: str
    encryption_key: str  # Fernet key (urlsafe base64, 32 bytes)
    fingerprint_key: str  # HMAC key for identity fingerprints

    access_token_expire_minutes: int = 480
    allow_registration: bool = True

    storage_dir: str = "./storage"
    max_upload_mb: int = 25
    max_files_per_upload: int = 20

    cors_origins: str = "http://localhost:5173,http://localhost:8080"

    ollama_base_url: str = "http://localhost:11434"
    default_llm_model: str = "qwen2.5:7b"
    llm_timeout_seconds: int = 300
    llm_max_retries: int = 2

    celery_task_always_eager: bool = False
    ocr_language: str = "eng"
    stale_job_minutes: int = 60

    @property
    def cors_origin_list(self) -> list[str]:
        return [s.strip() for s in self.cors_origins.split(",") if s.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
