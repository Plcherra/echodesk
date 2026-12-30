"""Conversation-level booking flow for a business with five services."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from calendar_api import calendar_handler
from scheduling.bookable_hours import default_bookable_hours
from voice.deterministic_turns import resolve_deterministic_turn
from voice.intent_router import resolve_calendar_fast_path
from voice.pipeline_templates import template_from_tool_result
from voice.receptionist_booking import booking_confirmation_reply
from voice.slot_selection import resolve_slot_selection
from voice import tool_dispatch


TZ = "America/New_York"
DAY = "2026-04-13"  # Monday
SERVICES = [
    {"id": "svc-15", "receptionist_id": "rec-1", "name": "Quick visit", "duration_minutes": 15, "price_cents": 2500},
    {"id": "svc-30", "receptionist_id": "rec-1", "name": "Standard visit", "duration_minutes": 30, "price_cents": 4000},
    {"id": "svc-45", "receptionist_id": "rec-1", "name": "Extended consult", "duration_minutes": 45, "price_cents": 6500},
    {"id": "svc-60", "receptionist_id": "rec-1", "name": "Full session", "duration_minutes": 60, "price_cents": 9000},
    {"id": "svc-90", "receptionist_id": "rec-1", "name": "Long session", "duration_minutes": 90, "price_cents": 14000},
]


class _Result:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, rows):
        self._rows = rows
        self._filters: dict[str, Any] = {}
        self._limit = None
        self._insert = None

    def select(self, *_a, **_k):
        return self

    def insert(self, payload):
        self._insert = payload
        return self

    def eq(self, key, value):
        self._filters[key] = value
        return self

    def limit(self, n):
        self._limit = n
        return self

    def execute(self):
        if self._insert is not None:
            row = dict(self._insert)
            row.setdefault("id", f"appt-{len(self._rows) + 1}")
            self._rows.append(row)
            return _Result([row])
        out = list(self._rows)
        for key, value in self._filters.items():
            out = [row for row in out if row.get(key) == value]
        if self._limit is not None:
            out = out[: self._limit]
        return _Result(out)


class _Supabase:
    def __init__(self):
        hours = default_bookable_hours()
        hours["weekly"]["mon"] = {"open": True, "start": "09:00", "end": "17:00"}
        self.tables = {
            "receptionists": [
                {
                    "id": "rec-1",
                    "user_id": "user-1",
                    "business_id": "biz-1",
                    "calendar_id": "primary",
                    "status": "active",
                    "active": True,
                    "mode": "personal",
                    "bookable_hours": hours,
                }
            ],
            "users": [{"id": "user-1", "calendar_refresh_token": "refresh"}],
            "services": [dict(row) for row in SERVICES],
            "businesses": [
                {
                    "id": "biz-1",
                    "owner_user_id": "user-1",
                    "name": "Northside Studio",
                    "service_required": True,
                    "default_appointment_minutes": 30,
                }
            ],
            "appointments": [],
            "call_logs": [],
            "receptionist_closed_dates": [],
        }

    def table(self, name):
        return _Query(self.tables.setdefault(name, []))


class _FakeCalendar:
    def __init__(self, busy=None):
        self.busy = list(busy or [])
        self.inserted = []

    def freebusy(self):
        return self

    def query(self, body):
        self._body = body
        return self

    def events(self):
        return self

    def insert(self, calendarId, body, sendUpdates="none"):
        self._insert_body = body
        return self

    def execute(self):
        if hasattr(self, "_insert_body"):
            event = {
                "id": f"evt-{len(self.inserted) + 1}",
                "htmlLink": "https://example.com",
                "start": self._insert_body["start"],
                "end": self._insert_body["end"],
                "summary": self._insert_body.get("summary"),
            }
            self.busy.append(
                {
                    "start": self._insert_body["start"]["dateTime"],
                    "end": self._insert_body["end"]["dateTime"],
                }
            )
            self.inserted.append(event)
            del self._insert_body
            return event
        time_min = self._body["timeMin"]
        time_max = self._body["timeMax"]
        busy = [item for item in self.busy if item["end"] > time_min and item["start"] < time_max]
        calendar_id = self._body["items"][0]["id"]
        return {"calendars": {calendar_id: {"busy": busy}}}


def _slot_end(slot: str, minutes: int) -> datetime:
    return datetime.fromisoformat(slot) + timedelta(minutes=minutes)


@pytest.fixture
def booking_flow(monkeypatch):
    supabase = _Supabase()
    calendar = _FakeCalendar()
    monkeypatch.setattr(calendar_handler.settings, "voice_server_api_key", "test-voice-key")
    monkeypatch.setattr(calendar_handler, "create_service_role_client", lambda: supabase)
    monkeypatch.setattr(calendar_handler, "_get_calendar_service", lambda _token: calendar)

    async def fake_tts(*_a, **_k):
        return None

    async def fake_call(base_url, api_key, rec_id, name, args, **_kwargs):
        result = calendar_handler.handle_calendar_request_sync(
            {
                "receptionist_id": rec_id,
                "action": name,
                "params": args,
            }
        )
        return json.dumps(result)

    monkeypatch.setattr(tool_dispatch, "generate_and_send_tts", fake_tts)
    monkeypatch.setattr(tool_dispatch, "call_calendar_tool", fake_call)

    session: dict[str, Any] = {"caller_name": "Pat"}
    offered: dict[str, Any] = {}
    tool_exec = tool_dispatch.make_calendar_tool_exec(
        config={
            "voice_server_base_url": "https://example.com",
            "voice_server_api_key": "k",
            "receptionist_id": "rec-1",
            "voice_session": session,
            "services": SERVICES,
        },
        on_audio=lambda _: None,
        on_error=None,
        tts_failure_logged=[False],
        offered_slots_state=offered,
    )
    return {
        "tool_exec": tool_exec,
        "session": session,
        "offered": offered,
        "calendar": calendar,
        "supabase": supabase,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("service", SERVICES, ids=[s["name"] for s in SERVICES])
async def test_each_service_availability_uses_its_duration(booking_flow, service):
    raw = await booking_flow["tool_exec"](
        "check_availability",
        {"date_text": DAY, "service_name": service["name"], "timezone": TZ},
    )
    parsed = json.loads(raw)
    assert parsed["success"] is True
    assert parsed["slot_duration_minutes"] == service["duration_minutes"]
    close = datetime(2026, 4, 13, 17, 0, tzinfo=ZoneInfo(TZ))
    assert parsed["exact_slots"]
    for slot in parsed["exact_slots"]:
        assert _slot_end(slot, service["duration_minutes"]) <= close
    spoken = template_from_tool_result(
        "check_availability",
        raw,
        requested_date=DAY,
        requested_time=None,
        voice_session=booking_flow["session"],
    )
    assert spoken
    assert booking_flow["offered"]["selected_service_name"] == service["name"]


@pytest.mark.asyncio
async def test_long_service_near_close_and_next_to_existing_appointment(booking_flow):
    booking_flow["calendar"].busy.append(
        {"start": "2026-04-13T10:00:00-04:00", "end": "2026-04-13T11:00:00-04:00"}
    )
    raw = await booking_flow["tool_exec"](
        "check_availability",
        {"date_text": DAY, "service_name": "Long session", "timezone": TZ},
    )
    parsed = json.loads(raw)
    starts = parsed["exact_slots"]
    assert "2026-04-13T16:00:00-04:00" not in starts
    assert "2026-04-13T15:30:00-04:00" in starts or any(
        datetime.fromisoformat(slot).hour == 15 for slot in starts
    )
    busy_start = datetime.fromisoformat("2026-04-13T10:00:00-04:00")
    busy_end = datetime.fromisoformat("2026-04-13T11:00:00-04:00")
    for slot in starts:
        start = datetime.fromisoformat(slot)
        end = start + timedelta(minutes=90)
        assert not (start < busy_end and end > busy_start)

    exact = await booking_flow["tool_exec"](
        "check_availability",
        {"date_text": "2026-04-13 at 4pm", "service_name": "Long session", "timezone": TZ},
    )
    exact_parsed = json.loads(exact)
    assert exact_parsed["slot_available"] is False


@pytest.mark.asyncio
async def test_switching_service_recalculates_slots(booking_flow):
    first = json.loads(
        await booking_flow["tool_exec"](
            "check_availability",
            {"date_text": DAY, "service_name": "Quick visit", "timezone": TZ},
        )
    )
    second = json.loads(
        await booking_flow["tool_exec"](
            "check_availability",
            {"date_text": DAY, "service_name": "Long session", "timezone": TZ},
        )
    )
    assert first["slot_duration_minutes"] == 15
    assert second["slot_duration_minutes"] == 90
    assert first["exact_slots"] != second["exact_slots"]
    assert booking_flow["offered"]["selected_service_name"] == "Long session"
    assert "2026-04-13T16:00:00-04:00" in first["exact_slots"]
    assert "2026-04-13T16:00:00-04:00" not in second["exact_slots"]


def test_price_and_duration_questions_are_answered_from_the_menu():
    price = resolve_deterministic_turn(
        "How much is a full session?",
        offered_slots_state={},
        use_calendar=True,
        slot_pre_attempted=False,
        last_slot_resolution=None,
        services=SERVICES,
    )
    duration = resolve_deterministic_turn(
        "How long does a long session take?",
        offered_slots_state={},
        use_calendar=True,
        slot_pre_attempted=False,
        last_slot_resolution=None,
        services=SERVICES,
    )
    both = resolve_deterministic_turn(
        "How much is a quick visit and how long does it take?",
        offered_slots_state={},
        use_calendar=True,
        slot_pre_attempted=False,
        last_slot_resolution=None,
        services=SERVICES,
    )
    assert price.handled and price.reply == "Full session is $90."
    assert duration.handled and duration.reply == "Long session takes 90 minutes."
    assert both.handled and "Quick visit is $25" in (both.reply or "")
    assert "15 minutes" in (both.reply or "")


@pytest.mark.asyncio
async def test_time_that_only_fits_shorter_services(booking_flow):
    short = json.loads(
        await booking_flow["tool_exec"](
            "check_availability",
            {"date_text": "2026-04-13 at 4:30pm", "service_name": "Quick visit", "timezone": TZ},
        )
    )
    long = json.loads(
        await booking_flow["tool_exec"](
            "check_availability",
            {"date_text": "2026-04-13 at 4:30pm", "service_name": "Long session", "timezone": TZ},
        )
    )
    assert short["slot_available"] is True
    assert long["slot_available"] is False


@pytest.mark.asyncio
async def test_booking_recap_keeps_service_day_time_and_price(booking_flow):
    avail = json.loads(
        await booking_flow["tool_exec"](
            "check_availability",
            {"date_text": DAY, "service_name": "Extended consult", "timezone": TZ},
        )
    )
    slot = avail["exact_slots"][0]
    offered = booking_flow["offered"]
    offered["exact_slots"] = avail["exact_slots"]
    offered["suggested_slots"] = avail["suggested_slots"]
    resolution = resolve_slot_selection("the first one", offered)
    # Fall back to booking the first offered slot through the same tool path.
    start = resolution.slot_iso if resolution.ok and resolution.slot_iso else slot
    fast = resolve_calendar_fast_path(
        "yes",
        offered,
        slot_pre_attempted=True,
        last_slot_resolution=type("R", (), {"ok": True, "slot_iso": start})(),
    )
    assert fast.fast_tool_args.get("service_name") == "Extended consult"
    assert fast.fast_tool_args.get("generic_appointment_requested") is not True
    booked_raw = await booking_flow["tool_exec"]("create_appointment", fast.fast_tool_args)
    booked = json.loads(booked_raw)
    assert booked["success"] is True
    assert booked["service_name"] == "Extended consult"
    assert booked["duration_minutes"] == 45
    assert booked["price_cents"] == 6500
    recap = template_from_tool_result(
        "create_appointment",
        booked_raw,
        requested_date=DAY,
        requested_time=None,
        voice_session=booking_flow["session"],
    )
    recap = recap or booking_confirmation_reply(
        start=booked.get("start_time"),
        caller_name="Pat",
        service_name=booked.get("service_name"),
        price_cents=booked.get("price_cents"),
    )
    lower = recap.lower()
    assert "extended consult" in lower
    assert "$65" in recap
    assert "monday" in lower
    assert "april" in lower
