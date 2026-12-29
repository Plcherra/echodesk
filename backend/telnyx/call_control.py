"""Telnyx Call Control helpers used by the voice pipeline and watchdogs."""

from __future__ import annotations

import logging

import httpx

from config import settings

logger = logging.getLogger(__name__)
TELNYX_API = "https://api.telnyx.com/v2"

# Telnyx Call Control: the leg is already gone. Treat as a successful hangup.
_ALREADY_ENDED_CODES = frozenset({"90018", "90019", "90034"})


def _error_codes(payload: object) -> set[str]:
    if not isinstance(payload, dict):
        return set()
    errors = payload.get("errors") or []
    codes: set[str] = set()
    if isinstance(errors, list):
        for item in errors:
            if isinstance(item, dict) and item.get("code") is not None:
                codes.add(str(item.get("code")))
    return codes


def _already_ended(status_code: int, body_text: str, payload: object) -> bool:
    if status_code in {404, 422}:
        return True
    if _error_codes(payload) & _ALREADY_ENDED_CODES:
        return True
    lowered = (body_text or "").lower()
    return any(
        token in lowered
        for token in (
            "already ended",
            "already hung",
            "call has ended",
            "no longer active",
            "not found",
        )
    )


async def hangup_call(call_control_id: str, *, reason: str = "") -> bool:
    """POST /v2/calls/{id}/actions/hangup. Safe if the caller already hung up."""
    cid = (call_control_id or "").strip()
    if not cid:
        return False
    api_key = (settings.telnyx_api_key or "").strip()
    if not api_key:
        logger.warning("[voice] hangup skipped: TELNYX_API_KEY missing call_control_id=%s", cid)
        return False
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{TELNYX_API}/calls/{cid}/actions/hangup",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={},
            )
        if resp.is_success:
            logger.info("[voice] hangup sent call_control_id=%s reason=%s", cid, reason or "-")
            return True
        payload: object = None
        try:
            payload = resp.json()
        except Exception:
            payload = None
        body = (resp.text or "")[:300]
        if _already_ended(resp.status_code, body, payload):
            logger.info(
                "[voice] hangup already completed call_control_id=%s status=%s reason=%s",
                cid,
                resp.status_code,
                reason or "-",
            )
            return True
        logger.warning(
            "[voice] hangup failed call_control_id=%s status=%s reason=%s body=%s",
            cid,
            resp.status_code,
            reason or "-",
            body,
        )
        return False
    except Exception as exc:
        logger.warning("[voice] hangup exception call_control_id=%s reason=%s: %s", cid, reason or "-", exc)
        return False
