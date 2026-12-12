"""Ollama local LLM & embedding client with model auto-detection, streaming, structured JSON, tool calling, and retries."""

import asyncio
import json
from typing import Any, AsyncIterator, Dict, List, Optional
import httpx

from pc2_ai.app.config import get_ai_settings


class OllamaClient:
    """Async HTTPX client for local Ollama server (http://localhost:11434)."""

    def __init__(self) -> None:
        self.settings = get_ai_settings()
        self._resolved_chat_model: Optional[str] = None
        self._resolved_embed_model: Optional[str] = None

    @property
    def base_url(self) -> str:
        return self.settings.OLLAMA_BASE_URL.rstrip("/")

    async def list_installed_models(self) -> List[Dict[str, Any]]:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(f"{self.base_url}/api/tags")
            r.raise_for_status()
            return r.json().get("models", [])

    async def list_running_models(self) -> List[Dict[str, Any]]:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(f"{self.base_url}/api/ps")
            r.raise_for_status()
            return r.json().get("models", [])

    async def resolve_chat_model(self) -> str:
        if self._resolved_chat_model:
            return self._resolved_chat_model
        configured = self.settings.OLLAMA_MODEL
        try:
            models = await self.list_installed_models()
            names = [m.get("name") or m.get("model") for m in models]
            if configured in names:
                self._resolved_chat_model = configured
                return configured
            # Prefer qwen3:4b or any installed qwen model
            for pref in ["qwen3:4b", "qwen2.5:1.5b"]:
                if pref in names:
                    self._resolved_chat_model = pref
                    return pref
            qwen = next((n for n in names if n and "qwen" in n.lower()), None)
            if qwen:
                self._resolved_chat_model = qwen
                return qwen
            non_embed = next((n for n in names if n and "embed" not in n.lower()), None)
            if non_embed:
                self._resolved_chat_model = non_embed
                return non_embed
        except Exception:
            pass
        self._resolved_chat_model = configured
        return configured

    async def resolve_embedding_model(self) -> str:
        if self._resolved_embed_model:
            return self._resolved_embed_model
        configured = self.settings.OLLAMA_EMBEDDING_MODEL
        try:
            models = await self.list_installed_models()
            names = [m.get("name") or m.get("model") for m in models]
            if configured in names:
                self._resolved_embed_model = configured
                return configured
            for cand in ["bge-m3:latest", "BAAI/bge-m3", "nomic-embed-text:latest"]:
                if cand in names:
                    self._resolved_embed_model = cand
                    return cand
            embed = next((n for n in names if n and "embed" in n.lower()), None)
            if embed:
                self._resolved_embed_model = embed
                return embed
        except Exception:
            pass
        self._resolved_embed_model = configured
        return configured

    async def health_check(self) -> Dict[str, Any]:
        try:
            installed = await self.list_installed_models()
            running = await self.list_running_models()
            chat_model = await self.resolve_chat_model()
            embed_model = await self.resolve_embedding_model()
            return {
                "reachable": True,
                "base_url": self.base_url,
                "chat_model": chat_model,
                "embedding_model": embed_model,
                "installed_models": [m.get("name") for m in installed],
                "running_models": [m.get("name") for m in running],
            }
        except Exception as exc:
            return {
                "reachable": False,
                "base_url": self.base_url,
                "error": str(exc),
            }

    async def chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        json_schema: Optional[Dict[str, Any]] = None,
        temperature: Optional[float] = None,
        num_ctx: Optional[int] = None,
        num_predict: Optional[int] = None,
        max_retries: int = 2,
    ) -> Dict[str, Any]:
        model = await self.resolve_chat_model()
        opts: Dict[str, Any] = {
            "temperature": self.settings.OLLAMA_TEMPERATURE if temperature is None else temperature,
            "num_ctx": num_ctx or self.settings.OLLAMA_NUM_CTX,
        }
        if num_predict is not None:
            opts["num_predict"] = num_predict
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": opts,
        }
        if tools:
            payload["tools"] = tools
        if json_schema:
            payload["format"] = json_schema

        last_exc: Optional[Exception] = None
        for attempt in range(max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=float(self.settings.OLLAMA_TIMEOUT_SECONDS)) as client:
                    r = await client.post(f"{self.base_url}/api/chat", json=payload)
                    r.raise_for_status()
                    data = r.json()
                    return {
                        "model": model,
                        "message": data.get("message", {}),
                        "content": (data.get("message") or {}).get("content", ""),
                        "tool_calls": (data.get("message") or {}).get("tool_calls", []),
                        "done": data.get("done", True),
                        "eval_count": data.get("eval_count"),
                    }
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_exc = exc
                if attempt < max_retries:
                    await asyncio.sleep(0.8 * (2**attempt))
        raise RuntimeError(f"Ollama chat failed after retries: {last_exc}")

    async def stream_chat(
        self,
        messages: List[Dict[str, Any]],
        temperature: Optional[float] = None,
        num_ctx: Optional[int] = None,
    ) -> AsyncIterator[str]:
        model = await self.resolve_chat_model()
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "options": {
                "temperature": self.settings.OLLAMA_TEMPERATURE if temperature is None else temperature,
                "num_ctx": num_ctx or self.settings.OLLAMA_NUM_CTX,
            },
        }
        async with httpx.AsyncClient(timeout=float(self.settings.OLLAMA_TIMEOUT_SECONDS)) as client:
            async with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                        delta = (chunk.get("message") or {}).get("content")
                        if delta:
                            yield delta
                    except json.JSONDecodeError:
                        continue

    async def embed(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        model = await self.resolve_embedding_model()
        async with httpx.AsyncClient(timeout=float(self.settings.OLLAMA_TIMEOUT_SECONDS)) as client:
            # Ollama /api/embed supports batch input
            r = await client.post(f"{self.base_url}/api/embed", json={"model": model, "input": texts})
            r.raise_for_status()
            data = r.json()
            if "embeddings" in data:
                return data["embeddings"]
            if "embedding" in data:
                return [data["embedding"]]
            raise RuntimeError("Unexpected Ollama /api/embed response format.")
