"""PC2 TarrifIQ AI FastAPI Microservice Entrypoint (port 8100)."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from pc2_ai.app.api.routes import router as ai_router
from pc2_ai.app.config import get_ai_settings

settings = get_ai_settings()

app = FastAPI(
    title=settings.AI_APP_NAME,
    version="2.0.0",
    description="Local Ollama Qwen + Hybrid RAG + 13-Stage LangGraph + GraphRAG Orchestrator (PC2)",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ai_router)
