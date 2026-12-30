"""Receptionist persona presets for generated voice prompts."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReceptionistPersona:
    key: str
    label: str
    voice_preset_key: str
    tone: str
    style_rule: str
    greeting_hint: str
    recovery_style: str
    confirmation_style: str


PERSONAS: dict[str, ReceptionistPersona] = {
    "professional_office": ReceptionistPersona(
        key="professional_office",
        label="Professional office",
        voice_preset_key="chirp_hd_kore",
        tone="professional",
        style_rule="Sound polished, calm, and efficient. Avoid slang.",
        greeting_hint="Thank callers plainly and offer help in one sentence.",
        recovery_style="Use calm, direct recovery questions.",
        confirmation_style="Confirm bookings in one precise sentence.",
    ),
    "warm_local_service": ReceptionistPersona(
        key="warm_local_service",
        label="Warm local service",
        voice_preset_key="chirp_hd_aoede",
        tone="warm",
        style_rule="Sound friendly, local, and welcoming while staying brief.",
        greeting_hint="Use a warm hello and quickly ask how you can help.",
        recovery_style="Use gentle, reassuring recovery questions.",
        confirmation_style="Confirm bookings warmly without extra chatter.",
    ),
    "premium_concierge": ReceptionistPersona(
        key="premium_concierge",
        label="Premium concierge",
        voice_preset_key="chirp_hd_charon",
        tone="professional",
        style_rule="Sound attentive, refined, and discreet. Do not over-explain.",
        greeting_hint="Use a composed, concierge-style welcome.",
        recovery_style="Use polished recovery language and one clear next step.",
        confirmation_style="Confirm bookings with a concise, polished close.",
    ),
    "conservative_care": ReceptionistPersona(
        key="conservative_care",
        label="Healthcare/legal conservative",
        voice_preset_key="chirp_hd_fenrir",
        tone="formal",
        style_rule="Sound careful, clear, and conservative. Do not speculate.",
        greeting_hint="Use a clear professional greeting and ask how you can help.",
        recovery_style="Ask one factual clarification at a time.",
        confirmation_style="Confirm only the essential booking details.",
    ),
    "upbeat_events": ReceptionistPersona(
        key="upbeat_events",
        label="Fitness/events upbeat",
        voice_preset_key="chirp_hd_puck",
        tone="casual",
        style_rule="Sound upbeat and confident, but keep every reply short.",
        greeting_hint="Use a bright, helpful greeting.",
        recovery_style="Use quick, positive recovery questions.",
        confirmation_style="Confirm bookings with friendly energy in one sentence.",
    ),
}


DEFAULT_PERSONA_KEY = "warm_local_service"


def get_persona(key: str | None) -> ReceptionistPersona:
    normalized = (key or "").strip().lower()
    return PERSONAS.get(normalized) or PERSONAS[DEFAULT_PERSONA_KEY]


# Chirp 3 HD presets reuse the closest existing persona; Neural2 mappings stay unchanged.
_CHIRP_PRESET_PERSONAS = {
    "chirp_hd_charon": "professional_office",
    "chirp_hd_orus": "warm_local_service",
    "chirp_hd_puck": "upbeat_events",
    "chirp_hd_fenrir": "conservative_care",
    "chirp_hd_aoede": "warm_local_service",
    "chirp_hd_kore": "professional_office",
    "chirp_hd_leda": "warm_local_service",
    "chirp_hd_zephyr": "upbeat_events",
}


def infer_persona_key_from_voice_preset(voice_preset_key: str | None) -> str:
    from voice_presets import canonicalize_preset_key

    raw = (voice_preset_key or "").strip()
    key = canonicalize_preset_key(raw) or raw
    for persona in PERSONAS.values():
        if persona.voice_preset_key == key:
            return persona.key
    mapped = _CHIRP_PRESET_PERSONAS.get(key)
    if mapped:
        return mapped
    return DEFAULT_PERSONA_KEY
