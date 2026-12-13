from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]

class Settings(BaseSettings):
    app_name: str = "Cloud Music Assistant API"
    storage_dir: Path = ROOT / "data"
    redis_url: str = "redis://localhost:6379/0"
    use_celery: bool = False
    max_upload_mb: int = 100
    soundfont_path: str | None = None
    ffmpeg_bin: str = "ffmpeg"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
(settings.storage_dir / "uploads").mkdir(parents=True, exist_ok=True)
(settings.storage_dir / "results").mkdir(parents=True, exist_ok=True)
