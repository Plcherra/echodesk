"""Persist assembled call transcripts onto call_logs at hangup."""

from __future__ import annotations

from typing import Any

import pytest

from voice.pipeline import persist_call_log_transcript


class _FakeQuery:
    def __init__(self, store: dict[str, Any]) -> None:
        self.store = store

    def update(self, payload: dict[str, Any]):
        self.store["payload"] = payload
        return self

    def eq(self, column: str, value: str):
        self.store["eq"] = (column, value)
        return self

    def execute(self):
        self.store["executed"] = True
        return self


class _FakeSupabase:
    def __init__(self, store: dict[str, Any]) -> None:
        self.store = store

    def table(self, name: str):
        self.store["table"] = name
        return _FakeQuery(self.store)


@pytest.mark.asyncio
async def test_persist_call_log_transcript_writes_call_logs(monkeypatch):
    store: dict[str, Any] = {}
    monkeypatch.setattr(
        "voice.pipeline.create_service_role_client",
        lambda: _FakeSupabase(store),
    )

    await persist_call_log_transcript(
        "v3:call-1",
        "Caller: Hello\nAlex: Hi. How can I help?",
    )

    assert store["table"] == "call_logs"
    assert store["payload"] == {"transcript": "Caller: Hello\nAlex: Hi. How can I help?"}
    assert store["eq"] == ("call_control_id", "v3:call-1")
    assert store["executed"] is True


@pytest.mark.asyncio
async def test_persist_call_log_transcript_skips_empty_values(monkeypatch):
    called = {"n": 0}

    def _boom():
        called["n"] += 1
        raise AssertionError("supabase should not be called")

    monkeypatch.setattr("voice.pipeline.create_service_role_client", _boom)

    await persist_call_log_transcript("", "Caller: Hello")
    await persist_call_log_transcript("v3:call-1", "  ")
    assert called["n"] == 0
