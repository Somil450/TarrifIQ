"""Currency FX normalization and Origin Evidence / Certificate management endpoints."""

from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.config.settings import DATA_DIR
from app.database.models import (
    ExportControlItem,
    HSClassification,
    HSCorrelation,
    HSVersion,
    LegalDocument,
    OriginCertificate,
    Product,
    RegulatoryRequirement,
)
from app.database.schemas import (
    CurrencyRateOut,
    ExportControlItemOut,
    HSCorrelationOut,
    OriginCertificateIn,
    OriginCertificateOut,
    RegulatoryRequirementOut,
)
from app.database.session import get_db
from app.normalization.country_mapper import normalize_country_code
from app.services.currency_service import list_current_rates, refresh_fx_rates

router = APIRouter(tags=["Currency, Evidence & HS"])


@router.get("/currency/rates", response_model=List[CurrencyRateOut])
def api_list_currency_rates(db: Session = Depends(get_db)):
    return list_current_rates(db)


@router.post("/currency/refresh")
def api_refresh_currency_rates(db: Session = Depends(get_db)):
    return refresh_fx_rates(db)


@router.get("/evidence", response_model=List[OriginCertificateOut])
def api_list_evidence(bom_id: Optional[str] = Query(None), db: Session = Depends(get_db)):
    q = db.query(OriginCertificate)
    if bom_id:
        q = q.filter(OriginCertificate.bom_id == bom_id)
    return q.order_by(desc(OriginCertificate.created_at)).limit(100).all()


@router.post("/evidence", response_model=OriginCertificateOut)
def api_create_evidence(payload: OriginCertificateIn, db: Session = Depends(get_db)):
    data = payload.model_dump()
    data["country"] = normalize_country_code(data["country"]) or data["country"].upper()
    cert = OriginCertificate(**data)
    db.add(cert)
    db.commit()
    db.refresh(cert)
    return cert


@router.post("/evidence/upload", response_model=OriginCertificateOut)
async def api_upload_evidence_document(
    file: UploadFile = File(...),
    document_name: str = Form(...),
    certificate_type: str = Form("COO"),
    issuing_organization: str = Form(...),
    country: str = Form(...),
    issue_date: str = Form(...),
    valid_to: Optional[str] = Form(None),
    bom_id: Optional[str] = Form(None),
    component_name: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    ev_dir = DATA_DIR / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(file.filename or "certificate.pdf").name
    dest = ev_dir / safe_name
    dest.write_bytes(await file.read())

    cert = OriginCertificate(
        document_name=document_name,
        certificate_type=certificate_type.upper(),
        issuing_organization=issuing_organization,
        country=normalize_country_code(country) or country.upper(),
        issue_date=issue_date,
        valid_to=valid_to,
        bom_id=bom_id or None,
        component_name=component_name or None,
        verification_status="USER_UPLOADED",
        source_or_file_ref=str(dest),
        notes=notes,
    )
    db.add(cert)
    db.commit()
    db.refresh(cert)
    return cert


@router.delete("/evidence/{cert_id}")
def api_delete_evidence(cert_id: str, db: Session = Depends(get_db)):
    cert = db.query(OriginCertificate).filter(OriginCertificate.cert_id == cert_id).first()
    if not cert:
        raise HTTPException(status_code=404, detail="Certificate not found.")
    db.delete(cert)
    db.commit()
    return {"status": "deleted", "cert_id": cert_id}


@router.get("/hs/versions")
def api_hs_versions(db: Session = Depends(get_db)):
    return db.query(HSVersion).all()


@router.get("/hs/classifications")
def api_hs_classifications(q: Optional[str] = Query(None), db: Session = Depends(get_db)):
    query = db.query(HSClassification)
    if q:
        pat = f"%{q.strip()}%"
        query = query.filter((HSClassification.hs_code.ilike(pat)) | (HSClassification.description.ilike(pat)))
    return query.order_by(HSClassification.hs_code).limit(200).all()


@router.get("/hs/correlations", response_model=List[HSCorrelationOut])
def api_hs_correlations(
    source_code: Optional[str] = Query(None),
    target_code: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    query = db.query(HSCorrelation)
    if source_code:
        query = query.filter(HSCorrelation.source_code.ilike(f"{source_code.strip().replace('.', '')}%"))
    if target_code:
        query = query.filter(HSCorrelation.target_code.ilike(f"{target_code.strip().replace('.', '')}%"))
    return query.limit(limit).all()


@router.get("/export-controls", response_model=List[ExportControlItemOut])
def api_export_controls(
    country_code: Optional[str] = Query(None),
    control_type: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=300),
    db: Session = Depends(get_db),
):
    query = db.query(ExportControlItem)
    if country_code:
        query = query.filter(ExportControlItem.country_code == country_code.upper())
    if control_type:
        query = query.filter(ExportControlItem.control_type == control_type.upper())
    if q:
        pat = f"%{q.strip()}%"
        query = query.filter((ExportControlItem.code.ilike(pat)) | (ExportControlItem.title.ilike(pat)))
    return query.limit(limit).all()


@router.get("/regulatory", response_model=List[RegulatoryRequirementOut])
def api_regulatory_requirements(
    country: Optional[str] = Query(None),
    jurisdiction: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=300),
    db: Session = Depends(get_db),
):
    query = db.query(RegulatoryRequirement)
    if country:
        query = query.filter(RegulatoryRequirement.country == country.upper())
    if jurisdiction:
        query = query.filter(RegulatoryRequirement.jurisdiction == jurisdiction.upper())
    if q:
        pat = f"%{q.strip()}%"
        query = query.filter((RegulatoryRequirement.title.ilike(pat)) | (RegulatoryRequirement.technical_requirements.ilike(pat)))
    return query.limit(limit).all()


@router.get("/documents")
def api_list_legal_documents(agreement_or_country: Optional[str] = Query(None), db: Session = Depends(get_db)):
    q = db.query(LegalDocument)
    if agreement_or_country:
        q = q.filter(LegalDocument.country_or_agreement == agreement_or_country)
    rows = q.all()
    return [
        {
            "doc_id": d.doc_id,
            "title": d.title,
            "doc_type": d.doc_type,
            "country_or_agreement": d.country_or_agreement,
            "source_url": d.source_url,
            "local_path": d.local_path,
            "published_at": d.published_at,
            "sha256_hash": d.sha256_hash,
            "page_count": d.page_count,
            "verification_status": d.verification_status,
        }
        for d in rows
    ]


@router.get("/documents/{doc_id}/content")
def api_get_legal_document_content(doc_id: str, db: Session = Depends(get_db)):
    doc = db.query(LegalDocument).filter(LegalDocument.doc_id == doc_id).first()
    if not doc or not doc.local_path:
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found.")
    p = Path(doc.local_path).resolve()
    data_root = DATA_DIR.resolve()
    if not str(p).startswith(str(data_root)) or not p.exists():
        raise HTTPException(status_code=404, detail="Approved document file unavailable.")
    return FileResponse(str(p), filename=p.name)


@router.get("/products")
def api_list_products(q: Optional[str] = Query(None), limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    query = db.query(Product)
    if q:
        pat = f"%{q.strip()}%"
        query = query.filter((Product.product_name.ilike(pat)) | (Product.hs_code.ilike(pat)))
    return query.limit(limit).all()


@router.get("/products/{product_id}")
def api_get_product(product_id: str, db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.product_id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found.")
    return prod
