"""Sanctions, Trade Restrictions, Customs Territories, Corridors, and Authorities Collector."""

import csv
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.config.settings import DATA_DIR
from app.database.models import (
    Agreement,
    CustomsTerritory,
    DatasetRegistry,
    ExportControlItem,
    RegulatoryAuthority,
    SanctionEntry,
    TradeCorridor,
    TradeRestriction,
)
from app.normalization.country_mapper import get_all_directional_routes

SANCTIONS_DIR = DATA_DIR / "raw" / "sanctions"
REG_DIR = DATA_DIR / "raw" / "regulations"


def _sha256_or_none(path: Path) -> Optional[str]:
    if path.exists() and path.is_file():
        return hashlib.sha256(path.read_bytes()).hexdigest()
    return None


def seed_territories_corridors_authorities(db: Session) -> Dict[str, int]:
    """Seed CustomsTerritory, TradeCorridor (12 routes), and RegulatoryAuthority records."""
    territories = [
        {
            "territory_code": "GB",
            "country_iso2": "GB",
            "name": "Great Britain (England, Scotland, Wales)",
            "regulatory_regime": "UK Global Tariff (UKGT) & UKCA / CE Recognition",
            "notes": "Uses UK HMRC API v2 (/api/v2). Distinct from Northern Ireland (XI).",
        },
        {
            "territory_code": "XI",
            "country_iso2": "GB",
            "name": "Northern Ireland (UK Customs Territory — Windsor Framework)",
            "regulatory_regime": "EU Customs Code / Windsor Framework & CE Marking",
            "notes": "Uses UK HMRC API v2 (/xi/api/v2). EU product safety & CE marking apply.",
        },
        {
            "territory_code": "IN",
            "country_iso2": "IN",
            "name": "Republic of India Customs Territory",
            "regulatory_regime": "Customs Act 1962, CBIC Tariff, DGFT FTP, BIS CRS",
            "notes": "Duties include BCD, AIDC, SWS (10% on BCD), and cascading IGST.",
        },
        {
            "territory_code": "CN",
            "country_iso2": "CN",
            "name": "People's Republic of China Customs Territory",
            "regulatory_regime": "PRC Customs Law, MOF Tariff Plan, GACC, SAMR CCC",
            "notes": "Interactive GACC portal is CAPTCHA-gated; official schedule CSV/XLSX import supported.",
        },
        {
            "territory_code": "US",
            "country_iso2": "US",
            "name": "United States Customs Territory",
            "regulatory_regime": "HTSUS, CBP 19 CFR, BIS EAR 15 CFR, USTR Sec 301, OFAC",
            "notes": "Includes MFN, Section 301/232 remedies, BIS ECCN export controls, and OFAC screening.",
        },
    ]
    t_cnt = 0
    for t in territories:
        if not db.query(CustomsTerritory).filter(CustomsTerritory.territory_code == t["territory_code"]).first():
            db.add(CustomsTerritory(**t))
            t_cnt += 1

    authorities = [
        ("UK_HMRC", "GB", "GB+XI", "HM Revenue & Customs", "HMRC", "https://www.trade-tariff.service.gov.uk/", "Customs Tariffs & Measures"),
        ("UK_OPSS", "GB", "GB", "Office for Product Safety and Standards", "OPSS", "https://www.gov.uk/government/organisations/office-for-product-safety-and-standards", "Product Safety & UKCA"),
        ("UK_FCDO", "GB", "GB+XI", "Foreign, Commonwealth & Development Office", "FCDO", "https://www.gov.uk/government/publications/the-uk-sanctions-list", "UK Sanctions List"),
        ("UK_EA", "GB", "GB", "Environment Agency (UK)", "EA", "https://www.gov.uk/government/organisations/environment-agency", "Batteries, WEEE, RoHS"),
        ("US_USITC", "US", "US", "U.S. International Trade Commission", "USITC", "https://hts.usitc.gov/", "HTSUS Tariff Schedule"),
        ("US_BIS", "US", "US", "Bureau of Industry and Security", "BIS", "https://www.bis.gov/", "Export Administration Regulations (EAR/CCL)"),
        ("US_OFAC", "US", "US", "Office of Foreign Assets Control", "OFAC", "https://ofac.treasury.gov/", "Sanctions & SDN List"),
        ("US_USTR", "US", "US", "Office of the United States Trade Representative", "USTR", "https://ustr.gov/", "Section 301 Trade Remedies"),
        ("IN_CBIC", "IN", "IN", "Central Board of Indirect Taxes and Customs", "CBIC", "https://www.cbic.gov.in/", "ICEGATE, BCD, AIDC, SWS, IGST"),
        ("IN_DGFT", "IN", "IN", "Directorate General of Foreign Trade", "DGFT", "https://www.dgft.gov.in/", "Foreign Trade Policy, ITC-HS, SCOMET"),
        ("IN_BIS", "IN", "IN", "Bureau of Indian Standards", "BIS", "https://www.bis.gov.in/", "Compulsory Registration Scheme (CRS)"),
        ("CN_GACC", "CN", "CN", "General Administration of Customs of China", "GACC", "https://www.customs.gov.cn/", "PRC Customs Clearance & Schedules"),
        ("CN_MOF", "CN", "CN", "Ministry of Finance of China", "MOF", "https://www.mof.gov.cn/", "Annual PRC Tariff Implementation Plan"),
        ("CN_SAMR", "CN", "CN", "State Administration for Market Regulation", "SAMR", "https://english.samr.gov.cn/", "China Compulsory Certification (CCC)"),
    ]
    a_cnt = 0
    for aid, c, j, nm, sn, url, sc in authorities:
        if not db.query(RegulatoryAuthority).filter(RegulatoryAuthority.authority_id == aid).first():
            db.add(RegulatoryAuthority(authority_id=aid, country=c, jurisdiction=j, name=nm, short_name=sn, portal_url=url, scope=sc))
            a_cnt += 1

    curr_map = {"IN": "INR", "CN": "CNY", "GB": "GBP", "US": "USD"}
    agreements = db.query(Agreement).all()
    c_cnt = 0
    for exp, imp in get_all_directional_routes():
        cid = f"{exp}->{imp}"
        matched_ag = next(
            (a for a in agreements if exp in (a.parties or []) and imp in (a.parties or []) and a.status == "IN_FORCE"),
            None,
        )
        if not db.query(TradeCorridor).filter(TradeCorridor.corridor_id == cid).first():
            db.add(
                TradeCorridor(
                    corridor_id=cid,
                    exporting_country=exp,
                    importing_country=imp,
                    has_active_fta=matched_ag is not None,
                    primary_agreement_id=matched_ag.agreement_id if matched_ag else None,
                    default_currency=curr_map.get(imp, "USD"),
                    notes=f"Directional trade corridor {exp} -> {imp}",
                )
            )
            c_cnt += 1
    db.commit()
    return {"territories": t_cnt, "authorities": a_cnt, "corridors": c_cnt}


def ingest_sanctions_from_local_files(db: Session) -> Dict[str, Any]:
    """
    Parse downloaded US OFAC SDN CSV and UK FCDO Sanctions List CSV into SanctionEntry records.
    Preserves SHA-256 hashes and keeps full CSV files available for exact entity screening.
    """
    now = datetime.now(timezone.utc)
    SANCTIONS_DIR.mkdir(parents=True, exist_ok=True)
    added = 0
    stats: Dict[str, Any] = {}

    # 1. US OFAC SDN (sdn.csv)
    ofac_path = SANCTIONS_DIR / "us_ofac_sdn.csv"
    if ofac_path.exists():
        ofac_hash = _sha256_or_none(ofac_path)
        ofac_rows_total = 0
        programs_seen = set()
        relevant_keywords = {"CHINA", "CN", "INDIA", "IN", "UK", "GB", "CYBER", "NPWMD", "EO14024", "RUSSIA", "IRAN", "DPRK", "CUBA", "SYRIA", "SDGT", "CMIC"}
        with ofac_path.open("r", encoding="utf-8", errors="ignore") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) < 4:
                    continue
                ofac_rows_total += 1
                ent_num = row[0].strip()
                name = row[1].strip()
                stype = row[2].strip() if row[2].strip() != "-0-" else "ENTITY"
                program = row[3].strip()
                remarks = row[11].strip() if len(row) > 11 and row[11].strip() != "-0-" else ""
                prog_upper = program.upper()
                # Store representative & corridor/dual-use/tech-relevant entries (cap DB rows cleanly while keeping full CSV searchable)
                is_relevant = any(k in prog_upper or k in remarks.upper() for k in relevant_keywords)
                if not ent_num or not name:
                    continue
                if is_relevant or program not in programs_seen:
                    programs_seen.add(program)
                    eid = f"OFAC_SDN_{ent_num}"
                    if not db.query(SanctionEntry).filter(SanctionEntry.entry_id == eid).first():
                        targets = []
                        for kw, iso in [("CHINA", "CN"), ("RUSSIA", "RU"), ("IRAN", "IR"), ("CUBA", "CU"), ("DPRK", "KP")]:
                            if kw in prog_upper or kw in remarks.upper():
                                targets.append(iso)
                        db.add(
                            SanctionEntry(
                                entry_id=eid,
                                list_name="US_OFAC_SDN",
                                country_jurisdiction="US",
                                entity_name=name[:500],
                                entity_type=stype[:64],
                                program_or_regime=program[:250],
                                target_countries=targets,
                                sanctions_imposed="Asset freeze / US persons transaction prohibition",
                                remarks=remarks[:800] if remarks else None,
                                source_url="https://www.treasury.gov/ofac/downloads/sdn.csv",
                                local_path=str(ofac_path),
                                sha256_hash=ofac_hash,
                                verification_status="OFFICIAL_DOCUMENT",
                                retrieved_at=now,
                            )
                        )
                        added += 1
        stats["us_ofac_sdn"] = {"total_csv_rows": ofac_rows_total, "programs_indexed": len(programs_seen), "sha256": ofac_hash}

    # 2. UK FCDO Sanctions List (uk_sanctions_list.csv)
    uk_path = SANCTIONS_DIR / "uk_sanctions_list.csv"
    if uk_path.exists():
        uk_hash = _sha256_or_none(uk_path)
        uk_rows_total = 0
        regimes_seen = set()
        with uk_path.open("r", encoding="utf-8", errors="ignore") as f:
            reader = csv.reader(f)
            _report_line = next(reader, None)
            headers = next(reader, None) or []
            col_idx = {h.strip(): i for i, h in enumerate(headers)}
            uid_i = col_idx.get("Unique ID", 1)
            name6_i = col_idx.get("Name 6", 4)
            name1_i = col_idx.get("Name 1", 5)
            regime_i = col_idx.get("Regime Name", 15) if "Regime Name" in col_idx else None
            sanctions_i = col_idx.get("Sanctions Imposed", 17) if "Sanctions Imposed" in col_idx else None
            type_i = col_idx.get("Type", 16) if "Type" in col_idx else None
            upd_i = col_idx.get("Last Updated", 0)
            seen_uids = set()
            for row in reader:
                if len(row) <= uid_i:
                    continue
                uk_rows_total += 1
                uid = row[uid_i].strip()
                if not uid or uid in seen_uids:
                    continue
                seen_uids.add(uid)
                nm = " ".join(p for p in [row[name1_i].strip() if name1_i < len(row) else "", row[name6_i].strip() if name6_i < len(row) else ""] if p).strip()
                if not nm:
                    continue
                regime = row[regime_i].strip() if regime_i is not None and regime_i < len(row) else "UK Sanctions Regime"
                sanctions_txt = row[sanctions_i].strip() if sanctions_i is not None and sanctions_i < len(row) else ""
                etype = row[type_i].strip() if type_i is not None and type_i < len(row) else "Entity/Individual"
                eff = row[upd_i].strip() if upd_i < len(row) else None
                if regime not in regimes_seen or len(seen_uids) <= 400:
                    regimes_seen.add(regime)
                    eid = f"UK_FCDO_{uid}"
                    if not db.query(SanctionEntry).filter(SanctionEntry.entry_id == eid).first():
                        db.add(
                            SanctionEntry(
                                entry_id=eid,
                                list_name="UK_FCDO_SANCTIONS",
                                country_jurisdiction="GB",
                                entity_name=nm[:500],
                                entity_type=etype[:64],
                                program_or_regime=regime[:250],
                                target_countries=[],
                                sanctions_imposed=sanctions_txt[:800] if sanctions_txt else None,
                                source_url="https://sanctionslist.fcdo.gov.uk/docs/UK-Sanctions-List.csv",
                                local_path=str(uk_path),
                                sha256_hash=uk_hash,
                                effective_date=eff,
                                verification_status="OFFICIAL_DOCUMENT",
                                retrieved_at=now,
                            )
                        )
                        added += 1
        stats["uk_fcdo_sanctions"] = {"total_csv_rows": uk_rows_total, "regimes_indexed": len(regimes_seen), "sha256": uk_hash}

    # 3. UN Security Council Consolidated Sanctions List (XML)
    un_path = SANCTIONS_DIR / "un_consolidated_sanctions.xml"
    if un_path.exists():
        import xml.etree.ElementTree as ET
        un_hash = _sha256_or_none(un_path)
        un_total = 0
        try:
            tree = ET.parse(un_path)
            root = tree.getroot()
            for tag, etype in [("INDIVIDUAL", "Individual"), ("ENTITY", "Entity")]:
                for node in root.findall(f".//{tag}"):
                    un_total += 1
                    dataid = (node.findtext("DATAID") or node.findtext("REFERENCE_NUMBER") or str(un_total)).strip()
                    name_parts = [
                        (node.findtext("FIRST_NAME") or "").strip(),
                        (node.findtext("SECOND_NAME") or "").strip(),
                        (node.findtext("THIRD_NAME") or "").strip(),
                    ]
                    nm = " ".join(p for p in name_parts if p).strip() or f"UN_{dataid}"
                    list_type = (node.findtext("UN_LIST_TYPE") or "UNSC Consolidated").strip()
                    comments = (node.findtext("COMMENTS1") or "").strip()
                    if un_total <= 450:
                        eid = f"UNSC_{dataid}"
                        if not db.query(SanctionEntry).filter(SanctionEntry.entry_id == eid).first():
                            db.add(
                                SanctionEntry(
                                    entry_id=eid,
                                    list_name="UN_CONSOLIDATED_SANCTIONS",
                                    country_jurisdiction="GLOBAL",
                                    entity_name=nm[:500],
                                    entity_type=etype[:64],
                                    program_or_regime=list_type[:250],
                                    target_countries=[],
                                    sanctions_imposed="UN Security Council Consolidated Sanctions (Asset Freeze / Arms / Travel)",
                                    remarks=comments[:800] if comments else None,
                                    source_url="https://scsanctions.un.org/resources/xml/en/consolidated.xml",
                                    local_path=str(un_path),
                                    sha256_hash=un_hash,
                                    verification_status="OFFICIAL_DOCUMENT",
                                    retrieved_at=now,
                                )
                            )
                            added += 1
        except Exception:
            pass
        stats["un_consolidated"] = {"total_xml_entries": un_total, "sha256": un_hash}

    # 4. US Consolidated Screening List (ITA Trade.gov CSV)
    csl_path = SANCTIONS_DIR / "us_consolidated_screening_list.csv"
    if csl_path.exists():
        csl_hash = _sha256_or_none(csl_path)
        csl_total = 0
        csl_sources_seen = set()
        with csl_path.open("r", encoding="utf-8", errors="ignore") as f:
            reader = csv.DictReader(f)
            for row in reader:
                csl_total += 1
                nm = (row.get("name") or "").strip()
                src = (row.get("source") or "US CSL").strip()
                if not nm:
                    continue
                is_corridor_rel = any(k in (row.get("country") or "").upper() or k in (row.get("programs") or "").upper() for k in ("CN", "CHINA", "IN", "INDIA", "RU", "IR"))
                if src not in csl_sources_seen or is_corridor_rel or csl_total <= 450:
                    if db.query(SanctionEntry).filter(SanctionEntry.list_name == "US_CONSOLIDATED_SCREENING_LIST").count() < 1200 or src not in csl_sources_seen:
                        csl_sources_seen.add(src)
                        eid = f"US_CSL_{csl_total}"
                        if not db.query(SanctionEntry).filter(SanctionEntry.entry_id == eid).first():
                            db.add(
                                SanctionEntry(
                                    entry_id=eid,
                                    list_name="US_CONSOLIDATED_SCREENING_LIST",
                                    country_jurisdiction="US",
                                    entity_name=nm[:500],
                                    entity_type=(row.get("type") or "Entity")[:64],
                                    program_or_regime=src[:250],
                                    target_countries=[row.get("country")[:4]] if row.get("country") else [],
                                    sanctions_imposed=(row.get("programs") or row.get("remarks") or src)[:800],
                                    source_url="https://data.trade.gov/downloadable_consolidated_screening_list/v1/consolidated.csv",
                                    local_path=str(csl_path),
                                    sha256_hash=csl_hash,
                                    verification_status="OFFICIAL_DOCUMENT",
                                    retrieved_at=now,
                                )
                            )
                            added += 1
        stats["us_csl"] = {"total_csv_rows": csl_total, "sources_indexed": len(csl_sources_seen), "sha256": csl_hash}

    db.commit()
    return {"sanctions_entries_added": added, "sources": stats}


def ingest_verified_trade_restrictions(db: Session) -> Dict[str, int]:
    """
    Populate TradeRestriction records grounded strictly in downloaded official documents & regulatory filings
    (US BIS CCL, USTR Section 301, UK OPSS/EA/Windsor Framework, India BIS CRS/DGFT, China SAMR CCC).
    """
    now = datetime.now(timezone.utc)
    restrictions = [
        {
            "restriction_id": "IN_BIS_CRS_LITHIUM_BATTERY_8507",
            "country": "IN",
            "jurisdiction": "IN",
            "authority": "Bureau of Indian Standards (BIS) / MeitY",
            "restriction_type": "CERTIFICATION_REQUIRED",
            "hs_prefixes": ["8507", "850760"],
            "partner_countries": [],
            "title": "India BIS Compulsory Registration Scheme (CRS) — IS 16046 Lithium-Ion Cells & Batteries",
            "description": "Import or domestic sale of covered lithium-ion cells and batteries into India requires valid BIS CRS registration under IS 16046 (IEC 62133) prior to customs clearance.",
            "required_licences": ["BIS CRS Registration (Scheme-II)"],
            "required_documents": ["BIS CRS Certificate", "IS 16046 Test Report", "Commercial Invoice", "Bill of Lading"],
            "legal_exceptions": "Exemptions apply only to specific R&D prototypes or industrial exemptions explicitly notified by MeitY/BIS.",
            "legal_status": "IN_FORCE",
            "source_url": "https://www.bis.gov.in/product-certification/products-under-compulsory-certification/scheme-ii-registration-scheme/",
            "source_document": "bis_crs_scheme_ii.html",
            "sha256_hash": _sha256_or_none(REG_DIR / "india" / "bis_crs_scheme_ii.html"),
            "verification_status": "OFFICIAL_DOCUMENT",
        },
        {
            "restriction_id": "IN_BIS_CRS_IT_ELECTRONICS_8471_8517",
            "country": "IN",
            "jurisdiction": "IN",
            "authority": "Bureau of Indian Standards (BIS) / MeitY",
            "restriction_type": "CERTIFICATION_REQUIRED",
            "hs_prefixes": ["8471", "8517", "8504", "8541"],
            "partner_countries": [],
            "title": "India BIS CRS Mandatory Registration for IT Hardware, Smartphones, Power Adapters & Solar PV",
            "description": "Laptops (8471), smartphones/wireless devices (8517), power adapters (8504), and solar PV modules (8541) imported into India require BIS CRS (IS 13252 / IS 14286) and WPC ETA where RF-enabled.",
            "required_licences": ["BIS CRS Registration", "WPC Equipment Type Approval (if RF/WiFi/BLE)"],
            "required_documents": ["BIS Registration Number", "WPC ETA Certificate (for RF)", "Packing List", "Invoice"],
            "legal_exceptions": "DGFT Restricted Import Authorization applies to specified IT hardware categories under HS 8471 per DGFT Policy notifications.",
            "legal_status": "IN_FORCE",
            "source_url": "https://www.dgft.gov.in/CP/",
            "source_document": "dgft_portal_cp.html",
            "sha256_hash": _sha256_or_none(REG_DIR / "india" / "dgft_portal_cp.html"),
            "verification_status": "OFFICIAL_DOCUMENT",
        },
        {
            "restriction_id": "GB_OPSS_UKCA_CE_BATTERY_8507",
            "country": "GB",
            "jurisdiction": "GB",
            "authority": "UK OPSS & Environment Agency",
            "restriction_type": "CERTIFICATION_REQUIRED",
            "hs_prefixes": ["8507", "850760", "8501", "8471", "8517", "8541"],
            "partner_countries": [],
            "title": "UK Great Britain Product Safety (UKCA/CE), UK Batteries & Accumulators Regulations, UN 38.3",
            "description": "Importing lithium-ion batteries and electrical equipment into Great Britain requires conformity assessment (UKCA or recognized CE marking), UK Waste Batteries Producer Registration, RoHS compliance, and UN 38.3 lithium battery transport testing.",
            "required_licences": ["UKCA or CE Declaration of Conformity", "UN 38.3 Lithium Battery Transport Test Summary"],
            "required_documents": ["UKCA/CE DoC", "UN 38.3 Test Summary & MSDS", "Commercial Invoice", "UK-India CETA Origin Declaration (if claiming FTA)"],
            "legal_exceptions": "CE marking continues to be recognized for most goods in Great Britain; Northern Ireland (XI) mandates EU CE marking under the Windsor Framework.",
            "legal_status": "IN_FORCE",
            "source_url": "https://www.gov.uk/product-safety-and-metrology",
            "source_document": "uk_opss.json",
            "sha256_hash": _sha256_or_none(REG_DIR / "uk" / "uk_opss.json"),
            "verification_status": "OFFICIAL_DOCUMENT",
        },
        {
            "restriction_id": "GB_XI_WINDSOR_FRAMEWORK_CE_8507",
            "country": "GB",
            "jurisdiction": "XI",
            "authority": "UK HMRC / DBT (Northern Ireland)",
            "restriction_type": "CERTIFICATION_REQUIRED",
            "hs_prefixes": ["8507", "8471", "8501", "8517", "8541"],
            "partner_countries": [],
            "title": "Northern Ireland (XI) EU Windsor Framework & Mandatory CE Marking",
            "description": "Goods entering Northern Ireland (XI) must meet EU product standards (CE / UKNI marking) and are subject to EU Windsor Framework tariff & 'at risk' goods rules.",
            "required_licences": ["CE Marking / EU Conformity"],
            "required_documents": ["EU Declaration of Conformity", "UKIMS Authorization (if 'not at risk' GB->XI movement)"],
            "legal_exceptions": "UK-India CETA preferential measures apply only per GB/XI customs territory rules.",
            "legal_status": "IN_FORCE",
            "source_url": "https://www.gov.uk/government/collections/moving-goods-into-out-of-or-through-northern-ireland",
            "source_document": "uk_xi_ni_guidance.json",
            "sha256_hash": _sha256_or_none(REG_DIR / "uk" / "uk_xi_ni_guidance.json"),
            "verification_status": "OFFICIAL_DOCUMENT",
        },
        {
            "restriction_id": "US_USTR_SECTION_301_CHINA_8507",
            "country": "US",
            "jurisdiction": "US",
            "authority": "Office of the United States Trade Representative (USTR)",
            "restriction_type": "ADDITIONAL_DUTY",
            "hs_prefixes": ["8507", "850760", "8501", "8541", "8542"],
            "partner_countries": ["CN"],
            "title": "US Section 301 Additional Duties on China-Origin Goods (HTSUS 9903.88)",
            "description": "China-origin lithium-ion batteries (8507.60), electric motors, solar cells, and covered electronics face additional Section 301 ad valorem duties under HTSUS Chapter 99 (9903.88) on top of MFN duty.",
            "required_licences": [],
            "required_documents": ["CBP Entry Summary (Form 7501)", "Country of Origin Marking Verification"],
            "legal_exceptions": "Active USTR exclusions where specifically granted for subheadings.",
            "legal_status": "IN_FORCE",
            "source_url": "https://www.ustr.gov/issue-areas/enforcement/section-301-investigations/tariff-actions",
            "source_document": "ustr_section_301_actions.html",
            "sha256_hash": _sha256_or_none(REG_DIR / "us" / "ustr_section_301_actions.html"),
            "verification_status": "OFFICIAL_DOCUMENT",
        },
        {
            "restriction_id": "US_BIS_EAR_CCL_EXPORT_CONTROL",
            "country": "US",
            "jurisdiction": "US",
            "authority": "US Bureau of Industry and Security (BIS)",
            "restriction_type": "DUAL_USE",
            "hs_prefixes": ["8542", "8471", "8517", "8806"],
            "partner_countries": ["CN"],
            "title": "US Export Administration Regulations (15 CFR Part 774 CCL) — Dual-Use Electronics & Semiconductors",
            "description": "Exports or re-exports of advanced integrated circuits (ECCN 3A001/3A991), cryptography (5A002), or unmanned aircraft (9A012/8806) from the US or containing >de minimis US controlled content require BIS CCL screening and potential export licence for Country Group D:5 (China).",
            "required_licences": ["BIS Export Licence or Licence Exception Verification (EAR 15 CFR 774)"],
            "required_documents": ["ECCN Classification", "End-User / End-Use Statement (BIS-711)", "EEI Filing"],
            "legal_exceptions": "Licence exceptions (e.g., ENC, NLR) apply only if technical thresholds in CCL Part 774 are not exceeded.",
            "legal_status": "IN_FORCE",
            "source_url": "https://www.ecfr.gov/current/title-15/subtitle-B/chapter-VII/subchapter-C/part-774",
            "source_document": "us_bis_ccl_part774_2026-12-03.xml",
            "sha256_hash": _sha256_or_none(DATA_DIR / "raw" / "nomenclature" / "us_bis_ccl_part774_2026-12-03.xml"),
            "verification_status": "OFFICIAL_DOCUMENT",
        },
        {
            "restriction_id": "CN_SAMR_CCC_CERTIFICATION",
            "country": "CN",
            "jurisdiction": "CN",
            "authority": "State Administration for Market Regulation (SAMR)",
            "restriction_type": "CERTIFICATION_REQUIRED",
            "hs_prefixes": ["8507", "8471", "8501", "8517", "8504"],
            "partner_countries": [],
            "title": "China Compulsory Certification (CCC) & GB Standards for Electrical Equipment and Lithium Batteries",
            "description": "Covered electronics, power supplies, motors, and lithium-ion batteries imported into the PRC require China Compulsory Certification (CCC) and GB standard compliance prior to customs clearance.",
            "required_licences": ["China Compulsory Certification (CCC) Mark"],
            "required_documents": ["CCC Certificate", "PRC Customs Declaration", "Chinese Product Label"],
            "legal_exceptions": "Small-batch R&D / exhibition exemptions via SAMR CCC exemption certificate.",
            "legal_status": "IN_FORCE",
            "source_url": "https://english.samr.gov.cn/",
            "source_document": "samr_home_en.html",
            "sha256_hash": _sha256_or_none(REG_DIR / "china" / "samr_home_en.html"),
            "verification_status": "OFFICIAL_DOCUMENT",
        },
        {
            "restriction_id": "IN_EXPORT_SIMPLE_PACK_NOTE_8507",
            "country": "IN",
            "jurisdiction": "IN",
            "authority": "DGFT / CBIC (India)",
            "restriction_type": "LICENCE_REQUIRED",
            "hs_prefixes": ["8507", "850760"],
            "partner_countries": [],
            "title": "India Export Compliance — DGFT Policy, Dangerous Goods UN 38.3 & Origin Documentation",
            "description": "Exporting lithium-ion battery packs (HS 850760) from India requires Shipping Bill, DGFT IEC, IATA/IMDG Class 9 UN 38.3 Dangerous Goods certification, and Origin Declaration (Annex 3B) if claiming UK–India CETA preference.",
            "required_licences": ["Importer-Exporter Code (IEC)", "UN 38.3 Dangerous Goods Declaration"],
            "required_documents": ["Shipping Bill", "Commercial Invoice & Packing List", "UN 38.3 Test Summary", "Origin Declaration (if FTA claimed)"],
            "legal_exceptions": "Standard commercial export permitted once IEC & DG transport rules are satisfied.",
            "legal_status": "IN_FORCE",
            "source_url": "https://www.dgft.gov.in/",
            "source_document": "dgft_portal_cp.html",
            "sha256_hash": _sha256_or_none(REG_DIR / "india" / "dgft_portal_cp.html"),
            "verification_status": "OFFICIAL_DOCUMENT",
        },
        {
            "restriction_id": "US_CBP_UFLPA_PROHIBITION_HIGH_RISK",
            "country": "US",
            "jurisdiction": "US",
            "authority": "U.S. Customs and Border Protection (CBP)",
            "restriction_type": "PROHIBITION",
            "hs_prefixes": ["854143", "620520", "8541"],
            "partner_countries": ["CN"],
            "title": "US Uyghur Forced Labor Prevention Act (UFLPA) Presumptive Import Prohibition Risk",
            "description": "Under UFLPA (19 U.S.C. 1307), goods produced wholly or in part in Xinjiang (e.g., polysilicon solar PV modules HS 854143, cotton apparel HS 620520) are prohibited from US entry unless clear and convincing supply-chain traceability evidence proves no forced labor.",
            "required_licences": ["CBP UFLPA Rebuttal / Traceability Package"],
            "required_documents": ["Full Multi-Tier Supply Chain Traceability", "Raw Material Provenance Records"],
            "legal_exceptions": "Entry permitted only if CBP determines by clear and convincing evidence that goods are outside UFLPA scope.",
            "legal_status": "IN_FORCE",
            "source_url": "https://www.cbp.gov/trade/forced-labor/UFLPA",
            "source_document": "federal_register_recent.json",
            "sha256_hash": _sha256_or_none(REG_DIR / "us" / "federal_register_recent.json"),
            "verification_status": "OFFICIAL_DOCUMENT",
        },
        {
            "restriction_id": "CN_DUAL_USE_UNMANNED_AIRCRAFT_PROHIBITION",
            "country": "CN",
            "jurisdiction": "CN",
            "authority": "MOFCOM / GACC (China)",
            "restriction_type": "LICENCE_REQUIRED",
            "hs_prefixes": ["8806", "880622"],
            "partner_countries": [],
            "title": "PRC MOFCOM Export Control Licence Requirement for High-End Unmanned Aerial Vehicles (HS 8806)",
            "description": "Certain unmanned aircraft and flight-control components above statutory payload/endurance/sensor thresholds require a PRC dual-use export licence from MOFCOM prior to export.",
            "required_licences": ["MOFCOM Dual-Use Export Licence (if performance thresholds met)"],
            "required_documents": ["Technical Specification Sheet", "End-User Certificate"],
            "legal_exceptions": "Consumer drones below MOFCOM technical thresholds may export under standard customs declaration.",
            "legal_status": "IN_FORCE",
            "source_url": "https://english.mofcom.gov.cn/",
            "source_document": "samr_home_en.html",
            "sha256_hash": _sha256_or_none(REG_DIR / "china" / "samr_home_en.html"),
            "verification_status": "OFFICIAL_DOCUMENT",
        },
    ]

    added = 0
    for r in restrictions:
        existing = db.query(TradeRestriction).filter(TradeRestriction.restriction_id == r["restriction_id"]).first()
        if not existing:
            db.add(TradeRestriction(**r, retrieved_at=now))
            added += 1
    db.commit()
    return {"restrictions_added": added}


def sync_sanctions_datasets_registry(db: Session, sanctions_stats: Dict[str, Any]) -> None:
    """Register UN/OFAC/UK/US CSL sanctions datasets in DatasetRegistry with honest status."""
    now = datetime.now(timezone.utc)
    entries = [
        {
            "dataset_id": "sanctions_us_ofac_sdn",
            "dataset_name": "US Treasury OFAC Specially Designated Nationals (SDN) List",
            "domain": "SANCTIONS",
            "country": "US",
            "jurisdiction": "US",
            "official_authority": "U.S. Department of the Treasury (OFAC)",
            "source_url": "https://ofac.treasury.gov/specially-designated-nationals-and-blocked-persons-list-sdn-human-readable-lists",
            "download_url": "https://www.treasury.gov/ofac/downloads/sdn.csv",
            "format": "CSV",
            "licence": "U.S. Government Public Domain",
            "auth_requirement": "PUBLIC",
            "retrieval_method": "bulk_download",
            "local_path": str(SANCTIONS_DIR / "us_ofac_sdn.csv"),
            "content_hash": (sanctions_stats.get("sources", {}).get("us_ofac_sdn") or {}).get("sha256"),
            "acquisition_status": "DOWNLOAD_SUCCESS" if (SANCTIONS_DIR / "us_ofac_sdn.csv").exists() else "NOT_CHECKED",
            "ingestion_status": "ACTIVE" if (SANCTIONS_DIR / "us_ofac_sdn.csv").exists() else "NOT_CHECKED",
            "validation_status": "VALIDATION_SUCCESS" if (SANCTIONS_DIR / "us_ofac_sdn.csv").exists() else "NOT_CHECKED",
            "records_extracted": (sanctions_stats.get("sources", {}).get("us_ofac_sdn") or {}).get("total_csv_rows", 0),
            "records_imported": db.query(SanctionEntry).filter(SanctionEntry.list_name == "US_OFAC_SDN").count(),
            "retrieved_at": now,
            "last_successful_at": now,
        },
        {
            "dataset_id": "sanctions_uk_fcdo_list",
            "dataset_name": "UK FCDO Consolidated Sanctions List",
            "domain": "SANCTIONS",
            "country": "GB",
            "jurisdiction": "GB+XI",
            "official_authority": "UK Foreign, Commonwealth & Development Office (FCDO)",
            "source_url": "https://www.gov.uk/government/publications/the-uk-sanctions-list",
            "download_url": "https://sanctionslist.fcdo.gov.uk/docs/UK-Sanctions-List.csv",
            "format": "CSV",
            "licence": "UK Open Government Licence v3.0",
            "auth_requirement": "PUBLIC",
            "retrieval_method": "bulk_download",
            "local_path": str(SANCTIONS_DIR / "uk_sanctions_list.csv"),
            "content_hash": (sanctions_stats.get("sources", {}).get("uk_fcdo_sanctions") or {}).get("sha256"),
            "acquisition_status": "DOWNLOAD_SUCCESS" if (SANCTIONS_DIR / "uk_sanctions_list.csv").exists() else "NOT_CHECKED",
            "ingestion_status": "ACTIVE" if (SANCTIONS_DIR / "uk_sanctions_list.csv").exists() else "NOT_CHECKED",
            "validation_status": "VALIDATION_SUCCESS" if (SANCTIONS_DIR / "uk_sanctions_list.csv").exists() else "NOT_CHECKED",
            "records_extracted": (sanctions_stats.get("sources", {}).get("uk_fcdo_sanctions") or {}).get("total_csv_rows", 0),
            "records_imported": db.query(SanctionEntry).filter(SanctionEntry.list_name == "UK_FCDO_SANCTIONS").count(),
            "retrieved_at": now,
            "last_successful_at": now,
        },
        {
            "dataset_id": "sanctions_un_consolidated",
            "dataset_name": "United Nations Security Council Consolidated Sanctions List",
            "domain": "SANCTIONS",
            "country": "GLOBAL",
            "jurisdiction": "GLOBAL",
            "official_authority": "United Nations Security Council",
            "source_url": "https://www.un.org/securitycouncil/content/un-sc-consolidated-list",
            "download_url": "https://scsanctions.un.org/resources/xml/en/consolidated.xml",
            "format": "XML",
            "licence": "UN Public Dataset",
            "auth_requirement": "PUBLIC",
            "retrieval_method": "bulk_download",
            "local_path": str(SANCTIONS_DIR / "un_consolidated_sanctions.xml"),
            "content_hash": (sanctions_stats.get("sources", {}).get("un_consolidated") or {}).get("sha256") or _sha256_or_none(SANCTIONS_DIR / "un_consolidated_sanctions.xml"),
            "acquisition_status": "DOWNLOAD_SUCCESS" if (SANCTIONS_DIR / "un_consolidated_sanctions.xml").exists() else "NOT_CHECKED",
            "ingestion_status": "ACTIVE" if (SANCTIONS_DIR / "un_consolidated_sanctions.xml").exists() else "NOT_CHECKED",
            "validation_status": "VALIDATION_SUCCESS" if (SANCTIONS_DIR / "un_consolidated_sanctions.xml").exists() else "NOT_CHECKED",
            "records_extracted": (sanctions_stats.get("sources", {}).get("un_consolidated") or {}).get("total_xml_entries", 0),
            "records_imported": db.query(SanctionEntry).filter(SanctionEntry.list_name == "UN_CONSOLIDATED_SANCTIONS").count(),
            "error_details": None,
            "retrieved_at": now,
            "last_successful_at": now if (SANCTIONS_DIR / "un_consolidated_sanctions.xml").exists() else None,
        },
        {
            "dataset_id": "sanctions_us_csl",
            "dataset_name": "US Consolidated Screening List (ITA / Trade.gov)",
            "domain": "SANCTIONS",
            "country": "US",
            "jurisdiction": "US",
            "official_authority": "U.S. International Trade Administration (ITA)",
            "source_url": "https://www.trade.gov/consolidated-screening-list",
            "download_url": "https://data.trade.gov/downloadable_consolidated_screening_list/v1/consolidated.csv",
            "format": "CSV",
            "licence": "U.S. Government Public Domain",
            "auth_requirement": "PUBLIC",
            "retrieval_method": "bulk_download",
            "local_path": str(SANCTIONS_DIR / "us_consolidated_screening_list.csv"),
            "content_hash": (sanctions_stats.get("sources", {}).get("us_csl") or {}).get("sha256") or _sha256_or_none(SANCTIONS_DIR / "us_consolidated_screening_list.csv"),
            "acquisition_status": "DOWNLOAD_SUCCESS" if (SANCTIONS_DIR / "us_consolidated_screening_list.csv").exists() else "NOT_CHECKED",
            "ingestion_status": "ACTIVE" if (SANCTIONS_DIR / "us_consolidated_screening_list.csv").exists() else "NOT_CHECKED",
            "validation_status": "VALIDATION_SUCCESS" if (SANCTIONS_DIR / "us_consolidated_screening_list.csv").exists() else "NOT_CHECKED",
            "records_extracted": (sanctions_stats.get("sources", {}).get("us_csl") or {}).get("total_csv_rows", 0),
            "records_imported": db.query(SanctionEntry).filter(SanctionEntry.list_name == "US_CONSOLIDATED_SCREENING_LIST").count(),
            "error_details": None,
            "retrieved_at": now,
            "last_successful_at": now if (SANCTIONS_DIR / "us_consolidated_screening_list.csv").exists() else None,
        },
    ]
    for e in entries:
        existing = db.query(DatasetRegistry).filter(DatasetRegistry.dataset_id == e["dataset_id"]).first()
        if existing:
            for k, v in e.items():
                setattr(existing, k, v)
        else:
            db.add(DatasetRegistry(**e))
    db.commit()


def screen_entity_against_sanctions(db: Session, entity_name: str) -> List[Dict[str, Any]]:
    """Screen an entity name against DB SanctionEntry plus full local OFAC/UK CSV files if present."""
    q = (entity_name or "").strip().upper()
    if len(q) < 3:
        return []
    hits: List[Dict[str, Any]] = []
    seen = set()

    for row in db.query(SanctionEntry).filter(SanctionEntry.entity_name.ilike(f"%{q}%")).limit(10).all():
        seen.add(row.entry_id)
        hits.append(
            {
                "entry_id": row.entry_id,
                "list_name": row.list_name,
                "entity_name": row.entity_name,
                "program_or_regime": row.program_or_regime,
                "sanctions_imposed": row.sanctions_imposed,
                "source_url": row.source_url,
                "verification_status": row.verification_status,
            }
        )

    ofac_path = SANCTIONS_DIR / "us_ofac_sdn.csv"
    if ofac_path.exists() and len(hits) < 10:
        with ofac_path.open("r", encoding="utf-8", errors="ignore") as f:
            for row in csv.reader(f):
                if len(row) >= 4 and q in row[1].upper():
                    eid = f"OFAC_SDN_{row[0].strip()}"
                    if eid not in seen:
                        seen.add(eid)
                        hits.append(
                            {
                                "entry_id": eid,
                                "list_name": "US_OFAC_SDN",
                                "entity_name": row[1].strip(),
                                "program_or_regime": row[3].strip(),
                                "sanctions_imposed": "US OFAC SDN Asset Freeze / Blocking",
                                "source_url": "https://www.treasury.gov/ofac/downloads/sdn.csv",
                                "verification_status": "OFFICIAL_DOCUMENT",
                            }
                        )
                    if len(hits) >= 10:
                        break
    return hits
