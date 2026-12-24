"""Regressions from live inbound QA Script 2 (qualified booking, stream reset, wrong date)."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest

from calendar_api import calendar_handler
from config import settings
from voice import pipeline
from voice.deepgram_client import (
    DEEPGRAM_KEEPALIVE_INTERVAL_SEC,
    DEEPGRAM_KEEPALIVE_MESSAGE,
    create_deepgram_live,
)
from voice.deterministic_turns import resolve_deterministic_turn
from voice.intent_router import resolve_calendar_fast_path
from voice.slot_selection import (
    resolve_slot_selection,
    slot_matches_spoken_date,
    utterance_blocks_immediate_booking,
)
from voice_presets import ResolvedTtsVoice


QUALIFIED_CONFIRM = (
    "Yeah. I'd like to. But I noticed you didn't list your hours or your prices anywhere. "
    "How much do you charge and what's your street address?"
)
RESCHEDULE_WITH_QUESTIONS = (
    "Forget Monday. Move it to Tuesday, December twenty ninth at two Pm instead. "
    "Also, do you take walk ins or give refunds?"
)
MONDAY_11 = "2026-12-28T11:00:00-05:00"
MONDAY_2PM = "2026-12-28T14:00:00-05:00"


def test_qualified_yeah_but_questions_do_not_count_as_slot_confirmation():
    state = {"exact_slots": [MONDAY_11], "suggested_slots": [], "last_date_text": "Monday December 28"}

    assert utterance_blocks_immediate_booking(QUALIFIED_CONFIRM) is True
    resolved = resolve_slot_selection(QUALIFIED_CONFIRM, state)
    assert resolved.ok is False

    decision = resolve_calendar_fast_path(
        QUALIFIED_CONFIRM,
        state,
        slot_pre_attempted=False,
        last_slot_resolution=None,
    )
    assert decision.fast_tool_name is None
    assert decision.slot_fast is False

    clean = resolve_slot_selection("Yeah, that works.", state)
    assert clean.ok is True
    assert clean.source == "single_slot_affirm"
    assert clean.slot_iso == MONDAY_11


def test_clean_single_slot_affirm_still_books_without_llm():
    result = resolve_deterministic_turn(
        "Yes, please.",
        offered_slots_state={"exact_slots": [MONDAY_11], "suggested_slots": []},
        use_calendar=True,
        slot_pre_attempted=True,
        last_slot_resolution=resolve_slot_selection(
            "Yes, please.",
            {"exact_slots": [MONDAY_11], "suggested_slots": []},
        ),
    )
    assert result.tool_name == "create_appointment"
    assert result.tool_args["start_time"] == MONDAY_11


def test_tuesday_reschedule_does_not_book_monday_two_pm():
    state = {
        "exact_slots": [
            "2026-12-28T11:30:00-05:00",
            MONDAY_2PM,
            "2026-12-28T15:00:00-05:00",
        ],
        "suggested_slots": [],
        "last_date_text": "Monday December 28",
    }

    assert slot_matches_spoken_date(RESCHEDULE_WITH_QUESTIONS, MONDAY_2PM) is False
    resolved = resolve_slot_selection(RESCHEDULE_WITH_QUESTIONS, state)
    assert resolved.ok is False
    assert resolved.slot_iso is None

    decision = resolve_calendar_fast_path(
        RESCHEDULE_WITH_QUESTIONS,
        state,
        slot_pre_attempted=False,
        last_slot_resolution=None,
    )
    assert decision.fast_tool_name is None
    assert decision.fast_tool_args.get("start_time") != MONDAY_2PM


def test_same_day_two_pm_still_matches_offered_monday_slot():
    state = {"exact_slots": [MONDAY_2PM], "suggested_slots": []}
    resolved = resolve_slot_selection("Monday at 2 pm", state)
    assert resolved.ok is True
    assert resolved.slot_iso == MONDAY_2PM


@pytest.mark.asyncio
async def test_deepgram_sends_keepalive_text_while_idle(monkeypatch):
    sent: list[Any] = []

    class _FakeWs:
        def __init__(self) -> None:
            self._closed = asyncio.Event()

        async def send(self, payload):
            sent.append(payload)

        def __aiter__(self):
            return self

        async def __anext__(self):
            await self._closed.wait()
            raise StopAsyncIteration

        async def close(self):
            self._closed.set()

    fake_ws = _FakeWs()

    async def fake_connect(*_args, **_kwargs):
        return fake_ws

    monkeypatch.setattr("voice.deepgram_client.websockets.connect", fake_connect)
    monkeypatch.setattr("voice.deepgram_client.DEEPGRAM_KEEPALIVE_INTERVAL_SEC", 0.05)

    ws, task = await create_deepgram_live(api_key="dg")
    await asyncio.sleep(0.12)
    keepalive_task = getattr(ws, "_echodesk_keepalive_task", None)
    if keepalive_task:
        keepalive_task.cancel()
    task.cancel()
    await fake_ws.close()

    assert DEEPGRAM_KEEPALIVE_MESSAGE in sent
    assert DEEPGRAM_KEEPALIVE_INTERVAL_SEC == 5.0


@pytest.mark.asyncio
async def test_calendar_handler_does_not_block_event_loop(monkeypatch):
    def slow_sync(_body: dict) -> dict:
        time.sleep(0.2)
        return {"success": True}

    monkeypatch.setattr(calendar_handler, "handle_calendar_request_sync", slow_sync)

    ticks = {"n": 0}

    async def ticker() -> None:
        while ticks["n"] < 3:
            ticks["n"] += 1
            await asyncio.sleep(0.04)

    tick_task = asyncio.create_task(ticker())
    result = await calendar_handler.handle_calendar_request({"action": "check_availability"})
    await tick_task

    assert result["success"] is True
    assert ticks["n"] >= 3


@pytest.mark.asyncio
async def test_stream_reconnect_does_not_replay_startup_greeting(monkeypatch):
    spoken: list[str] = []
    fake_ws_holder: dict[str, Any] = {}

    class _FakeDeepgramWs:
        async def send(self, _chunk):
            return None

        async def close(self):
            return None

    receive_task = asyncio.create_task(asyncio.sleep(60))

    async def fake_create_deepgram_live(**_kwargs):
        fake_ws_holder["ws"] = _FakeDeepgramWs()
        return fake_ws_holder["ws"], receive_task

    async def fake_tts(text: str, *_args, **_kwargs):
        spoken.append(text)

    async def fake_persist(*_args, **_kwargs):
        return None

    monkeypatch.setattr(pipeline, "create_deepgram_live", fake_create_deepgram_live)
    monkeypatch.setattr(pipeline, "generate_and_send_tts", fake_tts)
    monkeypatch.setattr(pipeline, "persist_call_log_transcript", fake_persist)
    monkeypatch.setattr(settings, "tts_warm_common_phrases", False)
    monkeypatch.setattr(settings, "voice_combine_consent_and_greeting", True)

    call_id = "call-script2-reconnect"
    pipeline.clear_startup_audio_played(call_id)
    config = {
        "deepgram_api_key": "dg",
        "grok_api_key": "grok",
        "system_prompt": "sys",
        "greeting": "Hello, thanks for calling. How can I help you today?",
        "consent_phrase": "This call may be recorded for quality and training purposes.",
        "assistant_identity": "Alex",
        "call_control_id": call_id,
        "on_consent_played": lambda: None,
        "resolved_tts_voice": ResolvedTtsVoice(
            google_language_code="en-US",
            google_voice_name="en-US-Neural2-A",
            model_id=None,
        ),
    }

    _send1, stop1 = await pipeline.run_voice_pipeline(config, on_audio=lambda _chunk: None)
    first_startup = list(spoken)
    await stop1()

    spoken.clear()
    _send2, stop2 = await pipeline.run_voice_pipeline(config, on_audio=lambda _chunk: None)
    await stop2()
    receive_task.cancel()
    pipeline.clear_startup_audio_played(call_id)

    assert first_startup, "first connection should play consent + greeting"
    assert spoken == []
    assert pipeline.startup_audio_already_played(call_id) is False
