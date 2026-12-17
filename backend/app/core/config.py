import base64
import binascii
from functools import lru_cache

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

WEAK_SECRETS = {"change-me", "changeme", "secret", "password", "dev", "test"}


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
    # Anyone may register; registering always creates a NEW workspace owned by that person, never access to an existing
    # one (people join an existing workspace only when its owner or an admin adds them). false = closed installation:
    # only the very first user can register.
    allow_registration: bool = True
    # Interactive API docs (/api/docs, /api/redoc, /api/openapi.json). None = on in development, off in production.
    enable_api_docs: bool | None = None

    # Login throttling (shared through Redis, so it holds across processes and restarts)
    login_max_failures_per_account: int = 5
    login_max_failures_per_ip: int = 30
    login_lockout_minutes: int = 15

    log_format: str = "auto"  # auto (json in production, text otherwise) | json | text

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

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in ("production", "prod")

    @property
    def api_docs_enabled(self) -> bool:
        return (not self.is_production) if self.enable_api_docs is None else self.enable_api_docs

    @property
    def json_logs(self) -> bool:
        return self.log_format == "json" or (self.log_format == "auto" and self.is_production)

    @field_validator("enable_api_docs", mode="before")
    @classmethod
    def _blank_is_default(cls, v):
        return None if isinstance(v, str) and not v.strip() else v

    @model_validator(mode="after")
    def _check_secrets(self):
        """Refuse to start with keys that are malformed, or (in production) weak; a bad key would otherwise only
        surface when the first PAN is encrypted, or would silently make tokens forgeable."""
        try:
            if len(base64.urlsafe_b64decode(self.encryption_key.encode())) != 32:
                raise ValueError
        except (ValueError, binascii.Error):
            raise ValueError("ENCRYPTION_KEY must be a Fernet key (url-safe base64 of 32 bytes); run scripts/generate_env.py")
        if self.is_production:
            for name in ("secret_key", "fingerprint_key"):
                value = getattr(self, name)
                if len(value) < 32 or value.lower() in WEAK_SECRETS:
                    raise ValueError(f"{name.upper()} must be a random value of at least 32 characters in production")
            if self.secret_key == self.fingerprint_key:
                raise ValueError("SECRET_KEY and FINGERPRINT_KEY must differ")
            if "*" in self.cors_origin_list:
                raise ValueError("CORS_ORIGINS must list explicit origins in production, not '*'")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
