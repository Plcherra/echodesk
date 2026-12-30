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


def test_preset_list_is_chirp_only() -> None:
    keys = [p["key"] for p in VOICE_PRESETS]
    assert keys == [
        "chirp_hd_aoede",
        "chirp_hd_kore",
        "chirp_hd_leda",
        "chirp_hd_zephyr",
        "chirp_hd_charon",
        "chirp_hd_orus",
        "chirp_hd_puck",
        "chirp_hd_fenrir",
    ]
    assert all(str(p["google_voice_name"]).startswith("en-US-Chirp3-HD-") for p in VOICE_PRESETS)
    api = list_presets_for_api()
    labels = {row["key"]: row["label"] for row in api}
    assert "friendly_warm" not in labels
    assert labels["chirp_hd_charon"] == "Natural Male — Charon"
    assert labels["chirp_hd_kore"] == "Natural Female — Kore"
    voice = resolve_tts_voice("chirp_hd_charon", None)
    assert voice.google_voice_name == "en-US-Chirp3-HD-Charon"
    default_voice = resolve_tts_voice(None, None)
    assert default_voice.google_voice_name == "en-US-Chirp3-HD-Kore"


def test_legacy_neural2_preset_and_voice_ids_map_to_chirp() -> None:
    from voice_presets import (
        DEFAULT_PRESET_KEY,
        canonicalize_preset_key,
        infer_preset_key_from_voice_id,
        resolve_voice_id,
    )

    assert DEFAULT_PRESET_KEY == "chirp_hd_kore"
    assert canonicalize_preset_key("friendly_warm") == "chirp_hd_aoede"
    assert canonicalize_preset_key("professional_calm") == "chirp_hd_kore"
    assert canonicalize_preset_key("premium_concierge") == "chirp_hd_charon"
    assert canonicalize_preset_key("energetic_upbeat") == "chirp_hd_puck"
    assert canonicalize_preset_key("confident_clear") == "chirp_hd_fenrir"
    assert resolve_tts_voice("confident_clear", "en-US-Neural2-A").google_voice_name == "en-US-Chirp3-HD-Fenrir"
    assert resolve_tts_voice(None, "en-US-Neural2-A").google_voice_name == "en-US-Chirp3-HD-Fenrir"
    assert resolve_tts_voice(None, "en-US-Neural2-F").google_voice_name == "en-US-Chirp3-HD-Aoede"
    assert resolve_tts_voice(None, "en-US-Neural2-J").google_voice_name == "en-US-Chirp3-HD-Charon"
    assert resolve_tts_voice(None, "en-US-Neural2-C").google_voice_name == "en-US-Chirp3-HD-Kore"
    assert infer_preset_key_from_voice_id("en-US-Neural2-D") == "chirp_hd_puck"
    assert resolve_voice_id("friendly_warm", None) == "en-US-Chirp3-HD-Aoede"
    custom = resolve_tts_voice(None, "custom-studio-voice")
    assert custom.google_voice_name == "custom-studio-voice"


def test_chirp_migration_sql_skips_clones_and_maps_genders() -> None:
    from pathlib import Path

    sql = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "050_migrate_neural2_voices_to_chirp3_hd.sql"
    ).read_text()
    assert "voice_clone_id IS NULL" in sql
    assert "en-US-Neural2-A" in sql and "en-US-Chirp3-HD-Fenrir" in sql
    assert "en-US-Neural2-F" in sql and "en-US-Chirp3-HD-Aoede" in sql
    assert "en-US-Neural2-J" in sql and "en-US-Chirp3-HD-Charon" in sql
    assert "en-US-Neural2-C" in sql and "en-US-Chirp3-HD-Kore" in sql
    assert "friendly_warm" in sql
    assert "professional_calm" in sql


def test_previewable_chirp_migration_sql_skips_clones_and_maps_removed_voices() -> None:
    from pathlib import Path

    sql = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "051_keep_previewable_chirp_voices.sql"
    ).read_text()
    assert "voice_clone_id IS NULL" in sql
    assert "r.voice_id IS NULL" in sql
    assert "btrim(r.voice_id) = ''" in sql
    assert "r.voice_id LIKE 'en-US-Chirp3-HD-%'" in sql
    for voice_id, preset in (
        ("en-US-Chirp3-HD-Aoede", "chirp_hd_aoede"),
        ("en-US-Chirp3-HD-Kore", "chirp_hd_kore"),
        ("en-US-Chirp3-HD-Leda", "chirp_hd_leda"),
        ("en-US-Chirp3-HD-Zephyr", "chirp_hd_zephyr"),
        ("en-US-Chirp3-HD-Charon", "chirp_hd_charon"),
        ("en-US-Chirp3-HD-Orus", "chirp_hd_orus"),
        ("en-US-Chirp3-HD-Puck", "chirp_hd_puck"),
        ("en-US-Chirp3-HD-Fenrir", "chirp_hd_fenrir"),
    ):
        assert voice_id in sql
        assert preset in sql
    assert "en-US-Neural2-A" in sql and "en-US-Chirp3-HD-Fenrir" in sql
    assert "confident_clear" in sql


@pytest.mark.asyncio
async def test_chirp_synthesis_failure_does_not_switch_voices_or_crash(monkeypatch) -> None:
    seen: list[str] = []

    async def fake_google(text: str, voice: ResolvedTtsVoice) -> bytes:
        seen.append(voice.google_voice_name)
        if text.startswith("Thanks"):
            raise RuntimeError("chirp synthesis failed")
        return b"a" * 1600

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
    errors: list[Exception] = []

    async def on_audio(chunk: bytes) -> None:
        sent.append(chunk)

    await tts_facade.generate_and_send_tts(
        "Thanks for calling.",
        config,
        on_audio,
        on_error=errors.append,
    )
    assert seen[0] == "en-US-Chirp3-HD-Charon"
    assert all(name == "en-US-Chirp3-HD-Charon" for name in seen)
    assert "en-US-Neural2-A" not in seen
    assert errors
    assert sent and sent[0].startswith(b"a")


@pytest.mark.asyncio
async def test_chirp_synthesis_total_failure_does_not_raise(monkeypatch) -> None:
    async def boom(text: str, voice: ResolvedTtsVoice) -> bytes:
        raise RuntimeError("chirp synthesis failed")

    monkeypatch.setattr(tts_facade, "_google_synthesize_to_mulaw", boom)
    config = {
        "resolved_tts_voice": ResolvedTtsVoice(
            google_language_code="en-US",
            google_voice_name="en-US-Chirp3-HD-Fenrir",
            model_id=None,
        ),
        "tts_state": {"requests": 0, "chars": 0},
    }

    async def on_audio(chunk: bytes) -> None:
        raise AssertionError("no audio should be sent")

    await tts_facade.generate_and_send_tts("Thanks for calling.", config, on_audio)


@pytest.mark.asyncio
async def test_google_tts_retries_transient_errors(monkeypatch) -> None:
    from google.api_core import exceptions as google_exceptions
    from voice.google_tts import GoogleTtsSynthesizeOptions, synthesize_text_with_retry

    calls = {"n": 0}

    def fake_blocking(text: str, opts: GoogleTtsSynthesizeOptions) -> bytes:
        calls["n"] += 1
        if calls["n"] < 3:
            raise google_exceptions.ServiceUnavailable("try again")
        return b"ok-audio"

    monkeypatch.setattr("voice.google_tts.synthesize_text_blocking", fake_blocking)
    opts = GoogleTtsSynthesizeOptions(
        language_code="en-US",
        voice_name="en-US-Chirp3-HD-Kore",
    )
    audio = await synthesize_text_with_retry(
        "Hello",
        opts,
        max_retries=3,
        base_seconds=0.0,
        max_seconds=0.0,
    )
    assert audio == b"ok-audio"
    assert calls["n"] == 3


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

    # Same phrase on another Chirp voice must miss the first cache entry.
    captured.clear()
    other = ResolvedTtsVoice(
        google_language_code="en-US",
        google_voice_name="en-US-Chirp3-HD-Kore",
        model_id=None,
    )
    await tts_facade._google_synthesize_to_mulaw("Hello there.", other)
    other_opts = captured["opts"]
    assert isinstance(other_opts, GoogleTtsSynthesizeOptions)
    assert other_opts.voice_name == "en-US-Chirp3-HD-Kore"
    assert other_opts.speaking_rate == 1.0
    assert other_opts.pitch is None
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
    assert all("Neural2" not in name for name in wl)
    assert "en-US-Chirp3-HD-Kore" in wl
    assert "en-US-Chirp3-HD-Fenrir" in wl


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

    async def fake_synthesize(text: str, voice: ResolvedTtsVoice) -> bytes:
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
