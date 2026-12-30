"""Voice Calendar API - Google Calendar operations."""

from __future__ import annotations

import asyncio
import logging

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

from config import settings
from google_oauth_scopes import SCOPES
from supabase_client import create_service_role_client
from calendar_api._parsing import parse_datetime_range
from calendar_api._booking import (
    _resolve_service_for_booking,
    apply_resolved_service_duration,
    mentioned_configured_services,
)
from scheduling import check_availability, create_booking, reschedule_booking

logger = logging.getLogger(__name__)

DEFAULT_SLOT_MINUTES = 30
# Default for broad availability queries (e.g. "tomorrow morning") when duration not specified.
DEFAULT_AVAILABILITY_SLOT_MINUTES = 60
DEFAULT_TIMEZONE = "America/New_York"

# Business-day and period windows for range queries
BUSINESS_DAY_START_HOUR = 9
BUSINESS_DAY_END_HOUR = 17
SUGGESTED_SLOTS_MAX = 3


def _parse_datetime_range(date_str: str, timezone: str = DEFAULT_TIMEZONE) -> tuple[dict[str, str] | None, str]:
    return parse_datetime_range(
        date_str,
        timezone=timezone,
        business_day_start_hour=BUSINESS_DAY_START_HOUR,
        business_day_end_hour=BUSINESS_DAY_END_HOUR,
    )


def _get_calendar_service(refresh_token: str):
    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        scopes=SCOPES,
    )
    creds.refresh(Request())
    return build("calendar", "v3", credentials=creds)


def _resolve_location_calendar_id(
    supabase,
    receptionist_id: str,
    params: dict,
    fallback_calendar_id: str,
) -> str:
    """Prefer a store/location calendar when the caller named a location."""
    fallback = (fallback_calendar_id or "").strip() or "primary"
    location_id = (params.get("location_id") or "").strip()
    store_name = (
        params.get("store_name")
        or params.get("location_name")
        or params.get("store")
        or ""
    ).strip()
    try:
        row = None
        if location_id:
            r = (
                supabase.table("locations")
                .select("calendar_id")
                .eq("id", location_id)
                .eq("receptionist_id", receptionist_id)
                .limit(1)
                .execute()
            )
            row = (r.data or [None])[0]
        elif store_name:
            r = (
                supabase.table("locations")
                .select("calendar_id, name")
                .eq("receptionist_id", receptionist_id)
                .ilike("name", f"%{store_name}%")
                .limit(5)
                .execute()
            )
            rows = r.data or []
            if len(rows) == 1:
                row = rows[0]
            elif rows:
                exact = next(
                    (
                        x
                        for x in rows
                        if (x.get("name") or "").strip().lower() == store_name.lower()
                    ),
                    None,
                )
                row = exact or rows[0]
        if row and (row.get("calendar_id") or "").strip():
            return (row.get("calendar_id") or "").strip()
    except Exception as e:
        logger.warning("location calendar resolve failed: %s", e)
    return fallback


def _resolve_staff_calendar_id(
    supabase,
    receptionist_id: str,
    params: dict,
    fallback_calendar_id: str,
) -> str:
    """Prefer a staff member's calendar when the caller named one."""
    fallback = (fallback_calendar_id or "").strip() or "primary"
    staff_id = (params.get("staff_id") or "").strip()
    staff_name = (
        params.get("staff_name")
        or params.get("employee_name")
        or params.get("with_staff")
        or ""
    ).strip()
    try:
        row = None
        if staff_id:
            r = (
                supabase.table("staff")
                .select("calendar_id")
                .eq("id", staff_id)
                .eq("receptionist_id", receptionist_id)
                .limit(1)
                .execute()
            )
            row = (r.data or [None])[0]
        elif staff_name:
            r = (
                supabase.table("staff")
                .select("calendar_id, name")
                .eq("receptionist_id", receptionist_id)
                .ilike("name", f"%{staff_name}%")
                .limit(5)
                .execute()
            )
            rows = r.data or []
            if len(rows) == 1:
                row = rows[0]
            elif rows:
                exact = next(
                    (
                        x
                        for x in rows
                        if (x.get("name") or "").strip().lower() == staff_name.lower()
                    ),
                    None,
                )
                row = exact or rows[0]
        if row and (row.get("calendar_id") or "").strip():
            return (row.get("calendar_id") or "").strip()
    except Exception as e:
        logger.warning("staff calendar resolve failed: %s", e)
    return fallback


def handle_calendar_request_sync(body: dict) -> dict:
    """Handle POST /api/voice/calendar. Returns dict for JSON response."""
    from fastapi import HTTPException

    api_key = settings.voice_server_api_key
    if not api_key or not api_key.strip():
        raise HTTPException(status_code=503, detail="Calendar API not configured")

    receptionist_id = body.get("receptionist_id")
    action = body.get("action")
    params = body.get("params") or {}
    call_control_id = (body.get("call_control_id") or "").strip() or None

    if not receptionist_id or not isinstance(receptionist_id, str):
        raise HTTPException(status_code=400, detail="receptionist_id required")
    if action not in ("check_availability", "create_appointment", "reschedule_appointment"):
        raise HTTPException(status_code=400, detail="action must be check_availability, create_appointment, or reschedule_appointment")

    supabase = create_service_role_client()
    rec_res = supabase.table("receptionists").select(
        "id, user_id, calendar_id, status, active, mode, bookable_hours"
    ).eq("id", receptionist_id).execute()
    if not rec_res.data or len(rec_res.data) == 0:
        raise HTTPException(status_code=404, detail="Receptionist not found")
    rec = rec_res.data[0]
    if rec.get("status") != "active" or rec.get("active") is False:
        raise HTTPException(status_code=404, detail="Receptionist not found or inactive")
    user_res = supabase.table("users").select("calendar_refresh_token").eq("id", rec["user_id"]).execute()
    if not user_res.data or len(user_res.data) == 0 or not user_res.data[0].get("calendar_refresh_token"):
        return {
            "success": False,
            "error": "calendar_not_connected",
            "message": "Google Calendar is not connected for this receptionist.",
        }

    default_calendar_id = (rec.get("calendar_id") or "primary").strip() or "primary"
    refresh_token = user_res.data[0]["calendar_refresh_token"]
    is_business = (rec.get("mode") or "personal").strip().lower() == "business"

    try:
        service = _get_calendar_service(refresh_token)
    except Exception as e:
        msg = str(e)
        if "invalid_grant" in msg or "Token has been expired" in msg:
            return {
                "success": False,
                "error": "calendar_token_expired",
                "message": "Calendar access expired. Please reconnect Google Calendar.",
            }
        logger.exception("Calendar auth failed")
        return {"success": False, "error": "calendar_error", "message": "Calendar request failed."}

    try:
        calendar_id = default_calendar_id
        # Solo/personal: always use receptionist calendar; ignore store/staff calendars.
        if is_business and action in ("check_availability", "create_appointment"):
            calendar_id = _resolve_location_calendar_id(
                supabase, receptionist_id, params, default_calendar_id
            )
            # Staff calendar wins when a specific person is requested.
            calendar_id = _resolve_staff_calendar_id(
                supabase, receptionist_id, params, calendar_id
            )
        if action == "check_availability":
            guard_err = _check_service_first_guard(supabase, receptionist_id, params)
            if guard_err:
                return guard_err
            multi_err = _reject_multiple_services(supabase, receptionist_id, params)
            if multi_err:
                return multi_err
            _apply_service_duration_from_params(supabase, receptionist_id, params)
            closed = _load_closed_dates(supabase, receptionist_id)
            return _handle_check_availability(
                service,
                calendar_id,
                params,
                bookable_hours=rec.get("bookable_hours"),
                closed_dates=closed,
            )
        if action == "create_appointment":
            if _service_required(supabase, receptionist_id):
                guard_err = _check_service_first_guard(supabase, receptionist_id, params)
                if guard_err:
                    return guard_err
            multi_err = _reject_multiple_services(supabase, receptionist_id, params)
            if multi_err:
                return multi_err
            _apply_service_duration_from_params(supabase, receptionist_id, params)
            closed = _load_closed_dates(supabase, receptionist_id)
            return _handle_create_appointment(
                service,
                calendar_id,
                params,
                receptionist_id,
                supabase,
                call_control_id=call_control_id,
                bookable_hours=rec.get("bookable_hours"),
                closed_dates=closed,
            )
        return _handle_reschedule(service, calendar_id, params, receptionist_id, supabase)
    except Exception as e:
        msg = str(e)
        if "invalid_grant" in msg or "Token has been expired" in msg:
            return {
                "success": False,
                "error": "calendar_token_expired",
                "message": "Calendar access expired. Please reconnect Google Calendar.",
            }
        logger.exception("Calendar error: %s", action)
        return {"success": False, "error": "calendar_error", "message": "Calendar request failed."}


async def handle_calendar_request(body: dict) -> dict:
    """Run blocking Google/Supabase/SMS work off the event loop so live audio keeps flowing."""
    return await asyncio.to_thread(handle_calendar_request_sync, body)


def _load_receptionist_services(supabase, receptionist_id: str) -> list[dict]:
    try:
        svc_res = (
            supabase.table("services")
            .select("id, name, duration_minutes, price_cents")
            .eq("receptionist_id", receptionist_id)
            .execute()
        )
        return list(svc_res.data or [])
    except Exception:
        try:
            svc_res = supabase.table("services").select("id").eq("receptionist_id", receptionist_id).execute()
            return list(svc_res.data or [])
        except Exception:
            return []


def _service_required(supabase, receptionist_id: str) -> bool:
    try:
        from business_profile import service_required_for_receptionist

        return service_required_for_receptionist(supabase, receptionist_id)
    except Exception:
        return False


def _apply_service_duration_from_params(supabase, receptionist_id: str, params: dict) -> None:
    resolved = _resolve_service_for_booking(
        supabase=supabase,
        receptionist_id=receptionist_id,
        service_id=params.get("service_id"),
        service_name=(params.get("service_name") or "").strip() or None,
    )
    apply_resolved_service_duration(params, resolved)
    try:
        duration = int(params.get("duration_minutes") or 0)
    except (TypeError, ValueError):
        duration = 0
    if duration > 0:
        return
    try:
        from business_profile import default_appointment_minutes_for_receptionist

        params["duration_minutes"] = default_appointment_minutes_for_receptionist(
            supabase, receptionist_id
        )
    except Exception:
        params["duration_minutes"] = DEFAULT_SLOT_MINUTES


def _reject_multiple_services(supabase, receptionist_id: str, params: dict) -> dict | None:
    service_name = (params.get("service_name") or "").strip()
    if not service_name:
        return None
    services = _load_receptionist_services(supabase, receptionist_id)
    mentioned = mentioned_configured_services(service_name, services)
    if len(mentioned) > 1:
        names = ", ".join((s.get("name") or "").strip() for s in mentioned if s.get("name"))
        return {
            "success": False,
            "error": "one_service_required",
            "message": f"I can book one service at a time. Which one should I schedule: {names}?",
        }
    return None


def _check_service_first_guard(supabase, receptionist_id: str, params: dict) -> dict | None:
    """If services exist and caller has not selected service or confirmed generic, return error dict; else None."""
    services = _load_receptionist_services(supabase, receptionist_id)
    services_count = len(services)
    has_service = bool(
        (str(params.get("service_id") or "").strip()) or (str(params.get("service_name") or "").strip())
    )
    generic_confirmed = params.get("generic_appointment_requested") is True
    required = _service_required(supabase, receptionist_id)
    if services_count > 0 and not has_service and (required or not generic_confirmed):
        logger.info(
            "[CAL_BOOK] service_first_guard services_count=%d has_service=%s generic_confirmed=%s required=%s action=blocked",
            services_count,
            has_service,
            generic_confirmed,
            required,
        )
        message = (
            "Sure — which service would you like to book?"
            if required
            else "Sure — what would you like to book? Are you looking for one of our services, or a general appointment?"
        )
        return {
            "success": False,
            "error": "service_selection_required",
            "message": message,
        }
    logger.info(
        "[CAL_BOOK] service_first_guard services_count=%d has_service=%s generic_confirmed=%s required=%s action=proceed",
        services_count,
        has_service,
        generic_confirmed,
        required,
    )
    return None


def _load_closed_dates(supabase, receptionist_id: str) -> set:
    """Load one-off closed dates (holidays / special closures) for this receptionist."""
    from datetime import date as date_cls

    try:
        res = (
            supabase.table("receptionist_closed_dates")
            .select("closed_on")
            .eq("receptionist_id", receptionist_id)
            .execute()
        )
    except Exception as e:
        logger.warning("closed_dates load failed receptionist_id=%s: %s", receptionist_id, e)
        return set()
    out: set = set()
    for row in res.data or []:
        raw = row.get("closed_on")
        if not raw:
            continue
        try:
            if isinstance(raw, date_cls):
                out.add(raw)
            else:
                out.add(date_cls.fromisoformat(str(raw)[:10]))
        except (TypeError, ValueError):
            continue
    return out


def _handle_check_availability(
    service,
    calendar_id: str,
    params: dict,
    *,
    bookable_hours=None,
    closed_dates=None,
) -> dict:
    return check_availability(
        service,
        calendar_id,
        params,
        default_timezone=DEFAULT_TIMEZONE,
        default_slot_minutes=DEFAULT_SLOT_MINUTES,
        default_availability_slot_minutes=DEFAULT_AVAILABILITY_SLOT_MINUTES,
        business_day_start_hour=BUSINESS_DAY_START_HOUR,
        business_day_end_hour=BUSINESS_DAY_END_HOUR,
        suggested_slots_max=SUGGESTED_SLOTS_MAX,
        staff_id=params.get("staff_id"),
        bookable_hours=bookable_hours,
        closed_dates=closed_dates,
    )


def _handle_create_appointment(
    service,
    calendar_id: str,
    params: dict,
    receptionist_id: str,
    supabase,
    *,
    call_control_id: str | None = None,
    bookable_hours=None,
    closed_dates=None,
) -> dict:
    return create_booking(
        service,
        calendar_id,
        params,
        receptionist_id,
        supabase,
        default_timezone=DEFAULT_TIMEZONE,
        default_slot_minutes=DEFAULT_SLOT_MINUTES,
        call_control_id=call_control_id,
        staff_id=params.get("staff_id"),
        bookable_hours=bookable_hours,
        closed_dates=closed_dates,
    )


def _handle_reschedule(
    service,
    calendar_id: str,
    params: dict,
    receptionist_id: str,
    supabase,
) -> dict:
    return reschedule_booking(
        service,
        calendar_id,
        params,
        default_timezone=DEFAULT_TIMEZONE,
        default_slot_minutes=DEFAULT_SLOT_MINUTES,
        parse_datetime_range_fn=_parse_datetime_range,
        receptionist_id=receptionist_id,
        supabase=supabase,
        staff_id=params.get("staff_id"),
    )


def load_scheduling_context_for_receptionist(receptionist_id: str) -> dict:
    """
    Sync load: Supabase row + Google Calendar service for scheduling engine calls.
    Used by SMS inbound (no voice_server_api_key).

    Returns:
        {"ok": True, "service": svc, "calendar_id": str, "supabase": sb, "receptionist": rec}
        or {"ok": False, "error": str, "message": str}
    """
    supabase = create_service_role_client()
    rec_res = (
        supabase.table("receptionists")
        .select("id, user_id, calendar_id, status, active, bookable_hours")
        .eq("id", receptionist_id)
        .execute()
    )
    if not rec_res.data:
        return {"ok": False, "error": "receptionist_not_found", "message": "Receptionist not found."}
    rec = rec_res.data[0]
    if rec.get("status") != "active" or rec.get("active") is False:
        return {"ok": False, "error": "receptionist_inactive", "message": "Receptionist not available."}

    user_res = supabase.table("users").select("calendar_refresh_token").eq("id", rec["user_id"]).execute()
    if not user_res.data or not user_res.data[0].get("calendar_refresh_token"):
        return {
            "ok": False,
            "error": "calendar_not_connected",
            "message": "Calendar is not connected for this business.",
        }

    calendar_id = (rec.get("calendar_id") or "primary").strip() or "primary"
    refresh_token = user_res.data[0]["calendar_refresh_token"]

    try:
        service = _get_calendar_service(refresh_token)
    except Exception as e:
        msg = str(e)
        if "invalid_grant" in msg or "Token has been expired" in msg:
            return {
                "ok": False,
                "error": "calendar_token_expired",
                "message": "Calendar access expired. Please reconnect Google Calendar.",
            }
        logger.exception("Calendar auth failed (SMS scheduling context)")
        return {"ok": False, "error": "calendar_error", "message": "Calendar request failed."}

    return {
        "ok": True,
        "service": service,
        "calendar_id": calendar_id,
        "supabase": supabase,
        "receptionist": rec,
    }
