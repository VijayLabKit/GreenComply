from fastapi import APIRouter, Depends, HTTPException

from app.auth import get_current_user
from app.config import SUPABASE_CONFIGURED
from app.db import get_supabase
from app import team


router = APIRouter(prefix="/api/admin", tags=["admin"])


def _require_admin(user: dict) -> None:
    if (user.get("role") or "").lower() != "admin":
        raise HTTPException(status_code=403, detail="Admin role required")


def _from_supabase(sb) -> dict:
    companies = sb.table("companies").select("*").order("name").execute().data or []
    users = sb.table("users").select("*").execute().data or []
    kpis = sb.table("dashboard_kpis").select("*").execute().data or []
    documents = sb.table("documents").select("company_id").execute().data or []
    suppliers = sb.table("suppliers").select("company_id").execute().data or []
    brsr = sb.table("brsr_reports").select("company_id,completeness").execute().data or []
    deadlines = sb.table("deadlines").select("company_id,days_left").execute().data or []

    def count(rows, company_id):
        return sum(1 for r in rows if r.get("company_id") == company_id)

    kpi_by_company = {k["company_id"]: k for k in kpis}
    brsr_by_company = {b["company_id"]: b["completeness"] for b in brsr}

    organisations = []
    for c in companies:
        kpi = kpi_by_company.get(c["id"], {})
        people = sorted(
            (
                {
                    "id": u["id"],
                    "name": u.get("full_name") or (u.get("email") or "").split("@")[0],
                    "email": u["email"],
                    "role": u.get("role") or "Viewer",
                    "lastActive": u.get("last_active"),
                }
                for u in users
                if u.get("company_id") == c["id"]
            ),
            key=lambda u: u["name"],
        )
        organisations.append({
            "id": c["id"],
            "name": c["name"],
            "sector": c.get("sector"),
            "location": c.get("location"),
            "gstin": c.get("gstin"),
            "plan": c.get("plan"),
            "contact": c.get("contact_name") or (people[0]["name"] if people else None),
            "email": c.get("contact_email") or (people[0]["email"] if people else None),
            "employees": c.get("employees"),
            "turnoverCr": c.get("turnover_cr"),
            "since": (c.get("created_at") or "")[:4] if c.get("created_at") else None,
            "users": people,
            "metrics": {
                "emissions": float(kpi.get("total_emissions") or 0),
                "intensity": None,
                "brsr": int(brsr_by_company.get(c["id"]) or 0),
                "documents": count(documents, c["id"]),
                "suppliers": count(suppliers, c["id"]),
                "users": len(people),
                "riskFlags": int(kpi.get("risk_flags") or 0),
                "deadlines": sum(
                    1 for d in deadlines
                    if d.get("company_id") == c["id"] and (d.get("days_left") or 0) >= 0
                ),
            },
        })

    emissions_total = sum(o["metrics"]["emissions"] for o in organisations)
    totals = {
        "organisations": len(organisations),
        "users": sum(len(o["users"]) for o in organisations),
        "emissions": round(emissions_total, 2),
        "documents": sum(o["metrics"]["documents"] for o in organisations),
        "suppliers": sum(o["metrics"]["suppliers"] for o in organisations),
        "riskFlags": sum(o["metrics"]["riskFlags"] for o in organisations),
        "admins": sum(1 for u in users if (u.get("role") or "").lower() == "admin"),
        "editors": sum(1 for u in users if (u.get("role") or "").lower() == "editor"),
        "viewers": sum(1 for u in users if (u.get("role") or "").lower() == "viewer"),
        "brsr": round(
            sum(o["metrics"]["emissions"] * o["metrics"]["brsr"] for o in organisations)
            / emissions_total
        ) if emissions_total else 0,
    }
    return {"totals": totals, "organisations": organisations, "roles": ["Admin", "Editor", "Viewer"]}


@router.get("/overview")
def overview(user: dict = Depends(get_current_user)):
    """Every organisation in the workspace, its people and its compliance data."""
    _require_admin(user)
    if SUPABASE_CONFIGURED:
        return _from_supabase(get_supabase())
    return team.overview()


@router.get("/users")
def users(user: dict = Depends(get_current_user)):
    """The full directory across organisations (the overview already nests it)."""
    _require_admin(user)
    if SUPABASE_CONFIGURED:
        return _from_supabase(get_supabase())
    return team.TEAM
