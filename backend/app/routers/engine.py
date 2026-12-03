from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import carbon
from app.auth import get_current_user
from app.mock_data import (
    ACTIVITY_LEDGER, ETS_REFERENCE_PRICE, PERIODS, PRODUCTION_TONNES,
    _suppliers_state, brsr_assessment,
)

router = APIRouter(prefix="/api/engine", tags=["engine"])

MAX_ENTRIES = 500


class CalculateRequest(BaseModel):
    entries: list[dict] = Field(default_factory=list)
    outputTonnes: float | None = None
    marketBasedGridFactor: float | None = None


class CbamRequest(BaseModel):
    shipments: list[dict] = Field(default_factory=list)
    etsPrice: float = ETS_REFERENCE_PRICE
    year: int = 2026
    benchmarkOverrides: dict[str, float] = Field(default_factory=dict)


class SupplierRiskRequest(BaseModel):
    suppliers: list[dict] = Field(default_factory=list)


def _guard(entries: list[dict]) -> None:
    if len(entries) > MAX_ENTRIES:
        raise HTTPException(status_code=413, detail=f"At most {MAX_ENTRIES} activity lines per request")


@router.get("/catalogue")
def catalogue(user: dict = Depends(get_current_user)):
    """Emission factor library with provenance, GWP values and data-quality rules."""
    return {
        **carbon.factor_catalogue(),
        "cbam": {
            "benchmarks": carbon.CBAM_BENCHMARKS,
            "schedule": [
                {"year": y, "certificateSharePct": p}
                for y, p in sorted(carbon.FREE_ALLOCATION_PHASE_DOWN.items())
            ],
            "notes": carbon.CBAM_NOTES,
        },
        "riskModel": carbon.RISK_MODEL,
        "brsr": {
            "requirements": carbon.BRSR_PRINCIPLE_REQUIREMENTS,
            "evidenceWeight": carbon.EVIDENCE_WEIGHT,
        },
    }


@router.get("/ledger")
def ledger(user: dict = Depends(get_current_user)):
    """The seeded activity ledger plus its calculation — seeds the engine page."""
    return {
        "periods": [{"period": p, "label": label} for p, label in PERIODS],
        "entries": ACTIVITY_LEDGER,
        "outputTonnes": PRODUCTION_TONNES[PERIODS[-1][0]],
        "result": carbon.calculate(
            ACTIVITY_LEDGER, output_tonnes=PRODUCTION_TONNES[PERIODS[-1][0]]
        ),
    }


@router.post("/calculate")
def calculate(body: CalculateRequest, user: dict = Depends(get_current_user)):
    """Activity data in, scope 1/2/3 tCO2e out (with quality, uncertainty, audit hash)."""
    _guard(body.entries)
    return carbon.calculate(
        body.entries,
        output_tonnes=body.outputTonnes,
        market_based_grid_factor=body.marketBasedGridFactor,
    )


@router.post("/cbam")
def cbam(body: CbamRequest, user: dict = Depends(get_current_user)):
    """
    CBAM certificate obligation for a shipment ledger: embedded emissions,
    benchmark comparison, free-allocation phase-down share and cost.
    """
    _guard(body.shipments)
    if body.etsPrice < 0:
        raise HTTPException(status_code=422, detail="ETS price cannot be negative")
    if not 2023 <= body.year <= 2040:
        raise HTTPException(status_code=422, detail="Year must be between 2023 and 2040")
    return carbon.cbam_declaration(
        body.shipments,
        ets_price=body.etsPrice,
        year=body.year,
        benchmark_overrides=body.benchmarkOverrides,
    )


@router.get("/suppliers/risk")
def supplier_risk(user: dict = Depends(get_current_user)):
    """Risk index for the current supplier directory, with per-component drivers."""
    return carbon.assess_suppliers(_suppliers_state)


@router.post("/suppliers/risk")
def score_suppliers(body: SupplierRiskRequest, user: dict = Depends(get_current_user)):
    _guard(body.suppliers)
    return carbon.assess_suppliers(body.suppliers)


@router.get("/brsr")
def brsr(user: dict = Depends(get_current_user)):
    """
    Principle-wise BRSR completeness recomputed from the evidence in the vault
    and the operational data linked right now — upload proof and it moves.
    """
    return brsr_assessment()
