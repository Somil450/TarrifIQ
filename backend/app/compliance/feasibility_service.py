"""Complete Trade Feasibility, Permissibility Separation, and Decision Matrix Engine (Section 13 & 17)."""

from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.collectors.sanctions_collector import screen_entity_against_sanctions
from app.compliance.duty_calculator import calculate_landed_cost
from app.compliance.eligibility_service import run_compliance_analysis
from app.compliance.sourcing_optimizer import analyze_alternative_sourcing
from app.database.models import (
    Agreement,
    BOM,
    ComplianceAnalysis,
    DatasetRegistry,
    ExportControlItem,
    OriginRule,
    RegulatoryRequirement,
    TradeDecisionRecord,
    TradeRestriction,
)
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph
from app.knowledge_graph.graph_queries import build_focused_trade_subgraph, reconstruct_evidence_paths
from app.normalization.country_mapper import normalize_country_code, normalize_jurisdiction
from app.normalization.hs_normalizer import try_normalize_hs_code


def assess_trade_permissibility(
    db: Session,
    importing_country: str,
    exporting_country: str,
    hs_code: str,
    import_jurisdiction: Optional[str] = None,
    entity_names: Optional[List[str]] = None,
    intended_use: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Separate legal trade permissibility (prohibitions, sanctions, export controls, licences, certifications)
    from FTA tariff preference eligibility. Never claims unrestricted permission if coverage gaps exist.
    """
    imp = normalize_country_code(importing_country) or importing_country.upper()
    exp = normalize_country_code(exporting_country) or exporting_country.upper()
    jur = (normalize_jurisdiction(import_jurisdiction) if import_jurisdiction else None) or imp
    hs_digits = "".join(ch for ch in (hs_code or "") if ch.isdigit())

    checked_regulations: List[Dict[str, Any]] = []
    prohibitions: List[Dict[str, Any]] = []
    restrictions: List[Dict[str, Any]] = []
    required_licences: List[Dict[str, Any]] = []
    required_documents: List[Dict[str, Any]] = []
    sanction_hits: List[Dict[str, Any]] = []
    coverage_gaps: List[str] = []

    # 1. Check DatasetRegistry for regulatory/sanctions/tariff coverage gaps on exp/imp
    for ds in db.query(DatasetRegistry).all():
        if ds.country in {imp, exp, "GLOBAL"} and ds.domain in {"TARIFFS", "REGULATORY", "SANCTIONS"}:
            if ds.acquisition_status in {"BLOCKED_OR_RESTRICTED", "DOWNLOAD_FAILED"} or ds.ingestion_status == "COVERAGE_GAP":
                coverage_gaps.append(
                    f"{ds.dataset_name} ({ds.country}): {ds.error_details or ds.acquisition_status}"
                )

    # 2. Screen TradeRestriction records for importing and exporting jurisdictions
    all_rest = db.query(TradeRestriction).filter(TradeRestriction.legal_status == "IN_FORCE").all()
    for r in all_rest:
        rc = (r.country or "").upper()
        rjur = (r.jurisdiction or rc).upper()
        if rc not in {imp, exp}:
            continue
        if rc == imp and imp == "GB" and rjur not in {jur, "GB+XI"}:
            continue
        partners = [p.upper() for p in (r.partner_countries or [])]
        if partners:
            other_party = exp if rc == imp else imp
            if other_party not in partners:
                continue
        prefixes = [str(p).strip() for p in (r.hs_prefixes or [])]
        if prefixes and not any(hs_digits.startswith(p) for p in prefixes):
            continue

        item = {
            "restriction_id": r.restriction_id,
            "country": r.country,
            "jurisdiction": r.jurisdiction,
            "authority": r.authority,
            "restriction_type": r.restriction_type,
            "title": r.title,
            "description": r.description,
            "legal_exceptions": r.legal_exceptions,
            "source_url": r.source_url,
            "source_document": r.source_document,
            "verification_status": r.verification_status,
        }
        checked_regulations.append(item)
        if r.restriction_type == "PROHIBITION":
            prohibitions.append(item)
        elif r.restriction_type in {"LICENCE_REQUIRED", "DUAL_USE", "CERTIFICATION_REQUIRED"}:
            restrictions.append(item)
            for lic in r.required_licences or []:
                required_licences.append({"licence": lic, "authority": r.authority, "country": r.country, "source_url": r.source_url})
        else:
            restrictions.append(item)

        for doc in r.required_documents or []:
            required_documents.append({"document": doc, "authority": r.authority, "country": r.country})

    # 3. Check RegulatoryRequirement records
    for rr in db.query(RegulatoryRequirement).filter(RegulatoryRequirement.country.in_([imp, exp])).all():
        rjur = (rr.jurisdiction or rr.country).upper()
        if rr.country == "GB" and imp == "GB" and rjur not in {jur, "GB+XI"}:
            continue
        refs = [str(x) for x in (rr.hs_references or [])]
        if not refs or any(hs_digits.startswith(p) for p in refs):
            checked_regulations.append(
                {
                    "restriction_id": rr.regulation_id,
                    "country": rr.country,
                    "jurisdiction": rr.jurisdiction,
                    "authority": rr.authority,
                    "restriction_type": "REGULATORY_STANDARD",
                    "title": rr.title,
                    "description": rr.technical_requirements,
                    "source_url": rr.source_url,
                    "verification_status": rr.verification_status,
                }
            )

    # 4. Check US BIS CCL Export Controls if US is exporter or re-export checked
    if exp == "US" and hs_digits[:4] in {"8542", "8471", "8517", "8806"}:
        eccns = (
            db.query(ExportControlItem)
            .filter(ExportControlItem.country_code == "US", ExportControlItem.control_type == "CCL_ECCN")
            .limit(5)
            .all()
        )
        for ec in eccns:
            checked_regulations.append(
                {
                    "restriction_id": f"ECCN_{ec.code}",
                    "country": "US",
                    "authority": "BIS",
                    "restriction_type": "DUAL_USE_SCREENING",
                    "title": f"ECCN {ec.code}: {ec.title}",
                    "source_url": ec.source_url,
                    "verification_status": ec.verification_status,
                }
            )

    # 5. Entity sanctions screening if entity names supplied
    for ename in entity_names or []:
        sanction_hits.extend(screen_entity_against_sanctions(db, ename))

    # Determine Permissibility Status
    if not hs_digits or len(hs_digits) < 4:
        status = "INSUFFICIENT_DATA"
        reason = "Valid 4-10 digit HS code is required to screen product restrictions and licensing requirements."
    elif sanction_hits:
        status = "PROHIBITED"
        reason = f"Sanctions screening matched {len(sanction_hits)} official sanctions entry/entries ({sanction_hits[0]['list_name']})."
    elif prohibitions:
        status = "PROHIBITED"
        reason = f"Verified import/export prohibition trigger: {prohibitions[0]['title']}."
    elif required_licences or any(r["restriction_type"] in {"LICENCE_REQUIRED", "DUAL_USE"} for r in restrictions):
        status = "RESTRICTED_LICENCE_REQUIRED"
        reason = "Trade requires prior regulatory licence, registration, or conformity certification before customs clearance."
    elif restrictions:
        status = "CONDITIONAL"
        reason = "Trade is subject to mandatory technical standards, conformity marking, or additional trade remedy measures."
    elif not checked_regulations:
        status = "INSUFFICIENT_DATA"
        reason = "Insufficient verified regulatory records for this corridor/HS combination."
    else:
        status = "PERMITTED_WITHIN_CHECKED_SCOPE"
        reason = "No prohibitions or entity sanctions matched within checked official regulations."

    return {
        "status": status,
        "reason": reason,
        "checked_regulations": checked_regulations,
        "prohibitions": prohibitions,
        "restrictions": restrictions,
        "required_licences": required_licences,
        "required_documents": required_documents,
        "sanction_hits": sanction_hits,
        "coverage_gaps": list(dict.fromkeys(coverage_gaps)),
    }


def run_complete_trade_decision(
    db: Session,
    importing_country: str,
    exporting_country: str,
    hs_code: str,
    import_jurisdiction: Optional[str] = None,
    bom_id: Optional[str] = None,
    bom_payload: Optional[Dict[str, Any]] = None,
    product_name: Optional[str] = None,
    agreement_id: Optional[str] = None,
    rvc_method_override: Optional[str] = None,
    assessment_date: Optional[str] = None,
    freight_cost: Optional[float] = None,
    insurance_cost: Optional[float] = None,
    entity_names: Optional[List[str]] = None,
    intended_use: Optional[str] = None,
    persist_decision: bool = True,
) -> Dict[str, Any]:
    """
    Execute complete deterministic Trade Feasibility + FTA Compliance + Duty/Landed Cost +
    Alternative Sourcing + Knowledge Graph Evidence Path assessment.
    """
    imp = normalize_country_code(importing_country) or importing_country.upper()
    exp = normalize_country_code(exporting_country) or exporting_country.upper()
    jur = (normalize_jurisdiction(import_jurisdiction) if import_jurisdiction else None) or imp
    hs_norm = try_normalize_hs_code(hs_code)
    hs_digits = hs_norm.digits if hs_norm else "".join(ch for ch in (hs_code or "") if ch.isdigit())

    # 1. Permissibility Assessment (separated from FTA eligibility!)
    permissibility = assess_trade_permissibility(
        db,
        importing_country=imp,
        exporting_country=exp,
        hs_code=hs_digits,
        import_jurisdiction=jur,
        entity_names=entity_names,
        intended_use=intended_use,
    )

    # 2. Deterministic FTA & Rules of Origin Assessment
    comp_res = run_compliance_analysis(
        db,
        importing_country=imp,
        exporting_country=exp,
        hs_code=hs_digits,
        bom_id=bom_id,
        bom_payload=bom_payload,
        product_name=product_name,
        agreement_id=agreement_id,
        rvc_method_override=rvc_method_override,
        assessment_date=assessment_date,
        auto_resolve_sample_bom=(bom_id is None and bom_payload is None),
    )
    analysis_obj = db.query(ComplianceAnalysis).filter(ComplianceAnalysis.analysis_id == comp_res["analysis_id"]).first()

    # Check historical effective date if assessment_date supplied
    fta_status = analysis_obj.outcome
    ag_obj = (
        db.query(Agreement).filter(Agreement.agreement_id == analysis_obj.agreement_id).first()
        if analysis_obj.agreement_id
        else None
    )
    historical_note = None
    if ag_obj and assessment_date and ag_obj.entry_into_force_date:
        if assessment_date[:10] < ag_obj.entry_into_force_date[:10]:
            fta_status = "NO_APPLICABLE_FTA"
            historical_note = (
                f"Agreement '{ag_obj.name}' entered into force on {ag_obj.entry_into_force_date}, "
                f"which is after requested assessment_date {assessment_date}; preferential treatment did not apply on that date."
            )

    # 3. BOM & Duty / Landed Cost Assessment
    bom_obj = db.query(BOM).filter(BOM.bom_id == analysis_obj.bom_id).first() if analysis_obj.bom_id else None
    bom_valuation = {
        "currency": bom_obj.currency if bom_obj else "INR",
        "ex_works_price": bom_obj.ex_works_price if bom_obj else None,
        "fob_value": bom_obj.fob_value if bom_obj else None,
        "customs_value": bom_obj.customs_value if bom_obj else None,
        "final_product_value": bom_obj.final_product_value if bom_obj else None,
    }
    duty_assessment = calculate_landed_cost(
        db,
        importing_country=imp,
        exporting_country=exp,
        hs_code=hs_digits,
        fta_eligible=(fta_status == "ELIGIBLE"),
        tariff_comparison=analysis_obj.tariff_comparison or {},
        bom_valuation=bom_valuation,
        freight_cost=freight_cost,
        insurance_cost=insurance_cost,
        trade_restrictions=permissibility.get("restrictions"),
    )

    # 4. Lawful Alternative Sourcing Optimization (when NOT_ELIGIBLE)
    alt_scenarios: List[Dict[str, Any]] = []
    sourcing_summary: Optional[Dict[str, Any]] = None
    if fta_status == "NOT_ELIGIBLE" and bom_obj and analysis_obj.rule_applied_id:
        rule_obj = db.query(OriginRule).filter(OriginRule.rule_id == analysis_obj.rule_applied_id).first()
        if rule_obj:
            orig_parties = set(ag_obj.parties or []) if ag_obj else {exp}
            opt_components = []
            for c in bom_obj.components:
                raw_st = (c.origin_status or "UNKNOWN").upper()
                coo_iso = normalize_country_code(getattr(c, "origin_country_code", None) or c.country_of_origin)
                eff_st = (
                    ("ORIGINATING" if coo_iso in orig_parties else "NON_ORIGINATING")
                    if raw_st in {"DECLARED", "DECLARED_TEST"} and coo_iso
                    else raw_st
                )
                opt_components.append(
                    {
                        "component_name": c.component_name,
                        "hs_code": c.hs_code,
                        "country_of_origin": coo_iso or c.country_of_origin,
                        "component_cost": c.component_cost,
                        "unit_price": c.unit_price,
                        "quantity": c.quantity,
                        "cost_basis": getattr(c, "cost_basis", "UNKNOWN"),
                        "currency": c.currency,
                        "origin_status": eff_st,
                    }
                )
            bom_dict = {
                "bom_id": bom_obj.bom_id,
                "product_name": bom_obj.product_name,
                "hs_code": bom_obj.hs_code,
                "final_product_value": bom_obj.final_product_value,
                "ex_works_price": bom_obj.ex_works_price,
                "fob_value": bom_obj.fob_value,
                "customs_value": bom_obj.customs_value,
                "currency": bom_obj.currency,
                "components": opt_components,
            }
            rule_dict = {
                "rule_id": rule_obj.rule_id,
                "rule_type": rule_obj.rule_type,
                "rule_logic": rule_obj.rule_logic,
                "rvc_threshold": rule_obj.rvc_threshold,
                "rvc_method": rule_obj.rvc_method,
                "tariff_shift_level": rule_obj.tariff_shift_level,
                "specific_manufacturing_process": rule_obj.specific_manufacturing_process,
                "verification_status": rule_obj.verification_status,
            }
            eval_dict = {
                "outcome": fta_status,
                "rvc_result": analysis_obj.rvc_result,
                "tariff_shift_result": analysis_obj.tariff_shift_result,
            }
            sourcing_summary = analyze_alternative_sourcing(
                rule=rule_dict,
                bom=bom_dict,
                eval_res=eval_dict,
                de_minimis_pct=ag_obj.tolerance_de_minimis_pct if ag_obj else None,
                rvc_method_override=rvc_method_override,
                exporting_country=exp,
                importing_country=imp,
            )
            alt_scenarios = sourcing_summary.get("scenarios", [])

    # 5. Deterministic Final Trade Decision Matrix (7 exact scenarios)
    p_status = permissibility["status"]
    if p_status == "PROHIBITED":
        final_decision = "TRADE_PROHIBITED"
    elif p_status == "INSUFFICIENT_DATA":
        final_decision = "TRADE_STATUS_UNDETERMINED"
    elif p_status == "REQUIRES_HUMAN_REVIEW":
        final_decision = "REQUIRES_HUMAN_REVIEW"
    elif p_status in {"RESTRICTED_LICENCE_REQUIRED", "CONDITIONAL"}:
        # Trade can proceed conditionally once required licences/certifications are obtained;
        # standard or preferential duty still applies depending on FTA status!
        final_decision = "TRADE_CONDITIONAL_ON_AUTHORIZATION"
    elif fta_status == "ELIGIBLE":
        final_decision = "TRADE_POSSIBLE_WITH_PREFERENTIAL_DUTY"
    elif fta_status == "NOT_ELIGIBLE":
        final_decision = "TRADE_POSSIBLE_WITH_STANDARD_DUTY"
    elif fta_status == "NO_APPLICABLE_FTA":
        final_decision = "TRADE_POSSIBLE_WITH_NON_PREFERENTIAL_DUTY"
    elif fta_status == "REQUIRES_HUMAN_REVIEW":
        final_decision = "REQUIRES_HUMAN_REVIEW"
    else:
        final_decision = "TRADE_STATUS_UNDETERMINED"

    # 6. Rebuild / query Knowledge Graph paths
    if persist_decision:
        rebuild_knowledge_graph(db)
    kg_res = reconstruct_evidence_paths(
        product_or_bom_id=bom_obj.product_id or bom_obj.bom_id if bom_obj else None,
        importing_country=imp,
        exporting_country=exp,
        hs_code=hs_digits,
        import_jurisdiction=jur,
    )

    rvc_res = analysis_obj.rvc_result or {}
    shift_res = analysis_obj.tariff_shift_result or {}
    missing_info = list(analysis_obj.missing_information or [])
    if historical_note:
        missing_info.append(historical_note)

    focused_subgraph = build_focused_trade_subgraph(
        backend=kg_res.get("backend") or "embedded_fallback",
        product_name=analysis_obj.product_name,
        hs_code=hs_digits,
        export_country=exp,
        import_country=imp,
        import_jurisdiction=jur,
        components=(shift_res.get("component_checks") or [])
        if not bom_obj
        else [
            {
                "component_name": c.component_name,
                "hs_code": c.hs_code,
                "origin_country_code": getattr(c, "origin_country_code", None) or normalize_country_code(c.country_of_origin),
                "country_of_origin": c.country_of_origin,
                "origin_status": c.origin_status,
                "component_cost": c.component_cost,
                "currency": c.currency,
            }
            for c in bom_obj.components
        ],
        agreement_name=ag_obj.short_name if ag_obj else None,
        agreement_status=ag_obj.status if ag_obj else None,
        fta_status=fta_status,
        rule_id=analysis_obj.rule_applied_id,
        rule_summary=analysis_obj.rule_summary,
        calculated_qvc=rvc_res.get("calculated_pct"),
        required_qvc=rvc_res.get("threshold_pct"),
        mfn_rate_text=(analysis_obj.tariff_comparison or {}).get("mfn_rate_text"),
        pref_rate_text=(analysis_obj.tariff_comparison or {}).get("preferential_rate_text"),
        additional_duties=duty_assessment.get("additional_duties") or [],
        restrictions=permissibility.get("restrictions") or permissibility.get("prohibitions") or [],
        licences=permissibility.get("required_licences") or [],
        final_trade_decision=final_decision,
        estimated_landed_cost=duty_assessment.get("estimated_landed_cost"),
        currency=duty_assessment.get("currency") or "INR",
    )

    required_docs = list(permissibility.get("required_documents", []))
    if fta_status == "ELIGIBLE" and ag_obj:
        required_docs.append({"document": f"Origin Declaration / Certificate of Origin ({ag_obj.short_name})", "authority": "Exporter / Authorized Body", "country": exp})
    elif fta_status == "NOT_ELIGIBLE":
        required_docs.append({"document": "Standard Non-Preferential Commercial Invoice & Packing List (FTA CoO not applicable)", "authority": "Customs", "country": imp})

    limitations: List[str] = []
    limitations.extend(permissibility.get("coverage_gaps", []))
    if historical_note:
        limitations.append(historical_note)
    if duty_assessment.get("standard_duty") is None:
        limitations.append("Standard customs duty monetary amount could not be computed due to missing tariff rate or valuation.")

    payload = {
        "assessment_id": analysis_obj.analysis_id,
        "product": {
            "name": analysis_obj.product_name,
            "hs_code": hs_digits,
            "classification_status": "VERIFIED" if hs_norm else "UNVERIFIED",
            "bom_id": analysis_obj.bom_id,
        },
        "trade_corridor": {
            "export_country": exp,
            "import_country": imp,
            "import_jurisdiction": jur,
            "assessment_date": assessment_date,
        },
        "trade_permissibility": permissibility,
        "fta_assessment": {
            "agreement": ag_obj.name if ag_obj else None,
            "agreement_id": analysis_obj.agreement_id if fta_status != "NO_APPLICABLE_FTA" else None,
            "agreement_status": ag_obj.status if ag_obj else "NO_AGREEMENT",
            "agreement_effective_date": ag_obj.entry_into_force_date if ag_obj else None,
            "qualification_status": fta_status,
            "rule_applied_id": analysis_obj.rule_applied_id,
            "rule_summary": analysis_obj.rule_summary,
            "required_qvc_percent": rvc_res.get("threshold_pct"),
            "calculated_qvc_percent": rvc_res.get("calculated_pct"),
            "rvc_method": rvc_res.get("method"),
            "tariff_shift_status": shift_res.get("status") or "UNKNOWN",
            "explanation": historical_note or analysis_obj.explanation,
        },
        "duty_assessment": duty_assessment,
        "final_trade_decision": final_decision,
        "required_documents": required_docs,
        "missing_information": list(dict.fromkeys(missing_info)),
        "alternative_scenarios": alt_scenarios,
        "sourcing_optimization_summary": sourcing_summary,
        "knowledge_graph_paths": kg_res.get("qualification_paths", []),
        "knowledge_graph_subgraph": focused_subgraph,
        "calculation_trace": [
            *duty_assessment.get("calculation_trace", []),
            *(
                [{"step": "rvc_calculation", "formula": rvc_res.get("formula"), "result": rvc_res.get("calculated_pct"), "status": rvc_res.get("status")}]
                if rvc_res.get("formula")
                else []
            ),
        ],
        "legal_evidence": [
            *(analysis_obj.citations or []),
            *[
                {
                    "source_document": cr.get("source_document") or cr.get("authority"),
                    "title": cr.get("title"),
                    "source_url": cr.get("source_url"),
                    "verification_status": cr.get("verification_status"),
                }
                for cr in permissibility.get("checked_regulations", [])[:5]
            ],
        ],
        "assessment_limitations": list(dict.fromkeys(limitations)),
        "legal_disclaimer": "Informational trade decision-support assessment only; does not constitute formal legal, customs broker, or export-control advice.",
    }

    if persist_decision:
        rec = TradeDecisionRecord(
            analysis_id=analysis_obj.analysis_id,
            product_name=analysis_obj.product_name,
            hs_code=hs_digits,
            export_country=exp,
            import_country=imp,
            import_jurisdiction=jur,
            assessment_date=assessment_date,
            trade_permissibility_status=p_status,
            fta_qualification_status=fta_status,
            final_trade_decision=final_decision,
            payload_json=payload,
        )
        db.add(rec)
        db.commit()

    return payload
