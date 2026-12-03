from fastapi import APIRouter, Depends

from app import carbon
from app.config import SUPABASE_CONFIGURED
from app.db import get_supabase
from app.auth import get_current_user
from app.mock_data import (
    EMISSIONS_TREND, SCOPE_BREAKDOWN, FACILITY_EMISSIONS,
    EMISSIONS_SUMMARY, PERIODS, PRODUCTION_TONNES, RECOMMENDATIONS,
)

router = APIRouter(prefix="/api/emissions", tags=["emissions"])

SCOPE_LABELS = {
    "scope1": "Scope 1 — Direct",
    "scope2": "Scope 2 — Purchased Energy",
    "scope3": "Scope 3 — Value Chain",
}


def _ledger(sb, company_id: str) -> list[dict]:
    """The activity ledger as the engine expects it, straight from Supabase."""
    rows = (
        sb.table("data_entries").select("*")
        .eq("company_id", company_id).order("period").execute().data
    )
    return [
        {
            "period": row["period"],
            "facility": row["facility"],
            "category": row["category"],
            "factor": row["factor_id"],
            "quantity": float(row["value"]),
            "quality": row.get("quality") or "invoiced",
        }
        for row in rows
    ]


def _computed_summary(sb, company_id: str) -> dict:
    ledger = _ledger(sb, company_id)
    if not ledger:
        return EMISSIONS_SUMMARY

    # Annual summary: intensity is annual tCO2e over annual output tonnage.
    output = sum(PRODUCTION_TONNES.values()) or None
    result = carbon.calculate(ledger, output_tonnes=output)

    facilities: dict[str, float] = {}
    for entry in ledger:
        single = carbon.calculate([entry])
        facilities[entry["facility"]] = facilities.get(entry["facility"], 0.0) + (
            single["totals"]["scope1"] + single["totals"]["scope2"]
        )

    return {
        "totalEmissions": result["totals"]["total"],
        "scopeBreakdown": [
            {"name": SCOPE_LABELS[key], "value": result["totals"][key]}
            for key in ("scope1", "scope2", "scope3")
        ],
        "facilityEmissions": [
            {"facility": name, "emissions": round(value, 2)}
            for name, value in sorted(facilities.items(), key=lambda kv: kv[1], reverse=True)
        ],
        "emissionFactors": carbon.FACTORS,
        "recommendations": RECOMMENDATIONS,
        "intensity": result["intensity"],
        "dataQuality": result["dataQuality"],
        "uncertainty": result["uncertainty"],
        "audit": result["audit"],
    }


@router.get("/summary")
def summary(user: dict = Depends(get_current_user)):
    if SUPABASE_CONFIGURED:
        sb = get_supabase()
        # Totals, scope split, facility split, intensity, data quality,
        # uncertainty and the audit hash all come out of the same engine run.
        return _computed_summary(sb, user["company_id"])
    return EMISSIONS_SUMMARY


@router.get("/trend")
def trend(user: dict = Depends(get_current_user)):
    if SUPABASE_CONFIGURED:
        sb = get_supabase()
        result = sb.table("emission_records").select("*").eq("company_id", user["company_id"]).order("period").execute()
        return result.data
    return EMISSIONS_TREND


@router.get("/scope-breakdown")
def scope_breakdown(user: dict = Depends(get_current_user)):
    if SUPABASE_CONFIGURED:
        sb = get_supabase()
        return _computed_summary(sb, user["company_id"])["scopeBreakdown"]
    return SCOPE_BREAKDOWN
