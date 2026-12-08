"""系統設定管理：一律透過環境變數注入敏感參數與端點。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """AIKM v2.1 應用程式設定。"""

    model_config = SettingsConfigDict(
        env_prefix="AIKM_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str | None = None
    storage_dir: Path = Path("data/blobs")
    domain_pack_path: Path = Path("domain_packs/healthcare/ckd-cert/framework.example.yaml")
    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = ""
    llm_model: str = "qwen2.5:14b"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """取得快取之設定物件。"""
    return Settings()
