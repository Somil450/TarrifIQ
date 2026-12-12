"""Enrich tradelens.db with full Annex 2A-a India MFN tariffs, UK HMRC GB/XI rates, and sample BOM CSVs."""

import csv
import hashlib
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.collectors.uk_hmrc import UKHMRCCollector
from app.config.settings import DATA_DIR
from app.database.models import BOM, BOMComponent, Product, TariffCommitment, TariffRecord
from app.database.repositories import upsert_tariff_record
from app.database.session import SessionLocal, init_db
from app.documents.agreement_parser import extract_commitments_from_annex2a_pdf
from app.documents.evidence_manager import AGREEMENTS_DIR
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph
from app.normalization.tariff_normalizer import normalize_tariff_record

SAMPLES_DIR = DATA_DIR / "samples"

EXTRA_SAMPLE_BOMS = [
    {
        "filename": "ev_battery_failing_bom.csv",
        "title": "EV Lithium-Ion Battery Pack (High Imported Cell Cost) [Sample CSV]",
        "hs_code": "850760",
        "category": "Energy Storage / EV",
        "ex_works_price": 85000.0,
        "currency": "INR",
        "rows": [
            ("Battery cells (Imported High Value)", "850760", "CN", "CN", "45000", "INR", "100", "cells", "Cell manufacturing", "NON_ORIGINATING", "Sample CN invoice (high value)"),
            ("Circuit board (BMS PCB)", "853400", "JP", "JP", "10000", "INR", "1", "unit", "PCB fabrication", "NON_ORIGINATING", "Sample JP datasheet"),
            ("Aluminum casing", "761699", "IN", "IN", "15000", "INR", "1", "unit", "Stamping & machining", "ORIGINATING", "Sample IN mill cert"),
            ("Module assembly & testing", "850760", "IN", "IN", "15000", "INR", "1", "pack", "Welding & BMS testing", "ORIGINATING", "Sample IN work order"),
        ],
    },
    {
        "filename": "laptop_bom.csv",
        "title": "Enterprise Laptop Computer (14-inch) [Sample CSV]",
        "hs_code": "847130",
        "category": "IT Hardware",
        "ex_works_price": 60000.0,
        "currency": "INR",
        "rows": [
            ("Processor / SoC Module", "854231", "TW", "TW", "18000", "INR", "1", "unit", "Semiconductor fab", "NON_ORIGINATING", "Sample TW wafer/IC invoice"),
            ("LCD Display Panel", "852411", "CN", "CN", "8000", "INR", "1", "unit", "Display module lamination", "NON_ORIGINATING", "Sample CN panel invoice"),
            ("Lithium-ion Battery & Power Board", "850760", "IN", "IN", "9000", "INR", "1", "unit", "Domestic battery assembly", "ORIGINATING", "Sample IN supplier declaration"),
            ("Magnesium Chassis, Motherboard SMT & Final Assembly", "847130", "IN", "IN", "25000", "INR", "1", "unit", "SMT, chassis CNC & BIOS test", "ORIGINATING", "Sample IN production record"),
        ],
    },
    {
        "filename": "solar_pv_module_bom.csv",
        "title": "Monocrystalline Solar PV Module (550W) [Sample CSV]",
        "hs_code": "854143",
        "category": "Clean Energy / Solar",
        "ex_works_price": 18000.0,
        "currency": "INR",
        "rows": [
            ("Silicon Photovoltaic Cells", "854142", "CN", "CN", "7500", "INR", "144", "cells", "Wafer slicing & cell diffusion", "NON_ORIGINATING", "Sample CN cell invoice"),
            ("Tempered Solar Glass & EVA Encapsulant", "700719", "IN", "IN", "4500", "INR", "1", "set", "Glass tempering & extrusion", "ORIGINATING", "Sample IN supplier invoice"),
            ("Anodized Aluminum Frame & Junction Box", "761090", "IN", "IN", "3200", "INR", "1", "set", "Extrusion & molding", "ORIGINATING", "Sample IN mill cert"),
            ("String Tabbing, Lamination & EL Testing", "854143", "IN", "IN", "2800", "INR", "1", "panel", "Automated lamination & flash test", "ORIGINATING", "Sample IN factory log"),
        ],
    },
    {
        "filename": "smartphone_bom.csv",
        "title": "5G Smartphone Handset [Sample CSV]",
        "hs_code": "851713",
        "category": "Telecom / Consumer Electronics",
        "ex_works_price": 25000.0,
        "currency": "INR",
        "rows": [
            ("5G RF SoC & Memory Package", "854231", "CN", "CN", "7500", "INR", "1", "unit", "IC packaging", "NON_ORIGINATING", "Sample CN semiconductor invoice"),
            ("AMOLED Display Assembly", "852412", "KR", "KR", "4500", "INR", "1", "unit", "OLED panel fab", "NON_ORIGINATING", "Sample KR invoice"),
            ("Li-ion Pouch Battery & Camera Module", "850760", "IN", "IN", "4500", "INR", "1", "set", "Cell pack & lens assembly", "ORIGINATING", "Sample IN supplier declaration"),
            ("Mainboard SMT, Enclosure & Final Test", "851713", "IN", "IN", "8500", "INR", "1", "unit", "SMT, RF calibration & assembly", "ORIGINATING", "Sample IN work order"),
        ],
    },
    {
        "filename": "ac_motor_bom.csv",
        "title": "Industrial Multi-Phase AC Motor (7.5 kW) [Sample CSV]",
        "hs_code": "850152",
        "category": "Industrial Machinery",
        "ex_works_price": 42000.0,
        "currency": "INR",
        "rows": [
            ("Electrical Steel Laminations", "722511", "CN", "CN", "12000", "INR", "25", "kg", "CRGO steel slitting", "NON_ORIGINATING", "Sample CN steel mill invoice"),
            ("Precision Bearings", "848210", "DE", "DE", "4500", "INR", "2", "pcs", "Bearing grinding", "NON_ORIGINATING", "Sample DE supplier invoice"),
            ("Enameled Copper Stator Windings", "854411", "IN", "IN", "11500", "INR", "1", "set", "Copper drawing & coil winding", "ORIGINATING", "Sample IN supplier declaration"),
            ("Cast Iron Frame, Rotor Assembly & Load Test", "850152", "IN", "IN", "14000", "INR", "1", "unit", "Casting, machining & balancing", "ORIGINATING", "Sample IN work order"),
        ],
    },
    {
        "filename": "cotton_shirt_bom.csv",
        "title": "Men's Woven Cotton Dress Shirt [Sample CSV]",
        "hs_code": "620520",
        "category": "Apparel & Textiles",
        "ex_works_price": 1200.0,
        "currency": "INR",
        "rows": [
            ("Woven 100% Cotton Poplin Fabric", "520821", "IN", "IN", "520", "INR", "1.8", "m", "Spinning, weaving & dyeing", "ORIGINATING", "Sample IN textile mill cert"),
            ("Interlining & Buttons", "960621", "CN", "CN", "120", "INR", "10", "pcs", "Molding", "NON_ORIGINATING", "Sample CN trim invoice"),
            ("Cutting, Stitching & Finishing", "620520", "IN", "IN", "560", "INR", "1", "unit", "Apparel cutting & sewing", "ORIGINATING", "Sample IN garment factory log"),
        ],
    },
    {
        "filename": "electronic_components_bom.csv",
        "title": "Embedded Microcontroller & Power IC Module [Sample CSV]",
        "hs_code": "854239",
        "category": "Electronic Components",
        "ex_works_price": 4500.0,
        "currency": "INR",
        "rows": [
            ("CMOS Microcontroller Die", "854231", "CN", "CN", "1900", "INR", "1", "unit", "Wafer fabrication", "NON_ORIGINATING", "Sample CN fab invoice"),
            ("MLCC Capacitors & Resistors", "853224", "CN", "CN", "700", "INR", "20", "pcs", "Ceramic firing", "NON_ORIGINATING", "Sample CN passive invoice"),
            ("Multi-Layer FR4 PCB & Assembly", "853400", "IN", "IN", "1900", "INR", "1", "unit", "PCB etching & SMT", "ORIGINATING", "Sample IN EMS work order"),
        ],
    },
]


def main() -> None:
    init_db()
    db = SessionLocal()
    try:
        # 1. Clean up duplicate eval BOMs from prior test runs
        from app.database.models import ComplianceAnalysis
        dup_boms = db.query(BOM).filter(BOM.verification_status == "ILLUSTRATIVE_DEMO").all()
        if dup_boms:
            dup_ids = [b.bom_id for b in dup_boms]
            db.query(ComplianceAnalysis).filter(ComplianceAnalysis.bom_id.in_(dup_ids)).update({"bom_id": None}, synchronize_session=False)
            for b in dup_boms:
                db.delete(b)
            db.commit()
            print(f"Cleaned {len(dup_boms)} duplicate eval BOMs.")

        # 2. Write & ingest all 7 sample BOM CSVs cleanly
        SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
        boms_added = 0
        for spec in EXTRA_SAMPLE_BOMS:
            csv_path = SAMPLES_DIR / spec["filename"]
            with csv_path.open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["component_name", "hs_code", "supplier_country", "country_of_origin", "component_cost", "currency", "quantity", "unit", "manufacturing_process", "origin_status", "evidence_reference"])
                w.writerows(spec["rows"])

            if not db.query(BOM).filter(BOM.product_name == spec["title"]).first():
                pid = str(uuid.uuid4())
                db.add(
                    Product(
                        product_id=pid,
                        product_name=spec["title"],
                        product_description=f"Sample BOM loaded from backend/data/samples/{spec['filename']}.",
                        hs_code=spec["hs_code"],
                        category=spec["category"],
                        source_dataset=f"samples:{spec['filename']}",
                        verification_status="ILLUSTRATIVE_SAMPLE_CSV",
                    )
                )
                db.flush()
                bom = BOM(
                    product_id=pid,
                    product_name=spec["title"],
                    product_description=f"Illustrative sample BOM ({spec['category']}) for compliance & optimization evaluation.",
                    hs_code=spec["hs_code"],
                    final_product_value=spec["ex_works_price"],
                    ex_works_price=spec["ex_works_price"],
                    fob_value=spec["ex_works_price"],
                    currency=spec["currency"],
                    source_dataset=f"samples:{spec['filename']}",
                    verification_status="ILLUSTRATIVE_SAMPLE_CSV",
                    data_quality_tag="ILLUSTRATIVE_SAMPLE",
                    is_sample=True,
                )
                db.add(bom)
                db.flush()
                for r in spec["rows"]:
                    db.add(
                        BOMComponent(
                            bom_id=bom.bom_id,
                            component_name=r[0],
                            hs_code=r[1],
                            supplier_country=r[2],
                            country_of_origin=r[3],
                            component_cost=float(r[4]),
                            currency=r[5],
                            quantity=float(r[6]),
                            unit=r[7],
                            manufacturing_process=r[8],
                            origin_status=r[9],
                            evidence_reference=r[10],
                            verification_status="ILLUSTRATIVE_SAMPLE_CSV",
                        )
                    )
                db.commit()
                boms_added += 1
        print("Sample BOM CSVs added:", boms_added)

        # 3. Parse full UK-India CETA Annex 2A-a (India 1,401p) & 2A-b (UK 26p)
        existing_cmt = {
            (c.importing_country, c.hs_code)
            for c in db.query(TariffCommitment).filter(TariffCommitment.agreement_id == "UK_INDIA_CETA").all()
        }
        existing_in_mfn = {
            t.hs_code
            for t in db.query(TariffRecord).filter(TariffRecord.importing_country == "IN", TariffRecord.is_current == True).all()
        }
        cmt_added = 0
        in_tariffs_added = 0
        now = datetime.now(timezone.utc)
        for pdf_name in ["uk_india_ceta_annex2a_b_uk.pdf", "uk_india_ceta_annex2a_a_india.pdf"]:
            p = AGREEMENTS_DIR / pdf_name
            if not p.exists():
                continue
            rows = extract_commitments_from_annex2a_pdf(p)
            print(f"Parsed {len(rows)} rows from {pdf_name}")
            for cm in rows:
                if (cm["importing_country"], cm["hs_code"]) not in existing_cmt:
                    existing_cmt.add((cm["importing_country"], cm["hs_code"]))
                    db.add(TariffCommitment(**cm))
                    cmt_added += 1

                # Also populate official India MFN TariffRecord from India's official Annex 2A-a Base Rate column
                if cm["importing_country"] == "IN" and cm["hs_code"] not in existing_in_mfn and cm.get("base_rate") is not None:
                    existing_in_mfn.add(cm["hs_code"])
                    norm = normalize_tariff_record(
                        {
                            "importing_country": "IN",
                            "jurisdiction": "IN",
                            "exporting_country": None,
                            "hs_code": cm["hs_code"],
                            "product_description": cm["product_description"],
                            "duty_type": "MFN_DUTY",
                            "duty_scope": "IMPORT",
                            "tariff_basis": "APPLIED",
                            "mfn_rate_raw": cm.get("base_rate_text"),
                            "effective_from": "2026-07-15",
                            "retrieved_at": now,
                            "source_id": "uk_india_ceta_docs",
                            "source_organization": "Government of India / UK DBT (Annex 2A-a)",
                            "source_name": "UK-India CETA Appendix 2A-a Schedule of India",
                            "source_url": "https://www.gov.uk/government/publications/uk-india-ceta-annex-2a-schedules-of-tariff-commitments-for-goods",
                            "source_document": pdf_name,
                            "retrieval_method": "pdf_extraction",
                            "verification_status": "OFFICIAL_DOCUMENT",
                        }
                    )
                    db.add(TariffRecord(**norm, is_current=True))
                    in_tariffs_added += 1
            db.commit()
        print(f"Added {cmt_added} TariffCommitments and {in_tariffs_added} India MFN TariffRecords from official Annex 2A.")

        # 4. Fetch missing UK HMRC GB & XI tariffs live for key HS codes
        for hs in ["854239", "854143", "847130", "851713", "880622"]:
            for jur in ["GB", "XI"]:
                try:
                    res = UKHMRCCollector(jurisdiction=jur).collect_tariff(hs, exporting_country="IN")
                    if res.success and res.records:
                        for raw in res.records:
                            upsert_tariff_record(db, normalize_tariff_record(raw))
                except Exception as exc:
                    print(f"HMRC {jur} {hs} warning: {exc}")

        print("Rebuilding Knowledge Graph...")
        print("KG:", rebuild_knowledge_graph(db))
    finally:
        db.close()


if __name__ == "__main__":
    main()
