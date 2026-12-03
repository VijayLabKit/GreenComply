"""
GreenComply carbon accounting engine
====================================

One calculation layer that every screen reads from. Nothing the product
shows is hardcoded per page: emissions are activity data multiplied by a
published emission factor, and the report exports are generated from the
same arithmetic that the dashboard renders.

Standards and references implemented here
-----------------------------------------
* GHG Protocol Corporate Standard — scope 1 / 2 / 3 classification, and the
  mandatory *dual reporting* of scope 2 (location-based + market-based).
* IPCC AR6 (2021) GWP-100 values — used to normalise CH4 / N2O to CO2e.
* CEA CO2 Baseline Database (India) — location-based grid emission factor.
* UK DESNZ / DEFRA GHG conversion factors — stationary combustion, freight
  and water/waste factors.
* Regulation (EU) 2023/956 (CBAM) + Implementing Regulation (EU) 2023/1773 —
  embedded emissions per tonne of goods, benchmark comparison.
* Directive (EU) 2023/959 — free-allocation phase-down schedule, i.e. the
  share of embedded emissions for which CBAM certificates must be
  surrendered (2.5% in 2026 rising to 100% by 2034).
* SEBI BRSR / NGRBC — principle-wise completeness derived from the evidence
  and operational data actually linked to the company.

Design rules
------------
1. Factors ship as *defaults with provenance* (source, reference year,
   uncertainty). A caller may override a factor; overrides are recorded in
   the returned audit trail so a filed report can be re-derived later.
2. The engine is pure: no I/O, no globals mutated. Same input → same output
   → same audit hash, which is what makes the reports tamper-evident.
3. Numbers are rounded only at the edge, never mid-calculation.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from math import sqrt

ENGINE_VERSION = "1.0.0"

# IPCC AR6 (2021) 100-year global warming potentials.
GWP_100 = {
    "co2": 1.0,
    "ch4": 29.8,   # fossil methane, AR6 GWP-100
    "n2o": 273.0,
}


# ── Activity data quality ────────────────────────────────────────────────
# Quality of the activity quantity itself, not of the factor. "measured" is
# a metered reading or calibrated weighbridge ticket; "invoiced" is a
# supplier invoice / utility bill; "estimated" is a pro-rated or assumed
# figure and carries the largest penalty.
QUALITY_SCORE = {"measured": 1.0, "invoiced": 0.85, "estimated": 0.5}
QUALITY_UNCERTAINTY_PCT = {"measured": 0.0, "invoiced": 3.0, "estimated": 15.0}


# ── Emission factor library ──────────────────────────────────────────────
# factor = kgCO2e per `unit` of `activity`.
FACTORS = [
    {
        "id": "grid_india",
        "label": "Purchased electricity — India grid (location-based)",
        "scope": 2,
        "unit": "kWh",
        "factor": 0.79,
        "source": "CEA CO2 Baseline Database for the Indian Power Sector",
        "reference_year": 2024,
        "uncertainty_pct": 8,
        "data_class": "published",
        "note": "Override with your DISCOM / state grid factor or a supplier-specific rate for market-based reporting.",
    },
    {
        "id": "diesel",
        "label": "Diesel — generators, furnaces, fleet",
        "scope": 1,
        "unit": "L",
        "factor": 2.68,
        "source": "UK DESNZ / DEFRA GHG conversion factors (diesel, gross CV)",
        "reference_year": 2023,
        "uncertainty_pct": 5,
        "data_class": "published",
        "note": "CO2 plus CH4 / N2O at AR6 GWP-100.",
    },
    {
        "id": "coal_bituminous",
        "label": "Coal — industrial bituminous",
        "scope": 1,
        "unit": "kg",
        "factor": 2.42,
        "source": "IPCC 2006 Guidelines, Vol. 2 (stationary combustion)",
        "reference_year": 2006,
        "uncertainty_pct": 7,
        "data_class": "published",
        "note": "Default net calorific value; replace with your lab-tested GCV for a tighter figure.",
    },
    {
        "id": "natural_gas",
        "label": "Natural gas — combustion",
        "scope": 1,
        "unit": "m3",
        "factor": 2.02,
        "source": "IPCC 2006 Guidelines, Vol. 2 (stationary combustion)",
        "reference_year": 2006,
        "uncertainty_pct": 5,
        "data_class": "published",
    },
    {
        "id": "lpg",
        "label": "LPG — combustion",
        "scope": 1,
        "unit": "kg",
        "factor": 2.94,
        "source": "UK DESNZ / DEFRA GHG conversion factors",
        "reference_year": 2023,
        "uncertainty_pct": 5,
        "data_class": "published",
    },
    {
        "id": "furnace_oil",
        "label": "Furnace oil — combustion",
        "scope": 1,
        "unit": "L",
        "factor": 3.11,
        "source": "IPCC 2006 Guidelines, Vol. 2 (stationary combustion)",
        "reference_year": 2006,
        "uncertainty_pct": 6,
        "data_class": "published",
    },
    {
        "id": "refrigerant_r410a",
        "label": "Refrigerant R-410A — leakage top-up",
        "scope": 1,
        "unit": "kg",
        "factor": 2088.0,
        "source": "IPCC AR4 GWP-100 (R-410A blend)",
        "reference_year": 2007,
        "uncertainty_pct": 10,
        "data_class": "published",
        "note": "Fugitive emissions; only the quantity recharged counts as leaked.",
    },
    {
        "id": "freight_road",
        "label": "Road freight — diesel HGV",
        "scope": 3,
        "unit": "tonne-km",
        "factor": 0.12,
        "source": "UK DESNZ / DEFRA freight conversion factors (rigid + artic average)",
        "reference_year": 2023,
        "uncertainty_pct": 20,
        "data_class": "published",
        "note": "Category 4 (upstream transport). Use actual tonne-km from dispatch records where available.",
    },
    {
        "id": "purchased_steel",
        "label": "Purchased steel scrap / billets (cradle-to-gate)",
        "scope": 3,
        "unit": "tonne",
        "factor": 1850.0,
        "source": "Worldsteel LCI average — replace with supplier-specific EPD",
        "reference_year": 2022,
        "uncertainty_pct": 25,
        "data_class": "supplier",
        "note": "Category 1 (purchased goods). Supplier-specific data removes most of this uncertainty.",
    },
    {
        "id": "waste_landfill",
        "label": "Waste — mixed, to landfill",
        "scope": 3,
        "unit": "kg",
        "factor": 0.45,
        "source": "UK DESNZ / DEFRA waste disposal factors",
        "reference_year": 2023,
        "uncertainty_pct": 30,
        "data_class": "published",
        "note": "Category 5. Hazardous waste and recycling carry materially different factors.",
    },
    {
        "id": "water_supply",
        "label": "Water — supply and treatment",
        "scope": 3,
        "unit": "m3",
        "factor": 0.34,
        "source": "UK DESNZ / DEFRA water supply and treatment factors",
        "reference_year": 2023,
        "uncertainty_pct": 15,
        "data_class": "published",
    },
]

FACTOR_BY_ID = {f["id"]: f for f in FACTORS}
FACTOR_SOURCES = sorted({f["source"] for f in FACTORS})

FACTOR_CONFIDENCE = {"published": 100, "supplier": 80, "override": 90, "default": 60}


def factor_catalogue() -> dict:
    """The factor library with its provenance, for API + UI display."""
    return {
        "engine": f"greencomply-carbon/{ENGINE_VERSION}",
        "gwp100": GWP_100,
        "factors": FACTORS,
        "sources": FACTOR_SOURCES,
        "quality": {
            "levels": list(QUALITY_SCORE.keys()),
            "score": QUALITY_SCORE,
            "uncertaintyPct": QUALITY_UNCERTAINTY_PCT,
        },
        "method": "Emissions (tCO2e) = quantity x factor / 1000, weighted-averaged by scope.",
    }


# ── Helpers ─────────────────────────────────────────────────────────────

def _r(value: float, places: int = 2) -> float:
    return round(float(value), places)


def _audit(core: dict) -> dict:
    """Deterministic, tamper-evident fingerprint of a calculation."""
    blob = json.dumps(core, sort_keys=True, separators=(",", ":"), default=str)
    return {
        "sha256": hashlib.sha256(blob.encode("utf-8")).hexdigest(),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "engine": f"greencomply-carbon/{ENGINE_VERSION}",
        "method": "SHA-256 over the canonical JSON of inputs and computed outputs",
    }


def _quality_label(score: float) -> tuple[str, str]:
    if score >= 90:
        return "A", "Audit-grade"
    if score >= 80:
        return "B", "Good — minor gaps"
    if score >= 65:
        return "C", "Estimated share is material"
    return "D", "Assurance risk"


# ── Scope 1 / 2 / 3 calculation ─────────────────────────────────────────

def calculate(
    entries: list[dict],
    output_tonnes: float | None = None,
    market_based_grid_factor: float | None = None,
) -> dict:
    """
    Activity data -> tCO2e by scope, facility and category.

    Each entry: {facility, factor, quantity, quality?, period?, category?,
                 factor_override?, override_source?}
    All quantities are in the factor's own unit (kWh, L, kg, m3, tonne,
    tonne-km).
    """
    rows: list[dict] = []
    warnings: list[str] = []
    by_facility: dict[str, dict] = {}
    scope_totals = {1: 0.0, 2: 0.0, 3: 0.0}
    scope2_market = 0.0
    weighted_quality = 0.0
    weighted_variance = 0.0
    estimated_share = 0.0
    category_totals: dict[str, float] = {}

    for raw in entries or []:
        factor_id = (raw.get("factor") or "").strip()
        base = FACTOR_BY_ID.get(factor_id)
        if base is None:
            warnings.append(f"Unknown emission factor '{factor_id}' — entry skipped.")
            continue

        try:
            quantity = float(raw.get("quantity") or 0)
        except (TypeError, ValueError):
            warnings.append(f"Non-numeric quantity for '{base['label']}' — entry skipped.")
            continue

        if quantity <= 0:
            continue

        factor = base
        override = raw.get("factor_override")
        if override is not None:
            try:
                override_value = float(override)
            except (TypeError, ValueError):
                override_value = None
            if override_value is not None and override_value >= 0:
                factor = {
                    **base,
                    "factor": override_value,
                    "data_class": "override",
                    "source": raw.get("override_source") or "Operator override",
                    "uncertainty_pct": 2,
                }

        quality = (raw.get("quality") or "invoiced").lower()
        if quality not in QUALITY_SCORE:
            warnings.append(f"Unknown data quality '{quality}' — treated as invoiced.")
            quality = "invoiced"

        kg = quantity * float(factor["factor"])
        tonnes = kg / 1000.0
        scope = int(factor["scope"])
        scope_totals[scope] += tonnes

        facility = raw.get("facility") or "Unassigned"
        bucket = by_facility.setdefault(
            facility, {"facility": facility, "scope1": 0.0, "scope2": 0.0, "scope3": 0.0}
        )
        bucket[f"scope{scope}"] += tonnes

        category = raw.get("category") or factor["label"]
        category_totals[category] = category_totals.get(category, 0.0) + tonnes

        entry_uncertainty = float(factor["uncertainty_pct"]) + QUALITY_UNCERTAINTY_PCT[quality]
        rows.append(
            {
                "facility": facility,
                "period": raw.get("period"),
                "category": category,
                "factor_id": factor["id"],
                "quantity": _r(quantity, 4),
                "unit": factor["unit"],
                "factor_used": factor["factor"],
                "co2e_tonnes": tonnes,
                "quality": quality,
                "uncertainty_pct": _r(entry_uncertainty, 1),
                "factor": {
                    "label": factor["label"],
                    "source": factor["source"],
                    "reference_year": factor["reference_year"],
                    "data_class": factor["data_class"],
                },
            }
        )

        if scope == 2 and factor["id"] == "grid_india" and market_based_grid_factor:
            scope2_market += quantity * float(market_based_grid_factor) / 1000.0

    total = sum(scope_totals.values())

    if total > 0:
        for row in rows:
            row["co2e_tonnes"] = _r(row["co2e_tonnes"])
            contribution = _r(100 * row["co2e_tonnes"] / total, 1) if total else 0.0
            row["share_pct"] = contribution
            weighted_quality += row["co2e_tonnes"] * (
                0.6 * FACTOR_CONFIDENCE.get(row["factor"]["data_class"], 60)
                + 0.4 * 100 * QUALITY_SCORE[row["quality"]]
            )
            weighted_variance += (row["co2e_tonnes"] * row["uncertainty_pct"]) ** 2
            if row["quality"] == "estimated":
                estimated_share += row["co2e_tonnes"]

    quality_score = _r(weighted_quality / total, 1) if total else 0.0
    grade, grade_label = _quality_label(quality_score)
    uncertainty_pct = _r(sqrt(weighted_variance) / total, 1) if total else 0.0

    if estimated_share and total and estimated_share / total > 0.15:
        warnings.append(
            f"{_r(100 * estimated_share / total, 0)}% of reported emissions rest on estimated activity data."
        )
    if scope_totals[3] == 0:
        warnings.append(
            "No scope 3 activity recorded — value-chain emissions are likely understated."
        )
    if not any(r["factor"]["data_class"] == "supplier" for r in rows):
        warnings.append(
            "No supplier-specific factors in use — scope 3 relies on industry averages."
        )

    facilities = sorted(
        (
            {
                "facility": v["facility"],
                "scope1": _r(v["scope1"]),
                "scope2": _r(v["scope2"]),
                "scope3": _r(v["scope3"]),
                "total": _r(v["scope1"] + v["scope2"] + v["scope3"]),
            }
            for v in by_facility.values()
        ),
        key=lambda f: f["total"],
        reverse=True,
    )

    scope2_location = scope_totals[2]
    market_total = total - scope2_location + scope2_market
    intensity = _r(total / float(output_tonnes), 3) if output_tonnes else None

    core = {
        "entries": [
            {
                k: raw.get(k)
                for k in ("facility", "factor", "quantity", "quality", "period", "factor_override")
            }
            for raw in entries or []
        ],
        "output_tonnes": output_tonnes,
        "market_based_grid_factor": market_based_grid_factor,
        "totals": {
            "scope1": _r(scope_totals[1]),
            "scope2": _r(scope2_location),
            "scope3": _r(scope_totals[3]),
            "total": _r(total),
        },
    }

    return {
        "totals": {
            **core["totals"],
            "scope2MarketBased": _r(scope2_market),
            "totalMarketBased": _r(market_total),
        },
        "entries": rows,
        "facilities": facilities,
        "categories": sorted(
            ({"category": k, "co2e_tonnes": _r(v)} for k, v in category_totals.items()),
            key=lambda c: c["co2e_tonnes"],
            reverse=True,
        ),
        "intensity": {
            "outputTonnes": _r(output_tonnes, 2) if output_tonnes else None,
            "tco2ePerTonne": intensity,
        },
        "dataQuality": {
            "score": quality_score,
            "grade": grade,
            "label": grade_label,
            "estimatedSharePct": _r(100 * estimated_share / total, 1) if total else 0.0,
            "weighting": "emission-weighted: 60% factor provenance confidence, 40% activity data quality",
        },
        "uncertainty": {
            "pct": uncertainty_pct,
            "low": _r(total * (1 - uncertainty_pct / 100)),
            "high": _r(total * (1 + uncertainty_pct / 100)),
            "method": "quadrature sum of per-line factor + activity-data uncertainty, normalised by total",
        },
        "facts": {"gwp100": GWP_100, "engine": f"greencomply-carbon/{ENGINE_VERSION}"},
        "warnings": warnings,
        "audit": _audit(core),
    }


# ── CBAM ────────────────────────────────────────────────────────────────
# Benchmark = free-allocation benchmark embedded emissions for the product
# (tCO2e per tonne). Used to show how far a shipment sits above or below the
# EU industry benchmark. Editable by the operator — verify against the
# current implementing regulation before filing.
CBAM_BENCHMARKS = {
    "cement_clinker": {"label": "Cement — clinker", "benchmark": 0.86},
    "steel_crude": {"label": "Iron & steel — crude steel", "benchmark": 1.406},
    "aluminium_unwrought": {"label": "Aluminium — unwrought", "benchmark": 1.464},
    "fertiliser_ammonia": {"label": "Fertiliser — ammonia", "benchmark": 1.650},
    "hydrogen": {"label": "Hydrogen", "benchmark": 6.840},
}

# Share of embedded emissions that requires CBAM certificates: the free
# allocation given to EU producers is phased out from 2026 to 2034, so the
# declarant pays for that growing share.
FREE_ALLOCATION_PHASE_DOWN = {
    2025: 0.0,     # transitional period — reporting only, no certificates
    2026: 2.5,
    2027: 5.0,
    2028: 10.0,
    2029: 22.5,
    2030: 48.5,
    2031: 61.0,
    2032: 73.5,
    2033: 86.0,
    2034: 100.0,
}

CBAM_NOTES = [
    "Certificate share is the free-allocation phase-down percentage: 2.5% in 2026 rising to 100% in 2034 (Directive (EU) 2023/959).",
    "Embedded emissions are per tonne of goods and include direct emissions plus relevant precursors.",
    "Benchmarks are reference values for comparison and are editable — confirm them against the current implementing regulation before filing.",
    "The transitional period (to end-2025) carries reporting duties only; the definitive regime starts 1 January 2026.",
]


def allocation_share(year: int) -> float:
    """Percentage of embedded emissions requiring certificates in `year`."""
    if year in FREE_ALLOCATION_PHASE_DOWN:
        return FREE_ALLOCATION_PHASE_DOWN[year]
    if year < 2026:
        return 0.0
    return 100.0


def cbam_declaration(
    shipments: list[dict],
    ets_price: float,
    year: int = 2026,
    benchmark_overrides: dict | None = None,
) -> dict:
    """
    Shipment ledger -> certificate obligation.

    Each shipment: {id, product, tonnes, embedded (tCO2e/t), benchmark?}
    Certificate cost = embedded x tonnes x certificate_share x ETS price.
    """
    overrides = benchmark_overrides or {}
    share_pct = allocation_share(year)
    rows: list[dict] = []
    warnings: list[str] = []

    total_tonnes = 0.0
    total_embedded = 0.0
    total_chargeable = 0.0
    total_cost = 0.0
    full_cost = 0.0

    for s in shipments or []:
        try:
            tonnes = float(s.get("tonnes") or 0)
            embedded = float(s.get("embedded") or 0)
        except (TypeError, ValueError):
            warnings.append(f"Shipment {s.get('id', '?')} has non-numeric mass/emissions — skipped.")
            continue
        if tonnes <= 0 or embedded < 0:
            continue

        key = s.get("benchmark") or "steel_crude"
        if key in overrides:
            benchmark = float(overrides[key])
            source = "operator override"
        else:
            benchmark = CBAM_BENCHMARKS.get(key, CBAM_BENCHMARKS["steel_crude"])["benchmark"]
            source = "EU CBAM benchmark reference"
        if key not in CBAM_BENCHMARKS:
            warnings.append(f"No benchmark mapped for '{s.get('id')}' — crude steel used.")

        embedded_tonnes = tonnes * embedded
        chargeable_tonnes = embedded_tonnes * share_pct / 100.0
        cost = chargeable_tonnes * float(ets_price)
        cost_at_full = embedded_tonnes * float(ets_price)

        total_tonnes += tonnes
        total_embedded += embedded_tonnes
        total_chargeable += chargeable_tonnes
        total_cost += cost
        full_cost += cost_at_full

        rows.append(
            {
                "id": s.get("id"),
                "product": s.get("product"),
                "benchmark_key": key,
                "tonnes": _r(tonnes, 2),
                "embeddedPerTonne": _r(embedded, 3),
                "embeddedTonnes": _r(embedded_tonnes),
                "benchmark": benchmark,
                "benchmarkSource": source,
                "vsBenchmarkPct": _r(100 * (embedded - benchmark) / benchmark, 1) if benchmark else None,
                "certificateSharePct": share_pct,
                "chargeableTonnes": _r(chargeable_tonnes),
                "cost": _r(cost),
                "costAtFullPhase": _r(cost_at_full),
                "status": s.get("status"),
                "declarationDue": s.get("declarationDue"),
            }
        )

    if year < 2026:
        warnings.append("Transitional period: reporting only, no certificates are due.")
    if share_pct < 100:
        warnings.append(
            f"Certificate share is {share_pct}% in {year}; the full embedded emissions become payable by 2034."
        )

    core = {
        "shipments": [
            {
                "id": s.get("id"),
                "tonnes": s.get("tonnes"),
                "embedded": s.get("embedded"),
                "benchmark": s.get("benchmark"),
            }
            for s in shipments or []
        ],
        "ets_price": ets_price,
        "year": year,
        "overrides": overrides,
    }

    return {
        "year": year,
        "phase": "transitional" if year < 2026 else "definitive",
        "etsPrice": _r(ets_price, 2),
        "certificateSharePct": share_pct,
        "shipments": rows,
        "totals": {
            "tonnes": _r(total_tonnes, 2),
            "embeddedTonnes": _r(total_embedded),
            "chargeableTonnes": _r(total_chargeable),
            "cost": _r(total_cost),
            "costAtFullPhase": _r(full_cost),
            "effectivePerTonne": _r(total_embedded / total_tonnes, 3) if total_tonnes else None,
        },
        "schedule": [{"year": y, "certificateSharePct": p} for y, p in sorted(FREE_ALLOCATION_PHASE_DOWN.items())],
        "benchmarks": CBAM_BENCHMARKS,
        "notes": CBAM_NOTES,
        "warnings": warnings,
        "audit": _audit(core),
    }


# ── Supplier risk model ─────────────────────────────────────────────────
# Weighted, explainable: every supplier gets a risk index plus the
# contribution of each component, so a procurement decision can be defended.
RISK_MODEL = {
    "weights": {
        "dataCoverage": 0.30,
        "sustainability": 0.35,
        "logistics": 0.15,
        "certification": 0.20,
    },
    "formula": "riskIndex = 100 - sum(weight x componentScore); components scored 0-100 where 100 is best.",
    "thresholds": [
        {"min": 65, "tier": "Critical"},
        {"min": 50, "tier": "High"},
        {"min": 35, "tier": "Medium"},
        {"min": 0, "tier": "Low"},
    ],
}


def _logistics_score(distance_km: float) -> float:
    """Nearby suppliers are easier to verify and audit; score decays with distance."""
    if distance_km <= 0:
        return 100.0
    return max(0.0, 100.0 - (distance_km - 50) / 4.0)


def assess_suppliers(suppliers: list[dict]) -> dict:
    rows = []
    for s in suppliers or []:
        score = float(s.get("sustainabilityScore") or s.get("sustainability_score") or 0)
        distance = float(s.get("distanceKm") or s.get("distance_km") or 0)
        has_data = s.get("hasData")
        if has_data is None:
            has_data = score > 0
        last_days = s.get("lastSubmissionDays")
        if not has_data:
            data_score = 0.0
        elif last_days is None:
            data_score = 100.0
        else:
            data_score = max(0.0, 100.0 - max(0, float(last_days) - 31) * 1.5)

        component_scores = {
            "dataCoverage": data_score,
            "sustainability": max(0.0, min(100.0, score)),
            "logistics": _logistics_score(distance),
            "certification": 100.0 if s.get("certified") else 45.0,
        }
        weights = RISK_MODEL["weights"]
        composite = sum(weights[k] * component_scores[k] for k in weights)
        risk_index = 100.0 - composite
        tier = next(t["tier"] for t in RISK_MODEL["thresholds"] if risk_index >= t["min"])

        rows.append(
            {
                "id": s.get("id"),
                "name": s.get("name"),
                "riskIndex": _r(risk_index, 1),
                "tier": tier,
                "componentScores": {k: _r(v, 1) for k, v in component_scores.items()},
                "contributions": {
                    k: _r(weights[k] * (100 - component_scores[k]), 1) for k in weights
                },
                "drivers": [
                    d
                    for d in (
                        "No emissions data received" if not has_data else None,
                        f"{last_days} days since last submission" if last_days and float(last_days) > 31 else None,
                        "No verified sustainability certificate on file" if not s.get("certified") else None,
                        f"{_r(distance, 0)} km from site" if distance > 150 else None,
                    )
                    if d
                ],
            }
        )

    rows.sort(key=lambda r: r["riskIndex"], reverse=True)
    counts = {t["tier"]: sum(1 for r in rows if r["tier"] == t["tier"]) for t in RISK_MODEL["thresholds"]}
    return {
        "suppliers": rows,
        "portfolioRisk": _r(sum(r["riskIndex"] for r in rows) / len(rows), 1) if rows else 0.0,
        "tiers": counts,
        "model": RISK_MODEL,
    }


# ── BRSR completeness ──────────────────────────────────────────────────
# Completeness is derived, not typed in: half from the evidence actually in
# the vault (each principle names the artefacts that satisfy it) and half from
# the completeness of the operational data that feeds that principle.
BRSR_PRINCIPLE_REQUIREMENTS = [
    {
        "id": 1,
        "title": "Ethics, Transparency & Accountability",
        "category": "Governance",
        "evidence": ["ethics", "code of conduct", "anti-bribery", "whistle"],
        "data": ["labor"],
    },
    {
        "id": 2,
        "title": "Safe & Sustainable Products",
        "category": "Social",
        "evidence": ["product", "quality", "safety"],
        "data": ["raw_material"],
    },
    {
        "id": 3,
        "title": "Employee Wellbeing",
        "category": "Social",
        "evidence": ["employee", "welfare", "training"],
        "data": ["labor"],
    },
    {
        "id": 4,
        "title": "Stakeholder Responsiveness",
        "category": "Social",
        "evidence": ["grievance", "stakeholder", "community"],
        "data": ["water", "waste"],
    },
    {
        "id": 5,
        "title": "Human Rights",
        "category": "Social",
        "evidence": ["human rights", "supplier audit", "due diligence"],
        "data": ["transport", "raw_material"],
    },
    {
        "id": 6,
        "title": "Environment Protection",
        "category": "Environment",
        "evidence": ["iso 14001", "environment", "emission"],
        "data": ["electricity", "fuel", "water", "waste"],
    },
    {
        "id": 7,
        "title": "Public & Regulatory Policy",
        "category": "Governance",
        "evidence": ["policy", "regulatory", "advocacy"],
        "data": ["labor"],
    },
    {
        "id": 8,
        "title": "Inclusive Growth",
        "category": "Social",
        "evidence": ["local procurement", "msme", "inclusive", "apprentice"],
        "data": ["raw_material"],
    },
    {
        "id": 9,
        "title": "Consumer Value",
        "category": "Governance",
        "evidence": ["customer", "consumer", "label"],
        "data": ["waste"],
    },
]


# Operational data carries most of the weight: an artefact alone does not
# make a disclosure truthful, it needs the operational data behind it.
EVIDENCE_WEIGHT = 0.4


def assess_brsr(documents: list[dict], data_sources: list[dict]) -> dict:
    names = [(d.get("name") or "").lower() for d in documents or []]
    completeness_by_category = {}
    for src in data_sources or []:
        key = src.get("id") or src.get("category")
        if key:
            completeness_by_category[key] = float(src.get("completeness") or 0)

    principles = []
    for req in BRSR_PRINCIPLE_REQUIREMENTS:
        matched, missing = [], []
        for keyword in req["evidence"]:
            hit = next((n for n in names if keyword in n), None)
            if hit:
                matched.append({"keyword": keyword, "document": hit})
            else:
                missing.append(keyword)

        evidence_pct = 100.0 * len(matched) / len(req["evidence"]) if req["evidence"] else 100.0
        data_values = [completeness_by_category.get(c, 0.0) for c in req["data"]]
        data_pct = sum(data_values) / len(data_values) if data_values else 0.0
        score = round(EVIDENCE_WEIGHT * evidence_pct + (1 - EVIDENCE_WEIGHT) * data_pct)

        principles.append(
            {
                "id": req["id"],
                "title": req["title"],
                "category": req["category"],
                "completeness": score,
                "evidencePct": round(evidence_pct, 1),
                "dataPct": round(data_pct, 1),
                "evidence": {"matched": matched, "missing": missing},
                "dataUsed": {c: completeness_by_category.get(c, 0) for c in req["data"]},
            }
        )

    categories = ["Environment", "Social", "Governance"]
    category_scores = []
    for cat in categories:
        members = [p["completeness"] for p in principles if p["category"] == cat]
        category_scores.append(
            {"category": cat, "score": round(sum(members) / len(members)) if members else 0}
        )

    core = {
        "documents": sorted(names),
        "dataSources": sorted(completeness_by_category.items()),
        "principles": [(p["id"], p["completeness"]) for p in principles],
    }
    completeness = round(sum(p["completeness"] for p in principles) / len(principles)) if principles else 0

    return {
        "completeness": completeness,
        "principles": principles,
        "categoryScores": category_scores,
        "method": (
            f"principle score = {int(EVIDENCE_WEIGHT * 100)}% evidence artefacts present in the vault + "
            f"{int((1 - EVIDENCE_WEIGHT) * 100)}% completeness of the linked operational data"
        ),
        "audit": _audit(core),
    }
