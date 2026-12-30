"""Classify and answer business-policy questions without inventing details."""

from __future__ import annotations

import re
from typing import Any, Optional

from voice.pipeline_transcript import (
    asks_business_info_question,
    extract_date_text_hint,
    extract_time_hint,
    normalize_for_whitelist,
)
from voice.slot_selection import is_new_availability_search_intent

_TOPIC_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("walk_in", ("walk in", "walk-in", "walkins", "walk ins", "walk-ins")),
    ("refund", ("refund", "refunds")),
    ("parking", ("parking", "park")),
    ("insurance", ("insurance", "insured")),
    ("pricing", ("price", "prices", "pricing", "how much", "cost")),
    ("hours", ("hours", "business hours", "opening hours", "are you open", "are you closed")),
    ("address", ("address", "located", "location", "where are you")),
)

_POLICY_KEYS = {
    "walk_in": ("walk_in_policy",),
    "refund": ("refund_policy", "refunds_policy", "refund"),
    "parking": ("parking_policy", "parking"),
    "insurance": ("insurance_policy", "insurance"),
    "pricing": ("pricing_policy", "pricing"),
    "hours": ("hours_policy", "hours"),
    "address": ("address",),
}

_POLICY_PROMPT_LABELS = {
    "walk_in": ("walk-in policy", "walk in policy", "walk-ins", "walk ins"),
    "refund": ("refund policy",),
    "parking": ("parking",),
    "insurance": ("insurance",),
    "pricing": ("pricing", "prices"),
    "hours": ("hours",),
    "address": ("address", "located"),
}

_FALLBACKS = {
    "walk_in": (
        "We work by appointment, but I can book you the next available time "
        "or take a message."
    ),
    "refund": (
        "I can take a message for the team about refunds, or help you with an appointment."
    ),
    "parking": (
        "I can take a message for the team about parking, or help you book a time."
    ),
    "insurance": (
        "I can take a message for the team about insurance, or help you book an appointment."
    ),
    "pricing": (
        "I can take a message for the team about pricing, or help you book an appointment."
    ),
    "hours": (
        "I can take a message for the team about hours, or help you book an appointment."
    ),
    "address": (
        "I can take a message for the team about our location, or help you book an appointment."
    ),
}

_GENERIC_FALLBACK = (
    "I can take a message for the team about that, or help you book an appointment."
)

_SCHEDULING_CUES = (
    "available",
    "availability",
    "opening",
    "slot",
    "book",
    "appointment",
    "reschedule",
    "tomorrow",
    "today",
)


def _phrase_in_text(phrase: str, raw: str, norm: str) -> bool:
    needle = phrase.lower()
    haystacks = (raw.lower(), norm)
    if " " in needle or "-" in needle:
        return any(needle in hay or needle.replace("-", " ") in hay for hay in haystacks)
    pattern = rf"\b{re.escape(needle)}\b"
    return any(re.search(pattern, hay) for hay in haystacks)


def classify_business_info_topic(text: str | None) -> Optional[str]:
    """Return the FAQ topic. Walk-in questions never classify as insurance."""
    raw = text or ""
    norm = normalize_for_whitelist(raw)
    if not norm:
        return None
    for topic, phrases in _TOPIC_PATTERNS:
        if any(_phrase_in_text(phrase, raw, norm) for phrase in phrases):
            return topic
    if asks_business_info_question(raw):
        return "general"
    return None


def _policy_from_mapping(mapping: Any, topic: str) -> str:
    if not isinstance(mapping, dict):
        return ""
    for key in _POLICY_KEYS.get(topic, ()):
        value = mapping.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _policy_from_prompt(prompt: str, topic: str) -> str:
    text = prompt or ""
    if not text.strip():
        return ""
    labels = _POLICY_PROMPT_LABELS.get(topic, ())
    for label in labels:
        match = re.search(
            rf"{re.escape(label)}\s*[:\-]\s*(.+)",
            text,
            re.IGNORECASE,
        )
        if match:
            line = match.group(1).strip().splitlines()[0].strip()
            if line:
                return line
    return ""


def configured_business_policy(topic: str, config: dict[str, Any] | None) -> str:
    cfg = config or {}
    if topic == "walk_in":
        direct = cfg.get("walk_in_policy")
        if isinstance(direct, str) and direct.strip():
            return direct.strip()
        for nested_key in ("receptionist", "business"):
            nested = cfg.get(nested_key)
            if isinstance(nested, dict):
                value = nested.get("walk_in_policy")
                if isinstance(value, str) and value.strip():
                    return value.strip()
        prompt_policy = _policy_from_prompt((cfg.get("system_prompt") or "").strip(), topic)
        if prompt_policy:
            return prompt_policy
        return ""
    for mapping in (
        cfg.get("business_policies"),
        cfg.get("payment_settings"),
        cfg,
    ):
        found = _policy_from_mapping(mapping, topic)
        if found:
            return found
    extra = (cfg.get("extra_instructions") or "").strip()
    if extra:
        found = _policy_from_prompt(extra, topic)
        if found:
            return found
        if topic != "general" and topic.replace("_", " ") in extra.lower():
            return extra
    prompt = (cfg.get("system_prompt") or "").strip()
    return _policy_from_prompt(prompt, topic)


def business_info_reply(text: str, config: dict[str, Any] | None = None) -> Optional[str]:
    topic = classify_business_info_topic(text)
    if not topic:
        return None
    policy = configured_business_policy(topic, config) if topic != "general" else ""
    if policy:
        spoken = policy if policy.endswith((".", "!", "?")) else f"{policy}."
        if "message" not in spoken.lower():
            spoken = f"{spoken} I can also take a message for the team."
        return spoken
    return _FALLBACKS.get(topic, _GENERIC_FALLBACK)


def _has_scheduling_request(text: str) -> bool:
    norm = normalize_for_whitelist(text)
    if is_new_availability_search_intent(text):
        return True
    if extract_date_text_hint(text) or extract_time_hint(text):
        return True
    return any(cue in norm for cue in _SCHEDULING_CUES)


def deterministic_business_info_reply(
    text: str,
    config: dict[str, Any] | None = None,
) -> Optional[str]:
    """Answer a standalone FAQ. Compound scheduling questions stay on the booking path."""
    if not asks_business_info_question(text) and not classify_business_info_topic(text):
        return None
    if _has_scheduling_request(text) and classify_business_info_topic(text) not in {None}:
        # Keep booking/availability in control when the caller also asked to schedule.
        if any(cue in normalize_for_whitelist(text) for cue in ("book", "available", "appointment", "reschedule")):
            return None
    return business_info_reply(text, config)
