"""Google Cloud Text-to-Speech synthesis (telephony μ-law 8 kHz and preview MP3)."""

from __future__ import annotations

import asyncio
import logging
import random
import re
from dataclasses import dataclass

from google.api_core import exceptions as google_exceptions
from google.cloud import texttospeech_v1 as tts

logger = logging.getLogger(__name__)

_tts_client: tts.TextToSpeechClient | None = None
_SSML_TAG_RE = re.compile(r"<[^>]+>")
CHIRP3_HD_MIN_SPEAKING_RATE = 0.25
CHIRP3_HD_MAX_SPEAKING_RATE = 2.0


def is_chirp3_hd_voice(voice_name: str | None) -> bool:
    """True for Google Chirp 3 HD voice names such as en-US-Chirp3-HD-Charon."""
    vn = (voice_name or "").strip().upper().replace("_", "-")
    return "CHIRP3-HD" in vn or "CHIRP-3-HD" in vn


def clamp_chirp_speaking_rate(rate: float) -> float:
    """Chirp 3 HD speaking_rate is supported in 0.25–2.0 for this telephony path."""
    try:
        value = float(rate)
    except (TypeError, ValueError):
        value = 1.0
    return min(CHIRP3_HD_MAX_SPEAKING_RATE, max(CHIRP3_HD_MIN_SPEAKING_RATE, value))


def plain_text_from_ssml(ssml: str) -> str:
    """Strip tags so Chirp 3 HD can speak SSML as plain text."""
    text = _SSML_TAG_RE.sub(" ", ssml or "")
    return " ".join(text.split())


def get_tts_client() -> tts.TextToSpeechClient:
    """Process-wide client (thread-safe for sync calls via to_thread)."""
    global _tts_client
    if _tts_client is None:
        _tts_client = tts.TextToSpeechClient()
    return _tts_client


@dataclass(frozen=True)
class GoogleTtsSynthesizeOptions:
    """Options for a single Google TTS request."""

    language_code: str
    voice_name: str
    speaking_rate: float = 1.0
    pitch: float | None = 0.0
    audio_encoding: str = "MULAW"  # MULAW | MP3 | LINEAR16
    sample_rate_hertz: int = 8000
    ssml_gender: int | None = None  # tts.SsmlVoiceGender


def _voice_params(opts: GoogleTtsSynthesizeOptions) -> tts.VoiceSelectionParams:
    gender = opts.ssml_gender
    if gender is None:
        # SSML_VOICE_GENDER_UNSPECIFIED lets the API use the voice's default
        gender = tts.SsmlVoiceGender.SSML_VOICE_GENDER_UNSPECIFIED
    return tts.VoiceSelectionParams(
        language_code=opts.language_code,
        name=opts.voice_name,
        ssml_gender=gender,
    )


def _audio_config(opts: GoogleTtsSynthesizeOptions) -> tts.AudioConfig:
    enc = (opts.audio_encoding or "MULAW").upper()
    if enc == "MULAW":
        ae = tts.AudioEncoding.MULAW
    elif enc == "MP3":
        ae = tts.AudioEncoding.MP3
    elif enc == "LINEAR16":
        ae = tts.AudioEncoding.LINEAR16
    else:
        raise ValueError(f"Unsupported audio_encoding: {opts.audio_encoding}")
    kwargs: dict[str, object] = {
        "audio_encoding": ae,
        "sample_rate_hertz": opts.sample_rate_hertz,
        "speaking_rate": opts.speaking_rate,
    }
    # Chirp 3 HD does not support pitch. Omit the field entirely for those voices.
    if not is_chirp3_hd_voice(opts.voice_name) and opts.pitch is not None:
        kwargs["pitch"] = opts.pitch
    return tts.AudioConfig(**kwargs)


def assert_voice_allowed(
    voice_name: str,
    *,
    allowlist: frozenset[str],
    allow_premium_tiers: bool,
) -> None:
    """Raise ValueError if voice is not allowlisted or violates tier policy."""
    vn = (voice_name or "").strip()
    if not vn:
        raise ValueError("empty Google TTS voice name")
    if allowlist and vn not in allowlist:
        raise ValueError(f"voice not in allowlist: {vn}")
    if not allow_premium_tiers:
        upper = vn.upper()
        # Chirp 3 HD is a supported receptionist family; Studio and other Chirp tiers stay gated.
        if is_chirp3_hd_voice(vn):
            return
        if "STUDIO" in upper or "CHIRP" in upper:
            raise ValueError(f"premium-tier voice blocked (set GOOGLE_TTS_ALLOW_PREMIUM_TIERS): {vn}")


class EmptyTtsAudioError(RuntimeError):
    """Google TTS returned no audio bytes."""


def _synthesize_blocking(
    client: tts.TextToSpeechClient,
    *,
    synthesis_input: tts.SynthesisInput,
    voice: tts.VoiceSelectionParams,
    audio_config: tts.AudioConfig,
) -> bytes:
    response = client.synthesize_speech(
        input=synthesis_input,
        voice=voice,
        audio_config=audio_config,
    )
    audio = response.audio_content or b""
    if not audio:
        raise EmptyTtsAudioError("Google TTS returned empty audio")
    return audio


def synthesis_input_for_text(text: str, voice_name: str) -> tts.SynthesisInput:
    """Build synthesis input. Chirp 3 HD always uses plain text (no SSML)."""
    _ = voice_name  # Chirp and Neural2 live path both send plain text.
    return tts.SynthesisInput(text=text or "")


def synthesis_input_for_ssml(ssml: str, voice_name: str) -> tts.SynthesisInput:
    """Chirp 3 HD has limited SSML; send stripped plain text instead."""
    if is_chirp3_hd_voice(voice_name):
        return tts.SynthesisInput(text=plain_text_from_ssml(ssml))
    return tts.SynthesisInput(ssml=ssml or "")


def synthesize_text_blocking(text: str, opts: GoogleTtsSynthesizeOptions) -> bytes:
    """Synchronous synthesis from plain text (blocking). Uses shared client."""
    client = get_tts_client()
    inp = synthesis_input_for_text(text, opts.voice_name)
    return _synthesize_blocking(
        client,
        synthesis_input=inp,
        voice=_voice_params(opts),
        audio_config=_audio_config(opts),
    )


def synthesize_ssml_blocking(ssml: str, opts: GoogleTtsSynthesizeOptions) -> bytes:
    """Synchronous synthesis from SSML (blocking). Chirp 3 HD uses plain text."""
    client = get_tts_client()
    inp = synthesis_input_for_ssml(ssml, opts.voice_name)
    return _synthesize_blocking(
        client,
        synthesis_input=inp,
        voice=_voice_params(opts),
        audio_config=_audio_config(opts),
    )


def _is_retryable(err: BaseException) -> bool:
    if isinstance(err, (EmptyTtsAudioError, TimeoutError, ConnectionError, asyncio.TimeoutError)):
        return True
    if isinstance(err, OSError) and not isinstance(err, (FileNotFoundError, PermissionError)):
        return True
    return isinstance(
        err,
        (
            google_exceptions.TooManyRequests,
            google_exceptions.ResourceExhausted,
            google_exceptions.ServiceUnavailable,
            google_exceptions.InternalServerError,
            google_exceptions.DeadlineExceeded,
            google_exceptions.Aborted,
            google_exceptions.BadGateway,
            google_exceptions.GatewayTimeout,
            google_exceptions.RetryError,
        ),
    )


async def _synthesize_with_retry(
    *,
    kind: str,
    voice_name: str,
    synthesize,
    max_retries: int,
    base_seconds: float,
    max_seconds: float,
) -> bytes:
    """Run blocking synthesis in a thread with exponential backoff + jitter."""
    retries = max(0, int(max_retries))
    attempt = 0
    while True:
        try:
            audio = await asyncio.to_thread(synthesize)
            if not audio:
                raise EmptyTtsAudioError("Google TTS returned empty audio")
            if attempt:
                logger.info(
                    "[Google TTS] %s recovered voice=%s attempts=%s bytes=%s",
                    kind,
                    voice_name,
                    attempt + 1,
                    len(audio),
                )
            return audio
        except asyncio.CancelledError:
            raise
        except Exception as err:
            attempt += 1
            if attempt > retries or not _is_retryable(err):
                logger.error(
                    "[Google TTS] %s failed voice=%s attempt=%s/%s retryable=%s error=%s",
                    kind,
                    voice_name,
                    attempt,
                    retries + 1,
                    _is_retryable(err),
                    err,
                )
                raise
            cap = min(max_seconds, base_seconds * (2 ** (attempt - 1)))
            delay = random.uniform(0, max(0.0, cap))
            logger.warning(
                "[Google TTS] %s retryable error voice=%s attempt=%s/%s: %s; sleeping %.2fs",
                kind,
                voice_name,
                attempt,
                retries,
                err,
                delay,
            )
            await asyncio.sleep(delay)


async def synthesize_text_with_retry(
    text: str,
    opts: GoogleTtsSynthesizeOptions,
    *,
    max_retries: int,
    base_seconds: float,
    max_seconds: float,
) -> bytes:
    """Run blocking synthesis in a thread with exponential backoff + jitter."""
    return await _synthesize_with_retry(
        kind="text",
        voice_name=opts.voice_name,
        synthesize=lambda: synthesize_text_blocking(text, opts),
        max_retries=max_retries,
        base_seconds=base_seconds,
        max_seconds=max_seconds,
    )


async def synthesize_ssml_with_retry(
    ssml: str,
    opts: GoogleTtsSynthesizeOptions,
    *,
    max_retries: int,
    base_seconds: float,
    max_seconds: float,
) -> bytes:
    return await _synthesize_with_retry(
        kind="ssml",
        voice_name=opts.voice_name,
        synthesize=lambda: synthesize_ssml_blocking(ssml, opts),
        max_retries=max_retries,
        base_seconds=base_seconds,
        max_seconds=max_seconds,
    )
