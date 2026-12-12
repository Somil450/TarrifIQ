"""Free Trade Agreements and Rules of Origin endpoints."""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.models import Agreement, OriginRule, TariffCommitment
from app.database.repositories import find_applicable_agreements, find_origin_rules_for_hs, get_commitments_for_route
from app.database.schemas import AgreementOut, OriginRuleOut
from app.database.session import get_db
from app.normalization.country_mapper import normalize_country_code

router = APIRouter(prefix="/agreements", tags=["Agreements"])


@router.get("", response_model=List[AgreementOut])
def api_list_agreements(
    importing_country: Optional[str] = Query(None),
    exporting_country: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    if importing_country and exporting_country:
        imp = normalize_country_code(importing_country)
        exp = normalize_country_code(exporting_country)
        return find_applicable_agreements(db, imp or "", exp or "")
    return db.query(Agreement).all()


@router.get("/{agreement_id}/rules", response_model=List[OriginRuleOut])
def api_get_agreement_rules(
    agreement_id: str,
    hs_code: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    ag = db.query(Agreement).filter(Agreement.agreement_id == agreement_id).first()
    if not ag:
        raise HTTPException(status_code=404, detail=f"Agreement '{agreement_id}' not found.")
    if hs_code:
        return find_origin_rules_for_hs(db, agreement_id, hs_code)
    return db.query(OriginRule).filter(OriginRule.agreement_id == agreement_id).order_by(OriginRule.hs_code_prefix).all()


@router.get("/{agreement_id}/commitments")
def api_get_agreement_commitments(
    agreement_id: str,
    importing_country: Optional[str] = Query(None),
    exporting_country: Optional[str] = Query(None),
    hs_code: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    ag = db.query(Agreement).filter(Agreement.agreement_id == agreement_id).first()
    if not ag:
        raise HTTPException(status_code=404, detail=f"Agreement '{agreement_id}' not found.")
    if importing_country and exporting_country and hs_code:
        imp = normalize_country_code(importing_country) or importing_country.upper()
        exp = normalize_country_code(exporting_country) or exporting_country.upper()
        return get_commitments_for_route(db, agreement_id, imp, exp, hs_code)[:limit]
    q = db.query(TariffCommitment).filter(TariffCommitment.agreement_id == agreement_id)
    if importing_country:
        q = q.filter(TariffCommitment.importing_country == (normalize_country_code(importing_country) or importing_country.upper()))
    if hs_code:
        digits = "".join(ch for ch in hs_code if ch.isdigit())
        q = q.filter(TariffCommitment.hs_code.like(f"{digits}%"))
    return q.limit(limit).all()
