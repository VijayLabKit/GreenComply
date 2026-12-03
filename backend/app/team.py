"""
The demo organisations and the people in them.

The product is single-tenant for a company user, but an Admin sees every
organisation in the workspace: who is in it, how much of its data is in the
vault, and what it reports. Demo mode builds that view from this module;
Supabase mode builds the identical shape from the database (see
``routers/admin.py``), and ``app/seed.py`` writes these rows.
"""

from __future__ import annotations

from app.mock_data import COMPANY, DOCUMENTS, KPIS

# Real-looking people, company domains and roles. The first Admin is the
# account the seeder creates, so its email/password come from .env.
TEAM = [
    {"id": 1,  "name": "Rituparna Sengupta", "email": "r.sengupta@himalayansteel.in",
     "role": "Admin",  "organisation": "Himalayan Steel Works Pvt. Ltd.",
     "lastActive": "2026-12-03T09:41:00+05:30"},
    {"id": 2,  "name": "Arindam Bose",       "email": "a.bose@himalayansteel.in",
     "role": "Editor", "organisation": "Himalayan Steel Works Pvt. Ltd.",
     "lastActive": "2026-12-03T08:12:00+05:30"},
    {"id": 3,  "name": "Sneha Iyer",          "email": "s.iyer@himalayansteel.in",
     "role": "Editor", "organisation": "Himalayan Steel Works Pvt. Ltd.",
     "lastActive": "2026-12-02T18:05:00+05:30"},
    {"id": 4,  "name": "Farhan Qureshi",      "email": "f.qureshi@himalayansteel.in",
     "role": "Editor", "organisation": "Himalayan Steel Works Pvt. Ltd.",
     "lastActive": "2026-12-02T11:26:00+05:30"},
    {"id": 5,  "name": "Nilanjana Ghosh",     "email": "n.ghosh@himalayansteel.in",
     "role": "Viewer", "organisation": "Himalayan Steel Works Pvt. Ltd.",
     "lastActive": "2026-12-01T16:48:00+05:30"},
    {"id": 6,  "name": "Priyanka Chettri",    "email": "p.chettri@himalayansteel.in",
     "role": "Viewer", "organisation": "Himalayan Steel Works Pvt. Ltd.",
     "lastActive": "2026-11-29T12:02:00+05:30"},
    {"id": 7,  "name": "Debashis Roy",         "email": "d.roy@dooarscoal.in",
     "role": "Admin",  "organisation": "Dooars Coal Traders",
     "lastActive": "2026-12-02T19:37:00+05:30"},
    {"id": 8,  "name": "Moumita Das",         "email": "m.das@dooarscoal.in",
     "role": "Editor", "organisation": "Dooars Coal Traders",
     "lastActive": "2026-11-30T09:15:00+05:30"},
    {"id": 9,  "name": "Karma Bhutia",         "email": "k.bhutia@kanchenjungalogistics.in",
     "role": "Admin",  "organisation": "Kanchenjunga Logistics Pvt Ltd",
     "lastActive": "2026-12-01T07:58:00+05:30"},
    {"id": 10, "name": "Tenzing Lepcha",       "email": "t.lepcha@kanchenjungalogistics.in",
     "role": "Viewer", "organisation": "Kanchenjunga Logistics Pvt Ltd",
     "lastActive": "2026-11-27T14:40:00+05:30"},
    {"id": 11, "name": "Abhishek Jha",         "email": "a.jha@teraialloys.in",
     "role": "Admin",  "organisation": "Terai Alloys Pvt Ltd",
     "lastActive": "2026-11-26T10:21:00+05:30"},
]

# Workspace view for an Admin. The primary organisation's numbers come from
# the engine (KPIS), the others carry their own reported figures.
ORGANISATIONS = [
    {
        "id": "org-hsw", "name": COMPANY["name"], "sector": COMPANY["sector"],
        "location": COMPANY["location"], "gstin": COMPANY["gstin"],
        "plan": COMPANY["plan"], "contact": "Rituparna Sengupta",
        "email": "r.sengupta@himalayansteel.in", "employees": COMPANY["employees"],
        "turnoverCr": COMPANY["turnover_cr"], "since": "2019",
        "metrics": {
            "emissions": KPIS["totalEmissions"],
            "intensity": KPIS["model"]["intensity"],
            "brsr": 93, "documents": len(DOCUMENTS),
            "suppliers": 14, "users": 6, "riskFlags": KPIS["riskFlags"],
            "deadlines": 4,
        },
    },
    {
        "id": "org-dct", "name": "Dooars Coal Traders", "sector": "Coal trading & washery",
        "location": "Jalpaiguri, West Bengal", "gstin": "19AAFCD7624M1Z8",
        "plan": "Supplier Pro", "contact": "Debashis Roy",
        "email": "d.roy@dooarscoal.in", "employees": 84, "turnoverCr": 37.6,
        "since": "2016",
        "metrics": {
            "emissions": 1842.6, "intensity": 4.12, "brsr": 41,
            "documents": 3, "suppliers": 3, "users": 2, "riskFlags": 2,
            "deadlines": 1,
        },
    },
    {
        "id": "org-kl", "name": "Kanchenjunga Logistics Pvt Ltd", "sector": "Road freight & warehousing",
        "location": "Siliguri, West Bengal", "gstin": "19AAGCK3381N1Z4",
        "plan": "Supplier Pro", "contact": "Karma Bhutia",
        "email": "k.bhutia@kanchenjungalogistics.in", "employees": 210,
        "turnoverCr": 64.2, "since": "2021",
        "metrics": {
            "emissions": 612.4, "intensity": 8.9, "brsr": 28,
            "documents": 3, "suppliers": 2, "users": 2, "riskFlags": 1,
            "deadlines": 1,
        },
    },
    {
        "id": "org-ta", "name": "Terai Alloys Pvt Ltd", "sector": "Steel billets & alloy wire",
        "location": "Siliguri, West Bengal", "gstin": "19AAHCT9057P1ZK",
        "plan": "Supplier", "contact": "Abhishek Jha",
        "email": "a.jha@teraialloys.in", "employees": 320, "turnoverCr": 118.5,
        "since": "2014",
        "metrics": {
            "emissions": 28905.7, "intensity": 2.44, "brsr": 57,
            "documents": 3, "suppliers": 3, "users": 1, "riskFlags": 3,
            "deadlines": 2,
        },
    },
]


def overview() -> dict:
    """Admin workspace view (demo mode) — same shape the Supabase branch builds."""
    organisations = []
    for org in ORGANISATIONS:
        people = [u for u in TEAM if u["organisation"] == org["name"]]
        organisations.append({
            **org,
            "users": people,
            "metrics": {**org["metrics"], "users": len(people)},
        })

    totals = {
        "organisations": len(organisations),
        "users": sum(len(o["users"]) for o in organisations),
        "emissions": round(sum(o["metrics"]["emissions"] for o in organisations), 2),
        "documents": sum(o["metrics"]["documents"] for o in organisations),
        "suppliers": sum(o["metrics"]["suppliers"] for o in organisations),
        "riskFlags": sum(o["metrics"]["riskFlags"] for o in organisations),
        "admins": sum(1 for u in TEAM if u["role"] == "Admin"),
        "editors": sum(1 for u in TEAM if u["role"] == "Editor"),
        "viewers": sum(1 for u in TEAM if u["role"] == "Viewer"),
        "brsr": round(
            sum(o["metrics"]["emissions"] * o["metrics"]["brsr"] for o in organisations)
            / max(1.0, sum(o["metrics"]["emissions"] for o in organisations))
        ),
    }
    return {"totals": totals, "organisations": organisations, "roles": ["Admin", "Editor", "Viewer"]}
