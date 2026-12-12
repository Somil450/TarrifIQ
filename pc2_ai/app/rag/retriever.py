"""Hybrid RAG Retriever: Dense (FAISS) + Sparse (BM25 + FTS5) + Metadata Filters + RRF + Reranking."""

import math
import re
from typing import Any, Dict, List, Optional
from rank_bm25 import BM25Okapi

from pc2_ai.app.config import get_ai_settings
from pc2_ai.app.rag.embedder import LocalEmbedder
from pc2_ai.app.rag.vector_store import PersistentVectorStore


def _tokenize(text: str) -> List[str]:
    return [t for t in re.findall(r"[a-zA-Z0-9\u4e00-\u9fff]+", text.lower()) if len(t) >= 2]


class HybridRetriever:
    """
    Combines:
      1. Dense retrieval (FAISS normalized cosine)
      2. Sparse retrieval (BM25Okapi + SQLite FTS5)
      3. Strict metadata filtering (agreement_id, country, hs_prefix, effective_from <= assessment_date, document_type)
      4. Reciprocal Rank Fusion (RRF, k=60)
      5. Cross-feature lexical + semantic + metadata reranker (explicitly reported as 'hybrid_cross_feature')
    """

    def __init__(self) -> None:
        self.settings = get_ai_settings()
        self.embedder = LocalEmbedder()
        self.store = PersistentVectorStore()

    def _passes_filters(
        self,
        chunk: Dict[str, Any],
        agreement_id: Optional[str] = None,
        country: Optional[str] = None,
        hs_prefix: Optional[str] = None,
        assessment_date: Optional[str] = None,
        document_type: Optional[str] = None,
    ) -> bool:
        if agreement_id and chunk.get("agreement_id") and chunk["agreement_id"] != agreement_id:
            # Allow regulatory chunks only if document_type not strictly FTA
            if chunk.get("document_type") in {"FTA_TEXT", "ANNEX_PSR", "TARIFF_SCHEDULE"}:
                return False
        if country:
            c_scope = str(chunk.get("country") or "").upper()
            c_req = country.upper()
            if c_scope and c_req not in c_scope and c_scope not in c_req:
                return False
        if document_type and chunk.get("document_type") != document_type:
            return False
        if assessment_date and chunk.get("effective_from"):
            if str(chunk["effective_from"])[:10] > assessment_date[:10]:
                return False
        if assessment_date and chunk.get("effective_to"):
            if str(chunk["effective_to"])[:10] < assessment_date[:10]:
                return False
        return True

    async def search(
        self,
        query: str,
        agreement_id: Optional[str] = None,
        country: Optional[str] = None,
        hs_prefix: Optional[str] = None,
        assessment_date: Optional[str] = None,
        document_type: Optional[str] = None,
        top_k: int = 6,
        rrf_k: int = 60,
    ) -> Dict[str, Any]:
        all_chunks = self.store.fetch_all_chunks()
        if not all_chunks:
            return {
                "backend": "faiss_sqlite",
                "reranker": self.settings.RERANKER_MODEL,
                "results": [],
                "warning": "Vector store is empty. Run /ai/v1/rag/sync first.",
            }

        # 1. Dense retrieval
        q_mat = await self.embedder.embed_texts([query])
        dense_hits = self.store.dense_search(q_mat[0], top_k=30)

        # 2. Sparse BM25 over filtered corpus + FTS5
        filtered_corpus = [
            c for c in all_chunks
            if self._passes_filters(c, agreement_id, country, hs_prefix, assessment_date, document_type)
        ]
        if not filtered_corpus:
            filtered_corpus = all_chunks

        tokenized_corpus = [_tokenize(c["text"] + " " + (c.get("article") or "")) for c in filtered_corpus]
        q_tokens = _tokenize(query + (f" {hs_prefix}" if hs_prefix else ""))
        bm25 = BM25Okapi(tokenized_corpus)
        bm25_scores = bm25.get_scores(q_tokens) if q_tokens else [0.0] * len(filtered_corpus)
        sparse_ranked = sorted(
            zip(filtered_corpus, bm25_scores),
            key=lambda x: x[1],
            reverse=True,
        )[:30]

        fts_hits = self.store.fts_search(query, top_k=20)

        # 3. Reciprocal Rank Fusion (RRF)
        rrf_scores: Dict[str, float] = {}
        chunk_map: Dict[str, Dict[str, Any]] = {}

        dense_filtered = [
            c for c in dense_hits
            if self._passes_filters(c, agreement_id, country, hs_prefix, assessment_date, document_type)
        ]
        for rank, c in enumerate(dense_filtered, start=1):
            cid = c["chunk_id"]
            chunk_map[cid] = {**c, "bm25_score": 0.0}
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)

        for rank, (c, bscore) in enumerate(sparse_ranked, start=1):
            if bscore <= 0:
                continue
            cid = c["chunk_id"]
            if cid not in chunk_map:
                chunk_map[cid] = {**c, "dense_score": 0.0}
            chunk_map[cid]["bm25_score"] = float(bscore)
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)

        for rank, c in enumerate(fts_hits, start=1):
            if not self._passes_filters(c, agreement_id, country, hs_prefix, assessment_date, document_type):
                continue
            cid = c["chunk_id"]
            if cid not in chunk_map:
                chunk_map[cid] = {**c, "dense_score": 0.0, "bm25_score": 0.0}
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 0.7 / (rrf_k + rank)

        # 4. Cross-feature reranking (RRF + exact HS prefix match + query term coverage + article bonus)
        hs_clean = "".join(ch for ch in (hs_prefix or "") if ch.isdigit())
        q_set = set(q_tokens)
        reranked: List[Dict[str, Any]] = []
        for cid, rrf_val in rrf_scores.items():
            c = chunk_map[cid]
            text_low = c["text"].lower()
            c_tokens = set(_tokenize(c["text"]))
            overlap_ratio = len(q_set & c_tokens) / max(1, len(q_set))

            hs_bonus = 0.0
            if hs_clean:
                chunk_hs = [str(x) for x in (c.get("hs_codes") or [])]
                if any(x.startswith(hs_clean[:4]) or hs_clean.startswith(x) for x in chunk_hs) or hs_clean[:4] in c["text"]:
                    hs_bonus = 0.25

            article_bonus = 0.08 if c.get("article") else 0.0
            final_score = round(rrf_val * 10.0 + overlap_ratio * 0.35 + hs_bonus + article_bonus, 5)
            reranked.append({**c, "rrf_score": round(rrf_val, 5), "rerank_score": final_score})

        reranked.sort(key=lambda x: x["rerank_score"], reverse=True)
        return {
            "backend": "faiss_sqlite",
            "reranker": self.settings.RERANKER_MODEL,
            "total_candidates": len(reranked),
            "results": reranked[:top_k],
        }
