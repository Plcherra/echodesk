"""Generic multi-service booking: one service, duration, hours, overlap, price recap."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from calendar_api.calendar_handler import _check_service_first_guard, _reject_multiple_services
from calendar_api._availability import handle_check_availability
from calendar_api._booking import (
    apply_resolved_service_duration,
    handle_create_appointment,
    mentioned_configured_services,
)
from scheduling.bookable_hours import appointment_fits_bookable_hours, default_bookable_hours
from voice.receptionist_booking import booking_confirmation_reply


TZ = "America/New_York"
DAY = "2026-04-13"  # Monday
SERVICES = [
    {
        "id": "svc-standard",
        "receptionist_id": "rec-1",
        "name": "Standard visit",
        "duration_minutes": 30,
        "price_cents": 4000,
    },
    {
        "id": "svc-extended",
        "receptionist_id": "rec-1",
        "name": "Extended visit",
        "duration_minutes": 90,
        "price_cents": 12000,
    },
    {
        "id": "svc-consult",
        "receptionist_id": "rec-1",
        "name": "Short consult",
        "duration_minutes": 15,
        "price_cents": 0,
    },
]


class _Result:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, rows):
        self._rows = list(rows)
        self._filters = {}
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
            row.setdefault("id", "appt-1")
            self._rows.append(row)
            return _Result([row])
        out = self._rows
        for key, value in self._filters.items():
            out = [row for row in out if row.get(key) == value]
        if self._limit is not None:
            out = out[: self._limit]
        return _Result(out)


class _Supabase:
    def __init__(self, *, services=None, businesses=None, appointments=None):
        self.tables = {
            "services": list(services or []),
            "businesses": list(businesses or []),
            "appointments": list(appointments or []),
            "receptionists": [
                {"id": "rec-1", "user_id": "user-1", "business_id": "biz-1"}
            ],
            "call_logs": [],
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
            start = self._insert_body["start"]["dateTime"]
            end = self._insert_body["end"]["dateTime"]
            self.busy.append({"start": start, "end": end})
            self.inserted.append(event)
            del self._insert_body
            return event
        time_min = self._body["timeMin"]
        time_max = self._body["timeMax"]
        busy = []
        for item in self.busy:
            if item["end"] > time_min and item["start"] < time_max:
                busy.append(item)
        return {"calendars": {"primary": {"busy": busy}}}


def _hours():
    hours = default_bookable_hours()
    hours["weekly"]["mon"] = {"open": True, "start": "09:00", "end": "17:00"}
    return hours


def test_each_booking_resolves_exactly_one_service():
    mentioned = mentioned_configured_services("Standard visit and Extended visit", SERVICES)
    assert {row["name"] for row in mentioned} == {"Standard visit", "Extended visit"}
    sb = _Supabase(services=SERVICES)
    err = _reject_multiple_services(
        sb, "rec-1", {"service_name": "Standard visit and Extended visit"}
    )
    assert err is not None
    assert err["error"] == "one_service_required"


def test_availability_uses_chosen_service_duration_and_respects_close():
    calendar = _FakeCalendar()
    params = {
        "date_text": f"{DAY}",
        "timezone": TZ,
        "service_name": "Extended visit",
        "duration_minutes": 90,
    }
    result = handle_check_availability(
        calendar,
        "primary",
        params,
        default_timezone=TZ,
        default_slot_minutes=30,
        default_availability_slot_minutes=60,
        business_day_start_hour=9,
        business_day_end_hour=17,
        suggested_slots_max=3,
        bookable_hours=_hours(),
    )
    assert result["success"] is True
    assert result["slot_duration_minutes"] == 90
    starts = result["exact_slots"]
    assert starts
    close = datetime(2026, 4, 13, 17, 0, tzinfo=ZoneInfo(TZ))
    for slot in starts:
        start = datetime.fromisoformat(slot)
        assert start + timedelta(minutes=90) <= close
        assert start.hour != 16 or start.minute != 0


def test_ninety_minute_service_cannot_start_at_4pm_when_closing_is_5pm():
    assert (
        appointment_fits_bookable_hours(
            "2026-04-13T16:00:00-04:00",
            90,
            _hours(),
        )
        is False
    )
    calendar = _FakeCalendar()
    result = handle_check_availability(
        calendar,
        "primary",
        {
            "date_text": "2026-04-13 at 4pm",
            "timezone": TZ,
            "duration_minutes": 90,
        },
        default_timezone=TZ,
        default_slot_minutes=30,
        default_availability_slot_minutes=60,
        business_day_start_hour=9,
        business_day_end_hour=17,
        suggested_slots_max=3,
        bookable_hours=_hours(),
    )
    assert result["slot_available"] is False
    assert result["outside_hours"] is True


def test_slots_do_not_overlap_existing_appointments():
    busy_start = "2026-04-13T10:00:00-04:00"
    busy_end = "2026-04-13T11:30:00-04:00"
    calendar = _FakeCalendar(busy=[{"start": busy_start, "end": busy_end}])
    result = handle_check_availability(
        calendar,
        "primary",
        {"date_text": DAY, "timezone": TZ, "duration_minutes": 90},
        default_timezone=TZ,
        default_slot_minutes=30,
        default_availability_slot_minutes=60,
        business_day_start_hour=9,
        business_day_end_hour=17,
        suggested_slots_max=3,
        bookable_hours=_hours(),
    )
    for slot in result["exact_slots"]:
        start = datetime.fromisoformat(slot)
        end = start + timedelta(minutes=90)
        assert not (
            start < datetime.fromisoformat(busy_end)
            and end > datetime.fromisoformat(busy_start)
        )


def test_second_booking_same_slot_is_rejected():
    calendar = _FakeCalendar()
    sb = _Supabase(services=SERVICES)
    first = handle_create_appointment(
        calendar,
        "primary",
        {
            "start_time": "2026-04-13T10:00:00-04:00",
            "service_name": "Standard visit",
            "summary": "Appointment – Pat",
            "timezone": TZ,
        },
        receptionist_id="rec-1",
        supabase=sb,
        default_timezone=TZ,
        default_slot_minutes=30,
        bookable_hours=_hours(),
    )
    assert first["success"] is True
    assert first["service_name"] == "Standard visit"
    assert first["duration_minutes"] == 30
    assert first["price_cents"] == 4000
    second = handle_create_appointment(
        calendar,
        "primary",
        {
            "start_time": "2026-04-13T10:00:00-04:00",
            "service_name": "Short consult",
            "summary": "Appointment – Riley",
            "timezone": TZ,
        },
        receptionist_id="rec-1",
        supabase=sb,
        default_timezone=TZ,
        default_slot_minutes=30,
        bookable_hours=_hours(),
    )
    assert second["success"] is False
    assert second["error"] == "slot_unavailable"


def test_booking_without_service_uses_default_length_and_omits_price():
    params = {"service_name": None}
    apply_resolved_service_duration(params, None)
    calendar = _FakeCalendar()
    sb = _Supabase(services=SERVICES)
    result = handle_create_appointment(
        calendar,
        "primary",
        {
            "start_time": "2026-04-13T11:00:00-04:00",
            "duration_minutes": 45,
            "summary": "Appointment – Pat",
            "timezone": TZ,
            "generic_appointment_requested": True,
        },
        receptionist_id="rec-1",
        supabase=sb,
        default_timezone=TZ,
        default_slot_minutes=30,
        bookable_hours=_hours(),
    )
    assert result["success"] is True
    assert result["duration_minutes"] == 45
    assert result.get("price_cents") in (None, 0)


def test_recap_includes_service_and_price_only_when_set():
    with_price = booking_confirmation_reply(
        start="2026-04-13T10:00:00-04:00",
        caller_name="Pat",
        service_name="Standard visit",
        price_cents=4000,
    )
    assert "Standard visit" in with_price
    assert "$40" in with_price
    without_price = booking_confirmation_reply(
        start="2026-04-13T10:00:00-04:00",
        caller_name="Pat",
        service_name="Short consult",
        price_cents=0,
    )
    assert "Short consult" in without_price
    assert "$" not in without_price


def test_service_required_blocks_booking_without_service():
    sb = _Supabase(
        services=SERVICES,
        businesses=[
            {
                "id": "biz-1",
                "owner_user_id": "user-1",
                "name": "Northside Clinic",
                "service_required": True,
            }
        ],
    )
    blocked = _check_service_first_guard(
        sb,
        "rec-1",
        {"date_text": DAY, "generic_appointment_requested": True},
    )
    assert blocked is not None
    assert blocked["error"] == "service_selection_required"
    allowed = _check_service_first_guard(
        sb,
        "rec-1",
        {"date_text": DAY, "service_name": "Standard visit"},
    )
    assert allowed is None
