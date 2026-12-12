"""Builds and synchronizes the TradeLens Knowledge Graph using Section 6 classes & relationships."""

from typing import Dict
from sqlalchemy.orm import Session

from app.database.models import (
    Agreement,
    AssessmentEvidence,
    BOM,
    ComplianceAnalysis,
    CustomsNotification,
    CustomsTerritory,
    LegalDocument,
    OriginCertificate,
    OriginRule,
    Product,
    RegulatoryAuthority,
    SanctionEntry,
    TariffRecord,
    TradeCorridor,
    TradeDecisionRecord,
    TradeRestriction,
)
from app.knowledge_graph.neo4j_client import KnowledgeGraphClient, graph_client
from app.normalization.country_mapper import CORE_COUNTRIES, EXTRA_COUNTRIES, get_all_directional_routes
from app.ontology.tradelens_ontology import export_ontology_artifacts


def rebuild_knowledge_graph(db: Session, client: KnowledgeGraphClient = graph_client) -> Dict[str, int]:
    """
    Populate Knowledge Graph with Section 6 nodes & relationships:
    Product, BOM, Component, Supplier, Country, ManufacturingProcess, HSCode,
    TradeAgreement, RulesOfOrigin, TariffRate, CustomsNotification, LegalDocument, ComplianceAssessment.
    """
    client.is_neo4j_connected()
    client.clear_graph()

    # 1. Countries & 12 Directional Corridors
    for iso2, meta in CORE_COUNTRIES.items():
        client.upsert_node(
            f"country:{iso2}",
            "Country",
            {"name": meta["name"], "iso2": iso2, "authority": meta["customs_authority"]},
        )
    for iso2, cname in EXTRA_COUNTRIES.items():
        if len(iso2) == 2:
            client.upsert_node(f"country:{iso2}", "Country", {"name": cname, "iso2": iso2})

    for exp, imp in get_all_directional_routes():
        client.upsert_edge(f"country:{exp}", f"country:{imp}", "EXPORTS_TO", {"route": f"{exp}->{imp}"})

    # 2. TradeAgreements, Parties, RulesOfOrigin, LegalDocuments
    for ag in db.query(Agreement).all():
        fta_id = f"fta:{ag.agreement_id}"
        client.upsert_node(
            fta_id,
            "TradeAgreement",
            {
                "name": ag.name,
                "short_name": ag.short_name,
                "agreement_type": ag.agreement_type,
                "status": ag.status,
                "entry_into_force": ag.entry_into_force_date,
            },
        )
        for p in ag.parties or []:
            client.upsert_edge(f"country:{p}", fta_id, "PARTY_TO")

    for doc in db.query(LegalDocument).all():
        doc_id = f"doc:{doc.doc_id}"
        client.upsert_node(doc_id, "LegalDocument", {"title": doc.title, "url": doc.source_url, "type": doc.doc_type})

    # 2b. Focused OriginRules (keep HUMAN_VERIFIED, rules matching BOM/active HS prefixes, and APTA Rule 3a fallback)
    all_boms = db.query(BOM).all()
    bom_hs_prefixes = {b.hs_code[:4] for b in all_boms if b.hs_code} | {b.hs_code[:2] for b in all_boms if b.hs_code}
    bom_hs_full = {b.hs_code for b in all_boms if b.hs_code} | {"850760", "854143", "854239", "847130", "851713", "850152", "620520"}
    active_hs_4 = {h[:4] for h in bom_hs_full} | {a.hs_code[:4] for a in db.query(ComplianceAnalysis).all() if a.hs_code}
    rules = db.query(OriginRule).all()
    for r in rules:
        pref = (r.hs_code_prefix or "").strip()
        if not (
            r.verification_status == "HUMAN_VERIFIED"
            or pref == "ALL"
            or pref[:4] in active_hs_4
            or pref in bom_hs_prefixes
        ):
            continue
        rule_id = f"rule:{r.rule_id}"
        client.upsert_node(
            rule_id,
            "RulesOfOrigin",
            {
                "rule_id": r.rule_id,
                "hs_prefix": pref,
                "rule_type": r.rule_type,
                "rvc_threshold": r.rvc_threshold,
                "tariff_shift_level": r.tariff_shift_level,
                "legal_text": (r.legal_text or "")[:180],
                "verification_status": r.verification_status,
            },
        )
        client.upsert_edge(f"fta:{r.agreement_id}", rule_id, "CONTAINS")

        hs_id = f"hs:{pref}"
        client.upsert_node(hs_id, "HSCode", {"code": pref, "description": (r.hs_scope_description or f"HS {pref}")[:140]})
        client.upsert_edge(rule_id, hs_id, "APPLIES_TO")
        # Also link matching active 6-digit HSCodes directly so 1-hop HS queries discover applicable OriginRules
        for full_hs in bom_hs_full:
            if pref == "ALL" or full_hs.startswith(pref):
                f_hs_id = f"hs:{full_hs}"
                client.upsert_node(f_hs_id, "HSCode", {"code": full_hs})
                client.upsert_edge(rule_id, f_hs_id, "APPLIES_TO")

        doc_id = f"doc:{r.source_document}"
        client.upsert_node(doc_id, "LegalDocument", {"title": r.source_document, "url": r.source_url})
        client.upsert_edge(doc_id, rule_id, "SUPPORTS", {"page": r.page_number, "article": r.article_reference})

    # 3. TariffRates & CustomsNotifications (keep all active-HS tariffs + up to 25 sample rows per country so all Products/Corridors fit cleanly)
    per_country_general_cnt: Dict[str, int] = {}
    for t in db.query(TariffRecord).filter(TariffRecord.is_current == True).all():  # noqa: E712
        hs4 = (t.hs_code or "")[:4]
        if hs4 not in active_hs_4:
            cnt = per_country_general_cnt.get(t.importing_country, 0)
            if cnt >= 25:
                continue
            per_country_general_cnt[t.importing_country] = cnt + 1
        hs_id = f"hs:{t.hs_code}"
        client.upsert_node(hs_id, "HSCode", {"code": t.hs_code, "description": (t.product_description or f"HS {t.hs_code}")[:160]})
        tariff_id = f"tariff:{t.record_id}"
        client.upsert_node(
            tariff_id,
            "TariffRate",
            {
                "importing_country": t.importing_country,
                "exporting_country": t.exporting_country or "ALL",
                "duty_type": t.duty_type,
                "duty_scope": t.duty_scope,
                "mfn_rate": t.mfn_rate,
                "mfn_rate_text": t.mfn_rate_text,
                "preferential_rate": t.preferential_rate,
                "verification_status": t.verification_status,
            },
        )
        client.upsert_edge(tariff_id, hs_id, "APPLIES_TO")
        client.upsert_edge(tariff_id, f"country:{t.importing_country}", "APPLIES_TO")
        if t.agreement_id:
            client.upsert_edge(tariff_id, f"fta:{t.agreement_id}", "GOVERNED_BY")

    for notif in db.query(CustomsNotification).all():
        nid = f"notif:{notif.id}"
        client.upsert_node(nid, "CustomsNotification", {"number": notif.notification_number, "title": notif.title[:160]})

    # 4. Products -> BOM -> Components -> Suppliers / Countries / Processes / HSCodes
    for prod in db.query(Product).all():
        client.upsert_node(
            f"product:{prod.product_id}",
            "Product",
            {"name": prod.product_name, "hs_code": prod.hs_code, "category": prod.category, "source": prod.source_dataset},
        )
        hs_id = f"hs:{prod.hs_code}"
        client.upsert_node(hs_id, "HSCode", {"code": prod.hs_code, "description": prod.product_name})
        client.upsert_edge(f"product:{prod.product_id}", hs_id, "CLASSIFIED_UNDER")

    for bom in db.query(BOM).all():
        prod_node_id = f"product:{bom.product_id or bom.bom_id}"
        if bom.product_id is None:
            client.upsert_node(
                prod_node_id,
                "Product",
                {"name": bom.product_name, "hs_code": bom.hs_code, "is_sample": bom.is_sample},
            )
            hs_id = f"hs:{bom.hs_code}"
            client.upsert_node(hs_id, "HSCode", {"code": bom.hs_code, "description": bom.product_name})
            client.upsert_edge(prod_node_id, hs_id, "CLASSIFIED_UNDER")

        bom_node_id = f"bom:{bom.bom_id}"
        client.upsert_node(
            bom_node_id,
            "BOM",
            {"name": bom.product_name, "hs_code": bom.hs_code, "currency": bom.currency, "value": bom.ex_works_price or bom.final_product_value},
        )
        client.upsert_edge(prod_node_id, bom_node_id, "HAS_BOM")

        for comp in bom.components:
            comp_id = f"component:{bom.bom_id}:{comp.id}"
            client.upsert_node(
                comp_id,
                "Component",
                {
                    "name": comp.component_name,
                    "hs_code": comp.hs_code,
                    "origin_status": comp.origin_status,
                    "cost": comp.component_cost,
                    "mass_g": comp.component_mass,
                    "currency": comp.currency,
                },
            )
            client.upsert_edge(bom_node_id, comp_id, "CONTAINS", {"qty": comp.quantity, "cost": comp.component_cost})

            if comp.hs_code:
                chs_id = f"hs:{comp.hs_code}"
                client.upsert_node(chs_id, "HSCode", {"code": comp.hs_code, "description": comp.component_name})
                client.upsert_edge(comp_id, chs_id, "CLASSIFIED_UNDER")

            if comp.supplier_name or comp.supplier_country:
                sup_label = comp.supplier_name or f"Supplier ({comp.supplier_country})"
                sup_id = f"supplier:{sup_label}:{comp.id}"
                client.upsert_node(sup_id, "Supplier", {"name": sup_label, "country": comp.supplier_country})
                client.upsert_edge(comp_id, sup_id, "SUPPLIED_BY")

            if comp.country_of_origin:
                client.upsert_node(
                    f"country:{comp.country_of_origin}",
                    "Country",
                    {"name": EXTRA_COUNTRIES.get(comp.country_of_origin, comp.country_of_origin), "iso2": comp.country_of_origin},
                )
                client.upsert_edge(comp_id, f"country:{comp.country_of_origin}", "ORIGINATES_IN")

            if comp.manufacturing_process:
                proc_id = f"process:{comp.id}"
                client.upsert_node(proc_id, "ManufacturingProcess", {"name": comp.manufacturing_process})
                client.upsert_edge(comp_id, proc_id, "UNDERGOES")

        # Support nested BOM parent_component_id hierarchy
        comp_by_cid = {comp.component_id: f"component:{bom.bom_id}:{comp.id}" for comp in bom.components}
        for comp in bom.components:
            if comp.parent_component_id and comp.parent_component_id in comp_by_cid:
                client.upsert_edge(comp_by_cid[comp.parent_component_id], f"component:{bom.bom_id}:{comp.id}", "CONTAINS")

    # 5. ComplianceAssessments & OriginEvidence
    for a in db.query(ComplianceAnalysis).all():
        ca_id = f"assessment:{a.analysis_id}"
        client.upsert_node(
            ca_id,
            "ComplianceAssessment",
            {"outcome": a.outcome, "route": f"{a.exporting_country}->{a.importing_country}", "hs_code": a.hs_code},
        )
        if a.bom_id:
            bom_rec = db.query(BOM).filter(BOM.bom_id == a.bom_id).first()
            target_prod = f"product:{bom_rec.product_id or bom_rec.bom_id}" if bom_rec else f"product:{a.bom_id}"
            client.upsert_edge(ca_id, target_prod, "EVALUATES")
        if a.rule_applied_id:
            client.upsert_edge(ca_id, f"rule:{a.rule_applied_id}", "APPLIES_RULE")

    for ev in db.query(AssessmentEvidence).limit(200).all():
        ev_id = f"evidence:{ev.id}"
        client.upsert_node(
            ev_id,
            "OriginEvidence",
            {
                "evidence_type": ev.evidence_type,
                "summary": ev.summary[:200],
                "source_table": ev.source_table,
                "citation_url": ev.citation_url,
            },
        )
        client.upsert_edge(f"assessment:{ev.analysis_id}", ev_id, "HAS_EVIDENCE")
        client.upsert_edge(ev_id, f"assessment:{ev.analysis_id}", "SUPPORTS")

    # 6. Extended Ontology: CustomsTerritories, TradeCorridors, RegulatoryAuthorities
    for auth in db.query(RegulatoryAuthority).all():
        client.upsert_node(
            f"auth:{auth.authority_id}",
            "RegulatoryAuthority",
            {
                "authority_id": auth.authority_id,
                "short_name": auth.short_name,
                "name": auth.name,
                "country": auth.country,
                "portal_url": auth.portal_url,
            },
        )

    for terr in db.query(CustomsTerritory).all():
        tid = f"territory:{terr.territory_code}"
        client.upsert_node(
            tid,
            "CustomsTerritory",
            {
                "territory_code": terr.territory_code,
                "name": terr.name,
                "country_iso2": terr.country_iso2,
                "regulatory_regime": terr.regulatory_regime,
            },
        )
        auth_id = {"GB": "auth:UK_HMRC", "XI": "auth:UK_HMRC", "IN": "auth:IN_CBIC", "CN": "auth:CN_GACC", "US": "auth:US_USITC"}.get(terr.territory_code)
        if auth_id:
            client.upsert_edge(tid, auth_id, "GOVERNED_BY")

    for corr in db.query(TradeCorridor).all():
        cid = f"corridor:{corr.corridor_id}"
        client.upsert_node(
            cid,
            "TradeCorridor",
            {
                "corridor_id": corr.corridor_id,
                "exporting_country": corr.exporting_country,
                "importing_country": corr.importing_country,
                "has_active_fta": corr.has_active_fta,
                "primary_agreement_id": corr.primary_agreement_id,
            },
        )
        if corr.primary_agreement_id:
            client.upsert_edge(cid, f"fta:{corr.primary_agreement_id}", "GOVERNED_BY")

    # 7. Extended Ontology: TradeRestrictions, ProhibitedProducts, Licences, Sanctions, Certificates, LegalClauses, AdditionalDuties
    for rest in db.query(TradeRestriction).all():
        is_prohib = rest.restriction_type == "PROHIBITION"
        node_label = "ProhibitedProduct" if is_prohib else "TradeRestriction"
        rid = f"restriction:{rest.restriction_id}"
        client.upsert_node(
            rid,
            node_label,
            {
                "restriction_id": rest.restriction_id,
                "restriction_type": rest.restriction_type,
                "title": rest.title[:200],
                "country": rest.country,
                "jurisdiction": rest.jurisdiction,
                "legal_status": rest.legal_status,
                "source_url": rest.source_url,
                "hs_prefixes": ",".join(rest.hs_prefixes or []),
            },
        )
        if rest.country and not is_prohib:
            client.upsert_edge(rid, f"country:{rest.country}", "APPLIES_TO")
        # Connect matching TradeCorridors & active Products directly to Restrictions / Prohibitions
        partners = {p.upper() for p in (rest.partner_countries or [])}
        for corr in db.query(TradeCorridor).all():
            if corr.importing_country == rest.country or corr.exporting_country == rest.country:
                other = corr.exporting_country if corr.importing_country == rest.country else corr.importing_country
                if not partners or other in partners:
                    client.upsert_edge(
                        f"corridor:{corr.corridor_id}",
                        rid,
                        "PROHIBITED_BY" if is_prohib else "RESTRICTED_BY",
                    )
        for hsp in rest.hs_prefixes or []:
            hs_id = f"hs:{hsp}"
            client.upsert_node(hs_id, "HSCode", {"code": hsp})
            if not is_prohib:
                client.upsert_edge(rid, hs_id, "APPLIES_TO")
            else:
                client.upsert_edge(rid, hs_id, "APPLIES_TO")
            client.upsert_edge(hs_id, rid, "PROHIBITED_BY" if is_prohib else "RESTRICTED_BY")
            # Connect matching Products directly
            for bom_item in all_boms:
                if (bom_item.hs_code or "").startswith(hsp):
                    pnode_id = f"product:{bom_item.product_id or bom_item.bom_id}"
                    if pnode_id in client._local_graph.get("nodes", {}):
                        client.upsert_edge(pnode_id, rid, "PROHIBITED_BY" if is_prohib else "RESTRICTED_BY")

        for lic_name in rest.required_licences or []:
            is_exp = "EXPORT" in lic_name.upper() or rest.restriction_type == "DUAL_USE"
            lic_lbl = "ExportLicence" if is_exp else "ImportLicence"
            lid = f"licence:{rest.country}:{abs(hash(lic_name)) % 1000000}"
            client.upsert_node(lid, lic_lbl, {"licence_name": lic_name, "authority": rest.authority, "country": rest.country})
            client.upsert_edge(rid, lid, "REQUIRES_LICENCE")
            for hsp in rest.hs_prefixes or []:
                client.upsert_edge(f"hs:{hsp}", lid, "REQUIRES_LICENCE")

        if rest.restriction_type == "ADDITIONAL_DUTY":
            ad_id = f"add_duty:{rest.restriction_id}"
            client.upsert_node(ad_id, "AdditionalDuty", {"duty_name": rest.title[:160], "country": rest.country, "legal_basis": rest.source_url})
            for hsp in rest.hs_prefixes or []:
                client.upsert_edge(f"hs:{hsp}", ad_id, "SUBJECT_TO_ADDITIONAL_DUTY")
                for full_hs in bom_hs_full:
                    if full_hs.startswith(hsp):
                        client.upsert_edge(f"hs:{full_hs}", ad_id, "SUBJECT_TO_ADDITIONAL_DUTY")
            for corr in db.query(TradeCorridor).all():
                if corr.importing_country == rest.country and (not partners or corr.exporting_country in partners):
                    client.upsert_edge(f"corridor:{corr.corridor_id}", ad_id, "SUBJECT_TO_ADDITIONAL_DUTY")

    # Standard Additional Duties for India & UK
    for ad_id, dname, ccode, rtxt in [
        ("add_duty:IN_SWS_10", "India Social Welfare Surcharge (10% of BCD)", "IN", "10% on BCD"),
        ("add_duty:IN_IGST_18", "India IGST (cascading on Customs Value + BCD + SWS + AIDC)", "IN", "18% IGST (typical electronics/batteries)"),
        ("add_duty:GB_VAT_20", "UK Import VAT (standard rate)", "GB", "20%"),
    ]:
        client.upsert_node(ad_id, "AdditionalDuty", {"duty_name": dname, "country": ccode, "rate_text": rtxt})
        for corr in db.query(TradeCorridor).filter(TradeCorridor.importing_country == ccode).all():
            client.upsert_edge(f"corridor:{corr.corridor_id}", ad_id, "SUBJECT_TO_ADDITIONAL_DUTY")
        for full_hs in bom_hs_full:
            client.upsert_edge(f"hs:{full_hs}", ad_id, "SUBJECT_TO_ADDITIONAL_DUTY")

    for s in db.query(SanctionEntry).limit(120).all():
        sid = f"sanction:{s.entry_id}"
        client.upsert_node(
            sid,
            "Sanction",
            {
                "entry_id": s.entry_id,
                "list_name": s.list_name,
                "entity_name": s.entity_name[:180],
                "program_or_regime": s.program_or_regime,
                "source_url": s.source_url,
            },
        )
        for tc in s.target_countries or []:
            if len(tc) == 2:
                client.upsert_node(f"country:{tc}", "Country", {"iso2": tc, "name": EXTRA_COUNTRIES.get(tc, tc)})
                client.upsert_edge(f"country:{tc}", sid, "SUBJECT_TO_SANCTION")

    for cert in db.query(OriginCertificate).all():
        cid = f"cert:{cert.cert_id}"
        client.upsert_node(
            cid,
            "CertificateOfOrigin",
            {
                "cert_id": cert.cert_id,
                "document_name": cert.document_name,
                "country": cert.country,
                "certificate_type": cert.certificate_type,
                "issue_date": cert.issue_date,
            },
        )
        if cert.bom_id:
            client.upsert_edge(f"bom:{cert.bom_id}", cid, "HAS_EVIDENCE")

    # Key CETA LegalClauses & exceptions
    ceta_clauses = [
        ("clause:CETA_ART_3_5", "Article 3.5", "Qualifying Value Content (QVC / RVC Build-Down 40% EXW / 45% FOB / Build-Up 35%)", 5),
        ("clause:CETA_ART_3_7_SIMPLE_ASSEMBLY", "Article 3.7(1)(n)", "Insufficient Working or Processing — simple assembly of parts does not confer originating status.", 8),
        ("clause:CETA_ART_3_8_CUMULATION", "Article 3.8", "Bilateral Cumulation between UK and India.", 9),
        ("clause:CETA_ART_3_9_DE_MINIMIS", "Article 3.9(1)(c)", "12.5% ex-works value de minimis tolerance for non-originating materials.", 10),
    ]
    for cl_id, art_ref, cl_txt, pg in ceta_clauses:
        client.upsert_node(cl_id, "LegalClause", {"clause_id": cl_id, "article_reference": art_ref, "legal_text": cl_txt, "page_number": pg})
        if db.query(OriginRule).filter(OriginRule.agreement_id == "UK_INDIA_CETA").first():
            for vr_id in [
                "UK_INDIA_CETA_PSR_8507_VERIFIED",
                "UK_INDIA_CETA_PSR_8471_VERIFIED",
                "UK_INDIA_CETA_PSR_8501_VERIFIED",
                "UK_INDIA_CETA_PSR_62_VERIFIED",
                "UK_INDIA_CETA_PSR_854143_VERIFIED",
                "UK_INDIA_CETA_PSR_8517_VERIFIED",
            ]:
                if f"rule:{vr_id}" in client._local_graph.get("nodes", {}):
                    client.upsert_edge(f"rule:{vr_id}", cl_id, "HAS_LEGAL_EXCEPTION")

    for td in db.query(TradeDecisionRecord).order_by(TradeDecisionRecord.created_at.desc()).limit(30).all():
        td_id = f"decision:{td.decision_id}"
        client.upsert_node(
            td_id,
            "TradeDecision",
            {
                "decision_id": td.decision_id,
                "final_trade_decision": td.final_trade_decision,
                "trade_permissibility_status": td.trade_permissibility_status,
                "fta_qualification_status": td.fta_qualification_status,
            },
        )

    export_ontology_artifacts()
    client.flush()
    summary = client.get_full_graph(limit_nodes=25000)
    return {"nodes": summary["node_count"], "edges": summary["edge_count"]}
