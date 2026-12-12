"""PC2 TarrifIQ AI (tradelens-ai) service configuration."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
PC2_DATA_DIR = ROOT_DIR / "pc2_ai" / "data"


class AISettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    AI_APP_NAME: str = "TarrifIQ AI — Agentic GraphRAG & Trade Decision Service (PC2)"
    AI_HOST: str = "0.0.0.0"
    AI_PORT: int = 8100

    PC1_BASE_URL: str = "http://localhost:8000"
    SERVICE_TOKEN: str = "tradelens-local-dev-token"

    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen2.5:1.5b"
    OLLAMA_EMBEDDING_MODEL: str = "nomic-embed-text:latest"
    OLLAMA_TEMPERATURE: float = 0.1
    OLLAMA_NUM_CTX: int = 8192
    OLLAMA_TIMEOUT_SECONDS: int = 90

    VECTOR_BACKEND: str = "faiss_sqlite"
    RERANKER_MODEL: str = "hybrid_cross_feature"

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    @property
    def vector_dir(self) -> Path:
        p = PC2_DATA_DIR / "vector_store"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def db_path(self) -> Path:
        p = PC2_DATA_DIR / "tradelens_ai.db"
        p.parent.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_ai_settings() -> AISettings:
    PC2_DATA_DIR.mkdir(parents=True, exist_ok=True)
    return AISettings()
