from __future__ import annotations

import logging
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from api.auth import get_user_from_request
from api.mobile.call_logs_projection import fetch_call_logs_with_fallback

logger = logging.getLogger(__name__)
router = APIRouter()


def _require_auth(request: Request) -> tuple[dict | None, object | None]:
    user, supabase = get_user_from_request(request)
    if not user or not supabase:
        return (None, None)
    return (user, supabase)


@router.get("/dashboard-summary")
async def dashboard_summary(request: Request):
    user, supabase = _require_auth(request)
    if not user:
        return JSONResponse({"error": "Unauthorized"}, status_code=401)

    recs = supabase.table("receptionists").select("id").eq("user_id", user["id"]).execute()
    rec_ids = [r["id"] for r in (recs.data or [])] if recs and recs.data else []
    plan_usage = _user_plans_usage(supabase, user["id"])
    if not rec_ids:
        logger.info("[CALL_DIAG] dashboard-summary user_id=%s rec_count=0 (no receptionists)", user["id"])
        return {
            "total_calls": 0,
            "total_minutes": 0.0,
            "recent_calls": [],
            **plan_usage,
        }

    # Aggregate from call_logs via RPC (counts only status='completed')
    total_calls = 0
    total_seconds = 0
    try:
        rpc = supabase.rpc("get_dashboard_summary", {"p_user_id": user["id"]}).execute()
        raw = rpc.data if rpc else None
        if isinstance(raw, list) and len(raw) > 0:
            row = raw[0] if isinstance(raw[0], dict) else {}
        elif isinstance(raw, dict):
            row = raw
        else:
            row = {}
        total_calls = int(row.get("total_calls") or 0)
        total_seconds = int(row.get("total_seconds") or 0)
        logger.info(
            "[CALL_DIAG] dashboard-summary RPC user_id=%s total_calls=%s total_seconds=%s rec_count=%s",
            user["id"], total_calls, total_seconds, len(rec_ids),
        )
    except Exception as e:
        logger.warning("[CALL_DIAG] dashboard-summary RPC failed: %s", e)

    total_minutes = round(total_seconds / 60.0, 2) if total_seconds else 0.0

    recent_calls = []
    select_mode = "full"
    try:
        recent_calls, select_mode, degraded_reason = fetch_call_logs_with_fallback(
            supabase=supabase,
            receptionist_ids=rec_ids,
            limit=10,
            completed_only=True,
            diag_tag="dashboard-summary",
        )
        if degraded_reason:
            logger.info("[CALL_DIAG] dashboard-summary recent_calls degraded reason=%s", degraded_reason)
    except Exception as e:
        logger.warning("[CALL_DIAG] dashboard-summary recent_calls failed: %s", e)

    return {
        "total_calls": total_calls,
        "total_minutes": total_minutes,
        "recent_calls": recent_calls,
        "recent_calls_select_mode": select_mode,
        **plan_usage,
        **_pending_plan_fields(supabase, user["id"]),
    }


def _user_plans_usage(supabase, user_id: str) -> dict:
    """Authoritative current-period usage from user_plans when a row exists.

    used_* minutes of 0 after an upgrade/renewal is a real value, not a miss.
    usage_minutes_realtime is null when there is no user_plans row so clients
    can fall back to usage_snapshots for older Stripe accounts.
    """
    empty = {
        "usage_minutes_realtime": None,
        "usage_source": None,
        "allocated_minutes": None,
    }
    try:
        up = (
            supabase.table("user_plans")
            .select(
                "used_inbound_minutes, used_outbound_minutes, "
                "allocated_inbound_minutes, allocated_outbound_minutes"
            )
            .eq("user_id", user_id)
            .limit(1)
            .execute()
        )
        if not (up and up.data and len(up.data) > 0):
            return empty
        row = up.data[0] if isinstance(up.data[0], dict) else {}
        inbound = float(row.get("used_inbound_minutes") or 0)
        outbound = float(row.get("used_outbound_minutes") or 0)
        alloc_in = float(row.get("allocated_inbound_minutes") or 0)
        alloc_out = float(row.get("allocated_outbound_minutes") or 0)
        allocated = alloc_in + alloc_out
        allocated_minutes = int(allocated) if allocated == int(allocated) else allocated
        return {
            "usage_minutes_realtime": round(inbound + outbound, 2),
            "usage_source": "user_plans",
            "allocated_minutes": allocated_minutes,
        }
    except Exception as e:
        logger.debug("[dashboard-summary] user_plans read failed: %s", e)
        return empty


def _pending_plan_fields(supabase, user_id: str) -> dict:
    """Pending Apple plan change for the dashboard minutes card."""
    empty = {
        "apple_pending_product_id": None,
        "apple_pending_plan_id": None,
        "apple_pending_effective_at": None,
    }
    try:
        profile = (
            supabase.table("users")
            .select("billing_plan_metadata")
            .eq("id", user_id)
            .limit(1)
            .execute()
        )
        meta = {}
        if profile.data and isinstance(profile.data[0], dict):
            meta = profile.data[0].get("billing_plan_metadata") or {}
        pending_product = (meta.get("apple_pending_product_id") or None) if isinstance(meta, dict) else None
        pending_plan = (meta.get("apple_pending_plan_id") or None) if isinstance(meta, dict) else None
        pending_at = (meta.get("apple_pending_effective_at") or None) if isinstance(meta, dict) else None
        if pending_product or pending_plan:
            return {
                "apple_pending_product_id": pending_product,
                "apple_pending_plan_id": pending_plan,
                "apple_pending_effective_at": pending_at,
            }
        sub = (
            supabase.table("subscriptions")
            .select("apple_pending_product_id, apple_pending_effective_at")
            .eq("user_id", user_id)
            .limit(1)
            .execute()
        )
        if sub.data and isinstance(sub.data[0], dict):
            row = sub.data[0]
            product = row.get("apple_pending_product_id")
            if product:
                from billing.apple_plans import plan_for_product_id

                plan = plan_for_product_id(str(product))
                return {
                    "apple_pending_product_id": product,
                    "apple_pending_plan_id": (plan or {}).get("plan_id"),
                    "apple_pending_effective_at": row.get("apple_pending_effective_at"),
                }
    except Exception as exc:
        logger.debug("[dashboard-summary] pending plan lookup failed: %s", exc)
    return empty

