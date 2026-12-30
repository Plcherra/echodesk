"""Heuristic routing: calendar fast path (availability vs booking) before Grok."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Optional

from voice.pipeline_transcript import (
    extract_date_text_hint,
    extract_time_hint,
)
from voice.slot_selection import (
    SlotResolution,
    is_new_availability_search_intent,
    recent_offered_slots_present,
    resolve_slot_selection,
    utterance_blocks_immediate_booking,
)

logger = logging.getLogger(__name__)


@dataclass
class CalendarFastPathDecision:
    fast_tool_name: Optional[str]
    fast_tool_args: dict[str, Any]
    fast_date: Optional[str]
    fast_time: Optional[str]
    slot_fast: bool


def _booking_args_for_selected_slot(
    slot_iso: str,
    offered_slots_state: dict[str, Any],
) -> dict[str, Any]:
    """Keep the service chosen earlier in the call when booking an offered slot."""
    service_name = (offered_slots_state.get("selected_service_name") or "").strip()
    duration = offered_slots_state.get("selected_service_duration") or 30
    args: dict[str, Any] = {
        "start_time": slot_iso,
        "duration_minutes": duration,
        "summary": "Appointment",
    }
    if service_name:
        args["service_name"] = service_name
        service_id = (offered_slots_state.get("selected_service_id") or "").strip()
        if service_id:
            args["service_id"] = service_id
    else:
        args["generic_appointment_requested"] = True
    return args


def resolve_calendar_fast_path(
    user_text: str,
    offered_slots_state: dict[str, Any],
    *,
    slot_pre_attempted: bool,
    last_slot_resolution: Optional[SlotResolution],
) -> CalendarFastPathDecision:
    """Book an offered slot in the backend. New availability/booking phrasing goes to Grok."""
    fast_date = extract_date_text_hint(user_text)
    fast_time = extract_time_hint(
        user_text,
        slot_context=recent_offered_slots_present(offered_slots_state),
    )
    fast_tool_name = None
    fast_tool_args: dict[str, Any] = {}
    slot_fast = False

    if utterance_blocks_immediate_booking(user_text):
        logger.info(
            "[CALL_DIAG] slot_selection_fallback_to_llm reason=qualified_or_question transcript=%s",
            user_text[:120],
        )
        return CalendarFastPathDecision(
            fast_tool_name=None,
            fast_tool_args={},
            fast_date=fast_date,
            fast_time=fast_time,
            slot_fast=False,
        )

    sr_pre = last_slot_resolution
    if slot_pre_attempted and sr_pre and sr_pre.ok and sr_pre.slot_iso:
        slot_fast = True
        fast_tool_name = "create_appointment"
        fast_tool_args = _booking_args_for_selected_slot(sr_pre.slot_iso, offered_slots_state)
        fast_date = (offered_slots_state.get("last_date_text") or "").strip() or fast_date
        fast_time = None
        logger.info(
            "[CALL_DIAG] slot_selection_fast_path_selected transcript=%s",
            user_text[:120],
        )
    elif not slot_pre_attempted and not is_new_availability_search_intent(user_text):
        sr2 = resolve_slot_selection(user_text, offered_slots_state)
        if sr2.ok and sr2.slot_iso:
            slot_fast = True
            fast_tool_name = "create_appointment"
            fast_tool_args = _booking_args_for_selected_slot(sr2.slot_iso, offered_slots_state)
            fast_date = (offered_slots_state.get("last_date_text") or "").strip() or fast_date
            fast_time = None
            logger.info(
                "[CALL_DIAG] slot_selection_fast_path_selected transcript=%s",
                user_text[:120],
            )
            logger.info(
                "[CALL_DIAG] slot_selection_resolved slot=%s source=%s",
                sr2.slot_iso[:48],
                sr2.source,
            )
        elif sr2.ambiguous:
            logger.info("[CALL_DIAG] slot_selection_ambiguous transcript=%s", user_text[:120])
            logger.info("[CALL_DIAG] slot_selection_fallback_to_llm reason=ambiguous")
        else:
            logger.debug("[CALL_DIAG] slot_selection_no_match transcript=%s", user_text[:80])

    if fast_tool_name:
        logger.info(
            "[CALL_DIAG] fast_path_selected tool=%s transcript=%s args=%s",
            fast_tool_name,
            user_text[:120],
            json.dumps(fast_tool_args, separators=(",", ":"), sort_keys=True)[:220],
        )

    return CalendarFastPathDecision(
        fast_tool_name=fast_tool_name,
        fast_tool_args=fast_tool_args,
        fast_date=fast_date,
        fast_time=fast_time,
        slot_fast=slot_fast,
    )
