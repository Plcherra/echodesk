from __future__ import annotations

from types import SimpleNamespace

import pytest

from api.mobile import dashboard


class _FakeQuery:
    def __init__(self, table: str, state: dict):
        self._table = table
        self._state = state

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def in_(self, *_args, **_kwargs):
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args, **_kwargs):
        return self

    def execute(self):
        if self._table == "receptionists":
            return SimpleNamespace(data=self._state.get("receptionists", [{"id": "rec-1"}]))
        if self._table == "user_plans":
            return SimpleNamespace(data=self._state.get("user_plans", []))
        if self._table == "call_logs":
            return SimpleNamespace(data=[])
        if self._table in {"users", "subscriptions"}:
            return SimpleNamespace(data=[])
        return SimpleNamespace(data=[])


class _FakeSupabase:
    def __init__(self, state: dict):
        self._state = state

    def table(self, name: str):
        return _FakeQuery(name, self._state)

    def rpc(self, *_args, **_kwargs):
        return SimpleNamespace(
            execute=lambda: SimpleNamespace(data={"total_calls": 4, "total_seconds": 15240})
        )


@pytest.mark.asyncio
async def test_dashboard_summary_returns_zero_usage_after_user_plans_reset(monkeypatch):
    state = {
        "user_plans": [
            {
                "used_inbound_minutes": 0,
                "used_outbound_minutes": 0,
                "allocated_inbound_minutes": 600,
                "allocated_outbound_minutes": 150,
            }
        ]
    }
    monkeypatch.setattr(dashboard, "_require_auth", lambda _req: ({"id": "user-1"}, _FakeSupabase(state)))

    out = await dashboard.dashboard_summary(SimpleNamespace())

    assert out["usage_minutes_realtime"] == 0
    assert out["usage_source"] == "user_plans"
    assert out["allocated_minutes"] == 750
    assert out["total_minutes"] == 254.0


@pytest.mark.asyncio
async def test_dashboard_summary_returns_used_minutes_from_user_plans(monkeypatch):
    state = {
        "user_plans": [
            {
                "used_inbound_minutes": 10.5,
                "used_outbound_minutes": 2,
                "allocated_inbound_minutes": 200,
                "allocated_outbound_minutes": 50,
            }
        ]
    }
    monkeypatch.setattr(dashboard, "_require_auth", lambda _req: ({"id": "user-1"}, _FakeSupabase(state)))

    out = await dashboard.dashboard_summary(SimpleNamespace())

    assert out["usage_minutes_realtime"] == 12.5
    assert out["usage_source"] == "user_plans"
    assert out["allocated_minutes"] == 250


@pytest.mark.asyncio
async def test_dashboard_summary_without_user_plans_is_not_authoritative(monkeypatch):
    monkeypatch.setattr(
        dashboard,
        "_require_auth",
        lambda _req: ({"id": "user-1"}, _FakeSupabase({"user_plans": []})),
    )

    out = await dashboard.dashboard_summary(SimpleNamespace())

    assert out["usage_minutes_realtime"] is None
    assert out["usage_source"] is None
    assert out["allocated_minutes"] is None


@pytest.mark.asyncio
async def test_dashboard_summary_includes_user_plans_usage_with_no_receptionists(monkeypatch):
    state = {
        "receptionists": [],
        "user_plans": [
            {
                "used_inbound_minutes": 0,
                "used_outbound_minutes": 0,
                "allocated_inbound_minutes": 600,
                "allocated_outbound_minutes": 150,
            }
        ],
    }
    monkeypatch.setattr(dashboard, "_require_auth", lambda _req: ({"id": "user-1"}, _FakeSupabase(state)))

    out = await dashboard.dashboard_summary(SimpleNamespace())

    assert out["total_calls"] == 0
    assert out["usage_minutes_realtime"] == 0
    assert out["usage_source"] == "user_plans"
    assert out["allocated_minutes"] == 750
