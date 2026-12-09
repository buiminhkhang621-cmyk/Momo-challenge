"""Runtime settings for development and one-instance cloud demo deployment."""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "FlowOps AI API"
    debug: bool = False
    upload_dir: str = "uploads"
    # Frontend development uses the Vite proxy; explicit HTTPS origins are
    # required for browsers accessing the backend directly on production.
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    database_path: str = ""  # e.g. /data/flowops.db on a Railway volume

    # Optional MVP abuse protection. Off in test/dev; turn on at the host.
    rate_limit_enabled: bool = False
    api_requests_per_minute: int = 120
    ai_requests_per_minute: int = 12
    live_requests_per_minute: int = 45
    heavy_request_concurrency: int = 1
    demo_mode: bool = False
    max_request_bytes: int = 28 * 1024 * 1024

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()
Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
