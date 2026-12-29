"""Hangup, silence timeout, max-duration watchdog, and reconnect guards."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from config import settings
from telnyx import call_control
from voice import call_lifecycle, handler, pipeline
from voice_presets import ResolvedTtsVoice


class _FakeDeepgramWs:
    def __init__(self) -> None:
        self.closed = False

    async def send(self, _chunk: bytes) -> None:
        return None

    async def close(self) -> None:
        self.closed = True


class _FakeWebSocket:
    def __init__(self, query: str) -> None:
        self.scope = {"query_string": query.encode("utf-8")}
        self.client_state = SimpleNamespace(name="CONNECTED")
        self.closed = False
        self.close_reason = None

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed = True
        self.close_reason = reason
        self.client_state.name = "DISCONNECTED"

    async def send_text(self, _data: str) -> None:
        return None

    async def receive(self) -> dict:
        await asyncio.sleep(60)
        return {"type": "websocket.disconnect"}


def _pipeline_config(call_id: str, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "deepgram_api_key": "dg",
        "grok_api_key": "grok",
        "system_prompt": "sys",
        "greeting": "Hello, thanks for calling.",
        "assistant_identity": "Alex",
        "call_control_id": call_id,
        "resolved_tts_voice": ResolvedTtsVoice(
            google_language_code="en-US",
            google_voice_name="en-US-Neural2-C",
            model_id=None,
        ),
    }
    config.update(overrides)
    return config


@pytest.fixture(autouse=True)
def _reset_lifecycle():
    call_lifecycle.reset_call_lifecycle_for_tests()
    yield
    call_lifecycle.reset_call_lifecycle_for_tests()


async def _start_pipeline(monkeypatch, call_id: str, hangups: list[tuple[str, str]]):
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
        return "You're booked. Have a great day. Goodbye."

    async def fake_persist(*_args, **_kwargs):
        return None

    async def fake_hangup(call_control_id: str, *, reason: str = "") -> bool:
        hangups.append((call_control_id, reason))
        return True

    monkeypatch.setattr(pipeline, "create_deepgram_live", fake_create_deepgram_live)
    monkeypatch.setattr(pipeline, "_send_startup_audio", fake_startup)
    monkeypatch.setattr(pipeline, "generate_and_send_tts", fake_tts)
    monkeypatch.setattr(pipeline, "chat", fake_chat)
    monkeypatch.setattr(pipeline, "persist_call_log_transcript", fake_persist)
    monkeypatch.setattr(call_control, "hangup_call", fake_hangup)
    monkeypatch.setattr(call_lifecycle, "hangup_call", fake_hangup)
    monkeypatch.setattr(settings, "tts_warm_common_phrases", False)
    monkeypatch.setattr(settings, "voice_debounce_ms", 40)
    monkeypatch.setattr(settings, "voice_debounce_fallback_ms", 40)
    monkeypatch.setattr(settings, "voice_max_call_duration_seconds", 1800)

    pipeline.clear_startup_audio_played(call_id)
    _send_audio, stop = await pipeline.run_voice_pipeline(
        _pipeline_config(call_id),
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
async def test_farewell_plays_goodbye_then_hangs_up_once(monkeypatch):
    hangups: list[tuple[str, str]] = []
    call_id = "call-farewell-hangup"
    on_message, stop, spoken, receive_task = await _start_pipeline(monkeypatch, call_id, hangups)

    await on_message(_final_result("Thank you. Have a great night."))
    await asyncio.sleep(0.1)

    assert any("Have a great night" in line or "Goodbye" in line for line in spoken)
    assert hangups == [(call_id, "farewell")]
    assert call_lifecycle.conversation_already_ended(call_id) is True

    await stop()
    receive_task.cancel()
    pipeline.clear_startup_audio_played(call_id)


@pytest.mark.asyncio
async def test_silence_timeout_prompts_then_hangs_up(monkeypatch):
    hangups: list[tuple[str, str]] = []
    call_id = "call-silence-hangup"
    monkeypatch.setattr(settings, "voice_silence_prompt_seconds", 0.3)
    monkeypatch.setattr(settings, "voice_silence_hangup_seconds", 0.8)
    on_message, stop, spoken, receive_task = await _start_pipeline(monkeypatch, call_id, hangups)

    await asyncio.sleep(1.2)

    assert "Are you still there?" in spoken
    assert any("hang up now" in line.lower() or "goodbye" in line.lower() for line in spoken)
    prompt_at = spoken.index("Are you still there?")
    goodbye_at = next(i for i, line in enumerate(spoken) if "hang up now" in line.lower())
    assert prompt_at < goodbye_at
    assert hangups == [(call_id, "silence_timeout")]

    await stop()
    receive_task.cancel()
    pipeline.clear_startup_audio_played(call_id)


@pytest.mark.asyncio
async def test_max_duration_watchdog_hangs_up_without_websocket(monkeypatch):
    hangups: list[tuple[str, str]] = []

    async def fake_hangup(call_control_id: str, *, reason: str = "") -> bool:
        hangups.append((call_control_id, reason))
        return True

    monkeypatch.setattr(call_lifecycle, "hangup_call", fake_hangup)
    monkeypatch.setattr(settings, "voice_max_call_duration_seconds", 1)
    call_id = "call-max-duration"
    call_lifecycle.start_max_duration_watchdog(call_id)
    await asyncio.sleep(1.3)

    assert hangups == [(call_id, "max_duration_watchdog")]
    assert call_lifecycle.hangup_already_requested(call_id) is True


@pytest.mark.asyncio
async def test_reconnect_after_farewell_skips_greeting_and_reissues_hangup(monkeypatch):
    hangups: list[tuple[str, str]] = []
    pipeline_starts = {"n": 0}

    async def fake_hangup(call_control_id: str, *, reason: str = "") -> bool:
        hangups.append((call_control_id, reason))
        return True

    async def fake_pipeline(*_args, **_kwargs):
        pipeline_starts["n"] += 1
        raise AssertionError("pipeline must not restart after farewell")

    class _FakeQuery:
        def select(self, *_a, **_k):
            return self

        def eq(self, *_a, **_k):
            return self

        def limit(self, *_a, **_k):
            return self

        def execute(self):
            return SimpleNamespace(data=[{"answered_at": "2026-12-23T12:00:00+00:00"}])

    class _FakeSB:
        def table(self, _name):
            return _FakeQuery()

    monkeypatch.setattr(handler, "create_service_role_client", lambda: _FakeSB())
    monkeypatch.setattr(handler, "run_voice_pipeline", fake_pipeline)
    monkeypatch.setattr(call_lifecycle, "hangup_call", fake_hangup)
    monkeypatch.setattr(handler, "start_max_duration_watchdog", lambda *_a, **_k: None)

    call_id = "call-reconnect-ended"
    call_lifecycle.mark_conversation_ended(call_id, reason="farewell")
    ws = _FakeWebSocket(f"call_sid={call_id}&receptionist_id=rec-1")
    await handler.handle_voice_stream_connection(ws)

    assert pipeline_starts["n"] == 0
    assert hangups == [(call_id, "reconnect_after_ended")]
    assert ws.closed is True


@pytest.mark.asyncio
async def test_hangup_call_treats_already_ended_as_success(monkeypatch):
    class _Resp:
        is_success = False
        status_code = 422
        text = '{"errors":[{"code":"90018","title":"Call has already ended"}]}'

        def json(self):
            return {"errors": [{"code": "90018", "title": "Call has already ended"}]}

    class _Client:
        def __init__(self, * _a, **_k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a):
            return False

        async def post(self, *_a, **_k):
            return _Resp()

    monkeypatch.setattr(call_control.httpx, "AsyncClient", _Client)
    monkeypatch.setattr(settings, "telnyx_api_key", "test-telnyx-key")
    assert await call_control.hangup_call("v3:already-ended", reason="farewell") is True
