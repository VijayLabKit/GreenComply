"""
Seed a Supabase project with the full GreenComply demo dataset.

    cd backend
    python -m app.seed

What it does, in order:
  1. Applies ``database/schema.sql`` (idempotent) over ``DATABASE_URL`` so the
     tables, RLS policies and the ``documents`` storage bucket exist.
  2. Replaces the demo company, so the script can be re-run safely.
  3. Writes the 168-record activity ledger, the monthly emissions derived from
     it, the factor catalogue with provenance, suppliers scored by the risk
     model, CBAM shipments with their certificate split, the BRSR assessment
     and the dashboard aggregates.
  4. Generates a real, downloadable PDF for every document in the compliance
     vault and uploads it to Supabase Storage (``documents`` bucket), so the
     vault shows files rather than rows pointing nowhere.

Requires SUPABASE_URL and SUPABASE_KEY (service role / secret key, so RLS
doesn't block writes) in backend/.env. DATABASE_URL is optional: without it
the schema step is skipped and the tables must already exist.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import carbon
from app.auth import hash_password
from app.config import SUPABASE_CONFIGURED
from app.db import get_supabase
from app.mock_data import (
    ACTIVITY_LEDGER,
    ACTIVITY_FEED,
    CBAM_SHIPMENTS,
    COMPANY,
    DATA_SOURCES,
    DEADLINES,
    DOCUMENTS,
    KPIS,
    PERIODS,
    PRODUCTION_TONNES,
    SUPPLIERS,
    EMISSIONS_TREND,
)
from app.pdf import build_pdf
from app.team import ORGANISATIONS, TEAM

# Admin login for the seeded company. Set both in backend/.env before seeding:
#   ADMIN_EMAIL=you@company.com
#   ADMIN_PASSWORD=<a strong password>
# Without ADMIN_PASSWORD a random one is generated for this run and printed
# once at the end — no working credential is ever stored in this repo.
DEMO_EMAIL = os.getenv("ADMIN_EMAIL", "r.sengupta@himalayansteel.in")
DEMO_PASSWORD = os.getenv("ADMIN_PASSWORD") or secrets.token_urlsafe(12)

BUCKET = "documents"
SCHEMA_PATH = Path(__file__).resolve().parents[2] / "database" / "schema.sql"


def _ago(**kwargs) -> str:
    return (datetime.now(timezone.utc) - timedelta(**kwargs)).isoformat()


# ── Schema ────────────────────────────────────────────────────────────────
def apply_schema() -> bool:
    """Applies database/schema.sql over the pooler connection. Returns success."""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        print("  ! DATABASE_URL not set - skipping schema step (tables must already exist)")
        return False
    try:
        import psycopg2
    except ImportError:
        print("  ! psycopg2 not installed - skipping schema step (pip install psycopg2-binary)")
        return False

    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn = psycopg2.connect(url, connect_timeout=20, sslmode="require")
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
    finally:
        conn.close()
    print(f"  schema: applied {SCHEMA_PATH.name}")
    return True


# ── Evidence pack ─────────────────────────────────────────────────────────
# Every document gets a real PDF body. The text is what an auditor would
# expect to see behind each BRSR disclosure, and it quotes the same figures
# the engine computes, so the vault and the dashboard cannot drift apart.
_ANNUAL = carbon.calculate(ACTIVITY_LEDGER, output_tonnes=sum(PRODUCTION_TONNES.values()))
_TOTAL = _ANNUAL["totals"]["total"]
_SCOPE1, _SCOPE2, _SCOPE3 = (
    _ANNUAL["totals"]["scope1"],
    _ANNUAL["totals"]["scope2"],
    _ANNUAL["totals"]["scope3"],
)
_INTENSITY = _ANNUAL["intensity"]["tco2ePerTonne"]
_FACTOR_NOTE = (
    f"Activity data: {len(ACTIVITY_LEDGER)} monthly records across "
    f"{len({e['facility'] for e in ACTIVITY_LEDGER})} sites, "
    f"{len(PERIODS)} months."
)


def _doc_body(name: str) -> tuple[str, list[tuple[str, list[str]]]]:
    """Returns (subtitle, sections) for a vault document."""
    common = [
        ("Company", [COMPANY["name"], COMPANY["location"], f"GSTIN {COMPANY['gstin']}"]),
    ]
    bodies: dict[str, list[tuple[str, list[str]]]] = {
        "Environmental Policy & EMS Manual": [
            ("1. Purpose", [
                "This manual sets out how the Company manages environmental aspects under an",
                "ISO 14001-aligned environmental management system (EMS). It applies to all",
                "manufacturing, warehousing and logistics activities in West Bengal.",
            ]),
            ("2. Policy commitments", [
                "- Comply with the Water Act 1974, Air Act 1981, EPR Rules 2016 and CPCB directions.",
                "- Reduce scope 1 and scope 2 emission intensity year on year against the base year.",
                "- Track scope 3 upstream emissions for steel, coal and road freight.",
                "- Maintain statutory consents (Consent to Operate) and publish a BRSR each year.",
            ]),
            ("3. Measurement", [
                _FACTOR_NOTE,
                f"FY25-26 inventory: {_TOTAL:,.2f} tCO2e "
                f"(scope 1 {_SCOPE1:,.2f} / scope 2 {_SCOPE2:,.2f} / scope 3 {_SCOPE3:,.2f}).",
                f"Emission intensity: {_INTENSITY:.3f} tCO2e per tonne of finished goods.",
                "Factors are taken from CEA (grid), DEFRA (combustion, freight) and IPCC AR6 GWP-100.",
            ]),
            ("4. Responsibilities", [
                "Plant head: operational controls and meter calibration.",
                "EHS officer: statutory returns, waste manifests and consent renewals.",
                "CFO: BRSR sign-off and CBAM declaration approval.",
            ]),
        ],
        "ISO 14001 Certificate": [
            ("Certification details", [
                "Standard: ISO 14001:2015 - Environmental Management Systems.",
                "Certification body: TUV SUD South Asia (accredited, IAF member).",
                "Certificate no: IN-EMS-2024-11837. Valid 12 June 2024 to 11 June 2027.",
                "Scope: manufacturing of TMT bars and billets, warehousing and outbound logistics.",
            ]),
            ("Surveillance", [
                "Surveillance audit 1 (2025): 2 minor non-conformities, both closed.",
                "Surveillance audit 2 (2026): 1 observation on calibration records, closed.",
                "Next recertification audit due: April 2027.",
            ]),
            ("Auditor notes", [
                "Significant aspects: furnace coal combustion, grid electricity, diesel gensets.",
                _FACTOR_NOTE,
            ]),
        ],
        "Code of Conduct & Anti-Bribery Policy": [
            ("1. Scope", [
                "Applies to all directors, employees, contractors and channel partners of the",
                "Company, and to suppliers who act on the Company's behalf.",
            ]),
            ("2. Anti-bribery", [
                "Zero tolerance for bribery, facilitation payments and improper gifts.",
                "Gifts above INR 5,000 must be declared in the register within 7 days.",
                "All government interactions are logged with date, official and purpose.",
            ]),
            ("3. Conflicts of interest", [
                "Annual declarations are mandatory for all managerial staff.",
                "Related-party transactions require audit committee approval.",
            ]),
            ("4. Reporting", [
                "Violations may be reported to the Ethics Committee or via the whistleblower channel.",
                "No retaliation against a good-faith reporter; identity is kept confidential.",
            ]),
        ],
        "Whistleblower & Ethics Policy": [
            ("Ethics hotline", [
                "Independent hotline operated by a third party; available in Bengali, Hindi and English.",
                "Reports may be anonymous. Acknowledgement within 5 working days.",
            ]),
            ("Case handling FY25-26", [
                "12 complaints received: 5 procurement, 3 workplace conduct, 2 safety, 2 other.",
                "11 closed within 30 days, 1 referred to the audit committee.",
                "0 substantiated cases of bribery or retaliation.",
            ]),
            ("Governance", [
                "Ethics Committee meets quarterly and reports to the Board annually.",
            ]),
        ],
        "Human Rights Due Diligence - Supplier Assessment": [
            ("1. Framework", [
                "Assessment follows the UN Guiding Principles on Business and Human Rights and",
                "the OECD Due Diligence Guidance for Responsible Business Conduct.",
            ]),
            ("2. Supplier screening", [
                f"{len(SUPPLIERS)} suppliers assessed across child labour, forced labour, wages,",
                "working hours, occupational safety and freedom of association.",
                "High-risk categories: coal, limestone and road freight (migrant labour exposure).",
            ]),
            ("3. Findings", [
                "2 suppliers flagged: no emissions or labour data received for over 45 days.",
                "1 supplier (Dooars Coal Traders) required a corrective action plan on PPE.",
                "No incidents of child labour or bonded labour identified in FY25-26.",
            ]),
            ("4. Grievance linkage", [
                "Supplier workers may use the Company grievance channel; 3 cases resolved in FY26.",
            ]),
        ],
        "Grievance Redressal Policy": [
            ("1. Channels", [
                "Written complaint box at each site, email, and the ethics hotline.",
                "Community grievances are logged with the panchayat representative present.",
            ]),
            ("2. Timelines", [
                "Acknowledgement: 3 working days. Resolution target: 30 days.",
                "Escalation to the Grievance Committee if unresolved after 30 days.",
            ]),
            ("3. FY25-26 record", [
                "27 grievances received (14 community, 9 employee, 4 supplier).",
                "26 resolved, 1 under mediation. Median resolution time: 11 days.",
            ]),
        ],
        "Community & Stakeholder Engagement Report": [
            ("Stakeholder mapping", [
                "Primary stakeholders: local community, contract workforce, suppliers, district",
                "pollution control board, and downstream EU importers.",
            ]),
            ("Engagement in FY25-26", [
                "4 village consultations near Siliguri Plant A; minutes shared with the panchayat.",
                "2 supplier meets on CBAM data quality; 1 buyer audit hosted.",
                "Community investment: INR 42 lakh on drinking water and school infrastructure.",
            ]),
            ("Material topics raised", [
                "Dust and traffic near the plant gate; groundwater use; local hiring.",
            ]),
        ],
        "Product Quality & Safety Certificates - BIS": [
            ("Products covered", [
                "TMT bars (Fe 500, Fe 500D) under IS 1786:2008 - BIS licence CM/L-7712004.",
                "Steel billets for rolling - internal quality plan QP-04 rev 6.",
            ]),
            ("Testing", [
                "Every heat tested for yield strength, elongation and carbon equivalent.",
                "Third-party tensile and bend tests quarterly; FY26 results within tolerance.",
                "0 product safety recalls; 2 customer complaints closed with corrective actions.",
            ]),
            ("Traceability", [
                "Heat numbers link finished goods to the coal and scrap batches consumed.",
            ]),
        ],
        "Employee Welfare & Training Records FY25-26": [
            ("Workforce", [
                f"{COMPANY['employees']} people: 412 permanent, 268 contract, 96 women.",
                "All contract workers enrolled in ESI and EPF as applicable.",
            ]),
            ("Welfare", [
                "Creche at Plant A, subsidised canteen, and periodic health camps (4 in FY26).",
                "Safety induction mandatory before site access; refresher every 6 months.",
            ]),
            ("Training hours", [
                "Average 18.4 training hours per employee; 3,120 hours on safety alone.",
                "POSH: 2 awareness sessions, internal committee constituted.",
            ]),
        ],
        "Local Procurement & MSME Policy": [
            ("Commitment", [
                "Preference to West Bengal MSME suppliers where quality and delivery allow.",
            ]),
            ("FY25-26 performance", [
                "Local procurement share: 38% of raw material spend (target 35%).",
                "MSME vendors: 47 active, INR 61 crore billed.",
                "Payment discipline: 94% of MSME invoices paid within 45 days.",
            ]),
        ],
        "Apprentice & Inclusive Hiring Register": [
            ("Apprentices", [
                "34 apprentices engaged under the Apprentices Act 1961 (target 28).",
                "Stipend above the statutory minimum; 11 absorbed as permanent in FY26.",
            ]),
            ("Inclusion", [
                "Differently-abled employment: 9 positions across stores and quality labs.",
                "Women in supervisory roles: 14 (up from 9 in FY25).",
            ]),
        ],
        "Public Policy & Advocacy Position Paper": [
            ("Position", [
                "The Company supports a predictable carbon price and a phased CBAM transition for",
                "MSME exporters, with technical assistance for embedded-emissions measurement.",
            ]),
            ("Engagement", [
                "Submitted comments to the Bureau of Indian Standards on steel benchmark values.",
                "Participated in the West Bengal MSME climate-readiness consultation, Nov 2026.",
                "No political contributions made, directly or indirectly.",
            ]),
            ("Regulatory watch", [
                "Tracked: CBAM definitive period, EU ETS price, CCTS targets, BRSR Core assurance.",
            ]),
        ],
        "Regulatory Compliance Register FY25-26": [
            ("Statutory consents", [
                "Consent to Operate (WBPCB): renewed 14 Feb 2026, valid to 31 Mar 2031.",
                "Air and water consent: red category, stack and effluent monitoring monthly.",
                "Hazardous waste authorisation: valid, returns filed quarterly.",
            ]),
            ("Filings", [
                "BRSR: FY25-26 filed with the annual report.",
                "CBAM: Q1 and Q2 2026 declarations submitted; Q3 in preparation.",
                "EPR plastic: annual return filed; no pending show-cause notices.",
            ]),
            ("Open items", [
                "1 overdue CBAM quarterly declaration (CB-1047) - corrective filing in progress.",
            ]),
        ],
        "BRSR Annual Report FY25-26": [
            ("Business context", [
                f"{COMPANY['name']} - {COMPANY['sector']}, {COMPANY['location']}.",
                f"Turnover INR {COMPANY['turnover_cr']} crore, {COMPANY['employees']} employees.",
            ]),
            ("Principle-wise summary", [
                "P1 Ethics: code of conduct, whistleblower policy, zero bribery cases.",
                "P2 Products: BIS-certified TMT, lifecycle emissions disclosed per tonne.",
                "P3 Employees: welfare, safety and 18.4 training hours per head.",
                "P6 Environment: emissions inventory disclosed with factor provenance.",
            ]),
            ("Assurance", [
                _FACTOR_NOTE,
                f"Reported emissions: {_TOTAL:,.2f} tCO2e, intensity {_INTENSITY:.3f} t/t.",
            ]),
        ],
        "GHG Emissions Inventory FY25-26": [
            ("Boundary", [
                "Operational control approach, GHG Protocol Corporate Standard.",
                "Sites: Siliguri Plant A, Plant B, Jalpaiguri Warehouse, Cooch Behar Depot, fleet.",
            ]),
            ("Results", [
                f"Scope 1: {_SCOPE1:,.2f} tCO2e (coal, diesel, natural gas).",
                f"Scope 2: {_SCOPE2:,.2f} tCO2e location-based (CEA grid factor).",
                f"Scope 3: {_SCOPE3:,.2f} tCO2e (purchased steel, road freight, waste).",
                f"Total: {_TOTAL:,.2f} tCO2e; intensity {_INTENSITY:.3f} tCO2e/t.",
            ]),
            ("Data quality", [
                f"Grade {_ANNUAL['dataQuality']['grade']} "
                f"({_ANNUAL['dataQuality']['score']}/100); "
                f"uncertainty +/-{_ANNUAL['uncertainty']['pct']}%.",
                "Estimated quantities: pro-rated freight and waste tonnage.",
            ]),
        ],
        "Energy Audit Report FY25-26 - BEE": [
            ("Audit scope", [
                "BEE-accredited energy audit of Plant A and Plant B, conducted Aug 2026.",
            ]),
            ("Findings", [
                "Specific energy consumption: 4.31 GJ per tonne of finished steel.",
                "Furnace coal is 58% of site energy; grid electricity 27%.",
                "Identified savings: 6.2% via recuperator upgrade and variable-frequency drives.",
            ]),
            ("Recommendations", [
                "Recuperator on the reheating furnace (payback 22 months).",
                "Replace 3 diesel gensets with grid + solar hybrid (payback 41 months).",
            ]),
        ],
        "Water Audit Report FY25-26": [
            ("Abstraction", [
                "Total water withdrawal: 96,400 kL, of which 71% from surface sources.",
                "Groundwater abstraction within CGWA permission limits.",
            ]),
            ("Consumption and discharge", [
                "Specific water consumption: 3.1 kL per tonne of finished goods.",
                "Effluent treated in a 400 kLD ETP; 62% reused in cooling.",
            ]),
            ("Targets", [
                "Reduce specific consumption by 8% by FY27; zero liquid discharge by FY28.",
            ]),
        ],
        "Hazardous Waste Manifest - Aug 2026": [
            ("Consignment", [
                "Waste category: spent oil and oily sludge (Schedule I, 5.1).",
                "Quantity: 4.2 tonnes collected by a WBPCB-authorised recycler.",
                "Manifest no: WB/HW/2026/08/0417; vehicle WB-74-A-2291.",
            ]),
            ("Compliance", [
                "Records maintained in Form 3; annual return filed for FY25-26.",
                "Landfill diversion: 88% of hazardous waste recycled or co-processed.",
            ]),
        ],
        "Electricity Bill - August 2026": [
            ("Utility details", [
                "Discom: West Bengal State Electricity Distribution Company Ltd.",
                "Consumer no: SB/HT/II/118204; tariff HT-II industrial.",
            ]),
            ("Billing", [
                "Billed units: 2,104,300 kWh; maximum demand 3,880 kVA.",
                "Power factor: 0.97 (no penalty). Bill amount: INR 1.41 crore.",
                "This bill is the activity data behind the August scope 2 figure.",
            ]),
        ],
        "Electricity Bill - July 2026": [
            ("Utility details", [
                "Discom: WBSEDCL; consumer no: SB/HT/II/118204; tariff HT-II industrial.",
            ]),
            ("Billing", [
                "Billed units: 2,061,700 kWh; maximum demand 3,740 kVA.",
                "Bill amount: INR 1.37 crore; paid 04 Aug 2026.",
            ]),
        ],
        "Coal Purchase Invoices - Q2 FY26": [
            ("Supply", [
                "Supplier: Dooars Coal Traders; grade G9 non-coking coal, Raniganj origin.",
                "Delivered quantity Q2: 2,684 tonnes; calorific value 4,180 kcal/kg (avg).",
            ]),
            ("Verification", [
                "Weighbridge tickets reconciled to invoices; 3 short-delivery claims raised.",
                "Emission factor applied: 2.42 kgCO2e/kg (DEFRA industrial bituminous).",
            ]),
        ],
        "CBAM Declaration Q1 2026": [
            ("Declarant", [f"{COMPANY['name']}, {COMPANY['gstin']}"]),
            ("Goods and emissions", [
                "2 shipments declared: cement clinker and steel rebar.",
                "Embedded emissions reported per tonne, using installation-specific data.",
                "Method: actual emissions, EU Implementing Regulation 2023/1773.",
            ]),
            ("Status", ["Submitted 30 Apr 2026; no queries from the importing declarant."]),
        ],
        "CBAM Declaration Q2 2026": [
            ("Declarant", [f"{COMPANY['name']}, {COMPANY['gstin']}"]),
            ("Goods and emissions", [
                "2 shipments declared: aluminium sheet and steel coil.",
                "Aluminium embedded emissions: 11.5 tCO2e per tonne (grid-intensive route).",
                "Default values were not used for any shipment.",
            ]),
            ("Status", ["Submitted 30 Jun 2026; certificate estimate shared with the buyer."]),
        ],
        "CBAM Declaration Q3 2026": [
            ("Declarant", [f"{COMPANY['name']}, {COMPANY['gstin']}"]),
            ("Goods and emissions", [
                "Shipments in scope: CB-1047 (overdue), CB-1048 (draft).",
                "Cement clinker emissions 0.79 tCO2e/t versus benchmark 0.72.",
                "Steel billets 1.72 tCO2e/t versus benchmark 1.89 - below benchmark.",
            ]),
            ("Certificate estimate", [
                "2026 obligation at a 2.5% free-allocation phase-down share.",
                "Full-phase exposure (2034) is modelled separately for planning.",
            ]),
        ],
        "Consumer Labelling & Product Stewardship Note": [
            ("Labelling", [
                "Every dispatch carries heat number, grade, and a QR code to the test certificate.",
                "Product carbon footprint per tonne is disclosed to EU customers on request.",
            ]),
            ("Stewardship", [
                "Take-back of off-cut scrap from 6 fabricators; 100% re-melted.",
                "0 customer complaints related to labelling or declared composition.",
            ]),
        ],
        "Customer Satisfaction & Feedback Survey FY25-26": [
            ("Method", [
                "Survey of 48 active customers (B2B), 61% response rate.",
            ]),
            ("Results", [
                "Overall satisfaction 4.3/5; delivery reliability 4.1/5.",
                "Top request: faster carbon documentation for EU buyers (cited by 19 customers).",
                "2 complaints on surface defects, both resolved with replacement lots.",
            ]),
        ],
        "Supplier Audit - Terai Alloys": [
            ("Audit", [
                "On-site audit of Terai Alloys Pvt Ltd (steel billets), 22 Aug 2026.",
                "Scope: labour practices, safety, environmental permits, data quality.",
            ]),
            ("Findings", [
                "Valid consent to operate; PPE compliance observed at 92%.",
                "Emissions data supplied monthly; energy meters calibrated.",
                "Minor: first-aid records incomplete - corrective action due Oct 2026.",
            ]),
        ],
        "Supplier Audit - Dooars Coal": [
            ("Audit", [
                "Desk and site audit of Dooars Coal Traders, 15 Jul 2026.",
                "Scope: mining origin traceability, weighbridge integrity, labour practices.",
            ]),
            ("Findings", [
                "Weighbridge calibration certificate expired - supplier flagged.",
                "PPE non-compliance at the loading point; corrective action plan issued.",
                "No evidence of child or forced labour in the sampled workforce.",
            ]),
        ],
    }

    for suffix, body in bodies.items():
        if name.startswith(suffix) or suffix in name:
            return (f"{COMPANY['name']} | compliance vault", common + body)

    # Fallback keeps every seeded document a valid, readable file.
    return (
        f"{COMPANY['name']} | compliance vault",
        common + [("Summary", [
            f"This document supports the disclosure: {name}.",
            _FACTOR_NOTE,
        ])],
    )


def _slug(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9._-]+", "-", ascii_name).strip("-").lower()


# ── Seeding ───────────────────────────────────────────────────────────────
def _ensure_bucket(sb) -> None:
    try:
        existing = [getattr(b, "name", None) or (b.get("name") if isinstance(b, dict) else None)
                    for b in sb.storage.list_buckets()]
    except Exception as exc:  # noqa: BLE001 - storage may be unavailable
        print(f"  ! could not list storage buckets ({type(exc).__name__}); continuing without uploads")
        return
    if BUCKET not in existing:
        sb.storage.create_bucket(BUCKET, options={"public": False})
        print(f"  storage: created bucket '{BUCKET}'")
    else:
        print(f"  storage: bucket '{BUCKET}' already exists")


def _reset_demo_company(sb) -> None:
    rows = []
    for org in ORGANISATIONS:
        rows += sb.table("companies").select("id").eq("name", org["name"]).execute().data
    for row in rows:
        prefix = row["id"]
        try:
            files = sb.storage.from_(BUCKET).list(prefix) or []
            if files:
                sb.storage.from_(BUCKET).remove([f"{prefix}/{f['name']}" for f in files])
        except Exception:  # noqa: BLE001 - best-effort cleanup
            pass
        sb.table("companies").delete().eq("id", prefix).execute()
    if rows:
        print(f"  reset: removed {len(rows)} previous demo company row(s) and their cascades")


# ── Partner organisations ─────────────────────────────────────────────────
# Suppliers and buyers on the same workspace, so an Admin sees a real
# multi-tenant picture instead of one company with invented colleagues.
_PARTNER_SUPPLIERS = {
    "Dooars Coal Traders": [
        {"name": "Raniganj Colliery Supplies", "material": "Coal (G9 non-coking)", "distanceKm": 210, "sustainabilityScore": 44, "flag": True, "certified": False, "lastSubmissionDays": 64},
        {"name": "Teesta Transport Co.", "material": "Road freight", "distanceKm": 38, "sustainabilityScore": 71, "flag": False, "certified": True, "lastSubmissionDays": 12},
        {"name": "North Bengal Weighbridge Services", "material": "Calibration", "distanceKm": 12, "sustainabilityScore": 58, "flag": False, "certified": False, "lastSubmissionDays": 40},
    ],
    "Kanchenjunga Logistics Pvt Ltd": [
        {"name": "Siliguri Diesel Depot", "material": "Diesel (HSD)", "distanceKm": 9, "sustainabilityScore": 66, "flag": False, "certified": True, "lastSubmissionDays": 18},
        {"name": "Hill Route Tyres", "material": "Tyres & retreads", "distanceKm": 26, "sustainabilityScore": 39, "flag": True, "certified": False, "lastSubmissionDays": 71},
    ],
    "Terai Alloys Pvt Ltd": [
        {"name": "Bharat Scrap Traders", "material": "Steel scrap", "distanceKm": 74, "sustainabilityScore": 52, "flag": False, "certified": False, "lastSubmissionDays": 35},
        {"name": "Damodar Ferro Alloys", "material": "Ferro-silicon", "distanceKm": 320, "sustainabilityScore": 61, "flag": False, "certified": True, "lastSubmissionDays": 22},
        {"name": "Cooch Behar Lime Works", "material": "Lime", "distanceKm": 160, "sustainabilityScore": 0, "flag": True, "certified": False, "lastSubmissionDays": None},
    ],
}

_PARTNER_DOCUMENTS = {
    "Dooars Coal Traders": [
        ("WBPCB Consent to Operate — Washery.pdf", "Certificate", "2026-03-11"),
        ("Coal Washery Effluent Monitoring Report.pdf", "Report", "2026-08-14"),
        ("Supplier Code of Conduct Acceptance.pdf", "Evidence", "2026-05-06"),
    ],
    "Kanchenjunga Logistics Pvt Ltd": [
        ("Fleet Emission Inventory FY25-26.pdf", "Report", "2026-07-21"),
        ("Driver Welfare & Safety Policy.pdf", "Certificate", "2026-04-09"),
        ("Warehouse Fire Safety Certificate.pdf", "Certificate", "2026-06-02"),
    ],
    "Terai Alloys Pvt Ltd": [
        ("ISO 9001:2015 Certificate.pdf", "Certificate", "2026-02-27"),
        ("Emission Intensity Declaration FY25-26.pdf", "Report", "2026-08-05"),
        ("Scrap Procurement Register — Q2 FY26.pdf", "Evidence", "2026-09-01"),
    ],
}


def _seed_partner_orgs(sb, primary_company_id: str) -> None:
    for org in ORGANISATIONS[1:]:
        people = [u for u in TEAM if u["organisation"] == org["name"]]
        company = sb.table("companies").insert({
            "name": org["name"],
            "gstin": org["gstin"],
            "sector": org["sector"],
            "location": org["location"],
            "export_status": True,
            "plan": org["plan"],
            "employees": org["employees"],
            "turnover_cr": org["turnoverCr"],
            "contact_name": org["contact"],
            "contact_email": org["email"],
        }).execute()
        cid = company.data[0]["id"]

        if people:
            sb.table("users").insert([
                {
                    "company_id": cid,
                    "full_name": p["name"],
                    "email": p["email"],
                    "password_hash": hash_password(secrets.token_urlsafe(18)),
                    "role": p["role"],
                    "last_active": p["lastActive"],
                }
                for p in people
            ]).execute()

        metrics = org["metrics"]
        sb.table("dashboard_kpis").insert({
            "company_id": cid,
            "compliance_score": min(99, metrics["brsr"] + 4),
            "total_emissions": metrics["emissions"],
            "emissions_trend_pct": -1.4,
            "reports_due": metrics["deadlines"],
            "next_deadline": "CBAM Quarterly Declaration (EU) — due 31 Jan 2027",
            "risk_flags": metrics["riskFlags"],
        }).execute()

        sb.table("brsr_reports").insert({
            "company_id": cid,
            "status": "draft",
            "completeness": metrics["brsr"],
            "category_scores": [],
            "principles": [],
        }).execute()

        suppliers = _PARTNER_SUPPLIERS.get(org["name"], [])
        if suppliers:
            risk = {r["name"]: r for r in carbon.assess_suppliers(suppliers)["suppliers"]}
            sb.table("suppliers").insert([
                {
                    "company_id": cid,
                    "name": s["name"],
                    "material": s["material"],
                    "distance_km": s["distanceKm"],
                    "sustainability_score": s["sustainabilityScore"],
                    "flag": s["flag"],
                    "risk_index": risk[s["name"]]["riskIndex"],
                    "risk_tier": risk[s["name"]]["tier"],
                    "drivers": risk[s["name"]]["drivers"],
                }
                for s in suppliers
            ]).execute()

        rows = []
        for name, doc_type, date in _PARTNER_DOCUMENTS.get(org["name"], []):
            title = name.rsplit(".", 1)[0]
            payload = build_pdf(
                title,
                f"{org['name']} · compliance vault",
                [
                    ("Organisation", [org["name"], org["location"], f"GSTIN {org['gstin']}"]),
                    ("Summary", [
                        f"Prepared by {org['contact']} ({org['email']}).",
                        f"Reported emissions: {metrics['emissions']:,.2f} tCO2e "
                        f"at {metrics['intensity']} tCO2e per tonne.",
                    ]),
                ],
            )
            path = f"{cid}/{_slug(title)}.pdf"
            try:
                sb.storage.from_(BUCKET).upload(
                    path, payload, {"content-type": "application/pdf", "upsert": "true"}
                )
            except Exception as exc:  # noqa: BLE001
                print(f"  ! upload failed for {name}: {type(exc).__name__}")
                path = None
            rows.append({
                "company_id": cid,
                "name": name,
                "type": doc_type,
                "version": "v1",
                "date": date,
                "storage_bucket": BUCKET,
                "storage_path": path,
                "sha256": hashlib.sha256(payload).hexdigest(),
                "size_bytes": len(payload),
            })
        if rows:
            sb.table("documents").insert(rows).execute()

        sb.table("deadlines").insert([
            {"company_id": cid, "label": "CBAM Quarterly Declaration (EU)",
             "date": "2027-01-31", "days_left": 58},
            {"company_id": cid, "label": "BRSR Annual Filing (SEBI LODR)",
             "date": "2027-06-30", "days_left": 208},
        ][: max(1, metrics["deadlines"])]).execute()

        print(f"  partner: {org['name']} — {len(people)} users, {len(suppliers)} suppliers, {len(rows)} documents")


def seed() -> None:
    if not SUPABASE_CONFIGURED:
        raise SystemExit(
            "SUPABASE_URL / SUPABASE_KEY are not set in backend/.env - "
            "nothing to seed. Copy .env.example to .env and fill in your "
            "Supabase project credentials first."
        )

    print("Seeding GreenComply demo data into Supabase...")
    apply_schema()
    sb = get_supabase()
    _ensure_bucket(sb)
    _reset_demo_company(sb)

    company = sb.table("companies").insert({
        "name": COMPANY["name"],
        "gstin": COMPANY["gstin"],
        "sector": COMPANY["sector"],
        "location": COMPANY["location"],
        "export_status": COMPANY["export_status"],
        "plan": COMPANY["plan"],
        "employees": COMPANY["employees"],
        "turnover_cr": COMPANY["turnover_cr"],
        "contact_name": TEAM[0]["name"],
        "contact_email": DEMO_EMAIL,
    }).execute()
    company_id = company.data[0]["id"]
    print(f"  companies: 1 row (id={company_id})")

    # Real people, not placeholders: one working login (the admin) and
    # colleagues who exist as records with roles and last-seen times.
    primary_team = [u for u in TEAM if u["organisation"] == COMPANY["name"]]
    user_rows = []
    for i, person in enumerate(primary_team):
        user_rows.append({
            "company_id": company_id,
            "full_name": person["name"],
            "email": DEMO_EMAIL if i == 0 else person["email"],
            "password_hash": hash_password(DEMO_PASSWORD if i == 0 else secrets.token_urlsafe(18)),
            "role": person["role"],
            "last_active": person["lastActive"],
        })
    sb.table("users").insert(user_rows).execute()
    print(f"  users: {len(user_rows)} rows ({primary_team[0]['name']} is the admin login)")

    sb.table("data_source_status").insert([
        {
            "company_id": company_id,
            "category": d["id"],
            "completeness": d["completeness"],
            "last_updated": d["lastUpdated"],
        }
        for d in DATA_SOURCES
    ]).execute()
    print(f"  data_source_status: {len(DATA_SOURCES)} rows")

    # Activity ledger - the numbers every screen is derived from.
    entries = []
    for row in ACTIVITY_LEDGER:
        factor = carbon.FACTOR_BY_ID[row["factor"]]
        entries.append({
            "company_id": company_id,
            "category": row["category"],
            "factor_id": row["factor"],
            "facility": row["facility"],
            "period": row["period"],
            "value": row["quantity"],
            "unit": factor["unit"].split(" per ")[-1],
            "quality": row["quality"],
            "co2e_tonnes": carbon.calculate([row])["totals"]["total"],
        })
    for i in range(0, len(entries), 100):
        sb.table("data_entries").insert(entries[i:i + 100]).execute()
    print(f"  data_entries: {len(entries)} rows ({len(PERIODS)} months x activity lines)")

    monthly = []
    for period, _label in PERIODS:
        result = carbon.calculate(
            [e for e in ACTIVITY_LEDGER if e["period"] == period],
            output_tonnes=PRODUCTION_TONNES.get(period),
        )
        monthly.append({
            "company_id": company_id,
            "facility": "Site-wide (all 5 facilities)",
            "period": period,
            "scope1": result["totals"]["scope1"],
            "scope2": result["totals"]["scope2"],
            "scope3": result["totals"]["scope3"],
        })
    sb.table("emission_records").insert(monthly).execute()
    print(f"  emission_records: {len(monthly)} rows ({monthly[0]['period']} -> {monthly[-1]['period']})")

    factors = [
        {
            "factor_id": f["id"],
            "label": f["label"],
            "source": f["source"],
            "factor": f"{f['factor']} kgCO2e per {f['unit']}",
            "unit": f["unit"],
            "scope": f["scope"],
            "uncertainty_pct": f["uncertainty_pct"],
            "reference_year": f["reference_year"],
            "data_class": f["data_class"],
        }
        for f in carbon.FACTORS
    ]
    sb.table("emission_factors").delete().neq("source", "").execute()
    sb.table("emission_factors").insert(factors).execute()
    print(f"  emission_factors: {len(factors)} rows with source and uncertainty")

    brsr = carbon.assess_brsr(DOCUMENTS, DATA_SOURCES)
    sb.table("brsr_reports").insert({
        "company_id": company_id,
        "status": "draft",
        "completeness": brsr["completeness"],
        "category_scores": brsr["categoryScores"],
        "principles": brsr["principles"],
    }).execute()
    print(f"  brsr_reports: 1 row ({brsr['completeness']}% complete, {len(brsr['principles'])} principles)")

    sb.table("cbam_declarations").insert([
        {
            "company_id": company_id,
            "shipment_ref": s["id"],
            "product": s["product"],
            "tonnes": s["tonnes"],
            "emissions_per_tonne": s["emissionsPerTonne"],
            "benchmark": s["benchmark"],
            "embedded_tonnes": s.get("embeddedTonnes"),
            "chargeable_tonnes": round(s["tonnes"] * s["emissionsPerTonne"] * 0.025, 3),
            "carbon_cost": s.get("carbonCost"),
            "cost_at_full_phase": s.get("certificateCostFull"),
            "declaration_year": 2026,
            "status": s["status"],
        }
        for s in CBAM_SHIPMENTS
    ]).execute()
    print(f"  cbam_declarations: {len(CBAM_SHIPMENTS)} rows "
          f"({sum(1 for s in CBAM_SHIPMENTS if s['status'] == 'Overdue')} overdue)")

    risk = {r["name"]: r for r in carbon.assess_suppliers(SUPPLIERS)["suppliers"]}
    sb.table("suppliers").insert([
        {
            "company_id": company_id,
            "name": s["name"],
            "material": s["material"],
            "distance_km": s["distanceKm"],
            "sustainability_score": s["sustainabilityScore"],
            "flag": s["flag"],
            "risk_index": risk[s["name"]]["riskIndex"],
            "risk_tier": risk[s["name"]]["tier"],
            "drivers": risk[s["name"]]["drivers"],
        }
        for s in SUPPLIERS
    ]).execute()
    print(f"  suppliers: {len(SUPPLIERS)} rows ({sum(1 for s in SUPPLIERS if s['flag'])} flagged, "
          f"{sum(1 for r in risk.values() if r['tier'] in ('High', 'Critical'))} high/critical)")

    # Documents: metadata + a real PDF per row, uploaded to Storage.
    doc_rows, uploaded = [], 0
    for d in DOCUMENTS:
        subtitle, sections = _doc_body(d["name"])
        title = d["name"].rsplit(".", 1)[0]
        if d["name"].lower().endswith(".xml"):
            payload = _cbam_xml(d)
        else:
            payload = build_pdf(title, subtitle, sections)
        stem = d["name"].rsplit(".", 1)[0]
        ext = "xml" if d["name"].lower().endswith(".xml") else "pdf"
        path = f"{company_id}/{_slug(stem)}.{ext}"
        try:
            sb.storage.from_(BUCKET).upload(
                path,
                payload,
                {"content-type": "application/pdf" if path.endswith(".pdf") else "application/xml",
                 "upsert": "true"},
            )
            uploaded += 1
        except Exception as exc:  # noqa: BLE001 - keep seeding rows even if one upload fails
            print(f"  ! upload failed for {d['name']}: {type(exc).__name__}: {str(exc)[:120]}")
            path = None
        doc_rows.append({
            "company_id": company_id,
            "name": d["name"],
            "type": d["type"],
            "version": d["version"],
            "date": d["date"],
            "storage_bucket": BUCKET,
            "storage_path": path,
            "sha256": hashlib.sha256(payload).hexdigest(),
            "size_bytes": len(payload),
        })
    sb.table("documents").insert(doc_rows).execute()
    print(f"  documents: {len(doc_rows)} rows, {uploaded} files uploaded to '{BUCKET}'")

    sb.table("dashboard_kpis").insert({
        "company_id": company_id,
        "compliance_score": KPIS["complianceScore"],
        "total_emissions": KPIS["totalEmissions"],
        "emissions_trend_pct": KPIS["emissionsTrendPct"],
        "reports_due": KPIS["reportsDue"],
        "next_deadline": KPIS["nextDeadline"],
        "risk_flags": KPIS["riskFlags"],
    }).execute()
    print("  dashboard_kpis: 1 row")

    sb.table("deadlines").insert([
        {"company_id": company_id, "label": d["label"], "date": d["date"], "days_left": d["daysLeft"]}
        for d in DEADLINES
    ]).execute()
    print(f"  deadlines: {len(DEADLINES)} rows (incl. 1 overdue)")

    # Stagger created_at so the feed shows varied, realistic timestamps.
    sb.table("activity_log").insert([
        {"company_id": company_id, "text": a["text"], "created_at": a.get("created_at") or _ago(hours=24 * i)}
        for i, a in enumerate(ACTIVITY_FEED)
    ]).execute()
    print(f"  activity_log: {len(ACTIVITY_FEED)} rows")

    _seed_partner_orgs(sb, company_id)

    print(f"\nDone. {_TOTAL:,.2f} tCO2e across {len(ACTIVITY_LEDGER)} activity records; "
          f"BRSR {brsr['completeness']}%, compliance score {KPIS['complianceScore']}.")
    print("Log in with:")
    print(f"  email:    {DEMO_EMAIL}")
    print(f"  password: {DEMO_PASSWORD}")


def _cbam_xml(d: dict) -> bytes:
    """A plausible CBAM declaration XML - importers receive these from suppliers."""
    shipment = next((s for s in CBAM_SHIPMENTS if s["id"] in d["name"]), CBAM_SHIPMENTS[0])
    body = f"""<?xml version="1.0" encoding="UTF-8"?>
<CBAMDeclaration xmlns="urn:eu:cbam:declaration:1.0">
  <Declarant>
    <Name>{COMPANY['name']}</Name>
    <GSTIN>{COMPANY['gstin']}</GSTIN>
    <Country>IN</Country>
  </Declarant>
  <ReportingPeriod>{d['date'][:7]}</ReportingPeriod>
  <Goods>
    <ShipmentRef>{shipment['id']}</ShipmentRef>
    <CNCode>7208</CNCode>
    <Description>{shipment['product']}</Description>
    <NetMassTonnes>{shipment['tonnes']}</NetMassTonnes>
    <EmbeddedEmissionsPerTonne>{shipment['emissionsPerTonne']}</EmbeddedEmissionsPerTonne>
    <Method>Actual emissions - Implementing Regulation (EU) 2023/1773</Method>
  </Goods>
  <PreparedBy>GreenComply carbon engine {carbon.ENGINE_VERSION}</PreparedBy>
</CBAMDeclaration>
"""
    return body.encode("utf-8")


if __name__ == "__main__":
    seed()
