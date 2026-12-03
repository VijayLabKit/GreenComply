import csv
import io

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app import carbon
from app.config import SUPABASE_CONFIGURED
from app.db import get_supabase
from app.auth import get_current_user
from app.pdf import build_pdf
from app.mock_data import (
    BRSR_COMPLETENESS, CBAM_SHIPMENTS, COMPANY, EMISSIONS_TREND,
    ETS_REFERENCE_PRICE, FACILITY_EMISSIONS, KPIS, SCOPE_BREAKDOWN,
    brsr_assessment, log_activity,
)

router = APIRouter(prefix="/api/reports", tags=["reports"])


# ---- BRSR ----

def _brsr_payload() -> dict:
    """
    The BRSR report: Section A/B are company facts, Section C completeness is
    recomputed from the evidence in the vault and the operational data linked
    right now, so uploading a missing policy moves the score immediately.
    """
    snapshot = brsr_assessment()
    return {
        "company": COMPANY,
        "categoryScores": snapshot["categoryScores"],
        "principles": snapshot["principles"],
        "completeness": snapshot["completeness"],
        "status": "draft",
        "method": snapshot["method"],
        "audit": snapshot["audit"],
    }


@router.get("/brsr")
def get_brsr(user: dict = Depends(get_current_user)):
    payload = _brsr_payload()
    if SUPABASE_CONFIGURED:
        sb = get_supabase()
        result = sb.table("brsr_reports").select("*").eq("company_id", user["company_id"]).execute()
        if result.data:
            # Keep the stored row's identity, but never serve a stale score:
            # completeness is always the live calculation.
            return {**result.data[0], **payload}
    return payload


@router.post("/brsr/generate")
def generate_brsr(user: dict = Depends(get_current_user)):
    payload = _brsr_payload()
    record = {
        "company_id": user["company_id"],
        "status": "generated",
        "completeness": payload["completeness"],
        "principles": payload["principles"],
        "category_scores": payload["categoryScores"],
    }
    if SUPABASE_CONFIGURED:
        sb = get_supabase()
        result = sb.table("brsr_reports").upsert(record, on_conflict="company_id").execute()
        generated = result.data[0]
    else:
        generated = {**payload, **record}
    log_activity(
        f"BRSR report regenerated — completeness {payload['completeness']}% "
        f"from linked evidence"
    )
    return generated


@router.get("/brsr/export")
def export_brsr(user: dict = Depends(get_current_user)):
    """Real PDF download, generated from the same live assessment."""
    payload = _brsr_payload()
    principles = payload["principles"]

    sections = [
        ("Section A — General Disclosures", [
            f"Legal name: {COMPANY['name']}",
            f"CIN / GSTIN: {COMPANY['gstin']}",
            f"Sector: {COMPANY['sector']}",
            f"Registered office: {COMPANY['location']}",
            f"Employees: {COMPANY['employees']}",
            f"Turnover (FY25-26): Rs. {COMPANY['turnover_cr']} Cr",
            "Listing status: Unlisted — top supplier disclosure",
        ]),
        ("Section B — Management & Process", [
            "Sustainability oversight sits with a Board-level ESG committee that meets quarterly.",
            "Policies covering environment, labor and human rights are reviewed annually and",
            "published on the company's investor relations page. Grievance redressal is available",
            "to employees, suppliers and local communities via a dedicated channel.",
        ]),
        ("Section C — Principle-wise Performance", [
            f"{p['id']}. {p['title']}: {p['completeness']}% complete "
            f"(evidence {p['evidencePct']}%, data {p['dataPct']}%)"
            + (
                f" — missing evidence: {', '.join(p['evidence']['missing'])}"
                if p["evidence"]["missing"]
                else ""
            )
            for p in principles
        ]),
        ("Completeness by category", [
            f"{c['category']}: {c['score']}%" for c in payload["categoryScores"]
        ]),
        ("Method & audit trail", [
            payload["method"],
            f"Engine: {payload['audit']['engine']}",
            f"Generated: {payload['audit']['generated_at']}",
            f"Audit hash: {payload['audit']['sha256']}",
        ]),
        ("Emissions Summary (12 months)", [
            f"{m['month']}: Scope 1 {m['scope1']} tCO2e, Scope 2 {m['scope2']} tCO2e, "
            f"Scope 3 {m['scope3']} tCO2e"
            for m in EMISSIONS_TREND
        ]),
        ("Scope & Facility Breakdown (current period)", [
            *(f"{s['name']}: {s['value']} tCO2e" for s in SCOPE_BREAKDOWN),
            "",
            *(f"{f['facility']}: {f['emissions']} tCO2e" for f in FACILITY_EMISSIONS),
        ]),
        ("Compliance Snapshot", [
            f"Overall compliance score: {KPIS['complianceScore']}%",
            f"Open risk flags: {KPIS['riskFlags']}",
            f"Reports due: {KPIS['reportsDue']} ({KPIS['nextDeadline']})",
            f"BRSR completeness: {BRSR_COMPLETENESS}%",
        ]),
    ]
    pdf = build_pdf(
        "BRSR Annual Report FY25-26",
        f"{COMPANY['name']} - generated by GreenComply",
        sections,
    )
    log_activity("BRSR Annual Report PDF exported")
    return StreamingResponse(
        iter([pdf]),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="BRSR_Annual_Report_FY25-26.pdf"'},
    )


# ---- CBAM ----

def _shipment_inputs(rows: list[dict]) -> list[dict]:
    """Normalise stored rows into engine inputs (one shape for DB and demo)."""
    return [
        {
            "id": s.get("id") or s.get("shipment_ref"),
            "product": s.get("product"),
            "tonnes": s.get("tonnes"),
            "embedded": s.get("emissionsPerTonne") or s.get("emissions_per_tonne"),
            "benchmark": s.get("benchmark"),
            "status": s.get("status"),
            "declarationDue": s.get("declarationDue") or s.get("declaration_due"),
        }
        for s in rows
    ]


def _normalise_shipment(s: dict) -> dict:
    base = _shipment_inputs([s])[0]
    return {
        "id": base["id"],
        "product": base["product"],
        "tonnes": base["tonnes"],
        "emissionsPerTonne": base["embedded"],
        "benchmark": base["benchmark"],
        "status": base["status"],
        "declarationDue": base["declarationDue"],
    }


@router.get("/cbam")
def get_cbam(user: dict = Depends(get_current_user)):
    if SUPABASE_CONFIGURED:
        sb = get_supabase()
        result = (
            sb.table("cbam_declarations")
            .select("*")
            .eq("company_id", user["company_id"])
            .order("shipment_ref")
            .execute()
        )
        rows = [_normalise_shipment(s) for s in result.data]
    else:
        rows = CBAM_SHIPMENTS

    # Certificate obligation is computed here, not read from a stored column, so
    # the declaration and the dashboard can never disagree.
    declaration = carbon.cbam_declaration(
        _shipment_inputs(rows), ets_price=ETS_REFERENCE_PRICE, year=2026
    )
    by_id = {row["id"]: row for row in declaration["shipments"]}
    return [
        {
            **row,
            **{
                k: v
                for k, v in by_id.get(row["id"], {}).items()
                if k in ("chargeableTonnes", "costAtFullPhase")
            },
            "certificateCost": by_id.get(row["id"], {}).get("cost"),
            "benchmarkUsed": by_id.get(row["id"], {}).get("benchmark"),
        }
        for row in rows
    ]


@router.post("/cbam/generate")
def generate_cbam(user: dict = Depends(get_current_user)):
    rows = CBAM_SHIPMENTS
    declaration = carbon.cbam_declaration(
        _shipment_inputs(rows), ets_price=ETS_REFERENCE_PRICE, year=2026
    )
    record = {
        "company_id": user["company_id"],
        "totalCost": declaration["totals"]["cost"],
        "totalCostAtFullPhase": declaration["totals"]["costAtFullPhase"],
        "totalTonnes": declaration["totals"]["tonnes"],
        "certificateSharePct": declaration["certificateSharePct"],
        "year": declaration["year"],
        "auditHash": declaration["audit"]["sha256"],
    }
    log_activity(
        f"CBAM declaration regenerated — {declaration['certificateSharePct']}% certificate "
        f"share, EUR {declaration['totals']['cost']:,} due for {declaration['year']}"
    )
    return {"shipments": rows, **record}


@router.get("/cbam/export")
def export_cbam(user: dict = Depends(get_current_user)):
    """CSV in a CBAM-declaration layout, with the computed certificate obligation."""
    declaration = carbon.cbam_declaration(
        _shipment_inputs(CBAM_SHIPMENTS), ets_price=ETS_REFERENCE_PRICE, year=2026
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "shipment_id", "goods_description", "net_mass_tonnes",
        "embedded_emissions_tco2e_per_tonne", "benchmark_tco2e_per_tonne",
        "certificate_share_pct", "chargeable_emissions_tco2e",
        "certificate_cost_eur", "cost_at_full_phase_eur",
        "declaration_due", "status",
    ])
    for s in declaration["shipments"]:
        writer.writerow([
            s["id"], s["product"], s["tonnes"], s["embeddedPerTonne"],
            s["benchmark"], s["certificateSharePct"], s["chargeableTonnes"],
            s["cost"], s["costAtFullPhase"], s["declarationDue"], s["status"],
        ])
    writer.writerow([])
    t = declaration["totals"]
    writer.writerow([
        "TOTAL", "", t["tonnes"], t["effectivePerTonne"], "",
        declaration["certificateSharePct"], t["chargeableTonnes"],
        t["cost"], t["costAtFullPhase"], "", "",
    ])
    writer.writerow([])
    writer.writerow(["ETS reference price (EUR/tCO2e)", declaration["etsPrice"]])
    writer.writerow(["Certificate share in year", declaration["year"], f"{declaration['certificateSharePct']}%"])
    writer.writerow(["Audit hash", declaration["audit"]["sha256"]])
    log_activity("CBAM declaration CSV exported (with computed certificate obligation)")
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="CBAM_Declaration_Q3_2026.csv"'},
    )
