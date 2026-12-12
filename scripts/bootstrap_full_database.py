"""Complete idempotent database seeding & local dataset ingestion script for TarrifIQ."""

import csv
import hashlib
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

import pymupdf

from app.collectors.bom_dataset_connector import BOMDatasetConnector
from app.collectors.regulatory_connector import RegulatoryConnector
from app.collectors.sanctions_collector import (
    ingest_sanctions_from_local_files,
    ingest_verified_trade_restrictions,
    seed_territories_corridors_authorities,
    sync_sanctions_datasets_registry,
)
from app.collectors.wco_classification_connector import WCOClassificationConnector
from app.collectors.wto_agreement_connector import ITCRulesOfOriginConnector, WTOAgreementConnector
from app.config.settings import DATA_DIR
from app.database.models import BOM, BOMComponent, LegalDocument, Product
from app.database.session import SessionLocal, init_db
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph
from app.services.acquisition_manager import TradeLensDataAcquisitionManager
from app.services.currency_service import refresh_fx_rates

# Reuse core seed helpers
sys.path.insert(0, str(ROOT_DIR / "scripts"))
from seed_database import seed_countries, seed_live_tariffs, seed_sources, seed_uk_india_ceta_rules


def ingest_ev_battery_sample_csv(db) -> bool:
    csv_path = DATA_DIR / "samples" / "ev_battery_bom.csv"
    if not csv_path.exists():
        return False
    title = "EV Lithium-Ion Battery Pack (48V/100Ah) [Sample CSV]"
    if db.query(BOM).filter(BOM.product_name == title).first():
        return False

    rows = []
    with csv_path.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.append(row)
    if not rows:
        return False

    pid = str(uuid.uuid4())
    db.add(
        Product(
            product_id=pid,
            product_name=title,
            product_description="Illustrative EV lithium-ion battery pack BOM from backend/data/samples/ev_battery_bom.csv.",
            hs_code="850760",
            category="Energy Storage / EV",
            source_dataset="samples:ev_battery_bom.csv",
            verification_status="ILLUSTRATIVE_SAMPLE_CSV",
        )
    )
    db.flush()
    bom = BOM(
        product_id=pid,
        product_name=title,
        product_description="EV battery pack assembled in India with CN cells & JP BMS PCB (85,000 INR EXW).",
        hs_code="850760",
        final_product_value=85000.0,
        ex_works_price=85000.0,
        fob_value=85000.0,
        currency="INR",
        source_dataset="samples:ev_battery_bom.csv",
        verification_status="ILLUSTRATIVE_SAMPLE_CSV",
        data_quality_tag="ILLUSTRATIVE_SAMPLE",
        is_sample=True,
        notes="Loaded from backend/data/samples/ev_battery_bom.csv for deterministic CETA & corridor compliance evaluation.",
    )
    db.add(bom)
    db.flush()
    for row in rows:
        db.add(
            BOMComponent(
                bom_id=bom.bom_id,
                component_name=row["component_name"],
                hs_code=row.get("hs_code") or None,
                supplier_country=row.get("supplier_country") or None,
                country_of_origin=row.get("country_of_origin") or None,
                component_cost=float(row["component_cost"]) if row.get("component_cost") else None,
                currency=row.get("currency") or "INR",
                quantity=float(row.get("quantity") or 1.0),
                unit=row.get("unit") or "unit",
                manufacturing_process=row.get("manufacturing_process") or None,
                origin_status=row.get("origin_status") or "UNKNOWN",
                evidence_reference=row.get("evidence_reference") or None,
                verification_status="ILLUSTRATIVE_SAMPLE_CSV",
            )
        )
    db.commit()
    return True


def register_all_local_legal_documents(db) -> int:
    """Ensure every PDF/HTML official document on disk is registered in LegalDocument with SHA-256."""
    added = 0
    now = datetime.now(timezone.utc)
    ceta_dir = DATA_DIR / "agreements" / "india_uk_ceta"
    apta_dir = DATA_DIR / "agreements" / "apta"

    for folder, agreement_id, base_url in [
        (ceta_dir, "UK_INDIA_CETA", "https://www.gov.uk/government/collections/comprehensive-economic-and-trade-agreement-between-the-united-kingdom-and-india"),
        (apta_dir, "APTA_PSA", "https://www.unescap.org/apta"),
    ]:
        if not folder.exists():
            continue
        for p in sorted(folder.iterdir()):
            if not p.is_file() or p.suffix.lower() not in {".pdf", ".html"}:
                continue
            doc_id = p.stem[:60]
            if db.query(LegalDocument).filter((LegalDocument.doc_id == doc_id) | (LegalDocument.local_path == str(p))).first():
                continue
            page_cnt = None
            if p.suffix.lower() == ".pdf":
                try:
                    d = pymupdf.open(str(p))
                    page_cnt = len(d)
                    d.close()
                except Exception:
                    pass
            sha = hashlib.sha256(p.read_bytes()).hexdigest()
            dtype = "ANNEX_PSR" if ("annex3a" in p.name.lower() or "roo" in p.name.lower()) else (
                "TARIFF_SCHEDULE" if ("annex2a" in p.name.lower() or "concession" in p.name.lower()) else "FTA_TEXT"
            )
            db.add(
                LegalDocument(
                    doc_id=doc_id,
                    title=p.stem.replace("_", " ").replace("-", " "),
                    doc_type=dtype,
                    country_or_agreement=agreement_id,
                    source_url=base_url,
                    local_path=str(p),
                    sha256_hash=sha,
                    page_count=page_cnt,
                    retrieved_at=now,
                    verification_status="OFFICIAL_DOCUMENT",
                )
            )
            added += 1
    db.commit()
    return added


def main() -> None:
    init_db()
    db = SessionLocal()
    try:
        print("1. Seeding countries, sources, and HS versions...")
        seed_countries(db)
        seed_sources(db)
        wco = WCOClassificationConnector()
        wco.ensure_hs_versions(db)

        print("2. Refreshing FX rates...")
        try:
            print("FX:", refresh_fx_rates(db))
        except Exception as exc:
            print("FX warning:", exc)

        print("3. Ingesting WTO RTAs, UK-India CETA, and APTA...")
        print("WTO:", WTOAgreementConnector().ingest_agreements(db))
        seed_uk_india_ceta_rules(db)
        print("APTA:", ITCRulesOfOriginConnector().ingest_apta_rules(db))

        print("4. Ingesting BOM datasets (HF, Figshare, TRANSIENCE, PCB-BOM-LIBRARY, EV Sample CSV)...")
        bom_conn = BOMDatasetConnector()
        print("HF:", bom_conn.ingest_hf_component_catalog(db))
        print("Figshare:", bom_conn.ingest_figshare_disassembly_boms(db))
        print("TRANSIENCE:", bom_conn.ingest_transience_database(db))
        print("PCB:", bom_conn.ingest_pcb_bom_library(db))
        print("EV Sample CSV:", ingest_ev_battery_sample_csv(db))

        print("5. Ingesting cached WCO correlations, USITC HTS, BIS CCL, and Schedule B...")
        mgr = TradeLensDataAcquisitionManager()
        mgr.ensure_registry_initialized(db)
        for ds_id in ["wco_hs_2022_2028_correlations", "usitc_htsus_full", "us_bis_ccl_part774", "us_census_schedule_b_2026"]:
            try:
                res = mgr.run_dataset(db, ds_id)
                print(f"Dataset {ds_id}: {res.get('acquisition_status')} imported={res.get('records_imported')}")
            except Exception as exc:
                print(f"Dataset {ds_id} warning: {exc}")

        print("6. Seeding territories, corridors, authorities, sanctions & verified restrictions...")
        print("Territories/Corridors/Authorities:", seed_territories_corridors_authorities(db))
        s_stats = ingest_sanctions_from_local_files(db)
        print("Sanctions:", s_stats)
        print("Restrictions:", ingest_verified_trade_restrictions(db))
        sync_sanctions_datasets_registry(db, s_stats)

        print("7. Ingesting 4-country regulations (cached/live) & live UK/US tariffs...")
        for ds_id in ["reg_uk_govuk_dbt", "reg_us_ecfr_federal_register", "reg_in_bis_dgft_bee", "reg_cn_samr_gacc_mofcom"]:
            try:
                res = mgr.run_dataset(db, ds_id)
                print(f"Reg {ds_id}: {res.get('acquisition_status')} imported={res.get('records_imported')}")
            except Exception as exc:
                print(f"Reg {ds_id} warning: {exc}")

        seed_live_tariffs(db)
        print("LegalDocuments registered:", register_all_local_legal_documents(db))

        print("8. Rebuilding Knowledge Graph...")
        kg_summary = rebuild_knowledge_graph(db)
        print("Knowledge Graph:", kg_summary)
        mgr.export_manifest_json(db)
    finally:
        db.close()


if __name__ == "__main__":
    main()
