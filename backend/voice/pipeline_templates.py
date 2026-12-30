"""Deterministic spoken responses (response templates) from tool results, SMS lines, availability guard."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from typing import Any, Optional

from telnyx.sms_delivery_registry import get_delivery_status
from voice.pipeline_transcript import is_post_booking_followup_message, normalize_for_whitelist
from voice.receptionist_booking import (
    booking_confirmation_reply,
    booking_start_from_result,
    first_availability_offer_reply,
    first_slot_datetime,
    holiday_mention,
    is_relative_date_phrase,
    spoken_weekday_date,
    us_holiday_name,
)

logger = logging.getLogger(__name__)


def _extract_spoken_slots(text: str) -> list[str]:
    """Best-effort extraction of time-like mentions from spoken response for guard logging."""
    if not text or not text.strip():
        return []
    t = text.lower()
    found: list[str] = []
    for m in re.finditer(r"\b(\d{1,2})\s*(?::\d{2})?\s*(am|pm|a\.m\.|p\.m\.|o'?clock)?\b", t, re.IGNORECASE):
        found.append(m.group(0).strip())
    for period in ("morning", "afternoon", "evening"):
        if period in t:
            found.append(period)
    return found


def log_availability_guard(response: str, tool_slots: dict[str, Any]) -> None:
    """Log tool slots vs spoken slots; warn if response mentions times not in tool result."""
    tool_exact = tool_slots.get("exact_slots") or []
    tool_suggested = tool_slots.get("suggested_slots") or []
    tool_periods = tool_slots.get("summary_periods") or []
    slots_str = ",".join(tool_exact or tool_suggested)
    logger.info("[AVAILABILITY_SPOKEN_GUARD] tool_slots=%s", slots_str or "(none)")
    spoken = _extract_spoken_slots(response)
    logger.info("[AVAILABILITY_SPOKEN_GUARD] spoken_slots=%s", ",".join(spoken) if spoken else "(none)")
    if not spoken:
        return
    allowed = set(str(s) for s in (tool_exact or tool_suggested))
    allowed_periods = set(p.lower() for p in tool_periods)
    for s in spoken:
        s_lower = s.lower()
        if s_lower in allowed_periods:
            continue
        if any(s_lower in a or a in s_lower for a in allowed):
            continue
        if re.match(r"^\d", s) and not allowed:
            logger.warning(
                "[AVAILABILITY_SPOKEN_GUARD] spoken time %r may not be in tool result tool_slots=%s",
                s,
                slots_str,
            )
        elif re.match(r"^\d", s):
            logger.warning(
                "[AVAILABILITY_SPOKEN_GUARD] spoken time %r differs from tool slots=%s",
                s,
                slots_str,
            )


def to_spoken_slot(slot: str) -> str:
    try:
        dt = datetime.fromisoformat(slot.replace("Z", "+00:00"))
        # Build manually (no %-I / %#I) so it renders identically on Linux and Windows.
        hour = dt.hour % 12 or 12
        meridiem = "am" if dt.hour < 12 else "pm"
        return f"{hour}:{dt.minute:02d} {meridiem}"
    except Exception:
        return slot


def slots_sentence(slots: list[str]) -> str:
    spoken = [to_spoken_slot(s) for s in slots[:3]]
    if not spoken:
        return ""
    if len(spoken) == 1:
        return spoken[0]
    if len(spoken) == 2:
        return f"{spoken[0]} or {spoken[1]}"
    return f"{spoken[0]}, {spoken[1]}, or {spoken[2]}"


def _openings_line_from_summary_periods(periods: list[str]) -> str:
    """Spoken bucket summary (morning / afternoon / evening) from tool `summary_periods`."""
    order = ("morning", "afternoon", "evening")
    seen = {p.lower() for p in periods if isinstance(p, str)}
    ordered = [p for p in order if p in seen]
    if not ordered:
        return "I have some openings"
    if len(ordered) == 1:
        return f"I have {ordered[0]} openings"
    if len(ordered) == 2:
        return f"I have {ordered[0]} and {ordered[1]} openings"
    return f"I have {ordered[0]}, {ordered[1]}, and {ordered[2]} openings"


# Align with calendar_api._availability._PERIOD_HOURS (local hour buckets)
_SLOT_PERIOD_HOURS = (
    ("morning", 6, 12),
    ("afternoon", 12, 17),
    ("evening", 17, 21),
)


def _infer_summary_periods_from_slots(slots: list[str]) -> list[str]:
    """Derive morning/afternoon/evening labels when API omitted summary_periods."""
    seen: set[str] = set()
    for s in slots:
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            h = dt.hour
            for name, lo, hi in _SLOT_PERIOD_HOURS:
                if lo <= h < hi:
                    seen.add(name)
                    break
        except (ValueError, TypeError):
            continue
    order = ("morning", "afternoon", "evening")
    return [p for p in order if p in seen]


def _compact_range_spoken(slots: list[str]) -> str:
    """Min–max spoken range for offered slots (same-day business hours)."""
    dts: list[datetime] = []
    for s in slots:
        try:
            dts.append(datetime.fromisoformat(s.replace("Z", "+00:00")))
        except (ValueError, TypeError):
            continue
    if not dts:
        return ""
    dts.sort()
    a, b = dts[0], dts[-1]
    if a == b:
        return to_spoken_slot(a.isoformat())
    return f"{to_spoken_slot(a.isoformat())} to {to_spoken_slot(b.isoformat())}"


def _day_phrase(day_text: str) -> str:
    label = (day_text or "").strip() or "that day"
    if label.lower().startswith(("on ", "for ")):
        return label
    return f"on {label}"


def _availability_reply_bucket_first(day_text: str, slots: list[str], periods_norm: list[str]) -> str:
    """Ask for a clock time; hint coverage (full day vs morning/afternoon/evening only).

    Prefer "what time?" over forcing a morning/afternoon choice — callers can still
    answer with a daypart and daypart_narrowing_reply will list concrete times.
    """
    day_phrase = _day_phrase(day_text)
    if len(periods_norm) >= 2:
        # Morning + afternoon (business-day coverage) → speak as full openings.
        period_set = {p.lower() for p in periods_norm}
        if {"morning", "afternoon"}.issubset(period_set) or len(period_set) >= 3:
            return f"What time works for you? I have full openings {day_phrase}."
        bucket = _openings_line_from_summary_periods(periods_norm)
        return f"What time works for you? {bucket} {day_phrase}."
    if len(periods_norm) == 1:
        p = periods_norm[0]
        span = _compact_range_spoken(slots)
        if span:
            return (
                f"What time works for you? I only have {p} openings {day_phrase}, "
                f"around {span}."
            )
        return f"What time works for you? I only have {p} openings {day_phrase}."
    return f"What time works for you? I found {slots_sentence(slots)} for {day_text}."


_CLOCK_TIME_IN_LABEL_RE = re.compile(
    r"\s+(?:at\s+)?\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)\b.*$",
    re.IGNORECASE,
)


def clean_spoken_date_label(day_text: str, slots: list[str] | None = None) -> str:
    """Return a date-only label. Prefer the resolved weekday + date from offered slots."""
    slot_dt = first_slot_datetime(slots)
    if slot_dt is not None:
        return spoken_weekday_date(slot_dt)
    raw = " ".join((day_text or "").split())
    cleaned = _CLOCK_TIME_IN_LABEL_RE.sub("", raw).strip(" ,")
    cleaned = re.sub(r"T\d{2}:\d{2}.*$", "", cleaned).strip(" ,")
    iso_only = bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned or ""))
    if iso_only:
        return spoken_weekday_date(cleaned) or cleaned
    if cleaned and cleaned.lower() != "that day" and not is_relative_date_phrase(cleaned):
        return cleaned
    return cleaned


def daypart_narrowing_reply(daypart: str, offered_slots_state: dict[str, Any]) -> Optional[str]:
    """Caller narrowed the just-offered availability to a daypart (e.g. said "mornings").

    Filter the already-offered slots to that bucket and list the concrete times, keeping the
    original day context. No calendar re-query and no date re-parse, so it stays fast and never
    loses the day the caller already chose.
    """
    if not isinstance(offered_slots_state, dict):
        return None
    slots = offered_slots_state.get("exact_slots") or offered_slots_state.get("suggested_slots") or []
    if not slots:
        return None
    bucket = {"morning": (6, 12), "afternoon": (12, 17), "evening": (17, 21)}.get(daypart)
    if not bucket:
        return None
    lo, hi = bucket
    in_bucket: list[str] = []
    for s in slots:
        try:
            dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        except (ValueError, TypeError):
            continue
        if lo <= dt.hour < hi:
            in_bucket.append(s)

    day_text = ""
    if isinstance(offered_slots_state, dict):
        day_text = clean_spoken_date_label(
            offered_slots_state.get("last_date_text") or "",
            slots,
        )

    if in_bucket:
        in_bucket.sort()
        when = f"{day_text} {daypart}" if day_text and day_text != "that day" else f"the {daypart}"
        reply = f"For {when}, I have {slots_sentence(in_bucket)}. Which works best?"
        holiday = holiday_mention(first_slot_datetime(slots))
        if holiday:
            return f"{reply} {holiday}"
        return reply

    # Nothing in that bucket — steer to the dayparts that do have openings.
    others = [p for p in _infer_summary_periods_from_slots(slots) if p != daypart]
    where = f"for {day_text}" if day_text and day_text != "that day" else "then"
    if others:
        return f"I don't have any {daypart} openings {where}. {_openings_line_from_summary_periods(others)}. What works best?"
    return f"I don't have any {daypart} openings {where}. Want me to check another day?"


def unavailable_requested_time_reply(
    requested_time: str,
    offered_slots_state: dict[str, Any],
) -> str:
    """Reply when caller asks for a concrete time that is not in the just-offered slots."""
    time_text = (requested_time or "that time").strip() or "that time"
    periods = offered_slots_state.get("summary_periods") if isinstance(offered_slots_state, dict) else []
    periods_norm = [p.lower() for p in (periods or []) if isinstance(p, str)]
    slots = []
    if isinstance(offered_slots_state, dict):
        slots = offered_slots_state.get("exact_slots") or offered_slots_state.get("suggested_slots") or []
    if periods_norm:
        return f"I don't see {time_text} in the openings I found. {_openings_line_from_summary_periods(periods_norm)}. What works best?"
    if slots:
        return f"I don't see {time_text} available. I found {slots_sentence(slots)}. Which works best?"
    return f"I don't see {time_text} available. Want me to check another time?"


def truth_aware_sms_line(voice_session: dict[str, Any] | None) -> str:
    """One short line about confirmation text; never claim delivered if API failed or delivery failed."""
    vs = voice_session or {}
    sms = vs.get("sms") if isinstance(vs.get("sms"), dict) else {}
    if not sms.get("attempted"):
        return ""
    if not sms.get("api_accepted"):
        return "I wasn't able to send a confirmation text."
    msg_id = (sms.get("telnyx_message_id") or "").strip()
    delivery = get_delivery_status(msg_id) if msg_id else None
    if delivery == "delivery_failed":
        return "A confirmation text didn't go through."
    return "I'll text you a confirmation."


def deterministic_farewell_reply(user_text: str) -> str:
    """Short spoken reply for courtesy goodbyes; caller already matched is_farewell_courtesy_intent."""
    norm = normalize_for_whitelist(user_text)
    if "have a great" in norm or "have a good" in norm:
        if "night" in norm or "evening" in norm:
            return "Of course. Have a great night."
        if "day" in norm or "weekend" in norm:
            return "Of course. Have a great day."
    if ("thank" in norm or "thanks" in norm) and ("night" in norm or "evening" in norm):
        return "Of course. Have a great night."
    if ("thank" in norm or "thanks" in norm) and "day" in norm:
        return "Of course. Have a great day."
    if "appreciate" in norm:
        return "You're welcome. Take care."
    return "You too. Goodbye."


def _tool_failure_reply(
    tool_name: str,
    parsed: dict[str, Any],
    requested_date: Optional[str],
    requested_time: Optional[str],
) -> Optional[str]:
    error = (parsed.get("error") or "").strip()
    message = (parsed.get("message") or "").strip()

    if error == "service_selection_required" and message:
        return message

    if error == "location_missing" and message:
        return message

    if error == "name_required":
        return "Can I have your name for the appointment?"

    if error == "holiday_confirm_required":
        start = (parsed.get("start_time") or parsed.get("start") or "").strip()
        mention = holiday_mention(start) or (parsed.get("message") or "").strip()
        when = spoken_weekday_date(start)
        if mention and when:
            return f"{when} is a holiday. {mention}"
        return mention or "That's a holiday — still want it?"

    if error == "date_missing":
        if tool_name == "check_availability":
            if requested_time:
                return f"Which day should I check for {requested_time}?"
            return "Which day should I check?"
        if tool_name == "create_appointment":
            return "What day and time should I book it for?"

    if error == "date_parse_failed":
        if tool_name == "check_availability":
            return "I didn't catch the day or time. What day should I check?"
        if tool_name == "create_appointment":
            return "I didn't catch the day or time. What day and time should I book?"

    if error == "slot_unavailable":
        slots = parsed.get("suggested_slots") or parsed.get("exact_slots") or []
        if parsed.get("outside_hours") is True:
            if isinstance(slots, list) and slots:
                return (
                    f"We're not open at {requested_time or 'that time'}. "
                    f"I found {slots_sentence(slots)}. Which works best?"
                )
            return (
                f"We're not open at {requested_time or 'that time'}. "
                "Want me to check another time during business hours?"
            )
        if isinstance(slots, list) and slots:
            return f"That time is no longer available. I found {slots_sentence(slots)}. Which works best?"
        if requested_time:
            date_part = f" on {requested_date}" if requested_date else ""
            return f"I don't see {requested_time}{date_part} available. Want me to check another time?"
        return "That time is no longer available. Want me to check another time?"

    if error in {"calendar_internal_error", "calendar_error", "calendar_not_configured"}:
        if tool_name == "create_appointment":
            return "I'm having trouble creating that appointment right now. Could you try again in a moment?"
        if tool_name == "check_availability":
            return "I'm having trouble reaching the calendar right now. Could you try again in a moment?"

    if message and len(message) <= 180:
        return message

    if tool_name == "check_availability":
        return "I couldn't fetch availability just now. Want me to try a different day?"
    if tool_name == "create_appointment":
        return "I couldn't complete that booking yet. Could you repeat the date and time?"
    return None


def template_from_tool_result(
    tool_name: str,
    result_json: str,
    requested_date: Optional[str],
    requested_time: Optional[str],
    *,
    voice_session: Optional[dict[str, Any]] = None,
    list_exact_times: bool = False,
) -> Optional[str]:
    try:
        parsed = json.loads(result_json or "{}")
    except Exception:
        return None
    if parsed.get("success") is not True:
        return _tool_failure_reply(tool_name, parsed, requested_date, requested_time)

    if tool_name == "check_availability":
        slots = parsed.get("exact_slots") or parsed.get("suggested_slots") or []
        if slots:
            day_text = clean_spoken_date_label(requested_date or "", slots) or requested_date or "that day"
            holiday = holiday_mention(first_slot_datetime(slots) or requested_date)
            if requested_time and parsed.get("slot_available") is True:
                vs = voice_session if isinstance(voice_session, dict) else None
                already_mentioned = bool(isinstance(vs, dict) and vs.get("holiday_mentioned"))
                reply = f"Yes, {requested_time} on {day_text} is available. Would you like me to book it?"
                if holiday and not already_mentioned:
                    reply = f"Yes, {requested_time} on {day_text} is available. {holiday}"
                    if vs is not None:
                        vs["holiday_mentioned"] = True
                return reply
            if requested_time and parsed.get("slot_available") is False:
                if parsed.get("outside_hours") is True:
                    return (
                        f"We're not open at {requested_time}. "
                        f"I found {slots_sentence(slots)} for {day_text}. Which works best?"
                    )
                return f"I don't see {requested_time} available. I found {slots_sentence(slots)}. Which works best?"
            periods = parsed.get("summary_periods") if isinstance(parsed.get("summary_periods"), list) else []
            periods_norm = [p.lower() for p in periods if isinstance(p, str)]
            if not periods_norm:
                periods_norm = _infer_summary_periods_from_slots(slots)
            suggested = parsed.get("suggested_slots") if isinstance(parsed.get("suggested_slots"), list) else slots
            if list_exact_times:
                reply = first_availability_offer_reply(
                    slots=slots,
                    suggested_slots=slots[:3],
                    periods=periods_norm,
                )
            else:
                reply = first_availability_offer_reply(
                    slots=slots,
                    suggested_slots=suggested or slots,
                    periods=periods_norm,
                )
            vs = voice_session if isinstance(voice_session, dict) else None
            if us_holiday_name(first_slot_datetime(slots)) and vs is not None:
                vs["holiday_mentioned"] = True
            return reply
        if requested_time and parsed.get("outside_hours") is True:
            return (
                f"We're not open at {requested_time}. "
                "Want me to check another time during business hours?"
            )
        return "I don't have open slots in that window. Want me to check another day?"

    if tool_name == "create_appointment":
        start = booking_start_from_result(parsed)
        sms_line = truth_aware_sms_line(voice_session)
        vs = voice_session if isinstance(voice_session, dict) else {}
        caller_name = (vs.get("caller_name") or parsed.get("caller_name") or "").strip() or None
        if not start and requested_time:
            date_part = clean_spoken_date_label(requested_date or "", None) or requested_date or "that day"
            name_bit = f", {caller_name}" if caller_name else ""
            base = f"You're all set{name_bit} — {date_part} at {requested_time}."
            return f"{base} {sms_line}".strip() if sms_line else base
        return booking_confirmation_reply(
            start=start or None,
            caller_name=caller_name,
            sms_line=sms_line,
            service_name=(parsed.get("service_name") or vs.get("booked_service_name") or ""),
            price_cents=parsed.get("price_cents") if parsed.get("price_cents") is not None else vs.get("booked_price_cents"),
        )
    return None


def deterministic_post_booking_reply(user_text: str, voice_session: dict[str, Any]) -> Optional[str]:
    """One short truth-aware reply for common post-booking questions; no chains."""
    if not voice_session.get("booking_completed"):
        return None
    if not is_post_booking_followup_message(user_text):
        return None
    sms_line = truth_aware_sms_line(voice_session).strip()
    start = (voice_session.get("booked_start") or "").strip() or None
    caller_name = (voice_session.get("caller_name") or "").strip() or None
    recap = booking_confirmation_reply(
        start=start,
        caller_name=caller_name,
        sms_line=sms_line,
        service_name=voice_session.get("booked_service_name"),
        price_cents=voice_session.get("booked_price_cents"),
    )
    if recap != "You're all set.":
        return recap
    if sms_line:
        return f"You're all set. {sms_line}"
    return "You're all set. If anything changes, just call us back."
