from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from api.auth import get_user_from_request
from business_profile import (
    load_business_for_owner,
    normalize_walk_in_note,
    normalize_walk_in_policy,
    parse_default_appointment_minutes,
    parse_service_required,
    validate_business_name,
)
from communication.ensure import get_default_business_for_owner, resolve_target_business_for_new_receptionist

router = APIRouter()


def _require_auth(request: Request) -> tuple[dict | None, object | None]:
    user, supabase = get_user_from_request(request)
    if not user or not supabase:
        return (None, None)
    return (user, supabase)


def _business_payload(user_row: dict | None, business: dict | None) -> dict:
    user_row = user_row or {}
    business = business or {}
    name = (business.get("name") or user_row.get("business_name") or "")
    address = user_row.get("business_address") or ""
    walk_in = business.get("walk_in_policy")
    return {
        "business_name": (str(name).strip() or None),
        "business_address": (str(address).strip() or None),
        "walk_in_policy": normalize_walk_in_policy(walk_in),
        "walk_in_note": normalize_walk_in_note(business.get("walk_in_note")),
        "service_required": parse_service_required(business.get("service_required")),
        "default_appointment_minutes": parse_default_appointment_minutes(
            business.get("default_appointment_minutes")
        ),
    }


@router.get("/settings/business")
async def get_settings_business(request: Request):
    user, supabase = _require_auth(request)
    if not user:
        return JSONResponse({"error": "Unauthorized"}, status_code=401)

    user_res = (
        supabase.table("users")
        .select("business_name, business_address")
        .eq("id", user["id"])
        .limit(1)
        .execute()
    )
    user_row = (user_res.data or [None])[0] if user_res.data else None
    business = load_business_for_owner(supabase, user["id"])
    return _business_payload(user_row if isinstance(user_row, dict) else {}, business)


@router.post("/settings/business")
@router.patch("/settings/business")
async def settings_business(request: Request):
    user, supabase = _require_auth(request)
    if not user:
        return JSONResponse({"error": "Unauthorized"}, status_code=401)

    try:
        body = await request.json()
    except Exception:
        body = {}

    business_name, name_error = validate_business_name(body.get("business_name"))
    if name_error:
        return JSONResponse({"error": name_error}, status_code=400)

    business_address = (body.get("business_address") or "").strip() or None
    now = datetime.utcnow().isoformat() + "Z"
    supabase.table("users").update({
        "business_name": business_name,
        "business_address": business_address,
        "updated_at": now,
    }).eq("id", user["id"]).execute()

    default_biz = get_default_business_for_owner(supabase, user["id"])
    if not default_biz:
        try:
            default_biz = resolve_target_business_for_new_receptionist(supabase, user["id"], None)
        except Exception:
            default_biz = None

    updates: dict = {"name": business_name, "updated_at": now}
    if "walk_in_policy" in body:
        raw_policy = body.get("walk_in_policy")
        if raw_policy in (None, ""):
            updates["walk_in_policy"] = None
        else:
            policy = normalize_walk_in_policy(raw_policy)
            if not policy:
                return JSONResponse(
                    {"error": "walk_in_policy must be yes, no, or sometimes."},
                    status_code=400,
                )
            updates["walk_in_policy"] = policy
    if "walk_in_note" in body:
        updates["walk_in_note"] = normalize_walk_in_note(body.get("walk_in_note"))
    if "service_required" in body:
        updates["service_required"] = parse_service_required(body.get("service_required"))
    if "default_appointment_minutes" in body:
        updates["default_appointment_minutes"] = parse_default_appointment_minutes(
            body.get("default_appointment_minutes")
        )

    if default_biz:
        try:
            supabase.table("businesses").update(updates).eq("id", default_biz["id"]).execute()
        except Exception:
            # Migration 052 may not be applied yet; still persist the required name.
            supabase.table("businesses").update(
                {"name": business_name, "updated_at": now}
            ).eq("id", default_biz["id"]).execute()

    business = load_business_for_owner(supabase, user["id"])
    return {"success": True, **_business_payload({"business_address": business_address, "business_name": business_name}, business)}


@router.post("/settings/plan-split")
async def settings_plan_split(request: Request):
    user, supabase = _require_auth(request)
    if not user:
        return JSONResponse({"error": "Unauthorized"}, status_code=401)

    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON"}, status_code=400)
    inbound_pct = body.get("inbound_percent")
    if isinstance(inbound_pct, str):
        try:
            inbound_pct = int(inbound_pct)
        except ValueError:
            inbound_pct = None
    if inbound_pct is None or not (0 <= inbound_pct <= 100):
        return JSONResponse({"error": "inbound_percent must be 0-100"}, status_code=400)

    existing = supabase.table("user_plans").select("allocated_inbound_minutes, allocated_outbound_minutes").eq("user_id", user["id"]).limit(1).execute()
    plan_row = existing.data[0] if existing.data and len(existing.data) > 0 else None
    if not plan_row:
        return JSONResponse({"error": "No plan found. Subscribe to a plan first."}, status_code=400)
    total = (plan_row.get("allocated_inbound_minutes") or 0) + (plan_row.get("allocated_outbound_minutes") or 0)
    outbound_pct = 100 - inbound_pct
    updates = {
        "inbound_percent": inbound_pct,
        "outbound_percent": outbound_pct,
        "updated_at": datetime.utcnow().isoformat() + "Z",
    }
    if total > 0:
        updates["allocated_inbound_minutes"] = int((total * inbound_pct) / 100)
        updates["allocated_outbound_minutes"] = total - updates["allocated_inbound_minutes"]
    supabase.table("user_plans").update(updates).eq("user_id", user["id"]).execute()
    return {"success": True}
