"""Unit tests for extracted pipeline transcript/template helpers (behavior lock for refactors)."""

from __future__ import annotations

import json

import pytest

from voice import pipeline_templates, pipeline_transcript


def test_passes_transcript_guard_whitelist_and_filler():
    assert pipeline_transcript.passes_transcript_guard("hello") is True
    assert pipeline_transcript.passes_transcript_guard("um") is False
    assert pipeline_transcript.passes_transcript_guard("book something tomorrow") is True


def test_is_booking_confirmation_requires_time_and_booking_phrase():
    assert pipeline_transcript.is_booking_confirmation_intent("book me at 3pm") is True
    assert pipeline_transcript.is_booking_confirmation_intent("book me") is False


def test_contains_clear_intent_post_booking_phrase():
    assert pipeline_transcript.contains_clear_intent("is there anything else I should know") is True


def test_contains_clear_intent_time_availability_question():
    assert pipeline_transcript.contains_clear_intent("Do you have nine AM?") is True


@pytest.mark.parametrize(
    "text",
    [
        "do you have tomorrow morning",
        "do you have any time tomorrow",
        "can you do 9",
        "book that",
        "the first one",
        "yes that works",
    ],
)
def test_contains_clear_intent_immediate_turn_patterns(text: str):
    assert pipeline_transcript.contains_clear_intent(text) is True


@pytest.mark.parametrize("text", ["can you", "tomorrow at", "I need"])
def test_incomplete_transcript_still_waits(text: str):
    assert pipeline_transcript.is_incomplete_transcript(text) is True


def test_is_farewell_courtesy_intent():
    assert pipeline_transcript.is_farewell_courtesy_intent("Thank you. Have a great night.") is True
    assert pipeline_transcript.is_farewell_courtesy_intent("good morning") is False
    assert pipeline_transcript.is_farewell_courtesy_intent("bye") is True


def test_template_create_appointment_success_includes_spoken_time():
    payload = json.dumps({"success": True, "start_time": "2026-03-17T15:00:00+00:00"})
    out = pipeline_templates.template_from_tool_result(
        "create_appointment",
        payload,
        requested_date="tomorrow",
        requested_time=None,
        voice_session={},
    )
    assert out and "all set" in out.lower()


def test_template_check_availability_failure_fixed_copy():
    payload = json.dumps({"success": False})
    out = pipeline_templates.template_from_tool_result(
        "check_availability",
        payload,
        requested_date=None,
        requested_time=None,
        voice_session=None,
    )
    assert out and "couldn't fetch availability" in out.lower()


def test_template_check_availability_missing_date_asks_one_question():
    payload = json.dumps({"success": False, "error": "date_missing"})
    out = pipeline_templates.template_from_tool_result(
        "check_availability",
        payload,
        requested_date=None,
        requested_time="9 am",
        voice_session=None,
    )
    assert out == "Which day should I check for 9 am?"


def test_template_check_availability_service_selection_uses_backend_message():
    msg = "Sure - what would you like to book?"
    payload = json.dumps({"success": False, "error": "service_selection_required", "message": msg})
    out = pipeline_templates.template_from_tool_result(
        "check_availability",
        payload,
        requested_date="tomorrow",
        requested_time=None,
        voice_session=None,
    )
    assert out == msg


def test_template_check_availability_success_bucket_then_times():
    payload = json.dumps(
        {
            "success": True,
            "suggested_slots": [
                "2026-04-11T13:00:00-04:00",
                "2026-04-11T14:00:00-04:00",
                "2026-04-11T15:00:00-04:00",
            ],
            "summary_periods": ["afternoon"],
        }
    )
    out = pipeline_templates.template_from_tool_result(
        "check_availability",
        payload,
        requested_date="tomorrow",
        requested_time=None,
        voice_session=None,
    )
    assert out
    assert "saturday, april 11th" in out.lower()
    assert "1 PM" in out or "1 pm" in out.lower()
    assert "which works" in out.lower()


def test_template_check_availability_full_openings_asks_for_time():
    payload = json.dumps(
        {
            "success": True,
            "suggested_slots": [
                "2026-04-11T09:00:00-04:00",
                "2026-04-11T14:00:00-04:00",
            ],
            "summary_periods": ["morning", "afternoon"],
        }
    )
    out = pipeline_templates.template_from_tool_result(
        "check_availability",
        payload,
        requested_date="tomorrow",
        requested_time=None,
        voice_session=None,
    )
    assert out
    assert "saturday, april 11th" in out.lower()
    assert "9 AM" in out or "9 am" in out.lower()
    assert "which works" in out.lower()


@pytest.mark.parametrize(
    "text,expected_substr",
    [
        ("Do you have Monday, December twenty eighth at 10 AM available?", "december twenty eighth"),
        ("December twenty-first at 10 AM", "december twenty first"),
        ("the first at 9 AM", "the first"),
        ("Monday December 28th at 10am", "monday december 28th"),
        ("next Friday please", "friday"),
        ("the 3rd at 2 pm", "3rd"),
    ],
)
def test_extract_date_text_hint_recognizes_spoken_dates(text: str, expected_substr: str):
    hint = pipeline_transcript.extract_date_text_hint(text)
    assert hint is not None
    assert expected_substr in hint


def test_extract_date_text_hint_ignores_slot_ordinals_and_bare_times():
    assert pipeline_transcript.extract_date_text_hint("the first one") is None
    assert pipeline_transcript.extract_date_text_hint("do you have 9 AM") is None
    assert pipeline_transcript.extract_date_text_hint("may I book 10 AM") is None


def test_assemble_call_transcript_formats_spoken_turns():
    text = pipeline_transcript.assemble_call_transcript(
        [
            ("assistant", "Hello, thanks for calling."),
            ("user", "Do you have Monday December twenty eighth at 10 AM?"),
            ("assistant", "Sure — which day should I check for 10 am?"),
        ],
        assistant_name="Alex",
    )
    assert text.splitlines() == [
        "Alex: Hello, thanks for calling.",
        "Caller: Do you have Monday December twenty eighth at 10 AM?",
        "Alex: Sure — which day should I check for 10 am?",
    ]


def test_daypart_preference_is_whitelisted_and_clear_intent():
    for text in ("afternoons", "mornings", "in the afternoon", "evening"):
        assert pipeline_transcript.is_whitelisted_short_utterance(text) is True
        assert pipeline_transcript.contains_clear_intent(text) is True
    assert pipeline_transcript.extract_daypart("good morning") is None
    assert pipeline_transcript.contains_clear_intent("good morning") is False


def test_template_check_availability_outside_hours_does_not_confirm():
    payload = json.dumps(
        {
            "success": True,
            "slot_available": False,
            "outside_hours": True,
            "exact_slots": [
                "2026-04-11T07:00:00-04:00",
                "2026-04-11T08:00:00-04:00",
                "2026-04-11T09:00:00-04:00",
            ],
            "suggested_slots": [
                "2026-04-11T07:00:00-04:00",
                "2026-04-11T08:00:00-04:00",
                "2026-04-11T09:00:00-04:00",
            ],
        }
    )
    out = pipeline_templates.template_from_tool_result(
        "check_availability",
        payload,
        requested_date="tomorrow",
        requested_time="10 pm",
        voice_session=None,
    )
    assert out
    assert "not open" in out.lower()
    assert "10 pm" in out.lower()
    assert "available" not in out.lower() or "not open" in out.lower()
    assert "7:00 am" in out.lower()


def test_template_check_availability_exact_time_available_answers_yes():
    payload = json.dumps(
        {
            "success": True,
            "slot_available": True,
            "exact_slots": ["2026-04-11T14:00:00-04:00"],
            "suggested_slots": ["2026-04-11T14:00:00-04:00"],
        }
    )
    out = pipeline_templates.template_from_tool_result(
        "check_availability",
        payload,
        requested_date="tomorrow",
        requested_time="2 pm",
        voice_session=None,
    )
    assert out
    assert "yes" in out.lower()
    assert "2 pm" in out.lower()
    assert "saturday, april 11th" in out.lower()
    assert "tomorrow" not in out.lower()


def test_template_check_availability_list_exact_times_when_requested():
    payload = json.dumps(
        {
            "success": True,
            "exact_slots": [
                "2026-04-11T09:00:00-04:00",
                "2026-04-11T10:00:00-04:00",
                "2026-04-11T11:00:00-04:00",
                "2026-04-11T12:00:00-04:00",
            ],
            "suggested_slots": [
                "2026-04-11T09:00:00-04:00",
                "2026-04-11T10:00:00-04:00",
                "2026-04-11T11:00:00-04:00",
            ],
            "summary_periods": ["morning", "afternoon"],
        }
    )
    out = pipeline_templates.template_from_tool_result(
        "check_availability",
        payload,
        requested_date="tomorrow",
        requested_time=None,
        voice_session=None,
        list_exact_times=True,
    )
    assert out
    assert "9 AM" in out or "9 am" in out.lower()
    assert "10 AM" in out or "10 am" in out.lower()
    assert "11 AM" in out or "11 am" in out.lower()


def test_template_create_appointment_slot_unavailable_offers_suggestions():
    payload = json.dumps(
        {
            "success": False,
            "error": "slot_unavailable",
            "suggested_slots": [
                "2026-04-11T15:00:00-04:00",
                "2026-04-11T15:30:00-04:00",
                "2026-04-11T16:00:00-04:00",
            ],
        }
    )
    out = pipeline_templates.template_from_tool_result(
        "create_appointment",
        payload,
        requested_date="tomorrow",
        requested_time="2 pm",
        voice_session=None,
    )
    assert out
    assert "no longer available" in out.lower()
    assert "3:00 pm, 3:30 pm, or 4:00 pm" in out.lower()
    assert "which works best" in out.lower()


def test_template_create_appointment_missing_date_asks_one_question():
    payload = json.dumps({"success": False, "error": "date_missing"})
    out = pipeline_templates.template_from_tool_result(
        "create_appointment",
        payload,
        requested_date=None,
        requested_time=None,
        voice_session=None,
    )
    assert out == "What day and time should I book it for?"


def test_template_create_appointment_calendar_error_clear_recovery():
    payload = json.dumps({"success": False, "error": "calendar_internal_error"})
    out = pipeline_templates.template_from_tool_result(
        "create_appointment",
        payload,
        requested_date="tomorrow",
        requested_time="2 pm",
        voice_session=None,
    )
    assert out == "I'm having trouble creating that appointment right now. Could you try again in a moment?"


def test_unavailable_requested_time_reply_uses_last_periods():
    out = pipeline_templates.unavailable_requested_time_reply(
        "9 am",
        {
            "exact_slots": [
                "2026-04-11T13:00:00-04:00",
                "2026-04-11T18:00:00-04:00",
            ],
            "suggested_slots": [],
            "summary_periods": ["afternoon", "evening"],
        },
    )
    assert "9 am" in out.lower()
    assert "afternoon and evening openings" in out.lower()


@pytest.mark.parametrize(
    "sms,expected_substr",
    [
        ({}, ""),
        ({"attempted": True, "api_accepted": False}, "wasn't able to send"),
        ({"attempted": True, "api_accepted": True, "telnyx_message_id": ""}, "I'll text you a confirmation."),
    ],
)
def test_truth_aware_sms_line_api_layer(sms: dict, expected_substr: str):
    line = pipeline_templates.truth_aware_sms_line({"sms": sms})
    if not expected_substr:
        assert line == ""
    else:
        assert expected_substr.lower() in line.lower()
