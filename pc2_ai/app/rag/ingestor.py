"""Production legal & regulatory document ingestion pipeline for PC2 Hybrid RAG."""

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
from bs4 import BeautifulSoup
import httpx
import pdfplumber
import pymupdf

from pc2_ai.app.config import ROOT_DIR, get_ai_settings
from pc2_ai.app.rag.chunker import chunk_legal_pages
from pc2_ai.app.rag.embedder import LocalEmbedder
from pc2_ai.app.rag.vector_store import PersistentVectorStore


def _extract_pages_from_pdf(path: Path, max_pages: Optional[int] = 80) -> List[Dict[str, Any]]:
    doc = pymupdf.open(str(path))
    limit = min(len(doc), max_pages) if max_pages else len(doc)
    pages: List[Dict[str, Any]] = []
    try:
        plumber = pdfplumber.open(str(path))
    except Exception:
        plumber = None

    try:
        for i in range(limit):
            txt = (doc[i].get_text("text") or "").strip()
            if len(txt) < 25:
                try:
                    import pytesseract
                    from PIL import Image
                    import io

                    pix = doc[i].get_pixmap(dpi=150)
                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    ocr_txt = pytesseract.image_to_string(img).strip()
                    if ocr_txt:
                        txt = ocr_txt
                except Exception:
                    pass
            tables: List[List[List[str]]] = []
            if plumber is not None and i < len(plumber.pages):
                try:
                    for t in (plumber.pages[i].extract_tables() or []):
                        cleaned = [[(c or "").strip() for c in r] for r in t if r and any(r)]
                        if cleaned:
                            tables.append(cleaned)
                except Exception:
                    pass
            pages.append({"page_number": i + 1, "text": txt, "tables": tables})
    finally:
        if plumber is not None:
            plumber.close()
        doc.close()
    return pages


def _extract_pages_from_html_or_json(path: Path) -> List[Dict[str, Any]]:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    if path.suffix.lower() == ".json":
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                # GOV.UK content API JSON or Federal Register JSON
                parts = []
                if data.get("title"):
                    parts.append(f"Title: {data['title']}")
                if data.get("description"):
                    parts.append(f"Description: {data['description']}")
                details = data.get("details") or {}
                if isinstance(details, dict) and details.get("body"):
                    soup = BeautifulSoup(str(details["body"]), "lxml")
                    parts.append(soup.get_text("\n", strip=True))
                if data.get("results") and isinstance(data["results"], list):
                    for item in data["results"][:20]:
                        parts.append(f"{item.get('document_number', '')}: {item.get('title', '')} — {item.get('abstract', '')}")
                text = "\n\n".join(parts) if parts else json.dumps(data, ensure_ascii=False)[:12000]
                return [{"page_number": 1, "text": text, "tables": []}]
        except Exception:
            pass
    if path.suffix.lower() == ".xml":
        soup = BeautifulSoup(raw[:250000], "xml")
        text = soup.get_text("\n", strip=True)
        return [{"page_number": 1, "text": text[:35000], "tables": []}]
    if path.suffix.lower() in {".html", ".htm"}:
        soup = BeautifulSoup(raw, "lxml")
        for tag in soup(["script", "style", "nav", "footer"]):
            tag.decompose()
        text = soup.get_text("\n", strip=True)
        return [{"page_number": 1, "text": text[:30000], "tables": []}]
    return [{"page_number": 1, "text": raw[:30000], "tables": []}]


class DocumentIngestor:
    """Ingests verified official legal, FTA, and regulatory files into the persistent Hybrid RAG index."""

    def __init__(self) -> None:
        self.settings = get_ai_settings()
        self.embedder = LocalEmbedder()
        self.store = PersistentVectorStore()

    async def ingest_file(
        self,
        path: Path,
        document_id: str,
        country: str,
        document_type: str,
        agreement_id: Optional[str],
        source_url: str,
        effective_from: Optional[str] = None,
        verification_status: str = "OFFICIAL_DOCUMENT",
        force: bool = False,
        max_pages: Optional[int] = 80,
    ) -> Dict[str, Any]:
        if not path.exists() or not path.is_file():
            return {"document_id": document_id, "status": "MISSING", "chunks": 0}
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        if not force and self.store.has_document_hash(document_id, sha):
            return {"document_id": document_id, "status": "SKIPPED_UNCHANGED", "chunks": 0}

        suf = path.suffix.lower()
        if suf == ".pdf":
            pages = _extract_pages_from_pdf(path, max_pages=max_pages)
        elif suf in {".html", ".htm", ".json", ".txt", ".csv", ".xml", ".md"}:
            pages = _extract_pages_from_html_or_json(path)
        else:
            return {"document_id": document_id, "status": "UNSUPPORTED_FORMAT", "chunks": 0}

        chunks = chunk_legal_pages(
            pages=pages,
            document_id=document_id,
            country=country,
            document_type=document_type,
            agreement_id=agreement_id,
            source_url=source_url,
            sha256=sha,
            verification_status=verification_status,
            effective_from=effective_from,
        )
        if not chunks:
            return {"document_id": document_id, "status": "NO_TEXT", "chunks": 0}

        embs = await self.embedder.embed_texts([c["text"] for c in chunks])
        count = self.store.add_document_chunks(
            doc_meta={
                "document_id": document_id,
                "sha256": sha,
                "country": country,
                "document_type": document_type,
                "agreement_id": agreement_id,
                "source_url": source_url,
            },
            chunks=chunks,
            embeddings=embs,
        )
        # Ensure FAISS index matches full SQLite chunk order cleanly
        all_chunks = self.store.fetch_all_chunks()
        if len(all_chunks) != self.store.stats()["faiss_vectors"]:
            full_embs = await self.embedder.embed_texts([c["text"] for c in all_chunks])
            self.store.rebuild_faiss_from_cache(full_embs)

        return {"document_id": document_id, "status": "INDEXED", "chunks": count, "sha256": sha}

    async def sync_official_corpus(self, force: bool = False) -> Dict[str, Any]:
        """
        Sync legal agreements (UK-India CETA, APTA) and 4-country regulatory documents.
        Queries PC1 GET /api/documents first when reachable, plus curated regulatory files.
        """
        targets: List[Dict[str, Any]] = []

        # 1. Try PC1 GET /api/documents
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.get(
                    f"{self.settings.PC1_BASE_URL.rstrip('/')}/api/documents",
                    headers={"X-Service-Token": self.settings.SERVICE_TOKEN},
                )
                if r.status_code == 200:
                    for doc in r.json():
                        lp = doc.get("local_path")
                        if not lp or not Path(lp).exists():
                            continue
                        # Skip massive 1,401-page Annex 2A-a tariff table PDF (already parsed into SQL tariff_commitments!)
                        if "annex2a_a_india" in lp.lower() or "concession" in lp.lower():
                            continue
                        ag_id = doc.get("country_or_agreement")
                        targets.append(
                            {
                                "path": Path(lp),
                                "document_id": doc["doc_id"],
                                "country": "GB-IN" if ag_id == "UK_INDIA_CETA" else "CN-IN",
                                "document_type": doc.get("doc_type") or "FTA_TEXT",
                                "agreement_id": ag_id if ag_id in {"UK_INDIA_CETA", "APTA_PSA"} else None,
                                "source_url": doc.get("source_url") or "",
                                "effective_from": "2026-07-15" if ag_id == "UK_INDIA_CETA" else "1976-06-17",
                                "verification_status": doc.get("verification_status") or "OFFICIAL_DOCUMENT",
                                "max_pages": 60,
                            }
                        )
        except Exception:
            pass

        # 2. Fallback direct discovery if PC1 offline during build
        if not targets:
            ceta_dir = ROOT_DIR / "backend" / "data" / "agreements" / "india_uk_ceta"
            for p in sorted(ceta_dir.glob("*.pdf")) + sorted(ceta_dir.glob("*.html")):
                if "annex2a_a_india" in p.name.lower():
                    continue
                targets.append(
                    {
                        "path": p,
                        "document_id": p.stem[:60],
                        "country": "GB-IN",
                        "document_type": "ANNEX_PSR" if "annex3a" in p.name.lower() else "FTA_TEXT",
                        "agreement_id": "UK_INDIA_CETA",
                        "source_url": "https://www.gov.uk/government/collections/comprehensive-economic-and-trade-agreement-between-the-united-kingdom-and-india",
                        "effective_from": "2026-07-15",
                        "verification_status": "OFFICIAL_DOCUMENT",
                        "max_pages": 60,
                    }
                )
            apta_dir = ROOT_DIR / "backend" / "data" / "agreements" / "apta"
            for name in [
                "3-1-Second-Amendment-to-the-APTA_Certified-copy.pdf",
                "3-2-Revised-RoO-for-the-Second-Amendment-to-the-APTA.pdf",
                "3-3-Sectoral-RoO-of-APTA.pdf",
                "3-4-Sectoral-RoO-Transposed-to-WCO-HS-2017.pdf",
            ]:
                p = apta_dir / name
                if p.exists():
                    targets.append(
                        {
                            "path": p,
                            "document_id": p.stem[:60],
                            "country": "CN-IN",
                            "document_type": "ANNEX_PSR" if "roo" in name.lower() else "FTA_TEXT",
                            "agreement_id": "APTA_PSA",
                            "source_url": "https://www.unescap.org/apta",
                            "effective_from": "1976-06-17",
                            "verification_status": "OFFICIAL_DOCUMENT",
                            "max_pages": 50,
                        }
                    )

        # 3. 4-country Regulatory snapshots in backend/data/raw/regulations/
        reg_dir = ROOT_DIR / "backend" / "data" / "raw" / "regulations"
        reg_map = {
            "us": ("US", "https://www.ecfr.gov/"),
            "uk": ("GB", "https://www.gov.uk/product-safety-and-metrology"),
            "india": ("IN", "https://www.bis.gov.in/"),
            "china": ("CN", "https://english.samr.gov.cn/"),
        }
        for sub, (ccode, surl) in reg_map.items():
            sdir = reg_dir / sub
            if not sdir.exists():
                continue
            for p in sorted(sdir.iterdir()):
                if p.is_file() and p.suffix.lower() in {".json", ".html", ".htm"}:
                    targets.append(
                        {
                            "path": p,
                            "document_id": f"reg_{sub}_{p.stem}"[:60],
                            "country": ccode,
                            "document_type": "REGULATORY",
                            "agreement_id": None,
                            "source_url": surl,
                            "effective_from": None,
                            "verification_status": "OFFICIAL_DOCUMENT",
                            "max_pages": None,
                        }
                    )

        # 4. UK-India CETA supplemental SPS/TBT/Preamble JSONs + WCO HS 2022-2028 + US BIS CCL + WTO China Profile
        extra_docs = [
            (ROOT_DIR / "backend" / "data" / "agreements" / "india_uk_ceta" / "chapter6_sps_content.json", "uk_india_ceta_ch6_sps", "GB-IN", "FTA_TEXT", "UK_INDIA_CETA", "https://www.gov.uk/government/collections/comprehensive-economic-and-trade-agreement-between-the-united-kingdom-and-india", "2026-07-15"),
            (ROOT_DIR / "backend" / "data" / "agreements" / "india_uk_ceta" / "chapter7_tbt_content.json", "uk_india_ceta_ch7_tbt", "GB-IN", "FTA_TEXT", "UK_INDIA_CETA", "https://www.gov.uk/government/collections/comprehensive-economic-and-trade-agreement-between-the-united-kingdom-and-india", "2026-07-15"),
            (ROOT_DIR / "backend" / "data" / "agreements" / "india_uk_ceta" / "preamble_content.json", "uk_india_ceta_preamble", "GB-IN", "FTA_TEXT", "UK_INDIA_CETA", "https://www.gov.uk/government/collections/comprehensive-economic-and-trade-agreement-between-the-united-kingdom-and-india", "2026-07-15"),
            (ROOT_DIR / "backend" / "data" / "agreements" / "apta" / "3-3-Sectoral-RoO-of-APTA.pdf", "APTA_SECTORAL_ROO_ORIG", "CN-IN", "ANNEX_PSR", "APTA_PSA", "https://www.unescap.org/apta", "1976-06-17"),
            (ROOT_DIR / "backend" / "data" / "agreements" / "apta" / "3-4-Sectoral-RoO-Transposed-to-WCO-HS-2017.pdf", "APTA_SECTORAL_ROO_HS2017", "CN-IN", "ANNEX_PSR", "APTA_PSA", "https://www.unescap.org/apta", "1976-06-17"),
            (ROOT_DIR / "backend" / "data" / "raw" / "china" / "WTO_China_Tariff_Profile_CN_E.pdf", "WTO_CHINA_TARIFF_PROFILE_2025", "CN", "TARIFF_PROFILE", None, "https://www.wto.org/english/res_e/statis_e/daily_update_e/tariff_profiles/CN_e.pdf", "2025-01-01"),
            (ROOT_DIR / "backend" / "data" / "raw" / "nomenclature" / "us_bis_ccl_part774_2026-12-03.xml", "US_BIS_CCL_PART774", "US", "REGULATORY", None, "https://www.ecfr.gov/current/title-15/subtitle-B/chapter-VII/subchapter-C/part-774", "2026-12-03"),
            (ROOT_DIR / "backend" / "data" / "raw" / "nomenclature" / "table-i-correlating-the-hs-2028-version-to-the-hs-2022-version.pdf", "WCO_HS2028_2022_CORR_I", "GLOBAL", "NOMENCLATURE", None, "https://www.wcoomd.org/", "2028-01-01"),
            (ROOT_DIR / "backend" / "data" / "raw" / "nomenclature" / "tables-ii-correlating-the-hs-2022-version-to-the-hs-2028-version.pdf", "WCO_HS2022_2028_CORR_II", "GLOBAL", "NOMENCLATURE", None, "https://www.wto.org/", "2028-01-01"),
        ]
        seen_ids = {t["document_id"] for t in targets}
        for ep, edoc, ec, etype, eag, eurl, eeff in extra_docs:
            if ep.exists() and edoc not in seen_ids:
                seen_ids.add(edoc)
                targets.append(
                    {
                        "path": ep,
                        "document_id": edoc,
                        "country": ec,
                        "document_type": etype,
                        "agreement_id": eag,
                        "source_url": eurl,
                        "effective_from": eeff,
                        "verification_status": "OFFICIAL_DOCUMENT",
                        "max_pages": 25,
                    }
                )

        indexed = 0
        skipped = 0
        total_chunks = 0
        details = []
        for t in targets:
            res = await self.ingest_file(**t, force=force)
            details.append(res)
            if res["status"] == "INDEXED":
                indexed += 1
                total_chunks += res["chunks"]
            elif res["status"] == "SKIPPED_UNCHANGED":
                skipped += 1

        return {
            "documents_scanned": len(targets),
            "newly_indexed": indexed,
            "skipped_unchanged": skipped,
            "chunks_added": total_chunks,
            "store_stats": self.store.stats(),
        }
