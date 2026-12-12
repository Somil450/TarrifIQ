"""Legal-aware document chunking preserving Articles, Annex tables, headnotes, HS codes, and source metadata."""

import hashlib
import re
from typing import Any, Dict, List, Optional


ARTICLE_RE = re.compile(r"(?=^(?:ARTICLE|Article)\s+\d+(?:\.\d+)?|\bSECTION\s+[A-Z0-9]+|\bANNEX\s+\d+[A-Z]?)", re.MULTILINE)
HS_RE = re.compile(r"\b(\d{4}(?:\.\d{2}){0,2})\b")
PCT_RE = re.compile(r"\b\d+(?:\.\d+)?\s*%")


def _approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _extract_hs_codes(text: str) -> List[str]:
    found = []
    seen = set()
    for m in HS_RE.findall(text):
        digits = m.replace(".", "")
        if len(digits) in {4, 6, 8} and not digits.startswith(("19", "20")) and digits not in seen:
            seen.add(digits)
            found.append(digits)
    return found[:25]


def _make_chunk_id(document_id: str, idx: int, text: str) -> str:
    h = hashlib.sha256(f"{document_id}|{idx}|{text[:200]}".encode("utf-8")).hexdigest()[:16]
    return f"{document_id}_c{idx}_{h}"


def chunk_legal_pages(
    pages: List[Dict[str, Any]],
    document_id: str,
    country: str,
    document_type: str,
    agreement_id: Optional[str],
    source_url: str,
    sha256: str,
    verification_status: str = "OFFICIAL_DOCUMENT",
    effective_from: Optional[str] = None,
    effective_to: Optional[str] = None,
    target_tokens: int = 550,
    overlap_tokens: int = 100,
) -> List[Dict[str, Any]]:
    """
    Split extracted PDF/HTML pages into legal-aware chunks (400-800 tokens target, 80-120 overlap)
    preserving article headers, annex table rows, and exact provenance metadata.
    """
    chunks: List[Dict[str, Any]] = []
    chunk_idx = 0
    current_chapter: Optional[str] = None
    current_article: Optional[str] = None
    current_annex: Optional[str] = "Annex 3A" if "annex3a" in document_id.lower() else (
        "Annex 2A" if "annex2a" in document_id.lower() else None
    )

    for page in pages:
        pnum = page.get("page_number")
        text = (page.get("text") or "").strip()
        tables = page.get("tables") or []

        # 1. Row-aware chunking for structured tables (e.g., Annex 3A PSR tables)
        if tables:
            for tbl in tables:
                if len(tbl) < 2:
                    continue
                header = " | ".join(str(c).strip() for c in tbl[0] if c)
                row_buf: List[str] = []
                for row in tbl[1:]:
                    row_line = " | ".join(str(c).replace("\n", " ").strip() for c in row)
                    if not row_line.strip(" |"):
                        continue
                    row_buf.append(row_line)
                    block = f"Table Header: {header}\n" + "\n".join(row_buf)
                    if _approx_tokens(block) >= 420:
                        chunks.append(
                            {
                                "document_id": document_id,
                                "chunk_id": _make_chunk_id(document_id, chunk_idx, block),
                                "country": country,
                                "document_type": document_type,
                                "agreement_id": agreement_id,
                                "chapter": current_chapter,
                                "article": current_article,
                                "annex": current_annex,
                                "page_number": pnum,
                                "hs_codes": _extract_hs_codes(block),
                                "effective_from": effective_from,
                                "effective_to": effective_to,
                                "source_url": source_url,
                                "sha256": sha256,
                                "verification_status": verification_status,
                                "text": block,
                            }
                        )
                        chunk_idx += 1
                        row_buf = []
                if row_buf:
                    block = f"Table Header: {header}\n" + "\n".join(row_buf)
                    chunks.append(
                        {
                            "document_id": document_id,
                            "chunk_id": _make_chunk_id(document_id, chunk_idx, block),
                            "country": country,
                            "document_type": document_type,
                            "agreement_id": agreement_id,
                            "chapter": current_chapter,
                            "article": current_article,
                            "annex": current_annex,
                            "page_number": pnum,
                            "hs_codes": _extract_hs_codes(block),
                            "effective_from": effective_from,
                            "effective_to": effective_to,
                            "source_url": source_url,
                            "sha256": sha256,
                            "verification_status": verification_status,
                            "text": block,
                        }
                    )
                    chunk_idx += 1

        if not text:
            continue

        # Detect Chapter / Article markers
        ch_m = re.search(r"\b(Chapter\s+\d+[^\n]{0,60})", text, re.IGNORECASE)
        if ch_m:
            current_chapter = " ".join(ch_m.group(1).split())[:80]

        sections = ARTICLE_RE.split(text)
        for sec in sections:
            sec = sec.strip()
            if not sec:
                continue
            art_m = re.match(r"^(?:ARTICLE|Article)\s+(\d+(?:\.\d+)?[^\n]{0,60})", sec)
            if art_m:
                current_article = f"Article {art_m.group(1).strip()}"[:80]

            words = sec.split()
            if not words:
                continue
            max_words = max(250, int(target_tokens * 0.75))
            ov_words = max(50, int(overlap_tokens * 0.75))
            step = max(100, max_words - ov_words)

            if len(words) <= max_words:
                sub_texts = [sec]
            else:
                sub_texts = []
                for start in range(0, len(words), step):
                    part = " ".join(words[start : start + max_words])
                    if part:
                        prefix = f"[{current_article}] " if current_article and current_article not in part else ""
                        sub_texts.append(prefix + part)
                    if start + max_words >= len(words):
                        break

            for st in sub_texts:
                chunks.append(
                    {
                        "document_id": document_id,
                        "chunk_id": _make_chunk_id(document_id, chunk_idx, st),
                        "country": country,
                        "document_type": document_type,
                        "agreement_id": agreement_id,
                        "chapter": current_chapter,
                        "article": current_article,
                        "annex": current_annex,
                        "page_number": pnum,
                        "hs_codes": _extract_hs_codes(st),
                        "effective_from": effective_from,
                        "effective_to": effective_to,
                        "source_url": source_url,
                        "sha256": sha256,
                        "verification_status": verification_status,
                        "text": st,
                    }
                )
                chunk_idx += 1

    return chunks
