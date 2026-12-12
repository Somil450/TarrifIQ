"""Local embedding generator using installed Ollama embedding model with SQLite embedding cache."""

import hashlib
import sqlite3
import struct
from typing import List
import numpy as np

from pc2_ai.app.config import get_ai_settings
from pc2_ai.app.llm.ollama_client import OllamaClient


class LocalEmbedder:
    """Generates normalized float32 embeddings via local Ollama (with persistent SQLite cache)."""

    def __init__(self) -> None:
        self.settings = get_ai_settings()
        self.ollama = OllamaClient()
        self.cache_db = self.settings.vector_dir / "embedding_cache.db"
        self._init_cache()

    def _init_cache(self) -> None:
        with sqlite3.connect(self.cache_db) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS embed_cache (
                    cache_key TEXT PRIMARY KEY,
                    model TEXT NOT NULL,
                    dim INTEGER NOT NULL,
                    vec BLOB NOT NULL
                )
                """
            )
            conn.commit()

    @staticmethod
    def _pack(vec: List[float]) -> bytes:
        arr = np.asarray(vec, dtype=np.float32)
        norm = np.linalg.norm(arr)
        if norm > 0:
            arr = arr / norm
        return arr.tobytes()

    @staticmethod
    def _unpack(blob: bytes) -> np.ndarray:
        return np.frombuffer(blob, dtype=np.float32)

    async def embed_texts(self, texts: List[str], batch_size: int = 16) -> np.ndarray:
        if not texts:
            return np.zeros((0, 768), dtype=np.float32)
        model = await self.ollama.resolve_embedding_model()

        keys = [hashlib.sha256(f"{model}|{t}".encode("utf-8")).hexdigest() for t in texts]
        cached_map = {}
        with sqlite3.connect(self.cache_db) as conn:
            for k in set(keys):
                row = conn.execute("SELECT vec FROM embed_cache WHERE cache_key = ?", (k,)).fetchone()
                if row:
                    cached_map[k] = self._unpack(row[0])

        missing_indices = [i for i, k in enumerate(keys) if k not in cached_map]
        if missing_indices:
            with sqlite3.connect(self.cache_db) as conn:
                for start in range(0, len(missing_indices), batch_size):
                    batch_idx = missing_indices[start : start + batch_size]
                    batch_texts = [texts[i][:3500] for i in batch_idx]
                    vecs = await self.ollama.embed(batch_texts)
                    for idx, vec in zip(batch_idx, vecs):
                        k = keys[idx]
                        blob = self._pack(vec)
                        arr = self._unpack(blob)
                        cached_map[k] = arr
                        conn.execute(
                            "INSERT OR REPLACE INTO embed_cache (cache_key, model, dim, vec) VALUES (?, ?, ?, ?)",
                            (k, model, len(arr), blob),
                        )
                conn.commit()

        dim = len(next(iter(cached_map.values())))
        mat = np.zeros((len(texts), dim), dtype=np.float32)
        for i, k in enumerate(keys):
            mat[i] = cached_map[k]
        return mat
