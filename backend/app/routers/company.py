from fastapi import APIRouter, Depends

from app.config import SUPABASE_CONFIGURED
from app.db import get_supabase
from app.auth import get_current_user
from app.models import CompanyProfileUpdate
from app.mock_data import COMPANY
from app.team import TEAM

router = APIRouter(prefix="/api/company", tags=["company"])


@router.get("/profile")
def get_profile(user: dict = Depends(get_current_user)):
    if SUPABASE_CONFIGURED:
        sb = get_supabase()
        result = sb.table("companies").select("*").eq("id", user["company_id"]).single().execute()
        return result.data
    return COMPANY


@router.get("/team")
def team(user: dict = Depends(get_current_user)):
    """The people with access to the signed-in company."""
    if SUPABASE_CONFIGURED:
        sb = get_supabase()
        rows = (
            sb.table("users")
            .select("email,full_name,role,last_active")
            .eq("company_id", user["company_id"]).execute().data
        )
        people = [
            {
                "name": r.get("full_name") or (r.get("email") or "").split("@")[0],
                "role": r.get("role") or "Viewer",
                "email": r["email"],
                "lastActive": r.get("last_active"),
            }
            for r in rows
        ]
        return sorted(people, key=lambda p: (p["role"] != "Admin", p["name"]))
    return [
        {"name": u["name"], "role": u["role"], "email": u["email"], "lastActive": u["lastActive"]}
        for u in TEAM if u["organisation"] == COMPANY["name"]
    ]


@router.put("/profile")
def update_profile(body: CompanyProfileUpdate, user: dict = Depends(get_current_user)):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if SUPABASE_CONFIGURED:
        sb = get_supabase()
        result = sb.table("companies").update(updates).eq("id", user["company_id"]).execute()
        return result.data[0]
    return {**COMPANY, **updates}
