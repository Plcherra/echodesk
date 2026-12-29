"""Per-call hangup state, reconnect guards, and max-duration watchdog.

State is in-process so a Telnyx media-stream reconnect can see that the
conversation already ended. The watchdog is started on call.answered and
does not depend on the WebSocket remaining connected.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any

from config import settings
from telnyx.call_control import hangup_call

logger = logging.getLogger(__name__)

_ENDED_REASONS_MAX = 4000

# call_control_id -> reason
_conversation_ended: dict[str, str] = {}
_hangup_requested: set[str] = set()
_watchdogs: dict[str, asyncio.Task] = {}
_answered_at_mono: dict[str, float] = {}


def max_call_duration_seconds() -> int:
    try:
        value = int(settings.voice_max_call_duration_seconds)
    except (TypeError, ValueError):
        value = 1800
    return max(1, value)


def conversation_already_ended(call_control_id: str | None) -> bool:
    cid = (call_control_id or "").strip()
    if not cid:
        return False
    return cid in _conversation_ended or cid in _hangup_requested


def hangup_already_requested(call_control_id: str | None) -> bool:
    cid = (call_control_id or "").strip()
    return bool(cid) and cid in _hangup_requested


def mark_conversation_ended(call_control_id: str | None, *, reason: str) -> None:
    cid = (call_control_id or "").strip()
    if not cid:
        return
    if cid not in _conversation_ended:
        _conversation_ended[cid] = reason or "ended"
        if len(_conversation_ended) > _ENDED_REASONS_MAX:
            oldest = next(iter(_conversation_ended))
            _conversation_ended.pop(oldest, None)
        logger.info("[voice] conversation ended call_control_id=%s reason=%s", cid, reason)


def mark_hangup_requested(call_control_id: str | None) -> None:
    cid = (call_control_id or "").strip()
    if cid:
        _hangup_requested.add(cid)
        if len(_hangup_requested) > _ENDED_REASONS_MAX:
            _hangup_requested.discard(next(iter(_hangup_requested)))


async def request_call_hangup(call_control_id: str | None, *, reason: str) -> bool:
    """Issue Call Control hangup. Re-issues on reconnect; Telnyx hangup is safe if already ended."""
    cid = (call_control_id or "").strip()
    if not cid:
        return False
    mark_hangup_requested(cid)
    mark_conversation_ended(cid, reason=reason)
    return await hangup_call(cid, reason=reason)


async def finish_conversation_and_hangup(call_control_id: str | None, *, reason: str) -> bool:
    cid = (call_control_id or "").strip()
    if not cid:
        return False
    mark_conversation_ended(cid, reason=reason)
    return await request_call_hangup(cid, reason=reason)


def _parse_answered_at(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
    else:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def remaining_max_duration_seconds(answered_at: Any | None = None, *, call_control_id: str | None = None) -> float:
    max_seconds = float(max_call_duration_seconds())
    cid = (call_control_id or "").strip()
    started_mono = _answered_at_mono.get(cid) if cid else None
    if started_mono is not None:
        elapsed = max(0.0, time.monotonic() - started_mono)
        return max(0.0, max_seconds - elapsed)
    parsed = _parse_answered_at(answered_at)
    if parsed is not None:
        elapsed = max(0.0, (datetime.now(timezone.utc) - parsed).total_seconds())
        return max(0.0, max_seconds - elapsed)
    return max_seconds


async def _watchdog_loop(call_control_id: str, delay_seconds: float) -> None:
    try:
        if delay_seconds > 0:
            await asyncio.sleep(delay_seconds)
        if hangup_already_requested(call_control_id) and conversation_already_ended(call_control_id):
            # Still re-issue hangup: the original request may have raced a reconnect.
            logger.warning(
                "[voice] max duration watchdog re-issuing hangup call_control_id=%s max_seconds=%s",
                call_control_id,
                max_call_duration_seconds(),
            )
        else:
            logger.warning(
                "[voice] max duration reached; hanging up call_control_id=%s max_seconds=%s",
                call_control_id,
                max_call_duration_seconds(),
            )
        await request_call_hangup(call_control_id, reason="max_duration_watchdog")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("[voice] max duration watchdog failed call_control_id=%s: %s", call_control_id, exc)


def start_max_duration_watchdog(
    call_control_id: str | None,
    *,
    answered_at: Any | None = None,
) -> None:
    """Start (or keep) a per-call hangup timer that survives stream disconnects."""
    cid = (call_control_id or "").strip()
    if not cid:
        return
    existing = _watchdogs.get(cid)
    if existing is not None and not existing.done():
        return
    if cid not in _answered_at_mono:
        parsed = _parse_answered_at(answered_at)
        if parsed is not None:
            elapsed = max(0.0, (datetime.now(timezone.utc) - parsed).total_seconds())
            _answered_at_mono[cid] = time.monotonic() - elapsed
        else:
            _answered_at_mono[cid] = time.monotonic()
    delay = remaining_max_duration_seconds(answered_at, call_control_id=cid)
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.warning("[voice] max duration watchdog skipped; no running loop call_control_id=%s", cid)
        return
    task = loop.create_task(_watchdog_loop(cid, delay), name=f"max-duration-{cid[:24]}")
    _watchdogs[cid] = task
    logger.info(
        "[voice] max duration watchdog started call_control_id=%s remaining_seconds=%.1f max_seconds=%s",
        cid,
        delay,
        max_call_duration_seconds(),
    )


def cancel_max_duration_watchdog(call_control_id: str | None) -> None:
    cid = (call_control_id or "").strip()
    if not cid:
        return
    task = _watchdogs.pop(cid, None)
    if task is not None and not task.done():
        task.cancel()
    _answered_at_mono.pop(cid, None)


def clear_call_lifecycle(call_control_id: str | None) -> None:
    """Drop in-memory state after Telnyx reports the leg hung up."""
    cid = (call_control_id or "").strip()
    if not cid:
        return
    cancel_max_duration_watchdog(cid)
    _conversation_ended.pop(cid, None)
    _hangup_requested.discard(cid)


def reset_call_lifecycle_for_tests() -> None:
    for cid in list(_watchdogs):
        cancel_max_duration_watchdog(cid)
    _conversation_ended.clear()
    _hangup_requested.clear()
    _watchdogs.clear()
    _answered_at_mono.clear()
