"""Regressions from live Script 2 QA: full-day freeBusy, daypart hijack, compound policy asks."""

from __future__ import annotations

import json
import re
from datetime import datetime

from calendar_api import calendar_handler
from calendar_api._parsing import parse_datetime_range, select_availability_parse_input
from prompts.builder import CUSTOM_PROMPT_GUARDRAILS, build_receptionist_prompt
from scheduling.bookable_hours import apply_bookable_window_to_range, default_bookable_hours
from voice.deterministic_turns import resolve_deterministic_turn
from voice.pipeline_constants import COMPOUND_QUESTION_REMINDER, VOICE_OUTPUT_INSTRUCTIONS
from voice.pipeline_templates import clean_spoken_date_label, daypart_narrowing_reply
from voice.pipeline_transcript import asks_business_info_question
from voice.slot_selection import (
    invalidate_stale_offered_slots,
    offered_slots_match_request_date,
)
from voice.tool_dispatch import make_calendar_tool_exec

RFC3339_OFFSET_RE = re.compile(r"(Z|[+-]\d{2}:\d{2})$")
MONDAY_3PM = "2026-12-28T15:00:00-05:00"
TUESDAY_AFTERNOON = "Okay. Is there anything close to that? Like, Tuesday afternoon."
COMPOUND_RESCHEDULE = (
    "Forget Monday, move it to Tuesday, December 29 at 2:00 PM instead. "
    "Also, do you take walk-ins or give refunds?"
)


class _FreebusyQuery:
    def __init__(self, result: dict):
        self._result = result

    def execute(self) -> dict:
        return self._result


class _Freebusy:
    def __init__(self, result: dict, capture: dict):
        self._result = result
        self._capture = capture

    def query(self, body: dict) -> _FreebusyQuery:
        self._capture.setdefault("freebusy_queries", []).append(body)
        return _FreebusyQuery(self._result)


class _Service:
    def __init__(self, freebusy_result: dict, capture: dict):
        self._freebusy_result = freebusy_result
        self._capture = capture

    def freebusy(self) -> _Freebusy:
        return _Freebusy(self._freebusy_result, self._capture)


def _assert_rfc3339(value: str) -> None:
    assert value, "timestamp is empty"
    assert RFC3339_OFFSET_RE.search(value), f"missing RFC3339 offset: {value!r}"
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    assert parsed.tzinfo is not None


def test_date_only_full_day_parse_includes_timezone_offset():
    range_data, mode = parse_datetime_range(
        "2026-12-30",
        timezone="America/New_York",
        business_day_start_hour=9,
        business_day_end_hour=17,
    )
    assert mode == "full_day"
    assert range_data is not None
    _assert_rfc3339(range_data["timeMin"])
    _assert_rfc3339(range_data["timeMax"])


def test_full_day_bookable_window_keeps_rfc3339_offset_when_input_was_naive():
    hours = default_bookable_hours()
    hours["weekly"]["wed"] = {"open": True, "start": "08:00", "end": "17:00"}
    out, err = apply_bookable_window_to_range(
        range_data={
            "timeMin": "2026-12-30T00:00:00",
            "timeMax": "2026-12-31T00:00:00",
        },
        parse_mode="full_day",
        bookable_hours=hours,
        closed_dates=None,
        timezone_name="America/New_York",
    )
    assert err is None
    assert out is not None
    _assert_rfc3339(out["timeMin"])
    _assert_rfc3339(out["timeMax"])
    assert "08:00:00" in out["timeMin"]
    assert "17:00:00" in out["timeMax"]


def test_full_day_check_availability_sends_rfc3339_freebusy():
    capture: dict = {}
    service = _Service({"calendars": {"primary": {"busy": []}}}, capture)
    hours = default_bookable_hours()
    hours["weekly"]["wed"] = {"open": True, "start": "08:00", "end": "17:00"}

    out = calendar_handler._handle_check_availability(
        service,
        "primary",
        params={
            "date_text": "2026-12-30",
            "start_date": "2026-12-30",
            "duration_minutes": 30,
            "timezone": "America/New_York",
        },
        bookable_hours=hours,
    )

    assert out["success"] is True
    queries = capture.get("freebusy_queries") or []
    assert queries, "expected a Google freeBusy query"
    _assert_rfc3339(queries[0]["timeMin"])
    _assert_rfc3339(queries[0]["timeMax"])
    assert queries[0]["timeMin"] != "2026-12-30T08:00:00"
    assert queries[0]["timeMax"] != "2026-12-30T17:00:00"
    assert "08:00:00" in queries[0]["timeMin"]
    assert "17:00:00" in queries[0]["timeMax"]


def test_afternoon_date_text_is_not_dropped_when_start_date_is_date_only():
    chosen = select_availability_parse_input("December 30th afternoon", "2026-12-30")
    assert chosen == "December 30th afternoon"
    _range_data, mode = parse_datetime_range(
        chosen,
        timezone="America/New_York",
        business_day_start_hour=9,
        business_day_end_hour=17,
    )
    assert mode == "range_afternoon"


def test_date_text_with_clock_time_wins_over_date_only_start_date():
    chosen = select_availability_parse_input(
        "Tuesday December 29th at 2 PM",
        "2026-12-29",
    )
    assert chosen == "Tuesday December 29th at 2 PM"

    range_data, mode = parse_datetime_range(
        chosen,
        timezone="America/New_York",
        business_day_start_hour=9,
        business_day_end_hour=17,
    )
    assert mode == "exact_time_window"
    assert range_data is not None
    _assert_rfc3339(range_data["timeMin"])
    assert "14:00:00" in range_data["timeMin"]


def test_exact_time_check_availability_uses_date_text_and_rfc3339():
    capture: dict = {}
    service = _Service({"calendars": {"primary": {"busy": []}}}, capture)

    out = calendar_handler._handle_check_availability(
        service,
        "primary",
        params={
            "date_text": "Tuesday December 29th at 2 PM",
            "start_date": "2026-12-29",
            "duration_minutes": 30,
            "timezone": "America/New_York",
        },
    )

    assert out["success"] is True
    assert out.get("requested_slot_start")
    _assert_rfc3339(out["requested_slot_start"])
    assert "14:00:00" in out["requested_slot_start"]
    queries = capture.get("freebusy_queries") or []
    assert len(queries) >= 1
    for query in queries:
        _assert_rfc3339(query["timeMin"])
        _assert_rfc3339(query["timeMax"])


def test_daypart_narrowing_does_not_hijack_a_different_weekday():
    state = {
        "exact_slots": [MONDAY_3PM],
        "suggested_slots": [],
        "summary_periods": ["afternoon"],
        "last_date_text": "December 28th at 3 PM",
    }
    result = resolve_deterministic_turn(
        TUESDAY_AFTERNOON,
        offered_slots_state=state,
        use_calendar=True,
        slot_pre_attempted=False,
        last_slot_resolution=None,
    )
    assert result.reason != "daypart_narrowing"
    assert result.handled is False
    assert "December 28" not in (result.reply or "")


def test_daypart_narrowing_same_day_still_works():
    state = {
        "exact_slots": [
            "2026-12-28T14:00:00-05:00",
            MONDAY_3PM,
        ],
        "suggested_slots": [],
        "summary_periods": ["afternoon"],
        "last_date_text": "Monday December 28",
    }
    result = resolve_deterministic_turn(
        "afternoons",
        offered_slots_state=state,
        use_calendar=True,
        slot_pre_attempted=False,
        last_slot_resolution=None,
    )
    assert result.handled is True
    assert result.reason == "daypart_narrowing"
    reply = (result.reply or "").lower()
    assert "afternoon" in reply
    assert "2" in reply or "3" in reply


def test_daypart_template_never_concatenates_clock_time_into_day_label():
    state = {
        "exact_slots": [MONDAY_3PM],
        "suggested_slots": [],
        "last_date_text": "December 28th at 3 PM",
    }
    reply = daypart_narrowing_reply("afternoon", state) or ""
    assert "3 PM afternoon" not in reply
    assert "at 3 PM afternoon" not in reply
    assert "Monday, December 28th afternoon" in reply
    assert clean_spoken_date_label("December 28th at 3 PM") == "December 28th"
    assert clean_spoken_date_label("2026-12-28", [MONDAY_3PM]) == "Monday, December 28th"


def test_stale_monday_slots_are_cleared_when_caller_switches_to_tuesday():
    state = {
        "exact_slots": [MONDAY_3PM],
        "suggested_slots": [MONDAY_3PM],
        "summary_periods": ["afternoon"],
        "last_date_text": "December 28th",
    }
    assert offered_slots_match_request_date(TUESDAY_AFTERNOON, state) is False
    cleared = invalidate_stale_offered_slots(state, TUESDAY_AFTERNOON)
    assert cleared is True
    assert state["exact_slots"] == []
    assert state["suggested_slots"] == []


async def test_check_availability_for_a_new_day_clears_stale_slots(monkeypatch):
    state = {
        "exact_slots": [MONDAY_3PM],
        "suggested_slots": [],
        "summary_periods": ["afternoon"],
        "last_date_text": "December 28th at 3 PM",
    }

    async def _no_tts(*_args, **_kwargs):
        return None

    async def _fake_calendar(*_args, **_kwargs):
        return json.dumps(
            {
                "success": False,
                "error": "calendar_internal_error",
            }
        )

    monkeypatch.setattr("voice.tool_dispatch.generate_and_send_tts", _no_tts)
    monkeypatch.setattr("voice.tool_dispatch.call_calendar_tool", _fake_calendar)

    tool_exec = make_calendar_tool_exec(
        config={
            "voice_server_base_url": "https://voice.example",
            "voice_server_api_key": "k",
            "receptionist_id": "rec-1",
            "skip_pre_tool_speech": True,
        },
        on_audio=lambda _chunk: None,
        on_error=None,
        tts_failure_logged=[False],
        offered_slots_state=state,
    )

    await tool_exec(
        "check_availability",
        {
            "date_text": "Tuesday December 29th at 2 PM",
            "start_date": "2026-12-29",
        },
    )
    assert state["exact_slots"] == []
    assert state["suggested_slots"] == []


def test_compound_walkin_refund_question_is_detected():
    assert asks_business_info_question(COMPOUND_RESCHEDULE) is True
    assert asks_business_info_question("do you take walk-ins or give refunds?") is True
    assert asks_business_info_question("Do you have Monday at 10 AM available?") is False


def test_compound_policy_question_is_not_swallowed_by_daypart_narrowing():
    state = {
        "exact_slots": [MONDAY_3PM],
        "suggested_slots": [],
        "last_date_text": "Monday December 28",
    }
    result = resolve_deterministic_turn(
        "Tuesday afternoon, also do you take walk-ins or give refunds?",
        offered_slots_state=state,
        use_calendar=True,
        slot_pre_attempted=False,
        last_slot_resolution=None,
    )
    assert result.reason != "daypart_narrowing"
    assert result.handled is False


def test_prompts_require_answering_compound_policy_questions():
    prompt = build_receptionist_prompt(
        name="Alex",
        phone_number="+16175550100",
        calendar_id="primary",
        staff=[],
        services=[],
        locations=[],
        promos=[],
        reminder_rules=[],
        compact=True,
    )
    for text in (prompt, CUSTOM_PROMPT_GUARDRAILS, VOICE_OUTPUT_INSTRUCTIONS, COMPOUND_QUESTION_REMINDER):
        lower = text.lower()
        assert "walk-in" in lower or "walk-ins" in lower
        assert "refund" in lower
        assert "never invent" in lower
        assert "answer both" in lower or "answer both in one" in lower
    assert "take a message" in prompt.lower()
    assert "on file" not in prompt.lower()
