"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve repository and backend root directories deterministically
APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
REPO_ROOT = BACKEND_DIR.parent
PROMPTS_DIR = BACKEND_DIR / "prompts"
EVALUATION_DIR = REPO_ROOT / "evaluation"
DEFAULT_DATA_DIR = BACKEND_DIR / "data"
DEFAULT_DATA_DIR.mkdir(parents=True, exist_ok=True)


class Settings(BaseSettings):
    """Centralized typed settings for LeadFlow AI."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "LeadFlow AI"
    APP_ENV: str = "development"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str = f"sqlite:///{(DEFAULT_DATA_DIR / 'leadflow.db').as_posix()}"

    # Google Gemini configuration (optional; empty triggers deterministic fallback)
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    LLM_TIMEOUT_SECONDS: int = 15
    LLM_MAX_RETRIES: int = 2
    LLM_RETRY_BASE_DELAY_SECONDS: float = 0.75

    ACTIVE_PROMPT_VERSION: str = "v2"

    # Guardrails & Automation settings
    MAX_FOLLOWUPS_PER_LEAD: int = 3
    MIN_FOLLOWUP_INTERVAL_MINUTES: int = 60
    FOLLOWUP_RETRY_LIMIT: int = 3
    CONFIDENCE_HANDOVER_THRESHOLD: float = 0.55

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def llm_configured(self) -> bool:
        return bool(self.GEMINI_API_KEY and self.GEMINI_API_KEY.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()


