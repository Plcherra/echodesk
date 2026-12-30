"""Business profile helpers: name, walk-in policy, and service-required booking."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

BUSINESS_NAME_MAX_LEN = 120
WALK_IN_NOTE_MAX_LEN = 240
WALK_IN_CHOICES = ("yes", "no", "sometimes")
BUSINESS_NAME_FALLBACK = "Your business"

DEFAULT_APPOINTMENT_MINUTES = 30
MIN_APPOINTMENT_MINUTES = 5
MAX_APPOINTMENT_MINUTES = 480

_BUSINESS_SELECT_FULL = (
    "id, owner_user_id, name, walk_in_policy, walk_in_note, service_required, "
    "default_appointment_minutes, primary_receptionist_id, created_at"
)
_BUSINESS_SELECT_LEGACY = "id, owner_user_id, name, primary_receptionist_id, created_at"


def normalize_business_name(value: Any) -> str | None:
    name = str(value or "").strip()
    return name or None


def display_business_name(value: Any, *, fallback: str = BUSINESS_NAME_FALLBACK) -> str:
    return normalize_business_name(value) or fallback


def spoken_business_thanks(value: Any) -> str:
    name = normalize_business_name(value)
    if name:
        return f"Thanks for calling {name}."
    return "Thanks for calling."


def validate_business_name(value: Any) -> tuple[str | None, str | None]:
    name = normalize_business_name(value)
    if not name:
        return None, "Business name is required."
    if len(name) > BUSINESS_NAME_MAX_LEN:
        return None, f"Business name must be {BUSINESS_NAME_MAX_LEN} characters or fewer."
    return name, None


def normalize_walk_in_policy(value: Any) -> str | None:
    raw = str(value or "").strip().lower()
    if raw in WALK_IN_CHOICES:
        return raw
    return None


def normalize_walk_in_note(value: Any) -> str | None:
    note = str(value or "").strip()
    if not note:
        return None
    return note[:WALK_IN_NOTE_MAX_LEN]


def format_walk_in_policy_sentence(policy: Any, note: Any = None) -> str | None:
    """Short sentence for assistant context key walk_in_policy."""
    choice = normalize_walk_in_policy(policy)
    extra = normalize_walk_in_note(note)
    if choice == "yes":
        sentence = "Yes, walk-ins are welcome."
    elif choice == "no":
        sentence = "Appointments only, no walk-ins."
    elif choice == "sometimes":
        sentence = "Walk-ins are sometimes accepted."
    else:
        return None
    if extra:
        return f"{sentence} {extra}"
    return sentence


def parse_default_appointment_minutes(value: Any) -> int:
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        return DEFAULT_APPOINTMENT_MINUTES
    if minutes < MIN_APPOINTMENT_MINUTES or minutes > MAX_APPOINTMENT_MINUTES:
        return DEFAULT_APPOINTMENT_MINUTES
    return minutes


def service_price_cents(value: Any) -> int | None:
    """Return a quotable price, or None when unset. Existing 0 values mean no price."""
    if value is None or value == "":
        return None
    try:
        cents = int(value)
    except (TypeError, ValueError):
        return None
    return cents if cents > 0 else None


def service_duration_minutes(value: Any, *, fallback: int = DEFAULT_APPOINTMENT_MINUTES) -> int:
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        minutes = 0
    return minutes if minutes > 0 else fallback


def parse_service_required(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    raw = str(value or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _first_row(result: Any) -> dict[str, Any] | None:
    data = getattr(result, "data", None)
    if isinstance(data, list):
        return data[0] if data else None
    if isinstance(data, dict):
        return data
    return None


def _select_business(supabase: Any, *, business_id: str | None = None, owner_user_id: str | None = None) -> dict[str, Any] | None:
    if not supabase:
        return None
    for fields in (_BUSINESS_SELECT_FULL, _BUSINESS_SELECT_LEGACY):
        try:
            query = supabase.table("businesses").select(fields)
            if business_id:
                query = query.eq("id", business_id)
            elif owner_user_id:
                query = query.eq("owner_user_id", owner_user_id)
            else:
                return None
            result = query.execute()
            data = getattr(result, "data", None) or []
            if isinstance(data, list) and data:
                return data[0]
            if isinstance(data, dict):
                return data
            return None
        except Exception as err:
            logger.info("[business_profile] select fallback fields=%s error=%s", fields, err)
    return None


def load_business_for_owner(supabase: Any, owner_user_id: str) -> dict[str, Any] | None:
    if not owner_user_id:
        return None
    try:
        from communication.ensure import get_default_business_for_owner

        default = get_default_business_for_owner(supabase, owner_user_id)
        if default and default.get("id"):
            loaded = _select_business(supabase, business_id=str(default["id"]))
            return loaded or default
    except Exception as err:
        logger.info("[business_profile] default business lookup failed: %s", err)
    return _select_business(supabase, owner_user_id=owner_user_id)


def load_business_for_receptionist(supabase: Any, receptionist_id: str) -> dict[str, Any] | None:
    if not supabase or not receptionist_id:
        return None
    try:
        rec_res = (
            supabase.table("receptionists")
            .select("id, user_id, business_id")
            .eq("id", receptionist_id)
            .execute()
        )
        rec = _first_row(rec_res)
    except Exception as err:
        logger.info("[business_profile] receptionist lookup failed: %s", err)
        return None
    if not rec:
        return None
    business_id = str(rec.get("business_id") or "").strip()
    if business_id:
        found = _select_business(supabase, business_id=business_id)
        if found:
            return found
    owner_id = str(rec.get("user_id") or "").strip()
    if owner_id:
        return load_business_for_owner(supabase, owner_id)
    return None


def assistant_business_context(business: dict[str, Any] | None) -> dict[str, Any]:
    row = business or {}
    name = normalize_business_name(row.get("name"))
    walk_in = format_walk_in_policy_sentence(row.get("walk_in_policy"), row.get("walk_in_note"))
    return {
        "business_name": name,
        "walk_in_policy": walk_in,
        "service_required": parse_service_required(row.get("service_required")),
        "default_appointment_minutes": parse_default_appointment_minutes(
            row.get("default_appointment_minutes")
        ),
    }


def format_assistant_business_context_block(context: dict[str, Any]) -> str:
    name = normalize_business_name(context.get("business_name"))
    walk_in = (context.get("walk_in_policy") or "").strip() or None
    service_required = bool(context.get("service_required"))
    lines = ["Assistant business context:"]
    if name:
        lines.append(f"business_name: {name}")
    else:
        lines.append("business_name: (not set)")
    if walk_in:
        lines.append(f"walk_in_policy: {walk_in}")
    else:
        lines.append("walk_in_policy: not configured")
    lines.append(f"service_required: {'true' if service_required else 'false'}")
    if service_required:
        lines.append(
            "Ask which service the caller needs before booking. Do not book without a service when services are configured."
        )
    else:
        lines.append(
            "Service choice is optional. If the caller wants a general appointment, you may book without a specific service."
        )
    if walk_in:
        lines.append("Answer walk-in questions from walk_in_policy. Do not invent a walk-in policy.")
    return "\n".join(lines)


def service_required_for_receptionist(supabase: Any, receptionist_id: str) -> bool:
    try:
        business = load_business_for_receptionist(supabase, receptionist_id)
    except Exception:
        return False
    if not business:
        return False
    return parse_service_required(business.get("service_required"))


def default_appointment_minutes_for_receptionist(supabase: Any, receptionist_id: str) -> int:
    try:
        business = load_business_for_receptionist(supabase, receptionist_id)
    except Exception:
        return DEFAULT_APPOINTMENT_MINUTES
    if not business:
        return DEFAULT_APPOINTMENT_MINUTES
    return parse_default_appointment_minutes(business.get("default_appointment_minutes"))
