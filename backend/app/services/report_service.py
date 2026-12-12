"""Compliance report formatting and PDF export helpers."""

import io
from typing import Any, Dict
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib import colors

from app.database.models import ComplianceAnalysis


def format_compliance_report(analysis: ComplianceAnalysis) -> Dict[str, Any]:
    return {
        "report_title": f"TradeLens FTA & Tariff Compliance Report — {analysis.product_name}",
        "analysis_id": analysis.analysis_id,
        "generated_at": analysis.created_at.isoformat(),
        "trade_route": {
            "exporting_country": analysis.exporting_country,
            "importing_country": analysis.importing_country,
            "hs_code": analysis.hs_code,
        },
        "outcome": analysis.outcome,
        "agreement_id": analysis.agreement_id,
        "rule_applied_id": analysis.rule_applied_id,
        "rule_summary": analysis.rule_summary,
        "tariff_comparison": analysis.tariff_comparison,
        "rvc_result": analysis.rvc_result,
        "tariff_shift_result": analysis.tariff_shift_result,
        "process_check_result": analysis.process_check_result,
        "inputs_used": analysis.inputs_used,
        "missing_information": analysis.missing_information,
        "citations": analysis.citations,
        "explanation": analysis.explanation,
        "legal_disclaimer": analysis.legal_disclaimer,
    }


def generate_trade_decision_pdf_bytes(payload: Dict[str, Any]) -> bytes:
    """Render a clean downloadable PDF report for either a ComplianceAnalysis or StructuredTradeAssessmentOut."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    story = []

    prod = payload.get("product") or {}
    corridor = payload.get("trade_corridor") or payload.get("trade_route") or {}
    perm = payload.get("trade_permissibility") or {}
    fta = payload.get("fta_assessment") or {}
    duty = payload.get("duty_assessment") or payload.get("tariff_comparison") or {}

    title = prod.get("name") or payload.get("report_title") or "TarrifIQ Trade Compliance Assessment"
    story.append(Paragraph(f"<b>TarrifIQ Trade Decision & Compliance Report</b>", styles["Title"]))
    story.append(Paragraph(f"<b>Product:</b> {title} (HS {prod.get('hs_code') or corridor.get('hs_code') or 'N/A'})", styles["Normal"]))
    story.append(
        Paragraph(
            f"<b>Corridor:</b> {corridor.get('export_country') or corridor.get('exporting_country')} -> "
            f"{corridor.get('import_country') or corridor.get('importing_country')} "
            f"({corridor.get('import_jurisdiction') or 'Default'}) | "
            f"<b>Assessment ID:</b> {payload.get('assessment_id') or payload.get('analysis_id')}",
            styles["Normal"],
        )
    )
    story.append(Spacer(1, 12))

    summary_rows = [
        ["Dimension", "Result"],
        ["Final Trade Decision", str(payload.get("final_trade_decision") or payload.get("outcome") or "N/A")],
        ["Trade Permissibility", str(perm.get("status") or "SEE COMPLIANCE CHECK")],
        ["FTA Qualification", str(fta.get("qualification_status") or payload.get("outcome") or "N/A")],
        ["Applicable Agreement", str(fta.get("agreement") or payload.get("agreement_id") or "NONE")],
        ["Required / Calculated QVC", f"{fta.get('required_qvc_percent', 'N/A')}% / {fta.get('calculated_qvc_percent', 'N/A')}%"],
        ["Tariff Shift Status", str(fta.get("tariff_shift_status") or "N/A")],
        ["Standard MFN Duty", f"{duty.get('mfn_rate_text') or duty.get('mfn_rate') or 'N/A'} ({duty.get('standard_duty', 'N/A')} {duty.get('currency', '')})"],
        ["Preferential Duty", f"{duty.get('preferential_rate_text') or duty.get('preferential_rate') or 'N/A'} ({duty.get('preferential_duty', 'N/A')} {duty.get('currency', '')})"],
        ["Estimated Landed Cost", f"{duty.get('estimated_landed_cost', 'N/A')} {duty.get('currency', '')}"],
    ]
    tbl = Table(summary_rows, colWidths=[170, 350])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(tbl)
    story.append(Spacer(1, 12))

    if payload.get("knowledge_graph_paths"):
        story.append(Paragraph("<b>Knowledge Graph Evidence Paths</b>", styles["Heading3"]))
        for p in payload["knowledge_graph_paths"][:12]:
            story.append(Paragraph(f"• {p}", styles["Normal"]))
        story.append(Spacer(1, 8))

    if payload.get("alternative_scenarios"):
        story.append(Paragraph("<b>Lawful Alternative Sourcing Scenarios</b>", styles["Heading3"]))
        for sc in payload["alternative_scenarios"][:5]:
            story.append(
                Paragraph(
                    f"• <b>{sc.get('title')}</b> — Outcome: {sc.get('recalculated_outcome')} "
                    f"(RVC: {sc.get('recalculated_rvc_pct')}%) — {sc.get('rationale')}",
                    styles["Normal"],
                )
            )
        story.append(Spacer(1, 8))

    ev_list = payload.get("legal_evidence") or payload.get("citations") or []
    if ev_list:
        story.append(Paragraph("<b>Official Legal Evidence & Citations</b>", styles["Heading3"]))
        for ev in ev_list[:10]:
            story.append(
                Paragraph(
                    f"• {ev.get('source_document') or ev.get('title') or ev.get('rule_id')}: "
                    f"{ev.get('article_reference') or ''} {ev.get('source_url') or ''}",
                    styles["Normal"],
                )
            )
        story.append(Spacer(1, 8))

    story.append(Paragraph("<b>Decision-Support Disclaimer</b>", styles["Heading3"]))
    story.append(Paragraph(str(payload.get("legal_disclaimer") or "Informational trade compliance assessment only."), styles["Normal"]))

    doc.build(story)
    return buf.getvalue()
