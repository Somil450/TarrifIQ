"""FTA compliance analysis, 12-corridor discovery matrix, and report retrieval endpoints."""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.collectors.sanctions_collector import screen_entity_against_sanctions
from app.compliance.eligibility_service import run_compliance_analysis
from app.compliance.feasibility_service import assess_trade_permissibility, run_complete_trade_decision
from app.compliance.origin_rule_engine import evaluate_origin_rule
from app.compliance.sourcing_optimizer import analyze_alternative_sourcing
from app.database.models import (
    Agreement,
    ComplianceAnalysis,
    OriginRule,
    SanctionEntry,
    TradeDecisionRecord,
    TradeRestriction,
)
from app.database.repositories import find_applicable_agreements, find_origin_rules_for_hs, search_tariffs
from app.database.schemas import (
    BOMCreateIn,
    ComplianceAnalysisOut,
    ComplianceAnalyzeRequest,
    SanctionEntryOut,
    StructuredTradeAssessmentOut,
    TradeDecisionRequest,
    TradeRestrictionOut,
)
from app.database.session import get_db
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph
from app.normalization.country_mapper import get_all_directional_routes, get_country_name
from app.services.report_service import format_compliance_report, generate_trade_decision_pdf_bytes

router = APIRouter(prefix="/compliance", tags=["Compliance"])


@router.get("/corridors")
def api_list_corridors(db: Session = Depends(get_db)):
    """Return status, applicable FTAs, and MFN availability across all 12 directional corridors."""
    corridors = []
    for exp, imp in get_all_directional_routes():
        agreements = find_applicable_agreements(db, imp, exp)
        in_force = [a for a in agreements if a.status == "IN_FORCE"]
        tariffs = search_tariffs(db, importing_country=imp, exporting_country=exp, limit=5)
        mfn = next((t for t in tariffs if t.duty_type == "MFN_DUTY" and t.duty_scope == "IMPORT"), None)
        ag = in_force[0] if in_force else (agreements[0] if agreements else None)
        rules_count = (
            db.query(OriginRule).filter(OriginRule.agreement_id == ag.agreement_id).count()
            if ag
            else 0
        )
        corridors.append(
            {
                "route": f"{exp}->{imp}",
                "exporting_country": exp,
                "exporting_name": get_country_name(exp),
                "importing_country": imp,
                "importing_name": get_country_name(imp),
                "has_fta": ag is not None and ag.status == "IN_FORCE",
                "agreement_id": ag.agreement_id if ag else None,
                "agreement_name": ag.short_name if ag else None,
                "agreement_status": ag.status if ag else "NO_AGREEMENT",
                "entry_into_force_date": ag.entry_into_force_date if ag else None,
                "origin_rules_count": rules_count,
                "sample_mfn_rate": mfn.mfn_rate_text if mfn else None,
                "expected_baseline_status": "ELIGIBLE_OR_RULE_CHECK" if (ag and ag.status == "IN_FORCE") else "NO_APPLICABLE_FTA",
            }
        )
    return corridors


@router.get("", response_model=List[ComplianceAnalysisOut])
def api_list_analyses(db: Session = Depends(get_db)):
    return db.query(ComplianceAnalysis).order_by(desc(ComplianceAnalysis.created_at)).limit(50).all()


@router.post("/analyze", response_model=ComplianceAnalysisOut)
def api_analyze_compliance(payload: ComplianceAnalyzeRequest, db: Session = Depends(get_db)):
    try:
        bom_dict = payload.bom.model_dump() if payload.bom else None
        result = run_compliance_analysis(
            db,
            importing_country=payload.importing_country,
            exporting_country=payload.exporting_country,
            hs_code=payload.hs_code,
            bom_id=payload.bom_id,
            bom_payload=bom_dict,
            product_name=payload.product_name,
            agreement_id=payload.agreement_id,
            rvc_method_override=payload.rvc_method_override,
            assessment_date=payload.assessment_date,
        )
        rebuild_knowledge_graph(db)
        obj = db.query(ComplianceAnalysis).filter(ComplianceAnalysis.analysis_id == result["analysis_id"]).first()
        return obj
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Compliance analysis error: {exc}") from exc


@router.post("/trade-decision", response_model=StructuredTradeAssessmentOut)
def api_trade_decision(payload: TradeDecisionRequest, db: Session = Depends(get_db)):
    try:
        bom_dict = payload.bom.model_dump() if payload.bom else None
        return run_complete_trade_decision(
            db,
            importing_country=payload.importing_country,
            exporting_country=payload.exporting_country,
            hs_code=payload.hs_code,
            import_jurisdiction=payload.import_jurisdiction,
            bom_id=payload.bom_id,
            bom_payload=bom_dict,
            product_name=payload.product_name,
            agreement_id=payload.agreement_id,
            rvc_method_override=payload.rvc_method_override,
            assessment_date=payload.assessment_date,
            freight_cost=payload.freight_cost,
            insurance_cost=payload.insurance_cost,
            entity_names=payload.entity_names,
            intended_use=payload.intended_use,
            persist_decision=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Trade decision error: {exc}") from exc


@router.get("/decisions")
def api_list_trade_decisions(limit: int = Query(30, ge=1, le=200), db: Session = Depends(get_db)):
    rows = db.query(TradeDecisionRecord).order_by(desc(TradeDecisionRecord.created_at)).limit(limit).all()
    return [r.payload_json for r in rows]


class RVCPreviewRequest(BaseModel):
    bom: BOMCreateIn
    agreement_id: str = "UK_INDIA_CETA"
    rvc_method_override: Optional[str] = None


@router.post("/rvc/preview")
def api_rvc_preview(payload: RVCPreviewRequest, db: Session = Depends(get_db)):
    """Stateless dry-run RVC & tariff-shift evaluation without persisting or rebuilding KG."""
    ag = db.query(Agreement).filter(Agreement.agreement_id == payload.agreement_id).first()
    rules = find_origin_rules_for_hs(db, payload.agreement_id, payload.bom.hs_code)
    if not rules:
        return {"outcome": "REQUIRES_HUMAN_REVIEW", "reason": f"No rule found for HS {payload.bom.hs_code} under {payload.agreement_id}"}
    rule = rules[0]
    rule_dict = {
        "rule_id": rule.rule_id,
        "rule_type": rule.rule_type,
        "rule_logic": rule.rule_logic,
        "rvc_threshold": rule.rvc_threshold,
        "rvc_method": rule.rvc_method,
        "tariff_shift_level": rule.tariff_shift_level,
        "specific_manufacturing_process": rule.specific_manufacturing_process,
        "verification_status": rule.verification_status,
    }
    bom_dict = payload.bom.model_dump()
    eval_res = evaluate_origin_rule(
        rule=rule_dict,
        bom=bom_dict,
        de_minimis_pct=ag.tolerance_de_minimis_pct if ag else None,
        rvc_method_override=payload.rvc_method_override,
    )
    sourcing = analyze_alternative_sourcing(
        rule=rule_dict,
        bom=bom_dict,
        eval_res=eval_res,
        de_minimis_pct=ag.tolerance_de_minimis_pct if ag else None,
        rvc_method_override=payload.rvc_method_override,
    )
    return {"rule_id": rule.rule_id, "evaluation": eval_res, "alternative_sourcing": sourcing}


@router.get("/restrictions", response_model=List[TradeRestrictionOut])
def api_list_trade_restrictions(
    country: Optional[str] = Query(None),
    hs_code: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    q = db.query(TradeRestriction)
    if country:
        q = q.filter(TradeRestriction.country == country.upper())
    rows = q.all()
    if hs_code:
        digits = "".join(ch for ch in hs_code if ch.isdigit())
        rows = [r for r in rows if not r.hs_prefixes or any(digits.startswith(str(p)) for p in r.hs_prefixes)]
    return rows


@router.get("/sanctions", response_model=List[SanctionEntryOut])
def api_screen_sanctions(
    q: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    if q and len(q.strip()) >= 3:
        hits = screen_entity_against_sanctions(db, q.strip())
        # Normalize to SanctionEntryOut shape
        return [
            SanctionEntryOut(
                entry_id=h["entry_id"],
                list_name=h["list_name"],
                country_jurisdiction="US" if h["list_name"].startswith("US") else "GB",
                entity_name=h["entity_name"],
                program_or_regime=h.get("program_or_regime"),
                sanctions_imposed=h.get("sanctions_imposed"),
                source_url=h["source_url"],
                verification_status=h["verification_status"],
            )
            for h in hits[:limit]
        ]
    return db.query(SanctionEntry).limit(limit).all()


@router.get("/{analysis_id}")
def api_get_compliance_analysis(analysis_id: str, db: Session = Depends(get_db)):
    analysis = db.query(ComplianceAnalysis).filter(ComplianceAnalysis.analysis_id == analysis_id).first()
    if not analysis:
        raise HTTPException(status_code=404, detail=f"Compliance analysis '{analysis_id}' not found.")
    return {
        **ComplianceAnalysisOut.model_validate(analysis).model_dump(),
        "report": format_compliance_report(analysis),
    }


@router.get("/{analysis_id}/pdf")
def api_download_compliance_pdf(analysis_id: str, db: Session = Depends(get_db)):
    td = db.query(TradeDecisionRecord).filter(TradeDecisionRecord.analysis_id == analysis_id).first()
    if td and td.payload_json:
        pdf_bytes = generate_trade_decision_pdf_bytes(td.payload_json)
    else:
        analysis = db.query(ComplianceAnalysis).filter(ComplianceAnalysis.analysis_id == analysis_id).first()
        if not analysis:
            raise HTTPException(status_code=404, detail=f"Compliance analysis '{analysis_id}' not found.")
        pdf_bytes = generate_trade_decision_pdf_bytes(format_compliance_report(analysis))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="tarrifiq_assessment_{analysis_id[:12]}.pdf"'},
    )
