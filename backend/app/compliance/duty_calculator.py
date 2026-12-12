"""Deterministic Customs Duty, Additional Charges, and Landed Cost Calculator using Decimal arithmetic."""

from decimal import Decimal, ROUND_HALF_UP
import re
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.services.currency_service import convert_amount


def _d(val: Optional[float | int | str | Decimal]) -> Optional[Decimal]:
    if val is None:
        return None
    try:
        return Decimal(str(val))
    except Exception:
        return None


def _q2(val: Optional[Decimal]) -> Optional[float]:
    if val is None:
        return None
    return float(val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _parse_specific_rate(rate_text: Optional[str]) -> Optional[Dict[str, Any]]:
    """Detect specific or compound duty clauses like '$0.50/kg' or '2.5% + 10c/kg'."""
    if not rate_text:
        return None
    txt = rate_text.strip()
    m = re.search(r"([$£€₹]\s*[0-9]+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?\s*(?:cents|c))\s*/\s*([a-zA-Z]+)", txt, re.IGNORECASE)
    if m:
        return {"raw": txt, "specific_component": m.group(0), "unit": m.group(2)}
    if "trq" in txt.lower() or "quota" in txt.lower():
        return {"raw": txt, "tariff_quota": True}
    return None


def calculate_landed_cost(
    db: Session,
    importing_country: str,
    exporting_country: str,
    hs_code: str,
    fta_eligible: bool,
    tariff_comparison: Dict[str, Any],
    bom_valuation: Dict[str, Any],
    freight_cost: Optional[float] = None,
    insurance_cost: Optional[float] = None,
    trade_restrictions: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Compute customs valuation, MFN/preferential duty, jurisdiction-specific additional duties,
    tax bases, estimated savings, and landed cost using Decimal precision.
    Never coerces missing tariff rates to 0%.
    """
    imp = importing_country.upper()
    exp = exporting_country.upper()
    currency = (bom_valuation.get("currency") or "USD").upper()
    exw = _d(bom_valuation.get("ex_works_price"))
    fob = _d(bom_valuation.get("fob_value"))
    explicit_cv = _d(bom_valuation.get("customs_value"))
    final_val = _d(bom_valuation.get("final_product_value"))

    assumptions: List[str] = []
    trace: List[Dict[str, Any]] = []

    base_product_val = explicit_cv or fob or exw or final_val
    freight_d = _d(freight_cost) or Decimal("0")
    ins_d = _d(insurance_cost) or Decimal("0")

    if explicit_cv is not None:
        customs_value = explicit_cv
        assumptions.append("Customs value taken directly from provided CIF/customs_value.")
    elif base_product_val is not None:
        customs_value = base_product_val + freight_d + ins_d
        if freight_cost is None and insurance_cost is None:
            assumptions.append(
                "Freight and insurance not supplied; customs value uses EXW/FOB product value directly (add CIF freight/insurance for final customs entry)."
            )
        else:
            assumptions.append("Customs value computed on CIF basis: Product Value + Freight + Insurance.")
    else:
        customs_value = None
        assumptions.append("Product valuation (EXW/FOB/Customs Value) not supplied; percentage duties shown as rates only.")

    mfn_rate = _d(tariff_comparison.get("mfn_rate"))
    pref_rate = _d(tariff_comparison.get("preferential_rate"))
    mfn_text = tariff_comparison.get("mfn_rate_text")
    pref_text = tariff_comparison.get("preferential_rate_text")

    specific_mfn = _parse_specific_rate(mfn_text)
    if specific_mfn:
        assumptions.append(f"Special/specific tariff structure detected: {specific_mfn}")

    standard_duty_amount: Optional[Decimal] = None
    preferential_duty_amount: Optional[Decimal] = None
    additional_duties_list: List[Dict[str, Any]] = []

    if customs_value is not None and mfn_rate is not None:
        standard_duty_amount = (customs_value * mfn_rate) / Decimal("100")
        trace.append(
            {
                "step": "standard_mfn_duty",
                "formula": f"{_q2(customs_value)} * {mfn_rate}% / 100",
                "result": _q2(standard_duty_amount),
                "currency": currency,
            }
        )
    elif mfn_rate is None:
        assumptions.append(f"Destination {imp} MFN tariff rate for HS {hs_code} is unavailable/null; standard duty cannot be totaled.")

    if customs_value is not None and pref_rate is not None:
        preferential_duty_amount = (customs_value * pref_rate) / Decimal("100")
        trace.append(
            {
                "step": "preferential_duty",
                "formula": f"{_q2(customs_value)} * {pref_rate}% / 100",
                "result": _q2(preferential_duty_amount),
                "currency": currency,
            }
        )

    # Jurisdiction-specific additional duties & tax bases
    active_base_duty = preferential_duty_amount if (fta_eligible and preferential_duty_amount is not None) else standard_duty_amount
    extra_duty_sum = Decimal("0")
    tax_or_vat_amount: Optional[Decimal] = None

    if imp == "IN":
        # India: BCD + AIDC (if any) + SWS (10% of BCD) + cascading IGST
        if active_base_duty is not None:
            sws_amt = active_base_duty * Decimal("0.10")
            extra_duty_sum += sws_amt
            additional_duties_list.append(
                {
                    "name": "Social Welfare Surcharge (SWS)",
                    "rate_text": "10% of BCD",
                    "amount": _q2(sws_amt),
                    "currency": currency,
                }
            )
            trace.append({"step": "india_sws", "formula": "10% * BCD", "result": _q2(sws_amt), "currency": currency})

            # Check additional measures from ICEGATE if present
            igst_pct = Decimal("18")
            for m in tariff_comparison.get("additional_measures") or []:
                mname = str(m.get("measure_type") or "")
                mrate = _d(m.get("rate"))
                if "AIDC" in mname.upper() and mrate is not None and customs_value is not None:
                    aidc_amt = (customs_value * mrate) / Decimal("100")
                    extra_duty_sum += aidc_amt
                    additional_duties_list.append({"name": "Customs AIDC", "rate_text": f"{mrate}%", "amount": _q2(aidc_amt), "currency": currency})
                if "IGST" in mname.upper() and mrate is not None:
                    igst_pct = mrate

            if customs_value is not None:
                igst_base = customs_value + active_base_duty + extra_duty_sum
                tax_or_vat_amount = (igst_base * igst_pct) / Decimal("100")
                additional_duties_list.append(
                    {
                        "name": f"IGST (cascading on CIF + BCD + SWS/AIDC)",
                        "rate_text": f"{igst_pct}%",
                        "amount": _q2(tax_or_vat_amount),
                        "currency": currency,
                        "recoverable_credit": True,
                    }
                )
                trace.append({"step": "india_igst", "formula": f"{igst_pct}% * ({_q2(igst_base)})", "result": _q2(tax_or_vat_amount), "currency": currency})

    elif imp == "US":
        # Check US Section 301 for China-origin goods & AD/CVD
        sec301_applies = exp == "CN" and any(
            (r.get("restriction_id") == "US_USTR_SECTION_301_CHINA") for r in (trade_restrictions or [])
        )
        if sec301_applies:
            sec301_rate = Decimal("25.0") if hs_code.startswith("8507") else None
            if sec301_rate is not None and customs_value is not None:
                s301_amt = (customs_value * sec301_rate) / Decimal("100")
                extra_duty_sum += s301_amt
                additional_duties_list.append(
                    {
                        "name": "USTR Section 301 Additional Duty (HTSUS 9903.88)",
                        "rate_text": f"{sec301_rate}%",
                        "amount": _q2(s301_amt),
                        "currency": currency,
                    }
                )
                trace.append({"step": "us_section_301", "formula": f"{sec301_rate}% * {_q2(customs_value)}", "result": _q2(s301_amt), "currency": currency})
            else:
                additional_duties_list.append(
                    {
                        "name": "USTR Section 301 Additional Duty (HTSUS 9903.88)",
                        "rate_text": "Applicable (verify exact Chapter 99 subheading rate)",
                        "amount": None,
                        "currency": currency,
                    }
                )

    elif imp == "GB":
        # UK Import VAT 20% on Customs Value + Duty
        vat_pct = Decimal("20")
        vat_txt = str(tariff_comparison.get("vat_or_gst_text") or "")
        m_vat = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*%", vat_txt)
        if m_vat:
            vat_pct = Decimal(m_vat.group(1))
        if customs_value is not None and active_base_duty is not None:
            vat_base = customs_value + active_base_duty
            tax_or_vat_amount = (vat_base * vat_pct) / Decimal("100")
            additional_duties_list.append(
                {
                    "name": "UK Import VAT (standard rate; typically recoverable for VAT-registered importers)",
                    "rate_text": f"{vat_pct}%",
                    "amount": _q2(tax_or_vat_amount),
                    "currency": currency,
                    "recoverable_credit": True,
                }
            )
            trace.append({"step": "uk_import_vat", "formula": f"{vat_pct}% * ({_q2(vat_base)})", "result": _q2(tax_or_vat_amount), "currency": currency})

    # Estimated total non-recoverable customs duty & landed cost
    estimated_total_duty: Optional[Decimal] = None
    if active_base_duty is not None:
        estimated_total_duty = active_base_duty + extra_duty_sum

    estimated_savings: Optional[Decimal] = None
    if standard_duty_amount is not None and preferential_duty_amount is not None:
        estimated_savings = max(Decimal("0"), standard_duty_amount - preferential_duty_amount)

    estimated_landed_cost: Optional[Decimal] = None
    if customs_value is not None and estimated_total_duty is not None:
        estimated_landed_cost = customs_value + estimated_total_duty + (tax_or_vat_amount or Decimal("0"))

    # Optional USD equivalent for corridor comparison
    usd_equiv = convert_amount(db, float(estimated_landed_cost), currency, "USD") if estimated_landed_cost is not None else None

    return {
        "currency": currency,
        "ex_works_price": _q2(exw),
        "fob_value": _q2(fob),
        "customs_value": _q2(customs_value),
        "mfn_rate_pct": _q2(mfn_rate),
        "mfn_rate_text": mfn_text,
        "preferential_rate_pct": _q2(pref_rate),
        "preferential_rate_text": pref_text,
        "standard_duty": _q2(standard_duty_amount),
        "preferential_duty": _q2(preferential_duty_amount),
        "additional_duties": additional_duties_list,
        "estimated_total_duty": _q2(estimated_total_duty),
        "estimated_savings": _q2(estimated_savings),
        "estimated_landed_cost": _q2(estimated_landed_cost),
        "estimated_landed_cost_usd": usd_equiv,
        "assumptions": assumptions,
        "calculation_trace": trace,
    }
