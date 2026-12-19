from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "schoolsystem-api"
    environment: str = "local"
    log_level: str = "INFO"
    database_url: str = "postgresql+psycopg://school:school@localhost:5433/schoolsystem"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    whatsapp_provider: str = "fake"
    whatsapp_verify_token: str = "local-verify-token"
    whatsapp_app_secret: str = "local-app-secret"
    whatsapp_graph_api_version: str = "v21.0"
    jwt_secret: str = "local-jwt-secret-change-me-32bytes"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    cookie_secure: bool = False
    login_rate_limit: int = 5
    login_rate_window_seconds: int = 900


@lru_cache
def get_settings() -> Settings:
    return Settings()
