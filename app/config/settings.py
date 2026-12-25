from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/triple_performance")
    qdrant_url: str = os.getenv("QDRANT_URL", "http://localhost:6333")
    wiki_api_url: str = os.getenv("WIKI_API_URL", "https://wiki.tripleperformance.fr/api.php")
    wiki_lang: str = os.getenv("WIKI_LANG", "fr")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    embedding_model: str = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
    app_env: str = os.getenv("APP_ENV", "development")
    app_port: int = int(os.getenv("APP_PORT", "8000"))
    log_level: str = os.getenv("LOG_LEVEL", "INFO")


settings = Settings()
