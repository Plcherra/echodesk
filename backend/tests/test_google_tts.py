"""Unit tests for Google TTS helpers, cache keys, and guardrails."""

from __future__ import annotations

import pytest

from config import settings
from voice import tts_facade
from voice.google_tts import (
    GoogleTtsSynthesizeOptions,
    _audio_config,
    assert_voice_allowed,
    is_chirp3_hd_voice,
    synthesis_input_for_ssml,
    synthesis_input_for_text,
)
from voice.tts_cache import MemoryLRUTtsCache, build_cache_key
from voice.tts_chars import (
    estimated_speech_minutes,
    normalize_text_for_cache_key,
    plain_text_billable_chars,
    ssml_billable_counts,
)
from voice.tts_facade import _truncate_text, google_tts_options_for_voice, speaking_rate_for_google_voice
from voice.tts_pronunciation import normalize_pronunciation_for_tts
from voice_presets import (
    VOICE_PRESETS,
    ResolvedTtsVoice,
    google_voice_allowlist,
    list_presets_for_api,
    resolve_tts_voice,
)


def test_normalize_text_for_cache_key_stable() -> None:
    assert normalize_text_for_cache_key("  hello   world  ") == "hello world"
    assert normalize_text_for_cache_key("café") == normalize_text_for_cache_key("café")


def test_cache_key_deterministic() -> None:
    a = build_cache_key(
        voice_name="en-US-Neural2-F",
        language_code="en-US",
        normalized_text="hello",
        speaking_rate=1.0,
        pitch=0.0,
        audio_encoding="MULAW",
        sample_rate_hertz=8000,
    )
    b = build_cache_key(
        voice_name="en-US-Neural2-F",
        language_code="en-US",
        normalized_text="hello",
        speaking_rate=1.0,
        pitch=0.0,
        audio_encoding="MULAW",
        sample_rate_hertz=8000,
    )
    assert a == b
    assert len(a) == 64


def test_plain_and_ssml_chars() -> None:
    assert plain_text_billable_chars("a b") == 3
    raw_len, san_len = ssml_billable_counts('<speak>Hi <mark name="m"/> there</speak>')
    assert raw_len > 0
    assert san_len < raw_len  # <mark> excluded from sanitized billable length


def test_estimated_minutes_floor() -> None:
    assert estimated_speech_minutes(1, 900) == 0.05
    assert estimated_speech_minutes(900, 900) == 1.0


def test_assert_voice_allowlist() -> None:
    allow = frozenset({"en-US-Neural2-F"})
    assert_voice_allowed("en-US-Neural2-F", allowlist=allow, allow_premium_tiers=False)
    with pytest.raises(ValueError):
        assert_voice_allowed("en-US-Studio-O", allowlist=frozenset({"en-US-Studio-O"}), allow_premium_tiers=False)
    assert_voice_allowed("en-US-Studio-O", allowlist=frozenset({"en-US-Studio-O"}), allow_premium_tiers=True)


def test_chirp3_hd_allowed_without_premium_flag() -> None:
    allow = frozenset({"en-US-Chirp3-HD-Charon"})
    assert_voice_allowed("en-US-Chirp3-HD-Charon", allowlist=allow, allow_premium_tiers=False)
    with pytest.raises(ValueError):
        assert_voice_allowed("en-US-Chirp-HD-F", allowlist=frozenset({"en-US-Chirp-HD-F"}), allow_premium_tiers=False)


def test_is_chirp3_hd_voice() -> None:
    assert is_chirp3_hd_voice("en-US-Chirp3-HD-Charon")
    assert is_chirp3_hd_voice("en-US-Chirp3-HD-Aoede")
    assert not is_chirp3_hd_voice("en-US-Neural2-A")
    assert not is_chirp3_hd_voice("en-US-Chirp-HD-F")


def test_chirp_request_omits_pitch_and_uses_plain_text() -> None:
    opts = GoogleTtsSynthesizeOptions(
        language_code="en-US",
        voice_name="en-US-Chirp3-HD-Charon",
        speaking_rate=1.0,
        pitch=4.0,
        audio_encoding="MULAW",
        sample_rate_hertz=8000,
    )
    chirp_cfg = _audio_config(opts)
    omitted = _audio_config(
        GoogleTtsSynthesizeOptions(
            language_code="en-US",
            voice_name="en-US-Chirp3-HD-Charon",
            speaking_rate=1.0,
            pitch=None,
            audio_encoding="MULAW",
            sample_rate_hertz=8000,
        )
    )
    assert chirp_cfg.speaking_rate == 1.0
    assert chirp_cfg._pb.SerializeToString() == omitted._pb.SerializeToString()
    inp = synthesis_input_for_text("Hello there.", opts.voice_name)
    assert inp.text == "Hello there."
    assert not inp.ssml
    ssml_inp = synthesis_input_for_ssml('<speak>Hello <prosody rate="slow">there</prosody>.</speak>', opts.voice_name)
    assert ssml_inp.text == "Hello there ."
    assert not ssml_inp.ssml


def test_neural2_request_keeps_pitch() -> None:
    opts = GoogleTtsSynthesizeOptions(
        language_code="en-US",
        voice_name="en-US-Neural2-A",
        speaking_rate=1.22,
        pitch=2.0,
        audio_encoding="MULAW",
        sample_rate_hertz=8000,
    )
    cfg = _audio_config(opts)
    assert cfg.speaking_rate == 1.22
    assert cfg.pitch == 2.0
    zero_pitch = _audio_config(
        GoogleTtsSynthesizeOptions(
            language_code="en-US",
            voice_name="en-US-Neural2-A",
            speaking_rate=1.22,
            pitch=0.0,
            audio_encoding="MULAW",
            sample_rate_hertz=8000,
        )
    )
    assert cfg._pb.SerializeToString() != zero_pitch._pb.SerializeToString()
    ssml_inp = synthesis_input_for_ssml("<speak>Hello</speak>", opts.voice_name)
    assert ssml_inp.ssml == "<speak>Hello</speak>"
    assert not ssml_inp.text


def test_speaking_rate_is_per_voice_family(monkeypatch) -> None:
    monkeypatch.setattr(settings, "google_tts_speaking_rate", 1.22)
    monkeypatch.setattr(settings, "voice_chirp_speaking_rate", 1.0)
    monkeypatch.setattr(settings, "google_tts_pitch", 1.5)
    assert speaking_rate_for_google_voice("en-US-Neural2-C") == 1.22
    assert speaking_rate_for_google_voice("en-US-Chirp3-HD-Charon") == 1.0
    chirp_opts = google_tts_options_for_voice(
        "en-US-Chirp3-HD-Kore",
        "en-US",
        audio_encoding="MULAW",
        sample_rate_hertz=8000,
    )
    neural_opts = google_tts_options_for_voice(
        "en-US-Neural2-C",
        "en-US",
        audio_encoding="MULAW",
        sample_rate_hertz=8000,
    )
    assert chirp_opts.speaking_rate == 1.0
    assert chirp_opts.pitch is None
    assert neural_opts.speaking_rate == 1.22
    assert neural_opts.pitch == 1.5
    monkeypatch.setattr(settings, "voice_chirp_speaking_rate", 3.5)
    assert speaking_rate_for_google_voice("en-US-Chirp3-HD-Puck") == 2.0


def test_cache_key_includes_voice_and_rate() -> None:
    neural = build_cache_key(
        voice_name="en-US-Neural2-A",
        language_code="en-US",
        normalized_text="hello",
        speaking_rate=1.22,
        pitch=0.0,
        audio_encoding="MULAW",
        sample_rate_hertz=8000,
    )
    chirp = build_cache_key(
        voice_name="en-US-Chirp3-HD-Charon",
        language_code="en-US",
        normalized_text="hello",
        speaking_rate=1.0,
        pitch=0.0,
        audio_encoding="MULAW",
        sample_rate_hertz=8000,
    )
    chirp_faster = build_cache_key(
        voice_name="en-US-Chirp3-HD-Charon",
        language_code="en-US",
        normalized_text="hello",
        speaking_rate=1.05,
        pitch=0.0,
        audio_encoding="MULAW",
        sample_rate_hertz=8000,
    )
    assert neural != chirp
    assert chirp != chirp_faster


def test_preset_list_keeps_neural2_and_adds_chirp() -> None:
    keys = [p["key"] for p in VOICE_PRESETS]
    assert keys[:5] == [
        "friendly_warm",
        "professional_calm",
        "premium_concierge",
        "energetic_upbeat",
        "confident_clear",
    ]
    chirp_names = {
        p["google_voice_name"]
        for p in VOICE_PRESETS
        if str(p["key"]).startswith("chirp_hd_")
    }
    assert chirp_names == {
        "en-US-Chirp3-HD-Charon",
        "en-US-Chirp3-HD-Orus",
        "en-US-Chirp3-HD-Puck",
        "en-US-Chirp3-HD-Fenrir",
        "en-US-Chirp3-HD-Aoede",
        "en-US-Chirp3-HD-Kore",
        "en-US-Chirp3-HD-Leda",
        "en-US-Chirp3-HD-Zephyr",
    }
    api = list_presets_for_api()
    labels = {row["key"]: row["label"] for row in api}
    assert labels["friendly_warm"] == "Friendly & Warm"
    assert labels["chirp_hd_charon"] == "Natural Male — Charon"
    voice = resolve_tts_voice("chirp_hd_charon", None)
    assert voice.google_voice_name == "en-US-Chirp3-HD-Charon"
    legacy = resolve_tts_voice("confident_clear", "en-US-Neural2-A")
    assert legacy.google_voice_name == "en-US-Neural2-A"
    stored = resolve_tts_voice(None, "en-US-Neural2-A")
    assert stored.google_voice_name == "en-US-Neural2-A"


@pytest.mark.asyncio
async def test_chirp_synthesis_falls_back_to_neural2_backup(monkeypatch) -> None:
    seen: list[str] = []

    async def fake_google(text: str, voice: ResolvedTtsVoice, *, use_backup_voice: bool = False) -> bytes:
        name = settings.google_tts_backup_voice_name if use_backup_voice else voice.google_voice_name
        seen.append(name)
        if not use_backup_voice:
            raise RuntimeError("chirp synthesis failed")
        return b"n" * 1600

    monkeypatch.setattr(settings, "google_tts_backup_voice_name", "en-US-Neural2-A")
    monkeypatch.setattr(tts_facade, "_google_synthesize_to_mulaw", fake_google)

    config = {
        "resolved_tts_voice": ResolvedTtsVoice(
            google_language_code="en-US",
            google_voice_name="en-US-Chirp3-HD-Charon",
            model_id=None,
        ),
        "tts_state": {"requests": 0, "chars": 0},
    }
    sent: list[bytes] = []

    async def on_audio(chunk: bytes) -> None:
        sent.append(chunk)

    await tts_facade.generate_and_send_tts("Thanks for calling.", config, on_audio)
    assert seen == ["en-US-Chirp3-HD-Charon", "en-US-Neural2-A"]
    assert sent and sent[0].startswith(b"n")


@pytest.mark.asyncio
async def test_google_mulaw_uses_chirp_rate_in_request_and_cache(monkeypatch) -> None:
    captured: dict[str, object] = {}

    async def fake_retry(text: str, opts: GoogleTtsSynthesizeOptions, **_kwargs) -> bytes:
        captured["text"] = text
        captured["opts"] = opts
        return b"c" * 800

    monkeypatch.setattr(settings, "tts_cache_backend", "memory")
    monkeypatch.setattr(settings, "voice_chirp_speaking_rate", 1.0)
    monkeypatch.setattr(settings, "google_tts_speaking_rate", 1.22)
    monkeypatch.setattr(settings, "google_tts_pitch", 3.0)
    monkeypatch.setattr(tts_facade, "synthesize_text_with_retry", fake_retry)
    tts_facade._cache = None

    voice = ResolvedTtsVoice(
        google_language_code="en-US",
        google_voice_name="en-US-Chirp3-HD-Charon",
        model_id=None,
    )
    audio = await tts_facade._google_synthesize_to_mulaw("Hello there.", voice)
    assert audio == b"c" * 800
    opts = captured["opts"]
    assert isinstance(opts, GoogleTtsSynthesizeOptions)
    assert opts.voice_name == "en-US-Chirp3-HD-Charon"
    assert opts.speaking_rate == 1.0
    assert opts.pitch is None
    assert captured["text"] == "Hello there."

    # Same phrase on Neural2 must miss the Chirp cache entry.
    captured.clear()
    neural = ResolvedTtsVoice(
        google_language_code="en-US",
        google_voice_name="en-US-Neural2-A",
        model_id=None,
    )
    await tts_facade._google_synthesize_to_mulaw("Hello there.", neural)
    neural_opts = captured["opts"]
    assert isinstance(neural_opts, GoogleTtsSynthesizeOptions)
    assert neural_opts.speaking_rate == 1.22
    assert neural_opts.pitch == 3.0
    tts_facade._cache = None


def test_truncate_text() -> None:
    assert _truncate_text("x" * 10, 100) == "x" * 10
    t = _truncate_text("a" * 100, 10)
    assert len(t) == 10
    assert t.endswith("...")


@pytest.mark.asyncio
async def test_memory_cache_hit() -> None:
    c = MemoryLRUTtsCache(max_entries=10, ttl_seconds=3600)
    assert await c.get("k1") is None
    await c.put("k1", b"abc")
    assert await c.get("k1") == b"abc"


def test_google_voice_allowlist_non_empty() -> None:
    wl = google_voice_allowlist()
    assert len(wl) >= 1


def test_pronunciation_normalizes_phone_numbers() -> None:
    out = normalize_pronunciation_for_tts("Call back at (617) 613-7764.")
    assert out == "Call back at 6 1 7, 6 1 3, 7 7 6 4."


def test_pronunciation_normalizes_prices() -> None:
    assert normalize_pronunciation_for_tts("That is $35.") == "That is 35 dollars."
    assert normalize_pronunciation_for_tts("That is $35.50.") == "That is 35 dollars and 50 cents."


def test_pronunciation_normalizes_times() -> None:
    assert normalize_pronunciation_for_tts("You are booked for 3:30pm.") == "You are booked for 3 30 P M."
    assert normalize_pronunciation_for_tts("You are booked for 9 AM.") == "You are booked for 9 A M."


def test_pronunciation_normalizes_common_acronyms() -> None:
    out = normalize_pronunciation_for_tts("Your AI sent an SMS with the URL and ID.")
    assert out == "Your A I sent an S M S with the U R L and I D."


@pytest.mark.asyncio
async def test_warm_tts_phrase_cache_uses_pronunciation_text(monkeypatch) -> None:
    captured: list[str] = []

    async def fake_synthesize(text: str, voice: ResolvedTtsVoice, *, use_backup_voice: bool = False) -> bytes:
        captured.append(text)
        return b"audio"

    monkeypatch.setattr(settings, "tts_cache_backend", "memory")
    monkeypatch.setattr(tts_facade, "_google_synthesize_to_mulaw", fake_synthesize)

    count = await tts_facade.warm_tts_phrase_cache(
        {
            "resolved_tts_voice": ResolvedTtsVoice(
                google_language_code="en-US",
                google_voice_name="en-US-Neural2-C",
                model_id=None,
            )
        },
        phrases=("Call +16176137764 at 3:30pm.",),
    )

    assert count == 1
    assert captured == ["Call 6 1 7, 6 1 3, 7 7 6 4 at 3 30 P M."]
