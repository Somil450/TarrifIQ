"""Deterministic Counterfactual & MILP Alternative Sourcing Optimizer for FTA Qualification."""

from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional
import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from app.compliance.origin_rule_engine import evaluate_origin_rule
from app.normalization.hs_normalizer import hs_codes_share_level


def _q2(v: float) -> float:
    return float(Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def analyze_alternative_sourcing(
    rule: Dict[str, Any],
    bom: Dict[str, Any],
    eval_res: Dict[str, Any],
    de_minimis_pct: Optional[float] = None,
    rvc_method_override: Optional[str] = None,
    exporting_country: str = "IN",
    importing_country: str = "GB",
) -> Dict[str, Any]:
    """
    When a product fails preferential FTA qualification (NOT_ELIGIBLE), compute exact deficit,
    tariff-shift blockers, and lawful counterfactual sourcing scenarios using SciPy MILP,
    re-running the deterministic origin rule engine on every proposed change.
    """
    outcome = eval_res.get("outcome")
    rvc_res = eval_res.get("rvc_result") or {}
    shift_res = eval_res.get("tariff_shift_result") or {}

    if outcome == "ELIGIBLE":
        return {
            "optimization_needed": False,
            "current_outcome": outcome,
            "value_content_deficit": None,
            "scenarios": [],
            "disclaimer": "Product already qualifies under the applicable origin rule.",
        }

    if outcome != "NOT_ELIGIBLE":
        return {
            "optimization_needed": False,
            "current_outcome": outcome,
            "value_content_deficit": None,
            "scenarios": [],
            "disclaimer": f"Alternative sourcing optimization requires complete BOM data and a NOT_ELIGIBLE determination (current: {outcome}).",
        }

    components = bom.get("components") or []
    denom = float(rvc_res.get("denominator") or bom.get("ex_works_price") or bom.get("fob_value") or bom.get("final_product_value") or 0.0)
    threshold = rvc_res.get("threshold_pct")
    method = (rvc_method_override or rvc_res.get("method") or rule.get("rvc_method") or "BUILD_DOWN").upper()
    curr = bom.get("currency", "INR")

    non_orig = [
        c for c in components
        if (c.get("origin_status") or "").upper() == "NON_ORIGINATING" and c.get("component_cost") is not None
    ]
    current_vnm = sum(float(c["component_cost"]) for c in non_orig)
    current_vom = sum(
        float(c["component_cost"]) for c in components
        if (c.get("origin_status") or "").upper() == "ORIGINATING" and c.get("component_cost") is not None
    )

    deficit_info: Optional[Dict[str, Any]] = None
    vnm_reduction_needed = 0.0
    if rvc_res.get("applicable") and threshold is not None and denom > 0:
        if method == "MAX_NOM":
            max_vnm = denom * (float(threshold) / 100.0)
            vnm_reduction_needed = max(0.0, current_vnm - max_vnm)
            deficit_info = {
                "method": method,
                "required_threshold_pct": threshold,
                "current_pct": rvc_res.get("calculated_pct"),
                "denominator": _q2(denom),
                "current_vnm": _q2(current_vnm),
                "max_permitted_vnm": _q2(max_vnm),
                "required_vnm_reduction": _q2(vnm_reduction_needed),
                "currency": curr,
            }
        elif method == "BUILD_UP":
            min_vom = denom * (float(threshold) / 100.0)
            vom_needed = max(0.0, min_vom - current_vom)
            vnm_reduction_needed = vom_needed
            deficit_info = {
                "method": method,
                "required_threshold_pct": threshold,
                "current_pct": rvc_res.get("calculated_pct"),
                "denominator": _q2(denom),
                "current_vom": _q2(current_vom),
                "min_required_vom": _q2(min_vom),
                "required_qualifying_value_increase": _q2(vom_needed),
                "currency": curr,
            }
        else:
            # BUILD_DOWN / EX_WORKS / NET_COST
            max_vnm = denom * (1.0 - float(threshold) / 100.0)
            vnm_reduction_needed = max(0.0, current_vnm - max_vnm)
            deficit_info = {
                "method": method,
                "required_threshold_pct": threshold,
                "current_pct": rvc_res.get("calculated_pct"),
                "denominator": _q2(denom),
                "current_vnm": _q2(current_vnm),
                "max_permitted_vnm": _q2(max_vnm),
                "required_vnm_reduction": _q2(vnm_reduction_needed),
                "currency": curr,
            }

    shift_blockers = [fc["component_name"] for fc in (shift_res.get("failing_components") or [])]
    shift_level = rule.get("tariff_shift_level")
    rule_logic = (rule.get("rule_logic") or "AND").upper()

    scenarios: List[Dict[str, Any]] = []

    if non_orig:
        # Build MILP to choose minimum-value subset of non-originating components to re-source lawfully
        n = len(non_orig)
        costs = np.array([float(c["component_cost"]) for c in non_orig], dtype=float)
        # Objective: minimize total re-sourced value (+ tiny penalty per component for fewer supplier switches)
        obj = costs + 1.0

        constraints: List[LinearConstraint] = []
        if rvc_res.get("applicable") and vnm_reduction_needed > 0 and (rule_logic != "OR" or not shift_res.get("applicable")):
            constraints.append(LinearConstraint(costs.reshape(1, -1), lb=vnm_reduction_needed - 1e-6, ub=np.inf))

        # If tariff shift is mandatory (AND/SINGLE), force all shift-blocking components (or enough to get under de minimis)
        if shift_res.get("applicable") and shift_res.get("status") == "FAIL" and rule_logic != "OR":
            blocker_vec = np.array([float(c["component_cost"]) if c.get("component_name") in shift_blockers else 0.0 for c in non_orig])
            total_non_shift = float(blocker_vec.sum())
            dm_limit = (denom * float(de_minimis_pct) / 100.0) if (de_minimis_pct and denom > 0) else 0.0
            shift_reduction_needed = max(0.0, total_non_shift - dm_limit)
            if shift_reduction_needed > 0:
                constraints.append(LinearConstraint(blocker_vec.reshape(1, -1), lb=shift_reduction_needed - 1e-6, ub=np.inf))

        if constraints:
            res = milp(
                c=obj,
                integrality=np.ones(n),
                bounds=Bounds(0, 1),
                constraints=constraints,
            )
            if res.success:
                chosen_idx = [i for i, val in enumerate(res.x) if val > 0.5]
                chosen_comps = [non_orig[i] for i in chosen_idx]
                scenarios.append(
                    _build_verified_scenario(
                        scenario_id="MILP_OPTIMAL_RESOURCING",
                        title=f"Minimum Lawful Re-Sourcing ({len(chosen_comps)} component(s) sourced in {exporting_country} or {importing_country})",
                        chosen_names={c["component_name"] for c in chosen_comps},
                        rule=rule,
                        bom=bom,
                        de_minimis_pct=de_minimis_pct,
                        rvc_method_override=rvc_method_override,
                        target_origin_country=exporting_country,
                        rationale=(
                            f"Re-sourcing {', '.join(c['component_name'] for c in chosen_comps)} to verified originating suppliers "
                            f"reduces non-originating value by {_q2(sum(float(c['component_cost']) for c in chosen_comps))} {curr}."
                        ),
                    )
                )

        # Scenario 2: Bilateral Cumulation scenario (if FTA partner exists, e.g. GB or IN)
        for c in sorted(non_orig, key=lambda x: float(x["component_cost"]), reverse=True)[:2]:
            cname = c["component_name"]
            if scenarios and scenarios[0]["re_sourced_components"] == [cname]:
                continue
            sc = _build_verified_scenario(
                scenario_id=f"COUNTERFACTUAL_{abs(hash(cname)) % 10000}",
                title=f"Source '{cname}' from {exporting_country} (Domestic) or {importing_country} (Bilateral Cumulation)",
                chosen_names={cname},
                rule=rule,
                bom=bom,
                de_minimis_pct=de_minimis_pct,
                rvc_method_override=rvc_method_override,
                target_origin_country=exporting_country,
                rationale=f"Tests replacing non-originating '{cname}' ({_q2(float(c['component_cost']))} {curr}) with a verified originating supplier.",
            )
            scenarios.append(sc)

        # Scenario 3: Partial value / local assembly increase scenario when only RVC failed by a small margin
        if vnm_reduction_needed > 0 and non_orig:
            biggest = max(non_orig, key=lambda x: float(x["component_cost"]))
            if float(biggest["component_cost"]) > vnm_reduction_needed:
                partial_bom = {
                    **bom,
                    "components": [
                        {
                            **comp,
                            "component_cost": _q2(float(comp["component_cost"]) - vnm_reduction_needed),
                        }
                        if comp.get("component_name") == biggest.get("component_name")
                        else comp
                        for comp in components
                    ]
                    + [
                        {
                            "component_name": f"Additional local {exporting_country} value-add / sub-tier localization",
                            "hs_code": bom.get("hs_code"),
                            "country_of_origin": exporting_country,
                            "component_cost": _q2(vnm_reduction_needed),
                            "currency": curr,
                            "origin_status": "ORIGINATING",
                        }
                    ],
                }
                re_eval = evaluate_origin_rule(rule, partial_bom, de_minimis_pct=de_minimis_pct, rvc_method_override=rvc_method_override)
                scenarios.append(
                    {
                        "scenario_id": "MINIMUM_VNM_REDUCTION_TARGET",
                        "title": f"Reduce Non-Originating Value by at least {_q2(vnm_reduction_needed)} {curr}",
                        "re_sourced_components": [biggest["component_name"]],
                        "value_shifted": _q2(vnm_reduction_needed),
                        "currency": curr,
                        "recalculated_outcome": re_eval["outcome"],
                        "recalculated_rvc_pct": (re_eval.get("rvc_result") or {}).get("calculated_pct"),
                        "recalculated_tariff_shift_status": (re_eval.get("tariff_shift_result") or {}).get("status"),
                        "eligible_after_change": re_eval["outcome"] == "ELIGIBLE",
                        "rationale": (
                            f"Assuming fixed EXW price ({_q2(denom)} {curr}), shifting at least {_q2(vnm_reduction_needed)} {curr} "
                            f"from non-originating materials into qualifying domestic value satisfies the {threshold}% threshold."
                        ),
                        "disclaimer": "Illustrative counterfactual scenario assuming unchanged total product value and genuine qualifying production; not a supplier quote.",
                    }
                )

    return {
        "optimization_needed": True,
        "current_outcome": outcome,
        "non_originating_components": [
            {
                "component_name": c.get("component_name"),
                "hs_code": c.get("hs_code"),
                "country_of_origin": c.get("country_of_origin"),
                "cost": c.get("component_cost"),
                "currency": c.get("currency"),
                "blocks_tariff_shift": c.get("component_name") in shift_blockers,
            }
            for c in non_orig
        ],
        "tariff_shift_blockers": shift_blockers,
        "value_content_deficit": deficit_info,
        "scenarios": scenarios,
        "disclaimer": (
            "Counterfactual optimization identifies lawful manufacturing or sourcing changes only. "
            "TarrifIQ never recommends origin relabeling, transshipment, or false declarations without real qualifying transformation."
        ),
    }


def _build_verified_scenario(
    scenario_id: str,
    title: str,
    chosen_names: set,
    rule: Dict[str, Any],
    bom: Dict[str, Any],
    de_minimis_pct: Optional[float],
    rvc_method_override: Optional[str],
    target_origin_country: str,
    rationale: str,
) -> Dict[str, Any]:
    curr = bom.get("currency", "INR")
    new_comps = []
    shifted_val = 0.0
    for c in bom.get("components") or []:
        if c.get("component_name") in chosen_names:
            shifted_val += float(c.get("component_cost") or 0.0)
            new_comps.append({**c, "origin_status": "ORIGINATING", "country_of_origin": target_origin_country})
        else:
            new_comps.append(c)

    new_bom = {**bom, "components": new_comps}
    re_eval = evaluate_origin_rule(rule, new_bom, de_minimis_pct=de_minimis_pct, rvc_method_override=rvc_method_override)
    return {
        "scenario_id": scenario_id,
        "title": title,
        "re_sourced_components": sorted(chosen_names),
        "value_shifted": _q2(shifted_val),
        "currency": curr,
        "recalculated_outcome": re_eval["outcome"],
        "recalculated_rvc_pct": (re_eval.get("rvc_result") or {}).get("calculated_pct"),
        "recalculated_tariff_shift_status": (re_eval.get("tariff_shift_result") or {}).get("status"),
        "eligible_after_change": re_eval["outcome"] == "ELIGIBLE",
        "rationale": rationale,
        "disclaimer": "Illustrative counterfactual scenario assuming genuine originating sourcing and documentary proof (Supplier Declaration / CoO).",
    }
