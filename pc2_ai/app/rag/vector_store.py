"""Persistent FAISS + SQLite Metadata + FTS5 Sparse Vector Store (local pgvector alternative)."""

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional
import faiss
import numpy as np

from pc2_ai.app.config import get_ai_settings


class PersistentVectorStore:
    """
    Stores legal chunks persistently in SQLite (with FTS5 full-text index) and dense vectors in FAISS IndexFlatIP.
    Reports backend='faiss_sqlite' explicitly.
    """

    INDEX_VERSION = "2.0.0"

    def __init__(self) -> None:
        self.settings = get_ai_settings()
        self.vdir: Path = self.settings.vector_dir
        self.db_path = self.vdir / "rag_chunks.db"
        self.faiss_path = self.vdir / "faiss.index"
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS rag_documents (
                    document_id TEXT PRIMARY KEY,
                    sha256 TEXT NOT NULL,
                    country TEXT,
                    document_type TEXT,
                    agreement_id TEXT,
                    source_url TEXT,
                    chunk_count INTEGER DEFAULT 0,
                    index_version TEXT,
                    indexed_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS rag_chunks (
                    rowid_seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    chunk_id TEXT UNIQUE NOT NULL,
                    document_id TEXT NOT NULL,
                    country TEXT,
                    document_type TEXT,
                    agreement_id TEXT,
                    chapter TEXT,
                    article TEXT,
                    annex TEXT,
                    page_number INTEGER,
                    hs_codes_json TEXT,
                    effective_from TEXT,
                    effective_to TEXT,
                    source_url TEXT,
                    sha256 TEXT,
                    verification_status TEXT,
                    text TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS rag_chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    text,
                    article,
                    hs_codes_json
                )
                """
            )
            conn.commit()

    def has_document_hash(self, document_id: str, sha256: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT sha256, chunk_count FROM rag_documents WHERE document_id = ?",
                (document_id,),
            ).fetchone()
            return bool(row and row[0] == sha256 and (row[1] or 0) > 0)

    def add_document_chunks(self, doc_meta: Dict[str, Any], chunks: List[Dict[str, Any]], embeddings: np.ndarray) -> int:
        if not chunks or embeddings.shape[0] != len(chunks):
            return 0
        doc_id = doc_meta["document_id"]
        with sqlite3.connect(self.db_path) as conn:
            # Remove prior version if document updated
            old_ids = [r[0] for r in conn.execute("SELECT chunk_id FROM rag_chunks WHERE document_id = ?", (doc_id,)).fetchall()]
            if old_ids:
                conn.execute("DELETE FROM rag_chunks WHERE document_id = ?", (doc_id,))
                for cid in old_ids:
                    conn.execute("DELETE FROM rag_chunks_fts WHERE chunk_id = ?", (cid,))

            for c in chunks:
                hs_str = json.dumps(c.get("hs_codes") or [])
                conn.execute(
                    """
                    INSERT OR REPLACE INTO rag_chunks (
                        chunk_id, document_id, country, document_type, agreement_id,
                        chapter, article, annex, page_number, hs_codes_json,
                        effective_from, effective_to, source_url, sha256, verification_status, text
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        c["chunk_id"],
                        c["document_id"],
                        c.get("country"),
                        c.get("document_type"),
                        c.get("agreement_id"),
                        c.get("chapter"),
                        c.get("article"),
                        c.get("annex"),
                        c.get("page_number"),
                        hs_str,
                        c.get("effective_from"),
                        c.get("effective_to"),
                        c.get("source_url"),
                        c.get("sha256"),
                        c.get("verification_status"),
                        c["text"],
                    ),
                )
                conn.execute(
                    "INSERT INTO rag_chunks_fts (chunk_id, text, article, hs_codes_json) VALUES (?, ?, ?, ?)",
                    (c["chunk_id"], c["text"], c.get("article") or "", hs_str),
                )

            conn.execute(
                """
                INSERT OR REPLACE INTO rag_documents (
                    document_id, sha256, country, document_type, agreement_id, source_url, chunk_count, index_version
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id,
                    doc_meta["sha256"],
                    doc_meta.get("country"),
                    doc_meta.get("document_type"),
                    doc_meta.get("agreement_id"),
                    doc_meta.get("source_url"),
                    len(chunks),
                    self.INDEX_VERSION,
                ),
            )
            conn.commit()

        # Rebuild/update FAISS index aligned to chunk row order
        self._append_or_rebuild_faiss(embeddings, rebuild_needed=bool(old_ids))
        return len(chunks)

    def _append_or_rebuild_faiss(self, new_embeddings: np.ndarray, rebuild_needed: bool = False) -> None:
        dim = int(new_embeddings.shape[1])
        emb_f32 = np.ascontiguousarray(new_embeddings, dtype=np.float32)
        if not rebuild_needed and self.faiss_path.exists():
            index = faiss.read_index(str(self.faiss_path))
            if index.d == dim:
                index.add(emb_f32)
                faiss.write_index(index, str(self.faiss_path))
                return
        index = faiss.IndexFlatIP(dim)
        index.add(emb_f32)
        faiss.write_index(index, str(self.faiss_path))

    def rebuild_faiss_from_cache(self, all_embeddings: np.ndarray) -> None:
        if all_embeddings.shape[0] == 0:
            return
        dim = int(all_embeddings.shape[1])
        index = faiss.IndexFlatIP(dim)
        index.add(np.ascontiguousarray(all_embeddings, dtype=np.float32))
        faiss.write_index(index, str(self.faiss_path))

    def stats(self) -> Dict[str, Any]:
        with sqlite3.connect(self.db_path) as conn:
            docs = conn.execute("SELECT COUNT(*) FROM rag_documents").fetchone()[0]
            chunks = conn.execute("SELECT COUNT(*) FROM rag_chunks").fetchone()[0]
        ntotal = 0
        if self.faiss_path.exists():
            try:
                ntotal = faiss.read_index(str(self.faiss_path)).ntotal
            except Exception:
                ntotal = 0
        return {
            "backend": "faiss_sqlite",
            "index_version": self.INDEX_VERSION,
            "documents_indexed": docs,
            "chunks_indexed": chunks,
            "faiss_vectors": ntotal,
        }

    def fetch_all_chunks(self) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM rag_chunks ORDER BY rowid_seq ASC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["hs_codes"] = json.loads(d.pop("hs_codes_json") or "[]")
            out.append(d)
        return out

    def dense_search(self, query_vec: np.ndarray, top_k: int = 25) -> List[Dict[str, Any]]:
        if not self.faiss_path.exists():
            return []
        index = faiss.read_index(str(self.faiss_path))
        if index.ntotal == 0:
            return []
        q = np.ascontiguousarray(query_vec.reshape(1, -1), dtype=np.float32)
        k = min(top_k, index.ntotal)
        scores, indices = index.search(q, k)

        all_chunks = self.fetch_all_chunks()
        results = []
        for score, idx in zip(scores[0], indices[0]):
            if 0 <= idx < len(all_chunks):
                item = {**all_chunks[idx], "dense_score": float(score)}
                results.append(item)
        return results

    def fts_search(self, query: str, top_k: int = 25) -> List[Dict[str, Any]]:
        tokens = ["".join(ch for ch in tok if ch.isalnum()) for tok in query.split()]
        tokens = [t for t in tokens if len(t) >= 2]
        if not tokens:
            return []
        fts_query = " OR ".join(tokens[:12])
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(
                    """
                    SELECT c.*, bm25(rag_chunks_fts) AS bm25_rank
                    FROM rag_chunks_fts f
                    JOIN rag_chunks c ON c.chunk_id = f.chunk_id
                    WHERE rag_chunks_fts MATCH ?
                    ORDER BY bm25_rank ASC
                    LIMIT ?
                    """,
                    (fts_query, top_k),
                ).fetchall()
            except Exception:
                rows = []
        out = []
        for r in rows:
            d = dict(r)
            d["hs_codes"] = json.loads(d.pop("hs_codes_json") or "[]")
            out.append(d)
        return out
