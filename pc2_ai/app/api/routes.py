"""PC2 AI FastAPI Router (/ai/v1/*): chat, SSE streaming, conversations, RAG sync/upload, and benchmarks."""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from pc2_ai.app.agent.graph import TradeAgentOrchestrator
from pc2_ai.app.config import ROOT_DIR, get_ai_settings
from pc2_ai.app.llm.ollama_client import OllamaClient
from pc2_ai.app.rag.ingestor import DocumentIngestor
from pc2_ai.app.rag.retriever import HybridRetriever
from pc2_ai.app.rag.vector_store import PersistentVectorStore
from pc2_ai.app.tools.trade_tools import TOOL_CATALOG_NAMES

router = APIRouter(prefix="/ai/v1", tags=["TarrifIQ AI (PC2)"])
_orchestrator = TradeAgentOrchestrator()
_ollama = OllamaClient()
_ingestor = DocumentIngestor()
_retriever = HybridRetriever()
_store = PersistentVectorStore()


class ChatRequest(BaseModel):
    session_id: Optional[str] = None
    message: str = Field(..., min_length=1)
    context: Dict[str, Any] = Field(default_factory=dict)
    use_kg: bool = True
    use_rag: bool = True
    use_tools: bool = True


class RAGSearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    agreement_id: Optional[str] = None
    country: Optional[str] = None
    hs_prefix: Optional[str] = None
    assessment_date: Optional[str] = None
    top_k: int = 6


@router.get("/health")
async def ai_health():
    ollama_info = await _ollama.health_check()
    pc1_ok = False
    try:
        h = await _orchestrator.tools.pc1.get("/api/health")
        pc1_ok = h.get("status") == "healthy"
    except Exception:
        pc1_ok = False

    return {
        "status": "healthy" if ollama_info.get("reachable") else "degraded",
        "service": "tradelens-ai (PC2)",
        "ollama": ollama_info,
        "pc1_reachable": pc1_ok,
        "vector_store": _store.stats(),
        "reranker": get_ai_settings().RERANKER_MODEL,
        "tools_registered": len(TOOL_CATALOG_NAMES),
    }


@router.post("/chat")
async def ai_chat(payload: ChatRequest):
    try:
        return await _orchestrator.run(
            query=payload.message,
            session_id=payload.session_id,
            context_overrides=payload.context,
            use_kg=payload.use_kg,
            use_rag=payload.use_rag,
            use_tools=payload.use_tools,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"AI orchestration error: {exc}") from exc


@router.post("/chat/stream")
async def ai_chat_stream(payload: ChatRequest):
    async def event_gen():
        yield f"data: {json.dumps({'type': 'status', 'stage': 'running_langgraph_agent'})}\n\n"
        try:
            res = await _orchestrator.run(
                query=payload.message,
                session_id=payload.session_id,
                context_overrides=payload.context,
                use_kg=payload.use_kg,
                use_rag=payload.use_rag,
                use_tools=payload.use_tools,
            )
            for step in res.get("decision_trace", []):
                yield f"data: {json.dumps({'type': 'trace', 'step': step})}\n\n"
            yield f"data: {json.dumps({'type': 'final', 'payload': res})}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)})}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@router.get("/conversations/{session_id}")
async def ai_get_conversation(session_id: str):
    return _orchestrator.conversations.get_session(session_id)


@router.post("/rag/sync")
async def ai_rag_sync(force: bool = False):
    return await _ingestor.sync_official_corpus(force=force)


@router.post("/rag/ingest")
async def ai_rag_ingest_upload(
    file: UploadFile = File(...),
    country: str = Form("GLOBAL"),
    document_type: str = Form("LEGAL_UPLOAD"),
    agreement_id: Optional[str] = Form(None),
    source_url: str = Form("User Uploaded Document"),
):
    safe_name = Path(file.filename or "uploaded_doc.pdf").name
    ext = Path(safe_name).suffix.lower()
    if ext not in {".pdf", ".html", ".htm", ".txt", ".json", ".csv"}:
        raise HTTPException(status_code=400, detail="Unsupported document extension for RAG ingestion.")
    upload_dir = get_ai_settings().vector_dir.parent / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    dest = (upload_dir / safe_name).resolve()
    if not str(dest).startswith(str(upload_dir.resolve())):
        raise HTTPException(status_code=400, detail="Invalid filename.")
    dest.write_bytes(await file.read())
    return await _ingestor.ingest_file(
        path=dest,
        document_id=f"upload_{Path(safe_name).stem}"[:60],
        country=country,
        document_type=document_type,
        agreement_id=agreement_id or None,
        source_url=source_url,
        verification_status="USER_UPLOADED",
        force=True,
    )


@router.post("/rag/search")
async def ai_rag_search(payload: RAGSearchRequest):
    return await _retriever.search(
        query=payload.query,
        agreement_id=payload.agreement_id,
        country=payload.country,
        hs_prefix=payload.hs_prefix,
        assessment_date=payload.assessment_date,
        top_k=payload.top_k,
    )


@router.get("/benchmarks")
async def ai_get_benchmarks():
    res_file = ROOT_DIR / "benchmarks" / "results" / "knowledge_forge_eval_summary.json"
    if not res_file.exists():
        return {"available": False, "summary": None}
    return {"available": True, **json.loads(res_file.read_text(encoding="utf-8"))}
