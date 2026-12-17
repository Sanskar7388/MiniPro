"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    llm_mode: str = "MOCK"  # "MOCK" or "LIVE"

    # API & Auth
    claimsense_api_key: str = "dev-api-key-123"
    api_base_url: str = "http://localhost:8000"

    # Storage paths
    chroma_persist_dir: str = "data/chroma"
    sqlite_db_path: str = "data/claimsense.db"
    checkpoint_db_path: str = "data/checkpoints.db"
    policy_dir: str = "data/policies"
    claims_data_path: str = "data/claims.json"

    # Thresholds
    fraud_threshold: float = 0.65
    confidence_threshold: float = 0.70
    faithfulness_threshold: float = 0.80
    senior_review_amount: float = 100000.0
    senior_review_fraud: float = 0.70

    # Logging
    log_level: str = "INFO"

    def ensure_dirs(self) -> None:
        Path(self.chroma_persist_dir).mkdir(parents=True, exist_ok=True)
        Path(self.sqlite_db_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.checkpoint_db_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.policy_dir).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
