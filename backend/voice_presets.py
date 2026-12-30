"""Curated voice presets for receptionist creation and settings.
   Mobile uses preset keys only; voice_id (google_voice_name) is resolved server-side.
   Picker presets are Chirp 3 HD. Neural2 remains the internal backup/fallback voice.
   Legacy Neural2 preset keys and voice ids map to the closest Chirp equivalent.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from config import settings

# NOTE: Preset keys are stable identifiers (API + DB). Labels/descriptions may evolve over time.
# Previous default professional_calm (Neural2-C, female) maps to Kore.
DEFAULT_PRESET_KEY = "chirp_hd_kore"

# Single shared neutral preview sentence. Voice presets must affect audio only, not content.
PREVIEW_SAMPLE_TEXT = "Hello, thanks for calling. How can I help you today?"

# Retired Neural2 picker keys -> closest Chirp 3 HD preset (same gender / style).
LEGACY_PRESET_TO_CHIRP: dict[str, str] = {
    "friendly_warm": "chirp_hd_aoede",  # Neural2-F female warm
    "professional_calm": "chirp_hd_kore",  # Neural2-C female professional
    "premium_concierge": "chirp_hd_charon",  # Neural2-J male polished
    "energetic_upbeat": "chirp_hd_puck",  # Neural2-D male upbeat
    "confident_clear": "chirp_hd_fenrir",  # Neural2-A male confident
}

# Neural2 voice ids -> Chirp preset. Male A/D/I/J, female C/E/F/G/H.
NEURAL2_VOICE_TO_CHIRP_PRESET: dict[str, str] = {
    "en-US-Neural2-A": "chirp_hd_fenrir",
    "en-US-Neural2-D": "chirp_hd_puck",
    "en-US-Neural2-I": "chirp_hd_orus",
    "en-US-Neural2-J": "chirp_hd_charon",
    "en-US-Neural2-C": "chirp_hd_kore",
    "en-US-Neural2-E": "chirp_hd_leda",
    "en-US-Neural2-F": "chirp_hd_aoede",
    "en-US-Neural2-G": "chirp_hd_zephyr",
    "en-US-Neural2-H": "chirp_hd_leda",
}

NEURAL2_MALE_VOICE_IDS = frozenset(
    {"en-US-Neural2-A", "en-US-Neural2-D", "en-US-Neural2-I", "en-US-Neural2-J"}
)
NEURAL2_FEMALE_VOICE_IDS = frozenset(
    {
        "en-US-Neural2-C",
        "en-US-Neural2-E",
        "en-US-Neural2-F",
        "en-US-Neural2-G",
        "en-US-Neural2-H",
    }
)

# Chirp 3 HD picker presets only. Neural2 is backup/fallback, not shown in app/web.
VOICE_PRESETS: list[dict[str, Any]] = [
    {
        "key": "chirp_hd_aoede",
        "label": "Natural Female — Aoede",
        "description": "Warm, natural Chirp 3 HD voice — welcoming for everyday calls.",
        "gender_or_style_label": "Female, warm",
        "google_voice_name": "en-US-Chirp3-HD-Aoede",
        "google_language_code": "en-US",
        "pocket_voice": None,
        "sample_text": PREVIEW_SAMPLE_TEXT,
    },
    {
        "key": "chirp_hd_kore",
        "label": "Natural Female — Kore",
        "description": "Clear, professional Chirp 3 HD voice — composed and easy to understand.",
        "gender_or_style_label": "Female, professional",
        "google_voice_name": "en-US-Chirp3-HD-Kore",
        "google_language_code": "en-US",
        "pocket_voice": None,
        "sample_text": PREVIEW_SAMPLE_TEXT,
    },
    {
        "key": "chirp_hd_leda",
        "label": "Natural Female — Leda",
        "description": "Soft, approachable Chirp 3 HD voice — gentle and conversational.",
        "gender_or_style_label": "Female, soft",
        "google_voice_name": "en-US-Chirp3-HD-Leda",
        "google_language_code": "en-US",
        "pocket_voice": None,
        "sample_text": PREVIEW_SAMPLE_TEXT,
    },
    {
        "key": "chirp_hd_zephyr",
        "label": "Natural Female — Zephyr",
        "description": "Light, upbeat Chirp 3 HD voice — bright and personable.",
        "gender_or_style_label": "Female, upbeat",
        "google_voice_name": "en-US-Chirp3-HD-Zephyr",
        "google_language_code": "en-US",
        "pocket_voice": None,
        "sample_text": PREVIEW_SAMPLE_TEXT,
    },
    {
        "key": "chirp_hd_charon",
        "label": "Natural Male — Charon",
        "description": "Deep, calm Chirp 3 HD voice — natural for a male receptionist.",
        "gender_or_style_label": "Male, calm",
        "google_voice_name": "en-US-Chirp3-HD-Charon",
        "google_language_code": "en-US",
        "pocket_voice": None,
        "sample_text": PREVIEW_SAMPLE_TEXT,
    },
    {
        "key": "chirp_hd_orus",
        "label": "Natural Male — Orus",
        "description": "Warm, steady Chirp 3 HD voice — friendly and grounded.",
        "gender_or_style_label": "Male, warm",
        "google_voice_name": "en-US-Chirp3-HD-Orus",
        "google_language_code": "en-US",
        "pocket_voice": None,
        "sample_text": PREVIEW_SAMPLE_TEXT,
    },
    {
        "key": "chirp_hd_puck",
        "label": "Natural Male — Puck",
        "description": "Bright, friendly Chirp 3 HD voice — upbeat without sounding rushed.",
        "gender_or_style_label": "Male, bright",
        "google_voice_name": "en-US-Chirp3-HD-Puck",
        "google_language_code": "en-US",
        "pocket_voice": None,
        "sample_text": PREVIEW_SAMPLE_TEXT,
    },
    {
        "key": "chirp_hd_fenrir",
        "label": "Natural Male — Fenrir",
        "description": "Confident, clear Chirp 3 HD voice — assured and easy to follow.",
        "gender_or_style_label": "Male, confident",
        "google_voice_name": "en-US-Chirp3-HD-Fenrir",
        "google_language_code": "en-US",
        "pocket_voice": None,
        "sample_text": PREVIEW_SAMPLE_TEXT,
    },
]

PRESET_KEYS = {p["key"] for p in VOICE_PRESETS}
LEGACY_PRESET_KEYS = frozenset(LEGACY_PRESET_TO_CHIRP)


def is_neural2_voice_id(voice_id: str | None) -> bool:
    vid = (voice_id or "").strip()
    return "NEURAL2" in vid.upper()


def is_chirp_voice_id(voice_id: str | None) -> bool:
    vid = (voice_id or "").strip().upper().replace("_", "-")
    return "CHIRP3-HD" in vid or "CHIRP-3-HD" in vid


def canonicalize_preset_key(key: str | None) -> str | None:
    """Map a picker or legacy Neural2 preset key to a current Chirp preset key."""
    raw = (key or "").strip() or None
    if not raw:
        return None
    if raw in PRESET_KEYS:
        return raw
    return LEGACY_PRESET_TO_CHIRP.get(raw)


def chirp_preset_for_neural2_voice(voice_id: str | None) -> str | None:
    """Closest Chirp preset for a Neural2 voice id, using gender when the letter is unknown."""
    vid = (voice_id or "").strip()
    if not vid:
        return None
    mapped = NEURAL2_VOICE_TO_CHIRP_PRESET.get(vid)
    if mapped:
        return mapped
    if not is_neural2_voice_id(vid):
        return None
    upper = vid.upper()
    if upper.endswith(("-A", "-D", "-I", "-J")):
        return "chirp_hd_charon"
    return "chirp_hd_kore"


def infer_preset_key_from_voice_id(voice_id: str | None) -> str | None:
    """Best-effort inference: map stored voice_id back to a current Chirp preset key."""
    vid = (voice_id or "").strip()
    if not vid:
        return None
    for p in VOICE_PRESETS:
        if (p.get("google_voice_name") or "").strip() == vid:
            return p["key"]
    return chirp_preset_for_neural2_voice(vid)


def get_preset(key: str) -> dict[str, Any] | None:
    """Return preset by current or legacy key, or None."""
    canonical = canonicalize_preset_key(key)
    if not canonical:
        return None
    for p in VOICE_PRESETS:
        if p["key"] == canonical:
            return p
    return None


# Fallback voice id (google_voice_name from default preset) when no preset key + no stored voice_id exists.
_dp = get_preset(DEFAULT_PRESET_KEY)
ENV_DEFAULT_VOICE_ID: str | None = (_dp.get("google_voice_name") if _dp else None) or None


@dataclass(frozen=True)
class ResolvedTtsVoice:
    """Resolved TTS voice from preset + optional Pocket clone.

    Clone wins when voice_clone_id + pocket_voice_path are set.
    Google fields always stay populated so clone failures can fall back.
    """

    google_language_code: str
    google_voice_name: str
    model_id: str | None
    provider: str = "google"  # google | pocket
    voice_clone_id: str | None = None
    pocket_voice_path: str | None = None
    pocket_voice: str | None = None  # unused until Phase 6 preset cutover


def _chirp_voice_name_for_preset(preset_key: str | None) -> str | None:
    preset = get_preset(preset_key or "")
    if not preset:
        return None
    return (preset.get("google_voice_name") or "").strip() or None


def resolve_voice_id(voice_preset_key: str | None, fallback_voice_id: str | None) -> str | None:
    """Resolve preset key to voice_id (google_voice_name) for DB storage.

    Rules:
    - valid or legacy preset key -> Chirp google_voice_name
    - missing preset key + Neural2 voice_id -> mapped Chirp voice
    - missing preset key + custom/Chirp voice_id -> keep existing voice_id
    - invalid preset key -> default Chirp preset google_voice_name
    """
    key = canonicalize_preset_key(voice_preset_key)
    raw_key = (voice_preset_key or "").strip() or None
    fb = (fallback_voice_id or "").strip() or None

    if key:
        return _chirp_voice_name_for_preset(key) or ENV_DEFAULT_VOICE_ID

    if raw_key:
        default_preset = get_preset(DEFAULT_PRESET_KEY)
        return (default_preset.get("google_voice_name") if default_preset else None) or ENV_DEFAULT_VOICE_ID

    if fb:
        mapped = infer_preset_key_from_voice_id(fb)
        if mapped and (is_neural2_voice_id(fb) or is_chirp_voice_id(fb)):
            return _chirp_voice_name_for_preset(mapped) or fb
        return fb
    return ENV_DEFAULT_VOICE_ID


def resolve_tts_voice(
    voice_preset_key: str | None,
    fallback_voice_id: str | None,
    *,
    voice_clone_id: str | None = None,
    pocket_voice_path: str | None = None,
) -> ResolvedTtsVoice:
    """Resolve Google voice (and optional Pocket clone) from preset + storage.

    Rule: clone wins when voice_clone_id is set and an embedding path exists.
    Legacy Neural2 presets and voice ids resolve to the mapped Chirp voice.
    Custom non-Neural2 voice ids stay unchanged.
    """
    key = canonicalize_preset_key(voice_preset_key)
    raw_key = (voice_preset_key or "").strip() or None
    fb = (fallback_voice_id or "").strip() or None

    preset: dict[str, Any] | None = None
    if key:
        preset = get_preset(key)
    elif raw_key:
        preset = get_preset(DEFAULT_PRESET_KEY)
    elif fb:
        inferred = infer_preset_key_from_voice_id(fb)
        if inferred:
            preset = get_preset(inferred)

    custom_voice = bool(fb and not is_neural2_voice_id(fb) and not is_chirp_voice_id(fb) and not preset)

    if custom_voice:
        gname = fb or (settings.google_tts_default_voice_name or ENV_DEFAULT_VOICE_ID or "en-US-Chirp3-HD-Kore")
        glang = (settings.google_tts_default_language_code or "en-US").strip()
        pocket_voice = None
    elif preset:
        gname = (preset.get("google_voice_name") or "").strip() or (
            settings.google_tts_default_voice_name or ""
        ).strip()
        glang = (preset.get("google_language_code") or "").strip() or (
            settings.google_tts_default_language_code or "en-US"
        ).strip()
        pocket_voice = (preset.get("pocket_voice") or "").strip() or None
    else:
        default_name = (settings.google_tts_default_voice_name or ENV_DEFAULT_VOICE_ID or "en-US-Chirp3-HD-Kore").strip()
        mapped = infer_preset_key_from_voice_id(default_name)
        if mapped:
            preset = get_preset(mapped)
            gname = (preset.get("google_voice_name") if preset else None) or default_name
        else:
            gname = default_name
        glang = (settings.google_tts_default_language_code or "en-US").strip()
        pocket_voice = None

    clone_id = (voice_clone_id or "").strip() or None
    clone_path = (pocket_voice_path or "").strip() or None
    use_pocket = bool(clone_id and clone_path and settings.voice_clone_enabled)
    return ResolvedTtsVoice(
        google_language_code=glang,
        google_voice_name=gname,
        model_id=None,
        provider="pocket" if use_pocket else "google",
        voice_clone_id=clone_id if use_pocket else None,
        pocket_voice_path=clone_path if use_pocket else None,
        pocket_voice=pocket_voice,
    )


def google_voice_allowlist() -> frozenset[str]:
    """Allowed Google voice names: env list, or Chirp presets + Neural2 backup/default."""
    raw = (settings.google_tts_voice_allowlist or "").strip()
    if raw:
        return frozenset(x.strip() for x in raw.split(",") if x.strip())
    names: set[str] = set()
    for p in VOICE_PRESETS:
        gn = (p.get("google_voice_name") or "").strip()
        if gn:
            names.add(gn)
    names.update(NEURAL2_MALE_VOICE_IDS)
    names.update(NEURAL2_FEMALE_VOICE_IDS)
    names.add((settings.google_tts_default_voice_name or "").strip())
    names.add((settings.google_tts_backup_voice_name or "").strip())
    names.add((ENV_DEFAULT_VOICE_ID or "").strip())
    return frozenset(n for n in names if n)


def list_presets_for_api() -> list[dict[str, Any]]:
    """Return Chirp presets for mobile API: no voice_id (internal only). Include preview_path."""
    out = []
    for p in VOICE_PRESETS:
        out.append({
            "key": p["key"],
            "label": p["label"],
            "description": p["description"],
            "gender_or_style_label": p.get("gender_or_style_label"),
            "sample_text": p.get("sample_text"),
            "preview_path": f"/api/mobile/voice-presets/{p['key']}/preview",
        })
    return out
