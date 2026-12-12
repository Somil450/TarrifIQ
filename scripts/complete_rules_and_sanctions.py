"""Download live UNSC/US CSL sanctions, complete APTA Rule 3(a) & Sectoral RoO, fill CETA Chapters 01-07, rebuild KG & fine-tune JSONL."""

import hashlib
import re
import sys
import urllib.request
from pathlib import Path

import pdfplumber
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from app.collectors.sanctions_collector import (
    SANCTIONS_DIR,
    ingest_sanctions_from_local_files,
    sync_sanctions_datasets_registry,
)
from app.database.models import Agreement, OriginRule
from app.database.session import SessionLocal
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph


def download_if_needed(url: str, dest: Path) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 10000:
        return True
    req = urllib.request.Request(url, headers={"User-Agent": "TarrifIQ/2.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    dest.write_bytes(data)
    return True


def fix_apta_rules(db) -> int:
    # 1. Update general Rule 3(a) prefix from "01" -> "ALL"
    gen = db.query(OriginRule).filter(OriginRule.rule_id == "APTA_ANNEX2_RULE3_PDF").first()
    if gen:
        gen.hs_code_prefix = "ALL"
        gen.rule_type = "RVC"
        gen.rule_logic = "SINGLE"
        gen.rvc_threshold = 55.0
        gen.rvc_method = "MAX_NOM"
        gen.verification_status = "OFFICIAL_DOCUMENT"
        gen.legal_text = (
            "APTA Annex II Rule 3(a): Products worked on or processed in a Participating State where "
            "the total value of non-originating or undetermined materials used does not exceed 55% of "
            "the FOB value (MaxNOM <= 55%, equivalent to >= 45% regional value content) qualify for "
            "APTA preferential concessions (subject to final manufacture in the exporting Participating State)."
        )

    # 2. Remove old line-fragmented APTA_SEC_* rows and parse official table cleanly with pdfplumber
    deleted = (
        db.query(OriginRule)
        .filter(OriginRule.agreement_id == "APTA_PSA", OriginRule.rule_id.like("APTA_SEC_%"))
        .delete(synchronize_session=False)
    )
    db.flush()

    pdf_path = ROOT / "backend" / "data" / "agreements" / "apta" / "3-4-Sectoral-RoO-Transposed-to-WCO-HS-2017.pdf"
    sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()

    # Exact footnote-cleaned mappings from Annex II.A table
    added = 0
    with pdfplumber.open(str(pdf_path)) as pdf:
        for pi, page in enumerate(pdf.pages, start=1):
            for tbl in page.extract_tables():
                for row in tbl:
                    cells = [c.strip().replace("\n", " ") for c in row if c and c.strip()]
                    if len(cells) < 3:
                        continue
                    col_hs, col_desc, col_crit = cells[0], cells[1], cells[2]
                    if "HS Heading" in col_hs:
                        continue
                    # Extract comma-separated codes; strip trailing superscript footnote digits beyond 4 digits
                    raw_tokens = [t.strip() for t in col_hs.split(",") if t.strip()]
                    headings = []
                    for tok in raw_tokens:
                        digits = "".join(ch for ch in tok if ch.isdigit())
                        if len(digits) >= 4:
                            headings.append(digits[:4])
                    headings = list(dict.fromkeys(headings))
                    is_ex = "except" in col_crit.lower()
                    for h in headings:
                        rid = f"APTA_SEC_{h}_HS2017"
                        if db.query(OriginRule).filter(OriginRule.rule_id == rid).first():
                            continue
                        db.add(
                            OriginRule(
                                rule_id=rid,
                                agreement_id="APTA_PSA",
                                hs_code_prefix=h,
                                hs_scope_description=col_desc[:250],
                                rule_type="CTH",
                                rule_logic="SINGLE",
                                tariff_shift_level="CTH",
                                legal_text=(
                                    f"APTA Annex II.A Sectoral RoO (HS {h} — {col_desc}): {col_crit}. "
                                    "(Note 2: If column 3 CTH is not met, Rule 3(a) MaxNOM <= 55% FOB applies sequentially.)"
                                ),
                                exceptions_and_tolerances=col_crit if is_ex else "Sequential fallback to Rule 3(a) MaxNOM <= 55% FOB per Annex II.A Note 2.",
                                source_document="3-4-Sectoral-RoO-Transposed-to-WCO-HS-2017.pdf",
                                source_url="https://www.unescap.org/apta",
                                page_number=pi,
                                verification_status="OFFICIAL_DOCUMENT",
                            )
                        )
                        added += 1
    db.commit()
    print(f"APTA cleanup: removed {deleted} fragmented rules, added {added} clean Sectoral headings + ALL Rule 3(a).")
    return added


def fill_ceta_chapters(db) -> int:
    pdf_path = ROOT / "backend" / "data" / "agreements" / "india_uk_ceta" / "uk_india_ceta_annex3a_product_specific_rules_of_origin.pdf"
    added = 0
    with pdfplumber.open(str(pdf_path)) as pdf:
        for pi, page in enumerate(pdf.pages, start=1):
            for tbl in page.extract_tables():
                for row in tbl:
                    cells = [c.strip().replace("\n", " ") for c in row if c and c.strip()]
                    if len(cells) < 3:
                        continue
                    col_hs, col_desc, col_crit = cells[0], cells[1], cells[-1]
                    m = re.match(r"^(?:Ex\s+)?Chapter\s+(\d{1,2})$", col_hs, flags=re.IGNORECASE)
                    if not m:
                        continue
                    chap = f"{int(m.group(1)):02d}"
                    existing = (
                        db.query(OriginRule)
                        .filter(OriginRule.agreement_id == "UK_INDIA_CETA", OriginRule.hs_code_prefix == chap)
                        .first()
                    )
                    if existing:
                        continue
                    rid = f"CETA_CH_{chap}_P{pi}"
                    crit_up = col_crit.upper()
                    rtype = "WO" if crit_up == "WO" or crit_up.startswith("WO ") else ("CC" if "CC" in crit_up else "CTH")
                    if "VA" in crit_up or "MAXNOM" in crit_up or "QVC" in crit_up or "%" in crit_up:
                        rtype = "COMPOUND"
                    db.add(
                        OriginRule(
                            rule_id=rid,
                            agreement_id="UK_INDIA_CETA",
                            hs_code_prefix=chap,
                            hs_scope_description=f"Chapter {chap}: {col_desc}"[:250],
                            rule_type=rtype,
                            rule_logic="OR" if " or " in col_crit.lower() else "SINGLE",
                            tariff_shift_level="CC" if "CC" in crit_up else ("CTH" if "CTH" in crit_up else None),
                            legal_text=f"Chapter {chap} ({col_desc}): {col_crit}",
                            source_document="uk_india_ceta_annex3a_product_specific_rules_of_origin.pdf",
                            source_url="https://www.gov.uk/government/publications/uk-india-free-trade-agreement-annexes",
                            page_number=pi,
                            verification_status="OFFICIAL_DOCUMENT",
                        )
                    )
                    added += 1
    db.commit()
    print(f"UK-India CETA Chapter-level rules added: {added}")
    return added


def main():
    print("1. Downloading official UNSC Consolidated XML & US Consolidated Screening List CSV...")
    download_if_needed("https://scsanctions.un.org/resources/xml/en/consolidated.xml", SANCTIONS_DIR / "un_consolidated_sanctions.xml")
    download_if_needed("https://data.trade.gov/downloadable_consolidated_screening_list/v1/consolidated.csv", SANCTIONS_DIR / "us_consolidated_screening_list.csv")
    if not (SANCTIONS_DIR / "us_ofac_sdn.csv").exists():
        try:
            download_if_needed("https://www.treasury.gov/ofac/downloads/sdn.csv", SANCTIONS_DIR / "us_ofac_sdn.csv")
        except Exception as e:
            print("OFAC fetch skipped:", e)

    db = SessionLocal()
    try:
        print("2. Ingesting sanctions & clearing coverage gaps in DatasetRegistry...")
        s_stats = ingest_sanctions_from_local_files(db)
        sync_sanctions_datasets_registry(db, s_stats)
        print("Sanctions ingest:", s_stats.get("sanctions_entries_added"), "entries added")

        print("3. Fixing APTA Rule 3(a) & Sectoral RoO + CETA Chapters 01-97...")
        fix_apta_rules(db)
        fill_ceta_chapters(db)

        print("4. Rebuilding Knowledge Graph...")
        kg = rebuild_knowledge_graph(db)
        print("KG rebuilt:", kg)
    finally:
        db.close()


if __name__ == "__main__":
    main()
