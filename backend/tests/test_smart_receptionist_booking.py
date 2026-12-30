"""Smart receptionist booking: concrete dates, holidays, names, recap, noon, farewell wait."""

from __future__ import annotations

import asyncio
import json
from datetime import date

import pytest

from voice.deterministic_turns import resolve_deterministic_turn
from voice.pipeline_templates import clean_spoken_date_label, template_from_tool_result, truth_aware_sms_line
from voice.pipeline_transcript import extract_time_hint
from voice.receptionist_booking import (
    apply_caller_name_to_booking_args,
    booking_confirmation_reply,
    extract_caller_name,
    rewrite_relative_dates_in_reply,
    spoken_weekday_date,
    us_holiday_name,
)
from voice.slot_selection import resolve_slot_selection
from voice import tool_dispatch


NYD_NOON = "2027-01-01T12:00:00-05:00"
NYD_8AM = "2027-01-01T08:00:00-05:00"
NYD_9AM = "2027-01-01T09:00:00-05:00"
NYD_10AM = "2027-01-01T10:00:00-05:00"


def test_availability_template_speaks_weekday_and_date_not_relative_phrase():
    payload = json.dumps(
        {
            "success": True,
            "suggested_slots": [NYD_8AM, NYD_9AM, NYD_10AM],
            "exact_slots": [NYD_8AM, NYD_9AM, NYD_10AM, NYD_NOON],
            "summary_periods": ["morning", "afternoon"],
        }
    )
    out = template_from_tool_result(
        "check_availability",
        payload,
        requested_date="three days from now",
        requested_time=None,
        voice_session={},
    )
    assert out
    lower = out.lower()
    assert "friday, january 1st" in lower
    assert "three days from now" not in lower
    assert "new year's day" in lower
    assert "morning and afternoon" in lower
    assert "which works" in lower


def test_exact_time_confirm_speaks_concrete_date():
    payload = json.dumps(
        {
            "success": True,
            "slot_available": True,
            "exact_slots": [NYD_NOON],
            "suggested_slots": [NYD_NOON],
        }
    )
    out = template_from_tool_result(
        "check_availability",
        payload,
        requested_date="three days from now",
        requested_time="12 pm",
        voice_session={},
    )
    assert out
    lower = out.lower()
    assert "friday, january 1st" in lower
    assert "12 pm" in lower
    assert "three days from now" not in lower
    assert "new year's day" in lower
    assert "still want it" in lower


def test_exact_time_does_not_reask_holiday_after_first_offer():
    payload = json.dumps(
        {
            "success": True,
            "slot_available": True,
            "exact_slots": [NYD_NOON],
            "suggested_slots": [NYD_NOON],
        }
    )
    out = template_from_tool_result(
        "check_availability",
        payload,
        requested_date="three days from now",
        requested_time="12 pm",
        voice_session={"holiday_mentioned": True},
    )
    assert out
    assert "still want it" not in out.lower()
    assert "friday, january 1st" in out.lower()


def test_non_holiday_first_offer_uses_weekday_and_times():
    payload = json.dumps(
        {
            "success": True,
            "suggested_slots": [
                "2027-01-08T08:00:00-05:00",
                "2027-01-08T09:00:00-05:00",
                "2027-01-08T10:00:00-05:00",
            ],
            "exact_slots": [
                "2027-01-08T08:00:00-05:00",
                "2027-01-08T09:00:00-05:00",
                "2027-01-08T10:00:00-05:00",
            ],
            "summary_periods": ["morning", "afternoon"],
        }
    )
    out = template_from_tool_result(
        "check_availability",
        payload,
        requested_date="next Friday",
        requested_time=None,
        voice_session={},
    )
    assert out
    assert out.startswith("On Friday, January 8th I have")
    assert "8 AM" in out and "9 AM" in out and "10 AM" in out
    assert "which works" in out.lower()
    assert "holiday" not in out.lower()


def test_llm_first_offer_is_rewritten_with_weekday_and_holiday():
    from voice.receptionist_booking import first_availability_offer_reply

    rewritten = first_availability_offer_reply(
        slots=[NYD_8AM, NYD_9AM, NYD_10AM, NYD_NOON],
        suggested_slots=[NYD_8AM, NYD_9AM, NYD_10AM],
        periods=["morning", "afternoon"],
    )
    assert rewritten == (
        "Friday, January 1st is New Year's Day — I have morning and afternoon openings: "
        "8 AM, 9 AM, or 10 AM. Which works?"
    )


def test_llm_reply_rewrites_relative_date_alongside_concrete_date():
    rewritten = rewrite_relative_dates_in_reply(
        "Yes, 12 pm three days from now is available.",
        [NYD_NOON],
    )
    assert "Friday, January 1st" in rewritten
    assert "three days from now" in rewritten.lower()


def test_clean_spoken_date_label_prefers_slots_over_relative_phrase():
    assert clean_spoken_date_label("three days from now", [NYD_NOON]) == "Friday, January 1st"
    assert clean_spoken_date_label("tomorrow", [NYD_NOON]) == "Friday, January 1st"


@pytest.mark.parametrize(
    "day,expected",
    [
        (date(2027, 1, 1), "New Year's Day"),
        (date(2026, 5, 25), "Memorial Day"),
        (date(2026, 7, 4), "July 4th"),
        (date(2026, 9, 7), "Labor Day"),
        (date(2026, 11, 26), "Thanksgiving"),
        (date(2026, 12, 25), "Christmas"),
        (date(2026, 12, 29), None),
    ],
)
def test_major_us_holidays(day: date, expected: str | None):
    assert us_holiday_name(day) == expected


def test_holiday_mention_does_not_block_booking_copy():
    payload = json.dumps({"success": False, "error": "holiday_confirm_required", "start_time": NYD_NOON})
    out = template_from_tool_result(
        "create_appointment",
        payload,
        requested_date="Friday, January 1st",
        requested_time="12 pm",
        voice_session={},
    )
    assert out
    assert "new year's day" in out.lower()
    assert "still want it" in out.lower()


def test_extract_caller_name_from_reply_and_explicit_phrase():
    assert extract_caller_name("Pedro", awaiting_name=True) == "Pedro"
    assert extract_caller_name("My name is Pedro Alvarez") == "Pedro Alvarez"
    assert extract_caller_name("Yes, please.", awaiting_name=True) is None


@pytest.mark.parametrize(
    "text",
    [
        "I'm calling to book",
        "I'm calling to Qa test and Ai receptionist.",
        "I'm looking for an appointment",
        "I'm just wondering",
        "Hey there. I'm calling to Qa test and Ai receptionist. I'm recording this call for my notes.",
    ],
)
def test_opening_non_names_are_not_inferred(text: str):
    assert extract_caller_name(text) is None
    assert extract_caller_name(text, awaiting_name=False) is None


def test_explicit_self_introductions_are_accepted():
    assert extract_caller_name("Hi, this is Maria") == "Maria"
    assert extract_caller_name("My name is Pedro") == "Pedro"
    assert extract_caller_name("this is Maria calling") == "Maria"


def test_name_answer_overrides_and_title_cases_short_reply():
    assert extract_caller_name("Qa test.", awaiting_name=True) in {"QA Test", "Qa Test"}
    session = {"caller_name": "Calling To", "awaiting_caller_name": True}
    answered = extract_caller_name("Qa test.", awaiting_name=True)
    assert answered
    session["caller_name"] = answered
    assert session["caller_name"] != "Calling To"
    assert "Calling" not in session["caller_name"]


def test_booking_args_store_caller_name_on_summary_and_notes():
    args = apply_caller_name_to_booking_args({"summary": "Appointment"}, "Pedro")
    assert args["summary"] == "Appointment – Pedro"
    assert "Pedro" in args["notes"]


def test_name_required_template_asks_for_name():
    out = template_from_tool_result(
        "create_appointment",
        json.dumps({"success": False, "error": "name_required"}),
        requested_date=None,
        requested_time=None,
        voice_session={},
    )
    assert out == "Can I have your name for the appointment?"


@pytest.mark.asyncio
async def test_tool_dispatch_asks_for_name_before_booking(monkeypatch):
    async def fake_tts(*_a, **_k):
        return None

    async def fake_call(*_a, **_k):
        raise AssertionError("must not book before the caller name is known")

    monkeypatch.setattr(tool_dispatch, "generate_and_send_tts", fake_tts)
    monkeypatch.setattr(tool_dispatch, "call_calendar_tool", fake_call)

    session: dict = {}
    tool_exec = tool_dispatch.make_calendar_tool_exec(
        config={
            "voice_server_base_url": "https://example.com",
            "voice_server_api_key": "k",
            "receptionist_id": "rec-1",
            "voice_session": session,
        },
        on_audio=lambda _: None,
        on_error=None,
        tts_failure_logged=[False],
        offered_slots_state={"exact_slots": [NYD_NOON], "suggested_slots": []},
    )
    # Holiday is mentioned first when it was not already spoken.
    first = json.loads(
        await tool_exec(
            "create_appointment",
            {"start_time": NYD_NOON, "duration_minutes": 30, "summary": "Appointment"},
        )
    )
    assert first["error"] == "holiday_confirm_required"
    session["holiday_confirmed"] = True
    session["holiday_mentioned"] = True
    second = json.loads(
        await tool_exec(
            "create_appointment",
            {"start_time": NYD_NOON, "duration_minutes": 30, "summary": "Appointment"},
        )
    )
    assert second["error"] == "name_required"
    assert session.get("awaiting_caller_name") is True


@pytest.mark.asyncio
async def test_tool_dispatch_books_with_caller_name(monkeypatch):
    captured: dict = {}

    async def fake_tts(*_a, **_k):
        return None

    async def fake_call(_base, _key, _rec, name, args, **_k):
        captured["name"] = name
        captured["args"] = args
        return json.dumps({"success": True, "start": NYD_NOON, "start_time": NYD_NOON, "summary": args.get("summary")})

    monkeypatch.setattr(tool_dispatch, "generate_and_send_tts", fake_tts)
    monkeypatch.setattr(tool_dispatch, "call_calendar_tool", fake_call)

    session = {"caller_name": "Pedro", "holiday_confirmed": True, "holiday_mentioned": True}
    tool_exec = tool_dispatch.make_calendar_tool_exec(
        config={
            "voice_server_base_url": "https://example.com",
            "voice_server_api_key": "k",
            "receptionist_id": "rec-1",
            "voice_session": session,
        },
        on_audio=lambda _: None,
        on_error=None,
        tts_failure_logged=[False],
        offered_slots_state={},
    )
    result = json.loads(
        await tool_exec(
            "create_appointment",
            {"start_time": NYD_NOON, "duration_minutes": 30, "summary": "Appointment"},
        )
    )
    assert result["success"] is True
    assert captured["args"]["summary"] == "Appointment – Pedro"
    assert "Pedro" in (captured["args"].get("notes") or "")
    assert session.get("booking_completed") is True
    assert session.get("booked_start") == NYD_NOON


def test_final_confirmation_recaps_name_weekday_date_and_time():
    payload = json.dumps({"success": True, "start": NYD_NOON})
    out = template_from_tool_result(
        "create_appointment",
        payload,
        requested_date="three days from now",
        requested_time=None,
        voice_session={"caller_name": "Pedro"},
    )
    assert out == "You're all set, Pedro — Friday, January 1st at 12 PM."


def test_confirmation_sms_line_is_short_and_only_when_attempted():
    assert truth_aware_sms_line({"sms": {}}) == ""
    line = truth_aware_sms_line({"sms": {"attempted": True, "api_accepted": True}})
    assert line == "I'll text you a confirmation."
    recap = booking_confirmation_reply(start=NYD_NOON, caller_name="Pedro", sms_line=line)
    assert recap == "You're all set, Pedro — Friday, January 1st at 12 PM. I'll text you a confirmation."
    assert "messaging delivery" not in recap.lower()


@pytest.mark.parametrize(
    "text",
    ["noon", "Do you have noon?", "Do you have a new?", "a new", "know n", "We have twelve Pm"],
)
def test_noon_and_stt_mishearings_map_to_12_pm(text: str):
    slot_context = "new" in text.lower() or "know" in text.lower()
    hint = extract_time_hint(text, slot_context=True if slot_context or "noon" in text.lower() else False)
    if "twelve" in text.lower():
        assert hint == "12 pm"
    else:
        assert hint == "12 pm"


def test_midnight_maps_sensibly():
    assert extract_time_hint("midnight") == "12 am"
    assert extract_time_hint("do you have midnight?") == "12 am"


def test_noon_mishearing_checks_prior_day_instead_of_generic_clarify():
    result = resolve_deterministic_turn(
        "Do you have a new?",
        offered_slots_state={
            "exact_slots": [NYD_8AM, NYD_9AM, NYD_10AM, NYD_NOON],
            "suggested_slots": [NYD_8AM, NYD_9AM, NYD_10AM],
            "last_date_text": "Friday, January 1st",
        },
        use_calendar=True,
        slot_pre_attempted=False,
        last_slot_resolution=None,
    )
    assert result.handled is True
    assert result.tool_name == "check_availability"
    assert "12 pm" in (result.tool_args.get("date_text") or "")
    assert "clarify" not in (result.reply or "").lower()


def test_ambiguous_noon_guess_when_noon_slot_is_offered():
    result = resolve_deterministic_turn(
        "a new",
        offered_slots_state={
            "exact_slots": [NYD_NOON],
            "suggested_slots": [NYD_NOON],
            "last_date_text": "Friday, January 1st",
        },
        use_calendar=True,
        slot_pre_attempted=False,
        last_slot_resolution=None,
    )
    # Bare "a new" in slot context is treated as 12 PM and reuses the prior day.
    assert result.handled is True
    assert result.requested_time == "12 pm" or (result.reply or "") == "Did you mean noon, 12 PM?"


def test_slot_selection_matches_noon_mishearing_to_offered_noon():
    state = {"exact_slots": [NYD_8AM, NYD_NOON], "suggested_slots": []}
    resolved = resolve_slot_selection("a new", state)
    assert resolved.ok is True
    assert resolved.slot_iso == NYD_NOON


def test_spoken_weekday_date_helper():
    assert spoken_weekday_date(NYD_NOON) == "Friday, January 1st"


@pytest.mark.asyncio
async def test_farewell_hangup_waits_for_playback(monkeypatch):
    from config import settings
    from telnyx import call_control
    from voice import call_lifecycle, pipeline
    from voice_presets import ResolvedTtsVoice

    hangups: list[tuple[str, float]] = []
    spoken: list[str] = []
    call_id = "call-farewell-playback-wait"
    captured: dict = {}
    fake_receive = asyncio.create_task(asyncio.sleep(60))

    class _FakeDeepgramWs:
        async def send(self, _chunk):
            return None

        async def close(self):
            return None

    async def fake_create_deepgram_live(**kwargs):
        captured["on_message"] = kwargs["on_message"]
        return _FakeDeepgramWs(), fake_receive

    async def fake_startup(*_a, **_k):
        return None

    async def fake_tts(text: str, config, *_a, **_k):
        spoken.append(text)
        config["last_tts_playback_seconds"] = 0.4

    async def fake_persist(*_a, **_k):
        return None

    async def fake_hangup(call_control_id: str, *, reason: str = "") -> bool:
        hangups.append((reason, asyncio.get_event_loop().time()))
        return True

    monkeypatch.setattr(pipeline, "create_deepgram_live", fake_create_deepgram_live)
    monkeypatch.setattr(pipeline, "_send_startup_audio", fake_startup)
    monkeypatch.setattr(pipeline, "generate_and_send_tts", fake_tts)
    monkeypatch.setattr(pipeline, "persist_call_log_transcript", fake_persist)
    monkeypatch.setattr(call_control, "hangup_call", fake_hangup)
    monkeypatch.setattr(call_lifecycle, "hangup_call", fake_hangup)
    monkeypatch.setattr(settings, "tts_warm_common_phrases", False)
    monkeypatch.setattr(settings, "voice_debounce_ms", 40)
    monkeypatch.setattr(settings, "voice_debounce_fallback_ms", 40)

    call_lifecycle.reset_call_lifecycle_for_tests()
    pipeline.clear_startup_audio_played(call_id)
    config = {
        "deepgram_api_key": "dg",
        "grok_api_key": "grok",
        "system_prompt": "sys",
        "greeting": "Hello",
        "assistant_identity": "Alex",
        "call_control_id": call_id,
        "resolved_tts_voice": ResolvedTtsVoice(
            google_language_code="en-US",
            google_voice_name="en-US-Neural2-C",
            model_id=None,
        ),
    }
    _send, stop = await pipeline.run_voice_pipeline(config, on_audio=lambda _chunk: None)
    t0 = asyncio.get_event_loop().time()
    await captured["on_message"](
        {
            "type": "Results",
            "is_final": True,
            "speech_final": True,
            "channel": {"alternatives": [{"transcript": "Thank you. Bye.", "confidence": 0.96}]},
        }
    )
    await asyncio.sleep(0.15)
    assert hangups == []
    await asyncio.sleep(0.8)
    assert hangups and hangups[0][0] == "farewell"
    assert hangups[0][1] - t0 >= 0.4
    await stop()
    fake_receive.cancel()
    pipeline.clear_startup_audio_played(call_id)
    call_lifecycle.reset_call_lifecycle_for_tests()
