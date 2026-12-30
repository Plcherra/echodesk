"""Ordered deterministic turn router for common voice-call utterances."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

from voice.intent_router import resolve_calendar_fast_path
from voice.pipeline_templates import daypart_narrowing_reply
from voice.pipeline_transcript import (
    asks_business_info_question,
    extract_date_text_hint,
    extract_daypart,
    extract_time_hint,
    is_availability_intent,
    is_courtesy_how_are_you,
    is_smalltalk_greeting,
    looks_like_noon_mishearing,
    normalize_for_whitelist,
)
from voice.receptionist_booking import spoken_clock_time
from voice.service_info import answer_service_info_question
from voice.slot_selection import (
    SlotResolution,
    offered_slots_match_request_date,
    recent_offered_slots_present,
)


@dataclass
class DeterministicTurnResult:
    handled: bool = False
    reply: Optional[str] = None
    tool_name: Optional[str] = None
    tool_args: dict[str, Any] = field(default_factory=dict)
    reason: str = "unhandled"
    requires_llm_fallback: bool = False
    requested_date: Optional[str] = None
    requested_time: Optional[str] = None
    slot_fast: bool = False


def _trim_spoken_repeat(text: str, *, max_chars: int = 240) -> str:
    spoken = " ".join((text or "").split())
    if len(spoken) <= max_chars:
        return spoken
    return spoken[: max_chars - 3].rstrip() + "..."


def _bare_hour_request(norm: str) -> str | None:
    if " am" in norm or " pm" in norm or re.search(r"\b\d{1,2}\s*(am|pm)\b", norm):
        return None
    m = re.search(r"\b(?:can you do|book me for|schedule me for|make it|do)\s+(\d{1,2})\b", norm)
    if not m:
        return None
    hour = int(m.group(1))
    if 1 <= hour <= 12:
        return str(hour)
    return None


def resolve_deterministic_turn(
    user_text: str,
    *,
    offered_slots_state: dict[str, Any],
    use_calendar: bool,
    slot_pre_attempted: bool,
    last_slot_resolution: Optional[SlotResolution],
    last_assistant_text: str = "",
    services: list[dict[str, Any]] | None = None,
) -> DeterministicTurnResult:
    """Return a deterministic reply/tool action for top known utterances."""
    norm = normalize_for_whitelist(user_text)
    if not norm:
        return DeterministicTurnResult()

    if norm in {"hello", "hi", "hey"}:
        return DeterministicTurnResult(
            handled=True,
            reply="Hi. How can I help?",
            reason="greeting",
        )

    # Natural greeting / pleasantry (e.g. "hi Eve, how are you today"): reply warmly
    # and immediately instead of misreading a stray "today" as an availability check.
    if is_smalltalk_greeting(user_text):
        if is_courtesy_how_are_you(user_text):
            reply = "I'm doing great, thanks for asking! How can I help you today?"
        else:
            reply = "Hi there! How can I help you today?"
        return DeterministicTurnResult(
            handled=True,
            reply=reply,
            reason="smalltalk_greeting",
        )

    if norm in {"can you hear me", "you there", "anybody there"} or "are you there" in norm:
        return DeterministicTurnResult(
            handled=True,
            reply="Yes, I'm here. How can I help?",
            reason="presence_check",
        )

    service_reply = answer_service_info_question(user_text, services or [])
    if service_reply:
        return DeterministicTurnResult(
            handled=True,
            reply=service_reply,
            reason="service_info",
        )

    if any(p in norm for p in ("repeat that", "say that again", "can you repeat", "what did you say")):
        if last_assistant_text:
            return DeterministicTurnResult(
                handled=True,
                reply=f"Of course. {_trim_spoken_repeat(last_assistant_text)}",
                reason="repeat_last_assistant",
            )
        return DeterministicTurnResult(
            handled=True,
            reply="Of course. What would you like me to repeat?",
            reason="repeat_without_context",
        )

    bare_hour = _bare_hour_request(norm)
    if bare_hour:
        return DeterministicTurnResult(
            handled=True,
            reply=f"Sure — did you mean {bare_hour} AM or {bare_hour} PM, and which day?",
            reason="clarify_bare_hour",
        )

    slot_context = recent_offered_slots_present(offered_slots_state)
    date_hint = extract_date_text_hint(user_text)
    time_hint = extract_time_hint(user_text, slot_context=slot_context)
    if use_calendar and time_hint and not date_hint and (
        is_availability_intent(user_text) or looks_like_noon_mishearing(user_text)
    ):
        prior_date = str(offered_slots_state.get("last_date_text") or "").strip()
        if prior_date:
            return DeterministicTurnResult(
                handled=True,
                tool_name="check_availability",
                tool_args={
                    "date_text": f"{prior_date} at {time_hint}",
                    **(
                        {"service_name": offered_slots_state.get("selected_service_name")}
                        if (offered_slots_state.get("selected_service_name") or "").strip()
                        else {}
                    ),
                },
                reason="availability_time_with_prior_date",
                requested_date=prior_date,
                requested_time=time_hint,
            )
        return DeterministicTurnResult(
            handled=True,
            reply=f"Sure — which day should I check for {time_hint}?",
            reason="clarify_time_without_date",
        )

    if use_calendar and slot_context and not time_hint and looks_like_noon_mishearing(user_text):
        noon_slots = []
        for slot in (offered_slots_state.get("exact_slots") or offered_slots_state.get("suggested_slots") or []):
            clock = spoken_clock_time(str(slot))
            if clock == "12 PM":
                noon_slots.append(slot)
        if len(noon_slots) == 1:
            return DeterministicTurnResult(
                handled=True,
                reply="Did you mean noon, 12 PM?",
                reason="confirm_noon_guess",
            )

    # Daypart narrowing against the slots we just offered (e.g. we said "morning and
    # afternoon", caller replies "mornings"). Filter the already-offered slots to that
    # bucket and list the concrete times — this keeps the day the caller already picked
    # instead of re-asking for a date, and needs no calendar re-query.
    if use_calendar and recent_offered_slots_present(offered_slots_state):
        daypart = extract_daypart(user_text)
        if (
            daypart
            and time_hint is None
            and not asks_business_info_question(user_text)
            and offered_slots_match_request_date(user_text, offered_slots_state)
            and not any(w in norm for w in ("book", "schedule", "reserve", "appointment"))
        ):
            reply = daypart_narrowing_reply(daypart, offered_slots_state)
            if reply:
                return DeterministicTurnResult(
                    handled=True,
                    reply=reply,
                    reason="daypart_narrowing",
                )

    if use_calendar:
        fp = resolve_calendar_fast_path(
            user_text,
            offered_slots_state,
            slot_pre_attempted=slot_pre_attempted,
            last_slot_resolution=last_slot_resolution,
        )
        if fp.fast_tool_name:
            return DeterministicTurnResult(
                handled=True,
                tool_name=fp.fast_tool_name,
                tool_args=fp.fast_tool_args,
                reason=f"calendar_{fp.fast_tool_name}",
                requested_date=fp.fast_date,
                requested_time=fp.fast_time,
                slot_fast=fp.slot_fast,
            )

    return DeterministicTurnResult()
