from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Student Performance Prediction API"
    environment: str = "development"
    secret_key: str = "development-only-change-me"
    database_url: str = "sqlite:///./student_performance.db"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ]
    data_dir: str = "./data"
    model_dir: str = "./models"
    reports_dir: str = "./reports"
    max_upload_bytes: int = 10 * 1024 * 1024
    max_dataset_rows: int = 100_000
    allow_registration: bool = True
    admin_email: str | None = None
    admin_password: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", enable_decoding=False
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, value):
        if isinstance(value, str):
            value = [origin.strip() for origin in value.split(",") if origin.strip()]
        if "*" in value:
            raise ValueError("Wildcard CORS origins are not allowed with credentialed requests")
        return value

    @field_validator("cookie_samesite")
    @classmethod
    def valid_samesite(cls, value):
        if value.lower() not in {"lax", "strict", "none"}:
            raise ValueError("COOKIE_SAMESITE must be lax, strict, or none")
        return value.lower()


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
