"""Turn-dispatch and transcript persistence regressions for the live voice pipeline."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from config import settings
from voice import pipeline
from voice_presets import ResolvedTtsVoice


TURN2_TRANSCRIPT = (
    "Monday, December twenty eighth, twenty twenty six. Could you check if that one's open?"
)


class _FakeDeepgramWs:
    def __init__(self) -> None:
        self.closed = False

    async def send(self, _chunk: bytes) -> None:
        return None

    async def close(self) -> None:
        self.closed = True


def _pipeline_config(**overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "deepgram_api_key": "dg",
        "grok_api_key": "grok",
        "system_prompt": "sys",
        "greeting": "Hello, thanks for calling.",
        "assistant_identity": "Alex",
        "call_control_id": "call-qa-1",
        "resolved_tts_voice": ResolvedTtsVoice(
            google_language_code="en-US",
            google_voice_name="en-US-Neural2-C",
            model_id=None,
        ),
    }
    config.update(overrides)
    return config


async def _start_pipeline(monkeypatch, *, debounce_ms: int = 80):
    captured: dict[str, Any] = {}
    spoken: list[str] = []
    fake_ws = _FakeDeepgramWs()
    receive_task = asyncio.create_task(asyncio.sleep(60))

    async def fake_create_deepgram_live(**kwargs):
        captured["on_message"] = kwargs["on_message"]
        return fake_ws, receive_task

    async def fake_startup(*_args, **_kwargs):
        return None

    async def fake_tts(text: str, *_args, **_kwargs):
        spoken.append(text)

    async def fake_chat(*_args, **_kwargs):
        spoken.append("llm-reply")
        return "Let me check that day."

    async def fake_persist(*_args, **_kwargs):
        return None

    monkeypatch.setattr(pipeline, "create_deepgram_live", fake_create_deepgram_live)
    monkeypatch.setattr(pipeline, "_send_startup_audio", fake_startup)
    monkeypatch.setattr(pipeline, "generate_and_send_tts", fake_tts)
    monkeypatch.setattr(pipeline, "chat", fake_chat)
    monkeypatch.setattr(pipeline, "persist_call_log_transcript", fake_persist)
    monkeypatch.setattr(settings, "tts_warm_common_phrases", False)
    monkeypatch.setattr(settings, "voice_debounce_ms", debounce_ms)
    monkeypatch.setattr(settings, "voice_debounce_fallback_ms", debounce_ms)

    _send_audio, stop = await pipeline.run_voice_pipeline(
        _pipeline_config(),
        on_audio=lambda _chunk: None,
    )
    return captured["on_message"], stop, spoken, receive_task


def _final_result(transcript: str) -> dict[str, Any]:
    return {
        "type": "Results",
        "is_final": True,
        "speech_final": True,
        "channel": {"alternatives": [{"transcript": transcript, "confidence": 0.96}]},
    }


@pytest.mark.asyncio
async def test_speech_final_then_utterance_end_dispatches_debounce_turn_once(monkeypatch):
    on_message, stop, spoken, receive_task = await _start_pipeline(monkeypatch, debounce_ms=80)

    await on_message(_final_result(TURN2_TRANSCRIPT))
    await on_message({"type": "UtteranceEnd", "last_word_end": 1.25})
    # voice_debounce_ms is clamped to a 300ms minimum.
    await asyncio.sleep(0.5)

    assert spoken.count("Let me check that day.") == 1

    await stop()
    receive_task.cancel()


@pytest.mark.asyncio
async def test_clear_intent_speech_final_then_utterance_end_does_not_double_dispatch(monkeypatch):
    on_message, stop, spoken, receive_task = await _start_pipeline(monkeypatch, debounce_ms=80)

    await on_message(_final_result("Do you have tomorrow morning available?"))
    await on_message({"type": "UtteranceEnd", "last_word_end": 1.1})
    await asyncio.sleep(0.05)

    assert spoken.count("Let me check that day.") == 1

    await stop()
    receive_task.cancel()


@pytest.mark.asyncio
async def test_pipeline_stop_persists_transcript_after_spoken_turns(monkeypatch):
    saved: dict[str, Any] = {}

    async def fake_persist(call_control_id: str, transcript: str) -> None:
        saved["call_control_id"] = call_control_id
        saved["transcript"] = transcript

    on_message, stop, spoken, receive_task = await _start_pipeline(monkeypatch, debounce_ms=40)
    monkeypatch.setattr(pipeline, "persist_call_log_transcript", fake_persist)

    await on_message(_final_result("Do you have tomorrow morning available?"))
    await asyncio.sleep(0.05)
    await stop()
    receive_task.cancel()

    assert saved["call_control_id"] == "call-qa-1"
    transcript = saved["transcript"]
    assert "Alex: Hello, thanks for calling." in transcript
    assert "Caller: Do you have tomorrow morning available?" in transcript
    assert spoken  # assistant reply was produced before hangup
