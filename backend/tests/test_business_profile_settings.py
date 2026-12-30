"""Business name validation, walk-in policy, and assistant context."""

from __future__ import annotations

from business_profile import (
    assistant_business_context,
    display_business_name,
    format_assistant_business_context_block,
    format_walk_in_policy_sentence,
    service_duration_minutes,
    service_price_cents,
    spoken_business_thanks,
    validate_business_name,
)
from prompts.builder import build_receptionist_prompt
from prompts.fetch import _build_from_supabase_sync


def test_validate_business_name_rejects_blank():
    name, err = validate_business_name("   ")
    assert name is None
    assert err == "Business name is required."


def test_validate_business_name_accepts_trimmed():
    name, err = validate_business_name("  Northside Clinic  ")
    assert err is None
    assert name == "Northside Clinic"


def test_legacy_blank_name_falls_back_for_display_and_speech():
    assert display_business_name(None) == "Your business"
    assert display_business_name("  ") == "Your business"
    assert spoken_business_thanks(None) == "Thanks for calling."
    assert spoken_business_thanks("Northside Clinic") == "Thanks for calling Northside Clinic."


def test_walk_in_policy_sentences():
    assert format_walk_in_policy_sentence("no") == "Appointments only, no walk-ins."
    assert format_walk_in_policy_sentence("yes") == "Yes, walk-ins are welcome."
    assert (
        format_walk_in_policy_sentence("sometimes", "If a slot is open")
        == "Walk-ins are sometimes accepted. If a slot is open"
    )
    assert format_walk_in_policy_sentence(None) is None


def test_existing_zero_price_maps_to_unset():
    assert service_price_cents(0) is None
    assert service_price_cents(None) is None
    assert service_price_cents(4500) == 4500
    assert service_duration_minutes(0, fallback=30) == 30
    assert service_duration_minutes(90, fallback=30) == 90


def test_assistant_context_uses_walk_in_policy_key():
    ctx = assistant_business_context(
        {
            "name": "Northside Clinic",
            "walk_in_policy": "no",
            "service_required": True,
            "default_appointment_minutes": 45,
        }
    )
    assert ctx["walk_in_policy"] == "Appointments only, no walk-ins."
    assert ctx["service_required"] is True
    block = format_assistant_business_context_block(ctx)
    assert "walk_in_policy: Appointments only, no walk-ins." in block
    assert "service_required: true" in block


def test_prompt_quotes_price_only_when_set_and_includes_walk_in_policy():
    prompt = build_receptionist_prompt(
        name="Alex",
        phone_number="+15555550100",
        calendar_id="primary",
        staff=[],
        services=[
            {"name": "Standard visit", "duration_minutes": 30, "price_cents": 4000},
            {"name": "Short consult", "duration_minutes": 15, "price_cents": 0},
        ],
        locations=[],
        promos=[],
        reminder_rules=[],
        business_name="Northside Clinic",
        walk_in_policy="Appointments only, no walk-ins.",
        service_required=True,
        compact=True,
    )
    assert "You represent Northside Clinic on the phone." in prompt
    assert "Standard visit: $40.00, 30 min" in prompt
    assert "Short consult: price not set, 15 min" in prompt
    assert "walk_in_policy: Appointments only, no walk-ins." in prompt
    assert "Service choice is required" in prompt
    assert "$0.00" not in prompt


class _Result:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, data):
        self._data = data

    def select(self, *_a, **_k):
        return self

    def eq(self, *_a, **_k):
        return self

    def order(self, *_a, **_k):
        return self

    def limit(self, *_a, **_k):
        return self

    def execute(self):
        return _Result(self._data)


class _Supabase:
    def __init__(self, tables):
        self._tables = tables

    def table(self, name):
        return _Query(self._tables.get(name, []))


def test_fetch_prompt_includes_walk_in_policy_and_blank_name_greeting():
    supabase = _Supabase(
        {
            "receptionists": [
                {
                    "id": "rec-1",
                    "name": "Alex",
                    "assistant_identity": "Alex",
                    "user_id": "user-1",
                    "business_id": "biz-1",
                    "phone_number": "+15555550100",
                    "calendar_id": "primary",
                    "system_prompt": "",
                    "greeting": "",
                    "voice_id": "",
                    "voice_preset_key": "chirp_hd_kore",
                    "mode": "personal",
                }
            ],
            "businesses": [
                {
                    "id": "biz-1",
                    "name": None,
                    "walk_in_policy": "no",
                    "walk_in_note": None,
                    "service_required": False,
                    "default_appointment_minutes": 30,
                }
            ],
            "services": [],
            "promos": [],
            "reminder_rules": [],
        }
    )
    built = _build_from_supabase_sync("rec-1", supabase)
    prompt, greeting = built.prompt, built.greeting
    assert built.walk_in_policy == "Appointments only, no walk-ins."
    assert "walk_in_policy: Appointments only, no walk-ins." in prompt
    assert "Walk-in policy: Appointments only, no walk-ins." in prompt
    assert greeting == "Hello, thanks for calling. How can I help you today?"
    assert "Thanks for calling ." not in greeting
