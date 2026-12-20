from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"


class Settings(BaseSettings):
    """Environment-driven settings. Every variable is prefixed TB_ (e.g. TB_JWT_SECRET)."""

    model_config = SettingsConfigDict(env_prefix="TB_", env_file=".env", extra="ignore")

    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'app.db').as_posix()}"
    jwt_secret: str = "dev-only-change-me-please-32-bytes-min"
    jwt_algorithm: str = "HS256"
    access_ttl_min: int = 15
    refresh_ttl_h: int = 8
    lockout_attempts: int = 5
    lockout_minutes: int = 15

    storage_dir: str = str(BACKEND_DIR / "data" / "objects")
    audio_max_mb: int = 10
    max_recordings: int = 5
    min_usable_recordings: int = 3
    retention_audio_days: int = 365

    ml_base_url: str = "http://localhost:8001"
    ml_timeout_s: float = 30.0
    ml_retry_max: int = 5
    ml_retry_base_s: float = 1.0
    ml_retry_cap_s: float = 300.0

    worker_enabled: bool = True
    worker_interval_s: float = 2.0

    symptom_schema_path: str = str(PROJECT_ROOT / "ml" / "config" / "pipeline.json")
    cors_origins: list[str] = ["http://localhost:5173"]
    secure_cookies: bool = False

    # Free trial: each click creates a throwaway health-worker account in a sample site.
    # Turn off in any deployment that holds real patient data.
    trial_enabled: bool = True
    trial_site_code: str = "TRIAL"
