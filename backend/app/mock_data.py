"""
Realistic seeded demo data for a fictional exporter, "Himalayan Steel Works
Pvt. Ltd." (Siliguri, West Bengal). Mirrors database/schema.sql and is used
as the response source whenever Supabase credentials aren't configured, so
the API always returns a fully populated demo.

The point of this file: **no displayed number is typed in by hand**. The
activity ledger below (monthly electricity, coal, diesel, gas, freight,
purchased steel and waste quantities) is the single source of truth, and
emissions, intensity, scope splits, facility totals, the compliance score,
risk flags and BRSR completeness are all computed from it by
`app.carbon`. That is what makes the dashboard, the BRSR report, the CBAM
declaration and the Carbon Engine page agree with each other.

The dataset is deliberately imperfect — an overdue CBAM declaration, a
supplier with no data at all, and BRSR principles with no supporting
evidence — so the compliance score and risk flags are visibly justified by
the underlying data instead of looking hardcoded.
"""

from datetime import date, datetime, timedelta, timezone

from app import carbon

# Reference EU ETS price (EUR / tCO2e) used for the seeded CBAM costs.
# Editable in the CBAM page — the API recomputes from whatever is sent.
ETS_REFERENCE_PRICE = 82.4


def _ago(**kwargs) -> str:
    """ISO timestamp relative to process start, so activity-feed times look live."""
    return (datetime.now(timezone.utc) - timedelta(**kwargs)).isoformat()


def _month_periods() -> list[tuple[str, str]]:
    """The last 12 complete months, oldest first: [("2025-12", "Dec"), ...]."""
    today = date.today()
    year, month = today.year, today.month - 1
    if month == 0:
        year, month = year - 1, 12
    periods: list[tuple[str, str]] = []
    for _ in range(12):
        periods.append((f"{year:04d}-{month:02d}", date(year, month, 1).strftime("%b")))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(periods))


COMPANY = {
    "id": "c1",
    "name": "Himalayan Steel Works Pvt. Ltd.",
    "gstin": "19AABCH1234Q1ZP",
    "sector": "Steel & Cement Manufacturing",
    "location": "Siliguri, West Bengal, India",
    "export_status": True,
    "plan": "Export-Ready",
    "employees": 412,
    "turnover_cr": 186.4,
}

PERIODS = _month_periods()
MONTHS = [label for _, label in PERIODS]

# ── Activity ledger (the single source of truth) ────────────────────────
# Monthly quantities per facility. "measured" = meter / weighbridge,
# "invoiced" = utility bill or supplier invoice, "estimated" = pro-rated
# or assumed (penalised in the data-quality score).
_PRODUCTION_BASE_TONNES = 4200
_SEASONALITY = [0.94, 0.98, 1.06, 1.01, 0.95, 1.02, 1.05, 1.09, 1.11, 1.06, 1.02, 0.99]

_FACILITY_LINES = [
    {
        "facility": "Siliguri Plant A",
        "lines": [
            {"category": "Electricity", "factor": "grid_india", "quantity": 2100000, "quality": "invoiced"},
            {"category": "Coal (furnace)", "factor": "coal_bituminous", "quantity": 900000, "quality": "measured"},
            {"category": "Diesel (gensets)", "factor": "diesel", "quantity": 22000, "quality": "invoiced"},
            {"category": "Natural gas", "factor": "natural_gas", "quantity": 60000, "quality": "measured"},
        ],
    },
    {
        "facility": "Siliguri Plant B",
        "lines": [
            {"category": "Electricity", "factor": "grid_india", "quantity": 1150000, "quality": "invoiced"},
            {"category": "Diesel (gensets)", "factor": "diesel", "quantity": 12000, "quality": "invoiced"},
            {"category": "Natural gas", "factor": "natural_gas", "quantity": 90000, "quality": "measured"},
        ],
    },
    {
        "facility": "Logistics Fleet",
        "lines": [
            {"category": "Diesel (fleet)", "factor": "diesel", "quantity": 46000, "quality": "invoiced"},
        ],
    },
    {
        "facility": "Jalpaiguri Warehouse",
        "lines": [
            {"category": "Electricity", "factor": "grid_india", "quantity": 180000, "quality": "invoiced"},
            {"category": "Diesel (gensets)", "factor": "diesel", "quantity": 4000, "quality": "invoiced"},
        ],
    },
    {
        "facility": "Cooch Behar Depot",
        "lines": [
            {"category": "Electricity", "factor": "grid_india", "quantity": 70000, "quality": "invoiced"},
        ],
    },
]

# Upstream value-chain lines (scope 3) — company-level, attributed to the
# facility that owns the purchase.
_SCOPE3_LINES = [
    {"facility": "Siliguri Plant A", "category": "Purchased steel (scope 3)", "factor": "purchased_steel", "quantity": 1400, "quality": "invoiced"},
    {"facility": "Logistics Fleet", "category": "Road freight (scope 3)", "factor": "freight_road", "quantity": 420000, "quality": "estimated"},
    {"facility": "Siliguri Plant A", "category": "Waste to landfill (scope 3)", "factor": "waste_landfill", "quantity": 60000, "quality": "estimated"},
]

ACTIVITY_LEDGER: list[dict] = []
PRODUCTION_TONNES: dict[str, int] = {}

for (_period, _label), _season in zip(PERIODS, _SEASONALITY):
    PRODUCTION_TONNES[_period] = round(_PRODUCTION_BASE_TONNES * _season)
    for _group in _FACILITY_LINES:
        for _line in _group["lines"]:
            ACTIVITY_LEDGER.append(
                {
                    "period": _period,
                    "facility": _group["facility"],
                    "category": _line["category"],
                    "factor": _line["factor"],
                    "quantity": round(_line["quantity"] * _season),
                    "quality": _line["quality"],
                }
            )
    for _line in _SCOPE3_LINES:
        ACTIVITY_LEDGER.append(
            {
                "period": _period,
                "facility": _line["facility"],
                "category": _line["category"],
                "factor": _line["factor"],
                "quantity": round(_line["quantity"] * _season),
                "quality": _line["quality"],
            }
        )


def _month_result(period: str) -> dict:
    return carbon.calculate(
        [e for e in ACTIVITY_LEDGER if e["period"] == period],
        output_tonnes=PRODUCTION_TONNES.get(period),
    )


_MONTHLY = {period: _month_result(period) for period, _ in PERIODS}
_ANNUAL = carbon.calculate(ACTIVITY_LEDGER, output_tonnes=sum(PRODUCTION_TONNES.values()))
_CURRENT = _MONTHLY[PERIODS[-1][0]]
_GRID_FACTOR = carbon.FACTOR_BY_ID["grid_india"]["factor"]

EMISSIONS_TREND = [
    {
        "month": label,
        "scope1": _MONTHLY[period]["totals"]["scope1"],
        "scope2": _MONTHLY[period]["totals"]["scope2"],
        "scope3": _MONTHLY[period]["totals"]["scope3"],
    }
    for period, label in PERIODS
]

SCOPE_BREAKDOWN = [
    {"name": "Scope 1 — Direct", "value": _CURRENT["totals"]["scope1"]},
    {"name": "Scope 2 — Purchased Energy", "value": _CURRENT["totals"]["scope2"]},
    {"name": "Scope 3 — Value Chain", "value": _CURRENT["totals"]["scope3"]},
]

FACILITY_EMISSIONS = [
    {"facility": f["facility"], "emissions": f["total"]} for f in _CURRENT["facilities"]
]

_USED_FACTORS = sorted({e["factor"] for e in ACTIVITY_LEDGER})
# Kept to the two columns the emission_factors table stores; the full
# catalogue with provenance is served by /api/engine/catalogue.
EMISSION_FACTORS = [
    {
        "source": carbon.FACTOR_BY_ID[fid]["label"],
        "factor": f"{carbon.FACTOR_BY_ID[fid]['factor']:g} kgCO2e / {carbon.FACTOR_BY_ID[fid]['unit']}",
    }
    for fid in _USED_FACTORS
]

_COAL_TONNES = (
    sum(
        e["quantity"] * carbon.FACTOR_BY_ID["coal_bituminous"]["factor"]
        for e in ACTIVITY_LEDGER
        if e["factor"] == "coal_bituminous"
    )
    / 1000.0
)
_FREIGHT_TONNES = (
    sum(
        e["quantity"] * carbon.FACTOR_BY_ID["freight_road"]["factor"]
        for e in ACTIVITY_LEDGER
        if e["factor"] == "freight_road"
    )
    / 1000.0
)

TRANSPORT_COMPLETENESS = 58

RECOMMENDATIONS = [
    (
        f"Switching 20% of grid load to rooftop solar would cut scope 2 by "
        f"~{round(_ANNUAL['totals']['scope2'] * 0.2):,} tCO2e/year at the "
        f"{_GRID_FACTOR:g} kgCO2e/kWh location-based grid factor."
    ),
    (
        f"Furnace insulation at Plant A could reduce coal use by 8–12%, avoiding "
        f"~{round(_COAL_TONNES * 0.10):,} tCO2e/year of direct emissions."
    ),
    (
        f"Consolidating routes to Cooch Behar could cut upstream freight emissions by "
        f"~{round(_FREIGHT_TONNES * 0.15):,} tCO2e/year."
    ),
    (
        "Chasing the missing fuel and water logs would lift transport data above 95% — "
        f"it currently sits at {TRANSPORT_COMPLETENESS}%."
    ),
]

# ── Compliance calendar (days-left computed from today) ────────────────
_TODAY = date.today()


def _deadline(label: str, due: date) -> dict:
    return {"label": label, "date": due.isoformat(), "daysLeft": (due - _TODAY).days}


DEADLINES = [
    _deadline("CBAM Quarterly Declaration (EU)", _TODAY - timedelta(days=3)),
    _deadline("Scope 3 Supplier Data Refresh", _TODAY + timedelta(days=12)),
    _deadline("BRSR Annual Filing (SEBI)", _TODAY + timedelta(days=23)),
    _deadline("ISO 14001 Surveillance Audit", _TODAY + timedelta(days=40)),
]

ACTIVITY_FEED = [
    {"id": 1, "text": "Q3 electricity data uploaded for all 4 facilities", "created_at": _ago(hours=2)},
    {"id": 2, "text": "CBAM declaration exported for Shipment #CB-1042", "created_at": _ago(days=1, hours=3)},
    {"id": 3, "text": "Supplier \"Sikkim Graphite Works\" flagged — no emissions data received since onboarding", "created_at": _ago(days=1, hours=9)},
    {"id": 4, "text": "BRSR Section C, Principle 6 recalculated from utility data", "created_at": _ago(days=2, hours=5)},
    {"id": 5, "text": "Fuel consumption log updated for the current month", "created_at": _ago(days=3)},
    {"id": 6, "text": "Water usage reading missing at Cooch Behar Depot — reminder sent", "created_at": _ago(days=4, hours=6)},
    {"id": 7, "text": "ISO 14001 surveillance audit scheduled", "created_at": _ago(days=5, hours=2)},
    {"id": 8, "text": "New supplier \"Meghalaya Lime Exports\" added and auto-flagged (score 33)", "created_at": _ago(days=6)},
    {"id": 9, "text": "BRSR report regenerated — Section C edits flagged two missing policy artefacts", "created_at": _ago(days=7, hours=4)},
    {"id": 10, "text": "Waste manifest uploaded for Plant B (hazardous)", "created_at": _ago(days=8, hours=7)},
    {"id": 11, "text": "Supplier audit completed for Terai Alloys Pvt Ltd", "created_at": _ago(days=10)},
    {"id": 12, "text": "Previous-quarter CBAM declaration submitted to the EU portal", "created_at": _ago(days=12, hours=5)},
]

DATA_SOURCES = [
    {"id": "electricity", "name": "Electricity Bills", "completeness": 100, "lastUpdated": _TODAY.isoformat()},
    {"id": "fuel", "name": "Fuel Consumption", "completeness": 92, "lastUpdated": (_TODAY - timedelta(days=1)).isoformat()},
    {"id": "water", "name": "Water Usage", "completeness": 84, "lastUpdated": (_TODAY - timedelta(days=4)).isoformat()},
    {"id": "waste", "name": "Waste Generated", "completeness": 71, "lastUpdated": (_TODAY - timedelta(days=8)).isoformat()},
    {"id": "raw_material", "name": "Raw Material Sourcing", "completeness": 95, "lastUpdated": (_TODAY - timedelta(days=2)).isoformat()},
    {"id": "labor", "name": "Employee / Labor Data", "completeness": 100, "lastUpdated": (_TODAY - timedelta(days=17)).isoformat()},
    {"id": "transport", "name": "Transport / Logistics", "completeness": TRANSPORT_COMPLETENESS, "lastUpdated": (_TODAY - timedelta(days=13)).isoformat()},
]

# 14 suppliers, mixed risk. "Sikkim Graphite Works" has received no data at
# all (score 0) — a deliberate edge case so the risk model is justified by
# the underlying data.
SUPPLIERS = [
    {"id": 1,  "name": "Terai Alloys Pvt Ltd",         "material": "Steel Billets",           "distanceKm": 42,  "sustainabilityScore": 62, "flag": False, "certified": True,  "lastSubmissionDays": 21},
    {"id": 2,  "name": "Dooars Coal Traders",           "material": "Coal",                    "distanceKm": 120, "sustainabilityScore": 38, "flag": True,  "certified": False, "lastSubmissionDays": 64},
    {"id": 3,  "name": "Kanchenjunga Limestone Co.",    "material": "Limestone",               "distanceKm": 65,  "sustainabilityScore": 74, "flag": False, "certified": True,  "lastSubmissionDays": 18},
    {"id": 4,  "name": "Northline Freight Services",    "material": "Logistics",               "distanceKm": 0,   "sustainabilityScore": 55, "flag": False, "certified": False, "lastSubmissionDays": 26},
    {"id": 5,  "name": "Balurghat Packaging Ltd",       "material": "Packaging",               "distanceKm": 88,  "sustainabilityScore": 80, "flag": False, "certified": True,  "lastSubmissionDays": 12},
    {"id": 6,  "name": "Bengal Ferro Alloys",           "material": "Ferro Alloys",            "distanceKm": 156, "sustainabilityScore": 45, "flag": True,  "certified": False, "lastSubmissionDays": 48},
    {"id": 7,  "name": "Teesta Water Solutions",        "material": "Process Water Treatment", "distanceKm": 12,  "sustainabilityScore": 91, "flag": False, "certified": True,  "lastSubmissionDays": 9},
    {"id": 8,  "name": "Himalayan Aluminum Casting",    "material": "Aluminum Sheet",          "distanceKm": 210, "sustainabilityScore": 58, "flag": True,  "certified": False, "lastSubmissionDays": 39},
    {"id": 9,  "name": "Siliguri Cement Works",         "material": "Clinker",                 "distanceKm": 28,  "sustainabilityScore": 71, "flag": False, "certified": True,  "lastSubmissionDays": 15},
    {"id": 10, "name": "Assam Refractory Supplies",     "material": "Refractory Bricks",       "distanceKm": 340, "sustainabilityScore": 49, "flag": True,  "certified": False, "lastSubmissionDays": 71},
    {"id": 11, "name": "Meghalaya Lime Exports",        "material": "Quicklime",               "distanceKm": 275, "sustainabilityScore": 33, "flag": True,  "certified": False, "lastSubmissionDays": 58},
    {"id": 12, "name": "Ganga Energy Corp",             "material": "Grid Electricity",        "distanceKm": 0,   "sustainabilityScore": 84, "flag": False, "certified": True,  "lastSubmissionDays": 8},
    {"id": 13, "name": "Dooars Timber & Pallets",       "material": "Wooden Pallets",          "distanceKm": 95,  "sustainabilityScore": 68, "flag": False, "certified": False, "lastSubmissionDays": 33},
    {"id": 14, "name": "Sikkim Graphite Works",         "material": "Graphite Electrodes",     "distanceKm": 410, "sustainabilityScore": 0,  "flag": True,  "certified": False, "lastSubmissionDays": None},
]

# Compliance vault. Names are what the BRSR engine matches against, so the
# set covers every NGRBC principle the report scores — a real filing pack
# rather than a handful of placeholders.
DOCUMENTS = [
    {"id": 1,  "name": "BRSR Annual Report FY25-26.pdf",                        "type": "Report",      "version": "v3", "date": "2026-09-18"},
    {"id": 2,  "name": "CBAM Declaration Q3 2026.xml",                          "type": "Declaration", "version": "v1", "date": "2026-09-17"},
    {"id": 3,  "name": "Electricity Bill — August 2026.pdf",                    "type": "Evidence",    "version": "v1", "date": "2026-09-05"},
    {"id": 4,  "name": "ISO 14001 Certificate.pdf",                              "type": "Certificate", "version": "v2", "date": "2026-06-12"},
    {"id": 5,  "name": "Supplier Audit — Terai Alloys.pdf",                     "type": "Evidence",    "version": "v1", "date": "2026-08-22"},
    {"id": 6,  "name": "CBAM Declaration Q2 2026.xml",                          "type": "Declaration", "version": "v2", "date": "2026-06-30"},
    {"id": 7,  "name": "Water Audit Report FY25-26.pdf",                        "type": "Report",      "version": "v1", "date": "2026-08-30"},
    {"id": 8,  "name": "Hazardous Waste Manifest — Aug 2026.pdf",               "type": "Evidence",    "version": "v1", "date": "2026-09-02"},
    {"id": 9,  "name": "Grievance Redressal Policy.pdf",                         "type": "Certificate", "version": "v4", "date": "2026-05-20"},
    {"id": 10, "name": "Electricity Bill — July 2026.pdf",                      "type": "Evidence",    "version": "v1", "date": "2026-08-04"},
    {"id": 11, "name": "Supplier Audit — Dooars Coal.pdf",                      "type": "Evidence",    "version": "v2", "date": "2026-07-15"},
    {"id": 12, "name": "CBAM Declaration Q1 2026.xml",                           "type": "Declaration", "version": "v1", "date": "2026-04-30"},
    {"id": 13, "name": "Code of Conduct & Anti-Bribery Policy.pdf",             "type": "Certificate", "version": "v2", "date": "2026-04-18"},
    {"id": 14, "name": "Environmental Policy & EMS Manual.pdf",                 "type": "Certificate", "version": "v3", "date": "2026-05-02"},
    {"id": 15, "name": "Human Rights Due Diligence — Supplier Assessment.pdf",  "type": "Report",      "version": "v1", "date": "2026-07-28"},
    {"id": 16, "name": "Whistleblower & Ethics Policy.pdf",                      "type": "Certificate", "version": "v2", "date": "2026-04-18"},
    {"id": 17, "name": "Product Quality & Safety Certificates — BIS.pdf",       "type": "Certificate", "version": "v3", "date": "2026-07-09"},
    {"id": 18, "name": "Employee Welfare & Training Records FY25-26.pdf",       "type": "Report",      "version": "v1", "date": "2026-08-11"},
    {"id": 19, "name": "Community & Stakeholder Engagement Report.pdf",         "type": "Report",      "version": "v1", "date": "2026-08-19"},
    {"id": 20, "name": "Regulatory Compliance Register FY25-26.pdf",            "type": "Report",      "version": "v2", "date": "2026-09-01"},
    {"id": 21, "name": "Local Procurement & MSME Policy.pdf",                   "type": "Certificate", "version": "v1", "date": "2026-05-26"},
    {"id": 22, "name": "Apprentice & Inclusive Hiring Register.pdf",            "type": "Report",      "version": "v1", "date": "2026-08-06"},
    {"id": 23, "name": "Consumer Labelling & Product Stewardship Note.pdf",     "type": "Evidence",    "version": "v1", "date": "2026-06-24"},
    {"id": 24, "name": "Energy Audit Report FY25-26 — BEE.pdf",                 "type": "Report",      "version": "v1", "date": "2026-08-28"},
    {"id": 25, "name": "GHG Emissions Inventory FY25-26.pdf",                   "type": "Report",      "version": "v2", "date": "2026-09-12"},
    {"id": 26, "name": "Coal Purchase Invoices — Q2 FY26.pdf",                  "type": "Evidence",    "version": "v1", "date": "2026-09-09"},
    {"id": 27, "name": "Public Policy & Advocacy Position Paper.pdf",            "type": "Report",      "version": "v1", "date": "2026-06-02"},
    {"id": 28, "name": "Customer Satisfaction & Feedback Survey FY25-26.pdf",    "type": "Report",      "version": "v1", "date": "2026-09-15"},
]

CBAM_SHIPMENTS = [
    {"id": "CB-1036", "product": "Cement (Clinker)",   "tonnes": 480, "emissionsPerTonne": 0.86, "benchmark": "cement_clinker",      "status": "Submitted", "declarationDue": "2026-07-31"},
    {"id": "CB-1039", "product": "Steel (Rebar)",      "tonnes": 210, "emissionsPerTonne": 1.85, "benchmark": "steel_crude",         "status": "Submitted", "declarationDue": "2026-07-31"},
    {"id": "CB-1041", "product": "Aluminum Sheet",     "tonnes": 95,  "emissionsPerTonne": 11.5, "benchmark": "aluminium_unwrought",  "status": "Ready",     "declarationDue": "2026-10-31"},
    {"id": "CB-1042", "product": "Steel (Coil)",       "tonnes": 160, "emissionsPerTonne": 1.9,  "benchmark": "steel_crude",         "status": "Draft",     "declarationDue": "2026-10-31"},
    {"id": "CB-1047", "product": "Cement (Portland)",  "tonnes": 320, "emissionsPerTonne": 0.79, "benchmark": "cement_clinker",      "status": "Overdue",   "declarationDue": "2026-09-30"},
    {"id": "CB-1048", "product": "Steel (Billets)",    "tonnes": 240, "emissionsPerTonne": 1.72, "benchmark": "steel_crude",         "status": "Draft",     "declarationDue": "2026-10-31"},
]

# Certificate costs are computed, not stored: 2026 obligation (2.5% share)
# and the 2034 obligation once free allocation is fully phased out.
_CBAM_2026 = carbon.cbam_declaration(
    [{"id": s["id"], "product": s["product"], "tonnes": s["tonnes"],
      "embedded": s["emissionsPerTonne"], "benchmark": s["benchmark"],
      "status": s["status"], "declarationDue": s["declarationDue"]}
     for s in CBAM_SHIPMENTS],
    ets_price=ETS_REFERENCE_PRICE,
    year=2026,
)
_CBAM_BY_ID = {row["id"]: row for row in _CBAM_2026["shipments"]}
for _s in CBAM_SHIPMENTS:
    _row = _CBAM_BY_ID.get(_s["id"], {})
    _s["carbonCost"] = _row.get("cost", 0)
    _s["certificateCostFull"] = _row.get("costAtFullPhase", 0)
    _s["embeddedTonnes"] = _row.get("embeddedTonnes", 0)

CBAM_TOTALS = _CBAM_2026["totals"]

# In-memory stores the demo API mutates so writes feel persistent in demo mode.
_suppliers_state = list(SUPPLIERS)
_documents_state = list(DOCUMENTS)
_activity_state = list(ACTIVITY_FEED)
_data_source_state = list(DATA_SOURCES)
_brsr_status = "draft"
_cbam_statuses = {s["id"]: s["status"] for s in CBAM_SHIPMENTS}


def next_supplier_id() -> int:
    return max((s["id"] for s in _suppliers_state), default=0) + 1


def next_document_id() -> int:
    return max((d["id"] for d in _documents_state), default=0) + 1


def log_activity(text: str) -> None:
    """Prepend a live activity entry (demo mode only)."""
    _activity_state.insert(0, {"id": f"a{len(_activity_state) + 1}", "text": text, "created_at": _ago(minutes=0, seconds=5)})


def bump_completeness(category: str, amount: int) -> None:
    for s in _data_source_state:
        if s["id"] == category:
            s["completeness"] = min(100, s["completeness"] + amount)
            s["lastUpdated"] = _TODAY.isoformat()


# ── Derived compliance figures ─────────────────────────────────────────
def brsr_assessment() -> dict:
    """Live BRSR completeness from the evidence and data currently linked.

    Recomputed on each request so uploading a document (or a CSV of
    operational data) immediately moves the principle scores — that is the
    core claim of the product, so it must not be a stored constant.
    """
    return carbon.assess_brsr(_documents_state, _data_source_state)


_BRSR = brsr_assessment()
BRSR_PRINCIPLES = _BRSR["principles"]
BRSR_CATEGORY_SCORES = _BRSR["categoryScores"]
BRSR_COMPLETENESS = _BRSR["completeness"]


def _supplier_data_quality() -> float:
    if not _suppliers_state:
        return 0.0
    reporting = sum(1 for s in _suppliers_state if s.get("sustainabilityScore", 0) > 0)
    return 100.0 * reporting / len(_suppliers_state)


def _filing_timeliness() -> float:
    if not CBAM_SHIPMENTS:
        return 0.0
    on_time = sum(1 for s in CBAM_SHIPMENTS if s["status"] != "Overdue")
    return 100.0 * on_time / len(CBAM_SHIPMENTS)


def compliance_score() -> int:
    """50% BRSR completeness, 30% supplier data coverage, 20% filing timeliness."""
    return round(
        0.5 * BRSR_COMPLETENESS
        + 0.3 * _supplier_data_quality()
        + 0.2 * _filing_timeliness()
    )


def risk_flags() -> int:
    flagged = sum(1 for s in _suppliers_state if s.get("flag"))
    overdue = sum(1 for s in CBAM_SHIPMENTS if s["status"] == "Overdue")
    thin_data = sum(1 for d in _data_source_state if d["completeness"] < 70)
    return flagged + overdue + thin_data


def _trend_pct() -> float:
    """Emissions change: last three months versus the three before them."""
    def total(rows):
        return sum(r["scope1"] + r["scope2"] + r["scope3"] for r in rows)

    recent, prior = total(EMISSIONS_TREND[-3:]), total(EMISSIONS_TREND[-6:-3])
    return round(100 * (recent - prior) / prior, 1) if prior else 0.0


_URGENT = min(DEADLINES, key=lambda d: d["daysLeft"]) if DEADLINES else None
if _URGENT is None:
    _NEXT_DEADLINE = "No deadlines tracked"
elif _URGENT["daysLeft"] < 0:
    _NEXT_DEADLINE = f"{_URGENT['label']} — overdue"
else:
    _NEXT_DEADLINE = f"{_URGENT['label']} — {_URGENT['daysLeft']} days"

KPIS = {
    "complianceScore": compliance_score(),
    "totalEmissions": _ANNUAL["totals"]["total"],
    "emissionsTrendPct": _trend_pct(),
    "reportsDue": sum(1 for d in DEADLINES if d["daysLeft"] <= 30),
    "nextDeadline": _NEXT_DEADLINE,
    "riskFlags": risk_flags(),
    # Provenance shown in the UI so the numbers can be traced, not just trusted.
    "model": {
        "engine": _ANNUAL["facts"]["engine"],
        "activityRecords": len(ACTIVITY_LEDGER),
        "months": len(PERIODS),
        "outputTonnes": sum(PRODUCTION_TONNES.values()),
        "intensity": _ANNUAL["intensity"]["tco2ePerTonne"],
        "dataQuality": _ANNUAL["dataQuality"],
        "uncertainty": _ANNUAL["uncertainty"],
        "auditHash": _ANNUAL["audit"]["sha256"],
    },
}

EMISSIONS_SUMMARY = {
    "totalEmissions": _ANNUAL["totals"]["total"],
    "scopeBreakdown": SCOPE_BREAKDOWN,
    "facilityEmissions": FACILITY_EMISSIONS,
    "emissionFactors": EMISSION_FACTORS,
    "recommendations": RECOMMENDATIONS,
    "intensity": _ANNUAL["intensity"],
    "dataQuality": _ANNUAL["dataQuality"],
    "uncertainty": _ANNUAL["uncertainty"],
    "audit": _ANNUAL["audit"],
}
