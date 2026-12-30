"""Answer price and duration questions from the configured service menu."""

from __future__ import annotations

import re
from typing import Any

from business_profile import service_duration_minutes, service_price_cents
from calendar_api._booking import _normalize_service_name
from voice.receptionist_booking import format_price_cents


_HOW_MUCH_RE = re.compile(r"\b(how much|what(?:'s| is) the price|price of|cost of)\b", re.I)
_HOW_LONG_RE = re.compile(r"\b(how long|how many minutes|duration of|take)\b", re.I)


def match_service_from_question(text: str, services: list[dict[str, Any]]) -> dict[str, Any] | None:
    incoming = _normalize_service_name(text)
    if not incoming or not services:
        return None
    hits: list[dict[str, Any]] = []
    for svc in services:
        name = _normalize_service_name(svc.get("name"))
        if name and name in incoming:
            hits.append(svc)
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        hits.sort(key=lambda s: len(_normalize_service_name(s.get("name"))), reverse=True)
        longest = _normalize_service_name(hits[0].get("name"))
        if all(
            _normalize_service_name(other.get("name")) in longest
            for other in hits[1:]
        ):
            return hits[0]
        return None
    return None


def answer_service_info_question(text: str, services: list[dict[str, Any]]) -> str | None:
    raw = text or ""
    asks_price = bool(_HOW_MUCH_RE.search(raw))
    asks_duration = bool(_HOW_LONG_RE.search(raw))
    if not asks_price and not asks_duration:
        return None
    service = match_service_from_question(raw, services)
    if not service:
        return None
    name = (service.get("name") or "that service").strip()
    duration = service_duration_minutes(service.get("duration_minutes"), fallback=0)
    price = format_price_cents(service_price_cents(service.get("price_cents")))
    if asks_price and asks_duration:
        if price and duration:
            return f"{name} is {price} and takes {duration} minutes."
        if duration:
            return f"{name} takes {duration} minutes. I don't have a price on file for it."
        if price:
            return f"{name} is {price}."
        return f"I don't have a price or duration on file for {name}."
    if asks_price:
        if price:
            return f"{name} is {price}."
        return f"I don't have a price on file for {name}."
    if duration:
        return f"{name} takes {duration} minutes."
    return f"I don't have a duration on file for {name}."
