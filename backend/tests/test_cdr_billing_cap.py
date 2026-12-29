"""CDR billing must cap a stuck Telnyx leg at the configured max call duration."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from config import settings
from telnyx import cdr_webhook


class _FakeTable:
    def __init__(self, name: str, state: dict):
        self._name = name
        self._state = state

    def insert(self, row: dict):
        self._state.setdefault("inserts", []).append((self._name, dict(row)))
        return self

    def update(self, row: dict):
        self._state.setdefault("updates", []).append((self._name, dict(row)))
        return self

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def limit(self, *_args, **_kwargs):
        return self

    def execute(self):
        if self._name == "call_logs":
            return SimpleNamespace(
                data=[
                    {
                        "id": "cl-1",
                        "started_at": "2026-12-23T12:00:00+00:00",
                        "answered_at": "2026-12-23T12:00:03+00:00",
                        "recording_consent_played": False,
                    }
                ]
            )
        if self._state.get("inserts"):
            last_table, last_row = self._state["inserts"][-1]
            if last_table == self._name:
                row = dict(last_row)
                row.setdefault("id", f"{self._name}-1")
                return SimpleNamespace(data=[row])
        return SimpleNamespace(data=[])


class _FakeSupabase:
    def __init__(self, state: dict):
        self._state = state

    def table(self, name: str):
        return _FakeTable(name, self._state)

    def rpc(self, name: str, params: dict):
        self._state.setdefault("rpcs", []).append((name, params))
        return self

    def execute(self):
        return SimpleNamespace(data=[])


@pytest.mark.asyncio
async def test_cdr_caps_billable_seconds_at_max_call_duration(monkeypatch, caplog):
    state: dict = {}
    monkeypatch.setattr(settings, "voice_max_call_duration_seconds", 1800)
    monkeypatch.setattr(cdr_webhook, "create_service_role_client", lambda: _FakeSupabase(state))
    monkeypatch.setattr(
        cdr_webhook,
        "get_receptionist_by_did_or_match",
        lambda *_args, **_kwargs: ({"id": "rec-1", "user_id": "user-1"}, "+1555", "+1666"),
    )
    monkeypatch.setattr(cdr_webhook, "extract_call_control_id", lambda *_args, **_kwargs: "call-stuck-1")
    monkeypatch.setattr(
        cdr_webhook,
        "extract_call_party_numbers",
        lambda *_args, **_kwargs: {
            "from_number": "+1666",
            "to_number": "+1555",
            "direction": "inbound",
            "our_did": "+1555",
            "caller_number": "+1666",
            "raw_direction": "incoming",
        },
    )
    monkeypatch.setattr(cdr_webhook, "get_active_subscription", lambda *_a, **_k: None)
    monkeypatch.setattr(cdr_webhook, "append_usage_ledger", lambda *_a, **_k: None)

    payload = {
        "data": {
            "event_type": "call.hangup",
            "payload": {
                "call_control_id": "call-stuck-1",
                "duration_millis": 14_399_000,
                "start_time": "2026-12-23T12:00:00+00:00",
                "end_time": "2026-12-23T16:00:00+00:00",
            },
        }
    }
    with caplog.at_level("WARNING"):
        out = await cdr_webhook.handle_cdr_webhook(
            raw_body=json.dumps(payload).encode("utf-8"),
            headers={},
        )

    assert out["received"] is True
    usage_rows = [row for table, row in state.get("inserts", []) if table == "call_usage"]
    assert usage_rows, "call_usage insert missing"
    assert usage_rows[0]["billed_minutes"] == pytest.approx(30.0)
    billing_rows = [row for table, row in state.get("inserts", []) if table == "billing_calls"]
    assert billing_rows
    assert billing_rows[0]["billable_seconds"] == 1800
    assert billing_rows[0]["billable_minutes"] == pytest.approx(30.0)
    rpcs = state.get("rpcs") or []
    assert rpcs
    assert rpcs[0][0] == "increment_user_plan_usage"
    assert rpcs[0][1]["p_minutes"] == pytest.approx(30.0)
    assert any("CDR billing cap applied" in rec.message for rec in caplog.records)
