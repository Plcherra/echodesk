"""Voice pipeline: Deepgram STT -> Grok LLM -> TTS (Google Cloud).

Orchestrates turn-taking, debounce, and delegates calendar fast-path to intent_router
and tool execution to tool_dispatch.
"""

import asyncio
import json
import logging
import re
import time
from collections import deque
from typing import Any, Callable, Awaitable, Optional

from config import settings
from voice.calendar_tools import CALENDAR_TOOLS
from voice.call_lifecycle import (
    conversation_already_ended,
    finish_conversation_and_hangup,
    max_call_duration_seconds,
)
from voice.conversation_state import new_offered_slots_state, new_voice_session
from voice.deepgram_client import create_deepgram_live
from voice.deterministic_turns import resolve_deterministic_turn
from voice.grok_client import chat, chat_with_tools
from voice.intent_router import resolve_calendar_fast_path
from voice.pipeline_constants import (
    FAST_ACK_AVAILABILITY,
    FAST_ACK_BOOKING,
    MAX_HISTORY,
    MIN_CONFIDENCE,
    SHORT_PAUSE_MAX_WORDS,
    COMPOUND_QUESTION_REMINDER,
    VOICE_OUTPUT_INSTRUCTIONS,
    voice_debounce_fallback_ms,
    voice_debounce_ms,
)
from voice.business_faq import deterministic_business_info_reply
from voice.service_info import answer_service_info_question
from voice.pipeline_templates import (
    deterministic_farewell_reply,
    deterministic_post_booking_reply,
    log_availability_guard,
    mark_booking_recap_spoken,
    template_from_tool_result,
    truth_aware_sms_line,
    unavailable_requested_time_reply,
)
from voice.receptionist_booking import (
    booking_confirmation_reply,
    assistant_asked_for_name,
    capture_name_or_reask,
    extract_caller_name,
    first_availability_offer_reply,
    first_slot_datetime,
    is_affirmative_reply,
    is_declining_reply,
    note_name_question_asked,
    rewrite_relative_dates_in_reply,
    spoken_weekday_date,
    us_holiday_name,
)
from supabase_client import create_service_role_client
from voice.pipeline_transcript import (
    assemble_call_transcript,
    asks_business_info_question,
    asks_for_time_list,
    contains_clear_intent,
    extract_date_text_hint,
    extract_time_hint,
    is_farewell_courtesy_intent,
    is_incomplete_transcript,
    should_hangup_after_assistant_reply,
    is_whitelisted_short_utterance,
    normalize_for_whitelist,
    passes_transcript_guard,
)
from voice.slot_selection import (
    invalidate_stale_offered_slots,
    is_new_availability_search_intent,
    recent_offered_slots_present,
    resolve_slot_selection,
    utterance_blocks_immediate_booking,
)
from voice.tool_dispatch import (
    CALENDAR_TOOL_NAMES,
    PRE_TOOL_FILLER_PHRASE,
    make_calendar_tool_exec,
    normalize_tool_args,
)
from voice.tts_facade import (
    generate_and_send_tts,
    interrupt_tts_playback,
    synthesize_to_mulaw_bytes,
    warm_tts_phrase_cache,
)
from voice.trace import mark_voice_event

logger = logging.getLogger(__name__)

# Calls that already played recording consent + greeting. A Telnyx stream reconnect
# must not replay startup audio or the caller hears the opening from scratch.
_startup_audio_played_calls: set[str] = set()


def startup_audio_already_played(call_control_id: str | None) -> bool:
    cid = (call_control_id or "").strip()
    return bool(cid) and cid in _startup_audio_played_calls


def mark_startup_audio_played(call_control_id: str | None) -> None:
    cid = (call_control_id or "").strip()
    if cid:
        _startup_audio_played_calls.add(cid)


def clear_startup_audio_played(call_control_id: str | None) -> None:
    cid = (call_control_id or "").strip()
    if cid:
        _startup_audio_played_calls.discard(cid)

__all__ = [
    "run_voice_pipeline",
    "normalize_tool_args",
    "make_calendar_tool_exec",
    "PRE_TOOL_FILLER_PHRASE",
    "CALENDAR_TOOL_NAMES",
]


def _deterministic_identity_reply(user_text: str, config: dict[str, Any]) -> str | None:
    norm = normalize_for_whitelist(user_text)
    if not norm:
        return None
    asks_name = (
        re.search(r"\bwhat(?:'s| is)\s+your\s+name\b", norm)
        or "who are you" in norm
        or "who am i speaking with" in norm
        or "who am i talking to" in norm
    )
    if not asks_name:
        return None
    identity = (config.get("assistant_identity") or "the receptionist").strip()
    if identity.lower() in {"receptionist", "the receptionist"}:
        return "I'm the receptionist. How can I help?"
    return f"I'm {identity}. How can I help?"


def _last_assistant_text(history: list[dict[str, Any]]) -> str:
    for msg in reversed(history):
        if msg.get("role") == "assistant":
            content = (msg.get("content") or "").strip()
            if content:
                return content
    return ""


async def persist_call_log_transcript(call_control_id: str, transcript: str) -> None:
    """Write the assembled call transcript onto call_logs.transcript."""
    ccid = (call_control_id or "").strip()
    text = (transcript or "").strip()
    if not ccid or not text:
        return
    try:
        supabase = create_service_role_client()
        await asyncio.to_thread(
            lambda: supabase.table("call_logs")
            .update({"transcript": text})
            .eq("call_control_id", ccid)
            .execute()
        )
        logger.info(
            "[voice/stream] call_logs.transcript saved call_control_id=%s chars=%d",
            ccid,
            len(text),
        )
    except Exception as e:
        logger.warning(
            "[voice/stream] failed to save call_logs.transcript call_control_id=%s: %s",
            ccid,
            e,
        )


async def _maybe_mark_consent_played(config: dict[str, Any]) -> None:
    on_consent_played = config.get("on_consent_played")
    if not callable(on_consent_played):
        return
    try:
        if asyncio.iscoroutinefunction(on_consent_played):
            await on_consent_played()
        else:
            on_consent_played()
    except Exception as e:
        logger.warning("[voice/stream] on_consent_played callback failed: %s", e)


def _startup_uses_pocket(config: dict[str, Any]) -> bool:
    voice = config.get("resolved_tts_voice")
    return getattr(voice, "provider", None) == "pocket"


async def _send_startup_audio(
    config: dict[str, Any],
    on_audio: Callable[[bytes], Awaitable[None]],
    on_error: Optional[Callable[[Exception], None]],
    tts_failure_logged: list[bool],
    greeting_prewarm: asyncio.Task | None = None,
) -> None:
    """Play startup consent/greeting in the fastest legally-safe shape."""
    consent_phrase = (config.get("consent_phrase") or "").strip()
    greeting = (config.get("greeting") or "").strip()
    has_consent_callback = callable(config.get("on_consent_played"))

    # Clone synth of the combined notice+greeting is too slow: the caller hears
    # silence, speaks first, then finally gets the recording policy. Play the
    # fixed legal notice on cached Google audio immediately; clone greeting follows.
    if _startup_uses_pocket(config) and consent_phrase and has_consent_callback:
        mark_voice_event(
            config.get("call_control_id"),
            "startup_audio_consent_google_greeting_pocket",
            chars=len(consent_phrase) + len(greeting),
        )
        await generate_and_send_tts(
            consent_phrase,
            config,
            on_audio,
            on_error,
            _tts_failure_logged=tts_failure_logged,
            trace_label="consent",
            force_google=True,
        )
        await _maybe_mark_consent_played(config)
        logger.info("[voice/stream] recording consent sent immediately; clone greeting follows")
        if greeting:
            prepared = None
            if greeting_prewarm is not None:
                try:
                    prepared = await greeting_prewarm
                except Exception as err:
                    logger.warning("[voice/stream] pocket greeting prewarm failed: %s", err)
            await generate_and_send_tts(
                greeting,
                config,
                on_audio,
                on_error,
                _tts_failure_logged=tts_failure_logged,
                trace_label="greeting",
                prepared_audio=prepared or None,
            )
        return

    if consent_phrase and greeting and has_consent_callback and settings.voice_combine_consent_and_greeting:
        startup_text = f"{consent_phrase.rstrip()} {greeting.lstrip()}"
        mark_voice_event(
            config.get("call_control_id"),
            "startup_audio_combined",
            chars=len(startup_text),
        )
        await generate_and_send_tts(
            startup_text,
            config,
            on_audio,
            on_error,
            _tts_failure_logged=tts_failure_logged,
            trace_label="startup_combined",
        )
        await _maybe_mark_consent_played(config)
        logger.info("[voice/stream] recording consent + greeting sent as combined startup audio")
        return

    if consent_phrase and has_consent_callback:
        await generate_and_send_tts(
            consent_phrase,
            config,
            on_audio,
            on_error,
            _tts_failure_logged=tts_failure_logged,
            trace_label="consent",
        )
        await _maybe_mark_consent_played(config)
        logger.info("[voice/stream] recording consent phrase sent; consent marked as played for this call")

    if greeting:
        await generate_and_send_tts(
            greeting,
            config,
            on_audio,
            on_error,
            _tts_failure_logged=tts_failure_logged,
            trace_label="greeting",
        )


async def run_voice_pipeline(
    config: dict[str, Any],
    on_audio: Callable[[bytes], Awaitable[None]],
    on_error: Optional[Callable[[Exception], None]] = None,
) -> tuple[Callable[[bytes], None], Callable[[], Awaitable[None]]]:
    """
    Run the voice pipeline. Returns (send_audio, stop).
    send_audio(chunk) sends audio to Deepgram.
    stop() closes the pipeline.

    Turn-taking: Grok is only called when a user turn is complete (speech_final or UtteranceEnd).
    Debounce prevents duplicate triggers from tiny transcript updates.
    New caller speech cancels any pending or in-flight response.
    """
    system_content = (config.get("system_prompt") or "") + VOICE_OUTPUT_INSTRUCTIONS
    history: list[dict[str, Any]] = [
        {"role": "system", "content": system_content},
    ]
    spoken_turns: list[tuple[str, str]] = []
    if config.get("consent_phrase"):
        spoken_turns.append(("assistant", str(config.get("consent_phrase"))))
    if config.get("greeting"):
        history.append({"role": "assistant", "content": config["greeting"]})
        spoken_turns.append(("assistant", str(config.get("greeting"))))

    def _record_spoken(role: str, content: str) -> None:
        text = (content or "").strip()
        if role in {"user", "assistant"} and text:
            spoken_turns.append((role, text))

    transcript_buffer: list[str] = []
    is_processing = False
    debounce_task: Optional[asyncio.Task] = None
    grok_task: Optional[asyncio.Task] = None
    turn_complete_transcript = ""
    turn_complete_confidence: Optional[float] = None
    last_rich_transcript = ""
    last_rich_transcript_ts = 0.0
    dg_ws: Any = None
    dg_task: Optional[asyncio.Task] = None
    tts_failure_logged: list[bool] = [False]
    tts_state: dict[str, int] = {"requests": 0, "chars": 0}
    config["tts_state"] = tts_state
    config.setdefault("tts_provider", (settings.tts_provider or "google").strip().lower())
    greeting_prewarm: asyncio.Task | None = None
    greeting_text = (config.get("greeting") or "").strip()
    if _startup_uses_pocket(config) and greeting_text:
        greeting_prewarm = asyncio.create_task(synthesize_to_mulaw_bytes(greeting_text, config))

    offered_slots_state = new_offered_slots_state()
    voice_session = new_voice_session()
    config["voice_session"] = voice_session
    pending_turn_queue: deque[tuple[str, Optional[float], int]] = deque()
    dispatch_commit_id_holder: dict[str, Optional[int]] = {"id": None}
    commit_seq = 0
    active_debounce_commit_id: list[Optional[int]] = [None]
    first_final_transcript_seen = False
    last_caller_speech_mono = time.monotonic()
    silence_prompt_played = False
    conversation_closing = False
    silence_task: Optional[asyncio.Task] = None
    max_duration_task: Optional[asyncio.Task] = None
    call_started_mono = time.monotonic()

    def _clear_assistant_audio(reason: str) -> None:
        clear_cb = config.get("clear_assistant_audio")
        if not callable(clear_cb):
            return
        mark_voice_event(config.get("call_control_id"), "assistant_audio_clear_requested", reason=reason)
        try:
            result = clear_cb()
            if asyncio.iscoroutine(result):
                asyncio.create_task(result)
        except Exception as e:
            logger.warning("[voice/stream] clear_assistant_audio callback failed: %s", e)

    def _cancel_pending_response() -> None:
        """Cancel debounce and in-flight Grok. Call when new caller speech arrives."""
        nonlocal debounce_task, grok_task
        if interrupt_tts_playback(config, reason="caller_speech"):
            _clear_assistant_audio("caller_speech")
        if debounce_task and not debounce_task.done():
            debounce_task.cancel()
            debounce_task = None
            logger.info(
                "[TURN_GUARD] dispatch_cancelled reason=new_speech_or_interim commit_id=%s",
                active_debounce_commit_id[0],
            )
            active_debounce_commit_id[0] = None
            logger.debug("[turn] Debounce cancelled (new speech)")
        if grok_task and not grok_task.done():
            grok_task.cancel()
            grok_task = None
            logger.debug("[turn] Grok task cancelled (new speech)")

    def _note_caller_speech() -> None:
        nonlocal last_caller_speech_mono, silence_prompt_played
        last_caller_speech_mono = time.monotonic()
        silence_prompt_played = False

    async def _wait_for_farewell_playback() -> None:
        """Wait until farewell audio should have finished playing on the Telnyx leg."""
        seconds = float(config.get("last_tts_playback_seconds") or 0.0)
        if seconds <= 0:
            return
        wait_for = min(seconds + 0.35, 12.0)
        logger.info(
            "[voice/stream] waiting for farewell playback call_control_id=%s seconds=%.2f",
            config.get("call_control_id"),
            wait_for,
        )
        await asyncio.sleep(wait_for)

    async def _close_after_goodbye(reason: str) -> None:
        nonlocal conversation_closing
        if conversation_closing:
            return
        conversation_closing = True
        await _wait_for_farewell_playback()
        logger.info(
            "[voice/stream] conversation complete; hanging up call_control_id=%s reason=%s",
            config.get("call_control_id"),
            reason,
        )
        mark_voice_event(config.get("call_control_id"), "assistant_hangup", reason=reason)
        await finish_conversation_and_hangup(config.get("call_control_id"), reason=reason)

    async def _silence_watch_loop() -> None:
        nonlocal silence_prompt_played, conversation_closing
        prompt_after = max(0.05, float(settings.voice_silence_prompt_seconds or 20.0))
        hangup_after = max(prompt_after, float(settings.voice_silence_hangup_seconds or 45.0))
        try:
            while not conversation_closing:
                await asyncio.sleep(0.25)
                if conversation_closing or conversation_already_ended(config.get("call_control_id")):
                    return
                if is_processing:
                    continue
                silent_for = time.monotonic() - last_caller_speech_mono
                if silent_for >= hangup_after:
                    goodbye = "I haven't heard anything, so I'll hang up now. Goodbye."
                    _record_spoken("assistant", goodbye)
                    await generate_and_send_tts(
                        goodbye,
                        config,
                        on_audio,
                        on_error,
                        _tts_failure_logged=tts_failure_logged,
                        trace_label="silence_goodbye",
                    )
                    await _close_after_goodbye("silence_timeout")
                    return
                if silent_for >= prompt_after and not silence_prompt_played:
                    silence_prompt_played = True
                    prompt = "Are you still there?"
                    _record_spoken("assistant", prompt)
                    logger.info(
                        "[voice/stream] silence prompt call_control_id=%s silent_for=%.1fs",
                        config.get("call_control_id"),
                        silent_for,
                    )
                    await generate_and_send_tts(
                        prompt,
                        config,
                        on_audio,
                        on_error,
                        _tts_failure_logged=tts_failure_logged,
                        trace_label="silence_prompt",
                    )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("[voice/stream] silence watchdog failed: %s", exc)

    async def _max_duration_loop() -> None:
        nonlocal conversation_closing
        max_seconds = float(max_call_duration_seconds())
        try:
            while not conversation_closing:
                remaining = max_seconds - (time.monotonic() - call_started_mono)
                if remaining <= 0:
                    break
                await asyncio.sleep(min(0.5, remaining))
            if conversation_closing or conversation_already_ended(config.get("call_control_id")):
                if not conversation_closing:
                    await finish_conversation_and_hangup(
                        config.get("call_control_id"),
                        reason="max_duration",
                    )
                return
            closing = "We've reached the maximum call length. Goodbye."
            _record_spoken("assistant", closing)
            logger.warning(
                "[voice/stream] max call duration reached call_control_id=%s max_seconds=%s",
                config.get("call_control_id"),
                int(max_seconds),
            )
            await generate_and_send_tts(
                closing,
                config,
                on_audio,
                on_error,
                _tts_failure_logged=tts_failure_logged,
                trace_label="max_duration_goodbye",
            )
            await _close_after_goodbye("max_duration")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("[voice/stream] max duration timer failed: %s", exc)
            await finish_conversation_and_hangup(config.get("call_control_id"), reason="max_duration")

    async def process_user_input() -> None:
        nonlocal is_processing, grok_task, turn_complete_transcript, turn_complete_confidence, last_caller_speech_mono
        user_text = turn_complete_transcript
        confidence = turn_complete_confidence
        turn_complete_transcript = ""
        turn_complete_confidence = None

        cid = dispatch_commit_id_holder["id"]
        dispatch_commit_id_holder["id"] = None
        logger.info("[TURN_GUARD] dispatch_started path=process commit_id=%s", cid)
        mark_voice_event(config.get("call_control_id"), "dispatch_started", path="process", commit_id=cid)

        config["active_turn_commit_id"] = cid
        is_processing = True
        grok_task = None
        try:
            if conversation_closing or conversation_already_ended(config.get("call_control_id")):
                return
            if user_text and is_farewell_courtesy_intent(user_text):
                fr = deterministic_farewell_reply(user_text)
                history.append({"role": "user", "content": user_text})
                history.append({"role": "assistant", "content": fr})
                _record_spoken("user", user_text)
                _record_spoken("assistant", fr)
                logger.info(
                    "[turn] TTS started commit_id=%s response_len=%d (farewell)",
                    cid,
                    len(fr),
                )
                await generate_and_send_tts(
                    fr,
                    config,
                    on_audio,
                    on_error,
                    _tts_failure_logged=tts_failure_logged,
                    trace_label="farewell",
                )
                await _close_after_goodbye("farewell")
                return

            vs_early = config.get("voice_session") if isinstance(config.get("voice_session"), dict) else {}
            calendar_ready = bool(
                config.get("receptionist_id")
                and config.get("voice_server_api_key")
                and config.get("voice_server_base_url")
            )
            awaiting_name = bool(vs_early.get("awaiting_caller_name")) or assistant_asked_for_name(
                _last_assistant_text(history)
            )
            captured_name = extract_caller_name(
                user_text or "",
                awaiting_name=awaiting_name,
            )
            if captured_name:
                # A direct answer after the name question always overrides an earlier guess.
                vs_early["caller_name"] = captured_name
                if awaiting_name:
                    vs_early["awaiting_caller_name"] = True

            if user_text and vs_early.get("awaiting_holiday_confirm"):
                history.append({"role": "user", "content": user_text})
                _record_spoken("user", user_text)
                if is_declining_reply(user_text):
                    vs_early["awaiting_holiday_confirm"] = False
                    vs_early.pop("pending_booking", None)
                    reply = "No problem. What other day works for you?"
                elif is_affirmative_reply(user_text) or captured_name:
                    vs_early["awaiting_holiday_confirm"] = False
                    vs_early["holiday_confirmed"] = True
                    reply = None
                    pending = vs_early.get("pending_booking") if isinstance(vs_early.get("pending_booking"), dict) else None
                    if pending and calendar_ready:
                        tool_exec = make_calendar_tool_exec(
                            config=config,
                            on_audio=on_audio,
                            on_error=on_error,
                            tts_failure_logged=tts_failure_logged,
                            offered_slots_state=offered_slots_state,
                        )
                        booked = await tool_exec("create_appointment", pending)
                        reply = template_from_tool_result(
                            "create_appointment",
                            booked,
                            requested_date=offered_slots_state.get("last_date_text"),
                            requested_time=None,
                            voice_session=vs_early,
                        )
                    reply = reply or "Can I have your name for the appointment?"
                    if reply == "Can I have your name for the appointment?":
                        note_name_question_asked(vs_early)
                    elif vs_early.get("booking_completed"):
                        mark_booking_recap_spoken(vs_early)
                else:
                    reply = "That's a holiday — still want that appointment?"
                if reply:
                    history.append({"role": "assistant", "content": reply})
                    _record_spoken("assistant", reply)
                    await generate_and_send_tts(
                        reply, config, on_audio, on_error,
                        _tts_failure_logged=tts_failure_logged,
                        trace_label="holiday_confirm",
                    )
                    return

            if user_text and vs_early.get("awaiting_caller_name"):
                history.append({"role": "user", "content": user_text})
                _record_spoken("user", user_text)
                captured_name, reask = capture_name_or_reask(user_text, vs_early)
                if captured_name and not reask:
                    pending = vs_early.get("pending_booking") if isinstance(vs_early.get("pending_booking"), dict) else None
                    reply = None
                    if pending:
                        tool_exec = make_calendar_tool_exec(
                            config=config,
                            on_audio=on_audio,
                            on_error=on_error,
                            tts_failure_logged=tts_failure_logged,
                            offered_slots_state=offered_slots_state,
                        )
                        booked = await tool_exec("create_appointment", pending)
                        reply = template_from_tool_result(
                            "create_appointment",
                            booked,
                            requested_date=offered_slots_state.get("last_date_text"),
                            requested_time=None,
                            voice_session=vs_early,
                        )
                    reply = reply or booking_confirmation_reply(
                        start=vs_early.get("booked_start"),
                        caller_name=captured_name,
                        service_name=vs_early.get("booked_service_name"),
                        price_cents=vs_early.get("booked_price_cents"),
                    )
                    if vs_early.get("booking_completed") or (reply or "").lower().startswith("you're all set"):
                        mark_booking_recap_spoken(vs_early)
                else:
                    reply = reask or "Can I have your name for the appointment?"
                history.append({"role": "assistant", "content": reply})
                _record_spoken("assistant", reply)
                await generate_and_send_tts(
                    reply, config, on_audio, on_error,
                    _tts_failure_logged=tts_failure_logged,
                    trace_label="caller_name",
                )
                return

            identity_reply = _deterministic_identity_reply(user_text, config)
            if identity_reply:
                history.append({"role": "user", "content": user_text})
                history.append({"role": "assistant", "content": identity_reply})
                _record_spoken("user", user_text)
                _record_spoken("assistant", identity_reply)
                logger.info(
                    "[turn] TTS started commit_id=%s response_len=%d (identity_deterministic)",
                    cid,
                    len(identity_reply),
                )
                await generate_and_send_tts(
                    identity_reply,
                    config,
                    on_audio,
                    on_error,
                    _tts_failure_logged=tts_failure_logged,
                    trace_label="identity",
                )
                return

            use_calendar = bool(
                config.get("receptionist_id")
                and config.get("voice_server_api_key")
                and config.get("voice_server_base_url")
            )

            slot_pre_attempted = False
            last_slot_resolution = None
            if user_text and recent_offered_slots_present(offered_slots_state):
                if invalidate_stale_offered_slots(offered_slots_state, user_text):
                    logger.info(
                        "[CALL_DIAG] stale_offered_slots_cleared commit_id=%s transcript=%s",
                        cid,
                        user_text[:120],
                    )
            explicit_datetime_request = bool(
                extract_date_text_hint(user_text or "")
                and extract_time_hint(
                    user_text or "",
                    slot_context=recent_offered_slots_present(offered_slots_state),
                )
            )
            if (
                user_text
                and recent_offered_slots_present(offered_slots_state)
                and not explicit_datetime_request
                and not is_new_availability_search_intent(user_text)
            ):
                slot_pre_attempted = True
                logger.info(
                    "[CALL_DIAG] slot_selection_attempted commit_id=%s transcript=%s recent_slots_present=true",
                    cid,
                    user_text[:120],
                )
                last_slot_resolution = resolve_slot_selection(user_text, offered_slots_state)
                if last_slot_resolution.ok and last_slot_resolution.slot_iso:
                    logger.info(
                        "[CALL_DIAG] slot_selection_resolved commit_id=%s selected_start=%s source=%s",
                        cid,
                        last_slot_resolution.slot_iso[:64],
                        last_slot_resolution.source,
                    )
                elif last_slot_resolution.ambiguous:
                    logger.info(
                        "[CALL_DIAG] slot_selection_rejected commit_id=%s reason=ambiguous recent_slots_present=true",
                        cid,
                    )
                else:
                    logger.info(
                        "[CALL_DIAG] slot_selection_rejected commit_id=%s reason=no_match recent_slots_present=true",
                        cid,
                    )

            slot_booking_bypass_guard = bool(
                last_slot_resolution
                and last_slot_resolution.ok
                and last_slot_resolution.slot_iso
                and use_calendar
            )

            requested_time_hint = extract_time_hint(
                user_text or "",
                slot_context=recent_offered_slots_present(offered_slots_state),
            )
            if (
                use_calendar
                and slot_pre_attempted
                and last_slot_resolution
                and not last_slot_resolution.ok
                and not last_slot_resolution.ambiguous
                and requested_time_hint
                and not utterance_blocks_immediate_booking(user_text or "")
            ):
                reply = unavailable_requested_time_reply(requested_time_hint, offered_slots_state)
                history.append({"role": "user", "content": user_text})
                history.append({"role": "assistant", "content": reply})
                _record_spoken("user", user_text)
                _record_spoken("assistant", reply)
                logger.info(
                    "[CALL_DIAG] unavailable_requested_time_reply commit_id=%s requested_time=%s",
                    cid,
                    requested_time_hint,
                )
                logger.info(
                    "[turn] TTS started commit_id=%s response_len=%d (unavailable_time)",
                    cid,
                    len(reply),
                )
                await generate_and_send_tts(
                    reply,
                    config,
                    on_audio,
                    on_error,
                    _tts_failure_logged=tts_failure_logged,
                    trace_label="unavailable_time",
                )
                return

            if not slot_booking_bypass_guard:
                if not user_text or not passes_transcript_guard(user_text):
                    detail = "empty_transcript" if not user_text else "failed_transcript_guard"
                    preview = repr((user_text or "")[:80])
                    logger.info(
                        "[TURN_GUARD] dispatch_skipped reason=guard_reject commit_id=%s detail=%s preview=%s",
                        cid,
                        detail,
                        preview,
                    )
                    return
                if confidence is not None and confidence < MIN_CONFIDENCE:
                    if not (
                        is_whitelisted_short_utterance(user_text)
                        or contains_clear_intent(user_text)
                    ):
                        logger.info("[TURN_GUARD] dispatch_skipped reason=low_confidence commit_id=%s", cid)
                        return
                    logger.info(
                        "[TURN_GUARD] low_confidence_whitelist_bypass transcript=%s confidence=%.2f",
                        user_text[:80],
                        confidence,
                    )

            vs = config.get("voice_session") or {}
            services = config.get("services") if isinstance(config.get("services"), list) else []
            if not services and config.get("receptionist_id"):
                try:
                    sb = create_service_role_client()
                    services = (
                        sb.table("services")
                        .select("id, name, duration_minutes, price_cents")
                        .eq("receptionist_id", config.get("receptionist_id"))
                        .execute()
                        .data
                        or []
                    )
                    config["services"] = services
                except Exception:
                    services = []
            service_reply = answer_service_info_question(user_text or "", services)
            if service_reply:
                history.append({"role": "user", "content": user_text})
                history.append({"role": "assistant", "content": service_reply})
                _record_spoken("user", user_text)
                _record_spoken("assistant", service_reply)
                await generate_and_send_tts(
                    service_reply,
                    config,
                    on_audio,
                    on_error,
                    _tts_failure_logged=tts_failure_logged,
                    trace_label="service_info",
                )
                return
            faq_reply = deterministic_business_info_reply(user_text or "", config)
            if faq_reply:
                history.append({"role": "user", "content": user_text})
                history.append({"role": "assistant", "content": faq_reply})
                _record_spoken("user", user_text)
                _record_spoken("assistant", faq_reply)
                logger.info(
                    "[turn] TTS started commit_id=%s response_len=%d (business_faq)",
                    cid,
                    len(faq_reply),
                )
                await generate_and_send_tts(
                    faq_reply,
                    config,
                    on_audio,
                    on_error,
                    _tts_failure_logged=tts_failure_logged,
                    trace_label="business_faq",
                )
                return

            dpb = deterministic_post_booking_reply(user_text, vs if isinstance(vs, dict) else {})
            if dpb:
                history.append({"role": "user", "content": user_text})
                history.append({"role": "assistant", "content": dpb})
                _record_spoken("user", user_text)
                _record_spoken("assistant", dpb)
                logger.info(
                    "[turn] TTS started commit_id=%s response_len=%d (post_booking_deterministic)",
                    cid,
                    len(dpb),
                )
                await generate_and_send_tts(
                    dpb,
                    config,
                    on_audio,
                    on_error,
                    _tts_failure_logged=tts_failure_logged,
                    trace_label="post_booking",
                )
                return

            services = config.get("services") if isinstance(config.get("services"), list) else services
            deterministic = resolve_deterministic_turn(
                user_text,
                offered_slots_state=offered_slots_state,
                services=services,
                use_calendar=use_calendar,
                slot_pre_attempted=slot_pre_attempted,
                last_slot_resolution=last_slot_resolution,
                last_assistant_text=_last_assistant_text(history),
            )
            if deterministic.reply:
                history.append({"role": "user", "content": user_text})
                history.append({"role": "assistant", "content": deterministic.reply})
                _record_spoken("user", user_text)
                _record_spoken("assistant", deterministic.reply)
                logger.info(
                    "[turn] TTS started commit_id=%s response_len=%d (deterministic_%s)",
                    cid,
                    len(deterministic.reply),
                    deterministic.reason,
                )
                mark_voice_event(
                    config.get("call_control_id"),
                    "deterministic_turn_reply",
                    commit_id=cid,
                    reason=deterministic.reason,
                )
                await generate_and_send_tts(
                    deterministic.reply,
                    config,
                    on_audio,
                    on_error,
                    _tts_failure_logged=tts_failure_logged,
                    trace_label=f"deterministic_{deterministic.reason}",
                )
                return

            logger.info("[turn] Grok task started transcript=%r", user_text[:80])
            t_turn_start = time.perf_counter()
            logger.info("[BOOKING_LATENCY] turn_start t=%.3f", t_turn_start)

            history.append({"role": "user", "content": user_text})
            _record_spoken("user", user_text)
            if asks_business_info_question(user_text):
                history.append({"role": "system", "content": COMPOUND_QUESTION_REMINDER})
            if len(history) > MAX_HISTORY + 2:
                history[2 : 2 + len(history) - MAX_HISTORY - 2] = []

            if use_calendar:
                fast_tool_name = deterministic.tool_name
                fast_tool_args = deterministic.tool_args
                fast_date = deterministic.requested_date
                fast_time = deterministic.requested_time
                if not fast_tool_name:
                    fp = resolve_calendar_fast_path(
                        user_text,
                        offered_slots_state,
                        slot_pre_attempted=slot_pre_attempted,
                        last_slot_resolution=last_slot_resolution,
                    )
                    fast_tool_name = fp.fast_tool_name
                    fast_tool_args = fp.fast_tool_args
                    fast_date = fp.fast_date
                    fast_time = fp.fast_time

                if fast_tool_name:
                    pre_ack = FAST_ACK_BOOKING if fast_tool_name == "create_appointment" else FAST_ACK_AVAILABILITY
                    logger.info("[CALL_DIAG] pre_ack_sent text=%r", pre_ack)
                    logger.info(
                        "[turn] TTS started commit_id=%s response_len=%d (pre_ack)",
                        cid,
                        len(pre_ack),
                    )
                    await generate_and_send_tts(
                        pre_ack,
                        config,
                        on_audio,
                        on_error,
                        _tts_failure_logged=tts_failure_logged,
                        trace_label="pre_ack",
                    )

                prev_skip_pre_tool = bool(config.get("skip_pre_tool_speech"))
                if fast_tool_name:
                    config["skip_pre_tool_speech"] = True
                tool_exec = make_calendar_tool_exec(
                    config=config,
                    on_audio=on_audio,
                    on_error=on_error,
                    tts_failure_logged=tts_failure_logged,
                    offered_slots_state=offered_slots_state,
                )

                if fast_tool_name:
                    logger.info("[CALL_DIAG] tool_direct_dispatch tool=%s", fast_tool_name)
                    fast_result = await tool_exec(fast_tool_name, fast_tool_args)
                    templated = None
                    if not asks_business_info_question(user_text):
                        templated = template_from_tool_result(
                            fast_tool_name,
                            fast_result,
                            requested_date=fast_date,
                            requested_time=fast_time,
                            voice_session=config.get("voice_session"),
                            list_exact_times=asks_for_time_list(user_text),
                        )
                    if templated:
                        logger.info("[CALL_DIAG] template_response_used type=%s", fast_tool_name)
                        vs_fast = config.get("voice_session") if isinstance(config.get("voice_session"), dict) else {}
                        if fast_tool_name == "create_appointment" and vs_fast.get("booking_completed"):
                            mark_booking_recap_spoken(vs_fast)
                        elif templated == "Can I have your name for the appointment?":
                            note_name_question_asked(vs_fast)
                        history.append({"role": "assistant", "content": templated})
                        _record_spoken("assistant", templated)
                        logger.info(
                            "[turn] TTS started commit_id=%s response_len=%d",
                            cid,
                            len(templated),
                        )
                        t_tts_start = time.perf_counter()
                        logger.info(
                            "[BOOKING_LATENCY] tts_start t=%.3f response_len=%d",
                            t_tts_start,
                            len(templated),
                        )
                        await generate_and_send_tts(
                            templated,
                            config,
                            on_audio,
                            on_error,
                            _tts_failure_logged=tts_failure_logged,
                            trace_label=f"template_{fast_tool_name}",
                        )
                        config["skip_pre_tool_speech"] = prev_skip_pre_tool
                        t_turn_end = time.perf_counter()
                        logger.info(
                            "[BOOKING_LATENCY] turn_end total_ms=%.0f tts_ms=%.0f fast_path=true",
                            (t_turn_end - t_turn_start) * 1000,
                            (t_turn_end - t_tts_start) * 1000,
                        )
                        return
                    logger.info(
                        "[CALL_DIAG] llm_fallback_used reason=template_unavailable tool=%s",
                        fast_tool_name,
                    )
                    config["skip_pre_tool_speech"] = prev_skip_pre_tool

                response = await chat_with_tools(
                    history,
                    CALENDAR_TOOLS,
                    tool_exec,
                    config["grok_api_key"],
                    trace_call_id=config.get("call_control_id"),
                    trace_commit_id=cid,
                )
            else:
                response = await chat(
                    history,
                    config["grok_api_key"],
                    trace_call_id=config.get("call_control_id"),
                    trace_commit_id=cid,
                )

            vs_after = config.get("voice_session") if isinstance(config.get("voice_session"), dict) else {}
            offered = offered_slots_state.get("exact_slots") or offered_slots_state.get("suggested_slots") or []
            faq_after = deterministic_business_info_reply(user_text or "", config)
            if faq_after:
                response = faq_after
                vs_after["just_booked"] = False
            elif vs_after.get("just_booked") and not vs_after.get("booking_recap_spoken"):
                response = booking_confirmation_reply(
                    start=vs_after.get("booked_start"),
                    caller_name=vs_after.get("caller_name"),
                    sms_line=truth_aware_sms_line(vs_after).strip(),
                    service_name=vs_after.get("booked_service_name"),
                    price_cents=vs_after.get("booked_price_cents"),
                )
                mark_booking_recap_spoken(vs_after)
            elif vs_after.get("just_booked"):
                vs_after["just_booked"] = False
            elif vs_after.get("awaiting_holiday_confirm"):
                pending_start = ""
                pending = vs_after.get("pending_booking")
                if isinstance(pending, dict):
                    pending_start = (pending.get("start_time") or pending.get("date_text") or "").strip()
                response = template_from_tool_result(
                    "create_appointment",
                    json.dumps({
                        "success": False,
                        "error": "holiday_confirm_required",
                        "start_time": pending_start,
                    }),
                    requested_date=offered_slots_state.get("last_date_text"),
                    requested_time=None,
                    voice_session=vs_after,
                ) or response
            elif vs_after.get("awaiting_caller_name"):
                response = "Can I have your name for the appointment?"
                note_name_question_asked(vs_after)
            else:
                offered_list = offered if isinstance(offered, list) else []
                response = rewrite_relative_dates_in_reply(response, offered_list)
                looks_like_offer = any(
                    cue in (response or "").lower()
                    for cue in ("available", "opening", "suggested", "which works", "i have")
                )
                if offered_list and looks_like_offer and not asks_business_info_question(user_text or ""):
                    periods = offered_slots_state.get("summary_periods") or []
                    suggested = offered_slots_state.get("suggested_slots") or offered_list
                    spoken_day = ""
                    slot_dt = first_slot_datetime(offered_list)
                    if slot_dt is not None:
                        spoken_day = spoken_weekday_date(slot_dt)
                    holiday = us_holiday_name(slot_dt) if slot_dt is not None else None
                    missing_weekday = bool(spoken_day) and spoken_day.lower() not in (response or "").lower()
                    missing_holiday = bool(holiday) and holiday.lower() not in (response or "").lower()
                    if missing_weekday or missing_holiday:
                        response = first_availability_offer_reply(
                            slots=offered_list,
                            suggested_slots=suggested if isinstance(suggested, list) else offered_list,
                            periods=periods if isinstance(periods, list) else [],
                        )
                    if holiday:
                        vs_after["holiday_mentioned"] = True
            history.append({"role": "assistant", "content": response})
            _record_spoken("assistant", response)
            if use_calendar and offered_slots_state:
                log_availability_guard(response, offered_slots_state)
            logger.info(
                "[turn] TTS started commit_id=%s response_len=%d",
                cid,
                len(response),
            )
            t_tts_start = time.perf_counter()
            logger.info("[BOOKING_LATENCY] tts_start t=%.3f response_len=%d", t_tts_start, len(response))
            await generate_and_send_tts(
                response, config, on_audio, on_error,
                _tts_failure_logged=tts_failure_logged,
                trace_label="llm_response",
            )
            t_turn_end = time.perf_counter()
            logger.info("[BOOKING_LATENCY] turn_end total_ms=%.0f tts_ms=%.0f", (t_turn_end - t_turn_start) * 1000, (t_turn_end - t_tts_start) * 1000)
            if should_hangup_after_assistant_reply(user_text, response):
                await _close_after_goodbye("llm_farewell")
        except asyncio.CancelledError:
            logger.debug("[turn] Grok task cancelled")
            raise
        except Exception as err:
            if on_error:
                on_error(err)
            apology = "I'm sorry, I didn't catch that. Could you repeat that?"
            _record_spoken("assistant", apology)
            logger.info(
                "[turn] TTS started commit_id=%s response_len=%d (error_apology)",
                cid,
                len(apology),
            )
            await generate_and_send_tts(
                apology,
                config,
                on_audio,
                on_error,
                _tts_failure_logged=tts_failure_logged,
                trace_label="error_apology",
            )
        finally:
            config.pop("active_turn_commit_id", None)
            is_processing = False
            last_caller_speech_mono = time.monotonic()
            if pending_turn_queue:
                t2, c2, cid2 = pending_turn_queue.popleft()
                turn_complete_transcript = t2
                turn_complete_confidence = c2
                dispatch_commit_id_holder["id"] = cid2
                logger.info("[TURN_GUARD] dispatch_started path=queued_flush commit_id=%s", cid2)
                mark_voice_event(config.get("call_control_id"), "dispatch_started", path="queued_flush", commit_id=cid2)
                grok_task = asyncio.create_task(process_user_input())

    def _schedule_trigger(alts: list, *, trigger_source: str) -> None:
        """Schedule Grok after debounce. Only one response per user turn."""
        nonlocal debounce_task, turn_complete_transcript, turn_complete_confidence, grok_task, commit_seq

        full_transcript = " ".join(transcript_buffer).strip()
        confidence = alts[0].get("confidence") if alts else None

        logger.debug(
            "[turn] Turn end detected transcript=%r interim_buf_len=%d confidence=%s",
            full_transcript[:50] if full_transcript else "",
            len(transcript_buffer),
            confidence,
        )

        if not full_transcript:
            # speech_final already committed this turn and cleared the buffer.
            # A later Deepgram UtteranceEnd must not cancel the pending debounce.
            if debounce_task and not debounce_task.done():
                logger.debug(
                    "[TURN_GUARD] duplicate_end_ignored trigger_source=%s commit_id=%s",
                    trigger_source,
                    active_debounce_commit_id[0],
                )
                return
            logger.debug("[turn] Trigger skipped: empty transcript")
            transcript_buffer.clear()
            return

        if conversation_closing or conversation_already_ended(config.get("call_control_id")):
            transcript_buffer.clear()
            return

        if debounce_task and not debounce_task.done():
            debounce_task.cancel()
            debounce_task = None

        if is_incomplete_transcript(full_transcript) and not contains_clear_intent(full_transcript):
            logger.info("[TURN_GUARD] incomplete_transcript_wait transcript=%s", full_transcript[:80])
            return

        commit_reason = "default"
        commit_text = full_transcript
        is_short_whitelist = is_whitelisted_short_utterance(full_transcript)
        has_clear_intent = contains_clear_intent(full_transcript)
        has_farewell = is_farewell_courtesy_intent(full_transcript)

        # Prevent short trailing fragments ("hi", "hello") from overriding a richer
        # caller turn that was captured moments earlier.
        now_mono = time.monotonic()
        if is_short_whitelist and last_rich_transcript and (now_mono - last_rich_transcript_ts) <= 8.0:
            commit_text = last_rich_transcript
            commit_reason = "reuse_recent_rich_transcript"
        elif has_clear_intent:
            commit_reason = "clear_intent_final"
        elif has_farewell:
            commit_reason = "farewell_courtesy"
        elif is_short_whitelist:
            commit_reason = "short_whitelist_final"

        transcript_buffer.clear()

        commit_seq += 1
        commit_id = commit_seq
        logger.info(
            "[TURN_GUARD] commit_candidate reason=%s transcript=%s",
            commit_reason,
            commit_text[:120],
        )
        logger.info("[TURN_GUARD] commit_enqueued commit_id=%s", commit_id)
        mark_voice_event(
            config.get("call_control_id"),
            "commit_enqueued",
            commit_id=commit_id,
            reason=commit_reason,
            trigger_source=trigger_source,
            word_count=len(commit_text.lower().split()),
        )

        words = commit_text.lower().split()
        word_count = len(words)

        # Fail-open policy: final short-whitelist, clear-intent, or farewell dispatch immediately.
        if is_short_whitelist or has_clear_intent or has_farewell:
            turn_complete_transcript = commit_text
            turn_complete_confidence = confidence
            if not is_processing:
                dispatch_commit_id_holder["id"] = commit_id
                logger.info(
                    "[TURN_GUARD] dispatch_started path=immediate reason=%s commit_id=%s transcript=%s",
                    commit_reason,
                    commit_id,
                    commit_text[:120],
                )
                mark_voice_event(config.get("call_control_id"), "dispatch_started", path="immediate", commit_id=commit_id, reason=commit_reason)
                grok_task = asyncio.create_task(process_user_input())
            else:
                pending_turn_queue.append((commit_text, confidence, commit_id))
                logger.info(
                    "[TURN_GUARD] dispatch_skipped reason=queued_for_after_processing commit_id=%s transcript=%s",
                    commit_id,
                    commit_text[:120],
                )
            return

        if word_count <= SHORT_PAUSE_MAX_WORDS:
            debounce_ms = voice_debounce_fallback_ms()
            logger.info("[TURN_GUARD] short_utterance_fallback_trigger transcript=%s", commit_text[:80])
        else:
            debounce_ms = voice_debounce_ms()

        snap_text, snap_conf, snap_id = commit_text, confidence, commit_id

        def _on_debounce_done(t: asyncio.Task) -> None:
            nonlocal debounce_task, grok_task, turn_complete_transcript, turn_complete_confidence
            debounce_task = None
            active_debounce_commit_id[0] = None
            if t.cancelled():
                logger.info(
                    "[TURN_GUARD] dispatch_cancelled reason=debounce_task_cancelled commit_id=%s",
                    snap_id,
                )
                return
            turn_complete_transcript = snap_text
            turn_complete_confidence = snap_conf
            if not is_processing:
                dispatch_commit_id_holder["id"] = snap_id
                logger.info(
                    "[TURN_GUARD] dispatch_started path=debounce commit_id=%s debounce_ms=%s",
                    snap_id,
                    debounce_ms,
                )
                mark_voice_event(config.get("call_control_id"), "dispatch_started", path="debounce", commit_id=snap_id, debounce_ms=debounce_ms)
                grok_task = asyncio.create_task(process_user_input())
            else:
                pending_turn_queue.append((snap_text, snap_conf, snap_id))
                logger.info(
                    "[TURN_GUARD] dispatch_skipped reason=queued_after_debounce commit_id=%s",
                    snap_id,
                )

        active_debounce_commit_id[0] = commit_id
        debounce_task = asyncio.create_task(asyncio.sleep(debounce_ms / 1000.0))
        debounce_task.add_done_callback(_on_debounce_done)

    async def on_dg_message(msg: dict) -> None:
        nonlocal transcript_buffer, last_rich_transcript, last_rich_transcript_ts, first_final_transcript_seen

        msg_type = msg.get("type", "Results")

        if msg_type == "UtteranceEnd":
            last_word_end = msg.get("last_word_end")
            if last_word_end == -1:
                logger.debug("[turn] UtteranceEnd ignored (last_word_end=-1, duplicate)")
                return
            logger.debug(
                "[turn] UtteranceEnd received last_word_end=%.2f buffer=%r",
                last_word_end or 0,
                transcript_buffer,
            )
            alts = []
            if isinstance(msg.get("channel"), dict):
                alts = msg["channel"].get("alternatives") or []
            mark_voice_event(config.get("call_control_id"), "utterance_end", source="deepgram_utterance_end")
            _schedule_trigger(alts, trigger_source="utterance_end")
            return

        channel = msg.get("channel")
        if not isinstance(channel, dict):
            channel = {}
        alts = channel.get("alternatives") or []
        transcript = (alts[0].get("transcript") or "").strip() if alts else ""
        is_final = msg.get("is_final") is True
        speech_final = msg.get("speech_final") is True

        logger.debug(
            "[turn] Transcript received is_final=%s speech_final=%s transcript=%r",
            is_final,
            speech_final,
            transcript[:40] if transcript else "",
        )

        if transcript:
            _note_caller_speech()
        if transcript and not speech_final:
            _cancel_pending_response()

        if is_final and transcript:
            transcript_buffer.append(transcript)
            if first_final_transcript_seen:
                mark_voice_event(config.get("call_control_id"), "final_transcript", transcript_len=len(transcript))
            else:
                mark_voice_event(config.get("call_control_id"), "first_final_transcript", transcript_len=len(transcript))
                first_final_transcript_seen = True
            # Save richer final transcripts so short trailing utterances do not erase intent.
            if contains_clear_intent(transcript) or len((transcript or "").split()) >= 5:
                last_rich_transcript = transcript
                last_rich_transcript_ts = time.monotonic()
            if not speech_final and is_whitelisted_short_utterance(transcript):
                logger.info(
                    "[TURN_GUARD] final_short_utterance_trigger transcript=%s",
                    transcript[:80],
                )
                _schedule_trigger(alts, trigger_source="final_short_utterance")
                return

        if speech_final:
            logger.debug("[turn] speech_final=True, scheduling trigger")
            mark_voice_event(config.get("call_control_id"), "speech_final", source="deepgram_results")
            mark_voice_event(config.get("call_control_id"), "utterance_end", source="speech_final")
            _schedule_trigger(alts, trigger_source="speech_final")

    def on_dg_error(err: Exception) -> None:
        logger.error("Deepgram error: %s", err)
        mark_voice_event(config.get("call_control_id"), "deepgram_error", error=str(err))
        if on_error:
            on_error(err)

    dg_ws, dg_task = await create_deepgram_live(
        api_key=config["deepgram_api_key"],
        encoding="mulaw",
        sample_rate=8000,
        on_message=on_dg_message,
        on_error=on_dg_error,
    )
    mark_voice_event(config.get("call_control_id"), "deepgram_connected")

    call_control_id = str(config.get("call_control_id") or "")
    if startup_audio_already_played(call_control_id):
        logger.info(
            "[voice/stream] skipping startup greeting on reconnect call_control_id=%s",
            call_control_id,
        )
        mark_voice_event(call_control_id, "startup_audio_skipped_reconnect")
    else:
        await _send_startup_audio(
            config,
            on_audio,
            on_error,
            tts_failure_logged,
            greeting_prewarm=greeting_prewarm,
        )
        mark_startup_audio_played(call_control_id)
    last_caller_speech_mono = time.monotonic()
    silence_task = asyncio.create_task(_silence_watch_loop())
    max_duration_task = asyncio.create_task(_max_duration_loop())
    if settings.tts_warm_common_phrases:
        asyncio.create_task(warm_tts_phrase_cache(config))

    def send_audio(chunk: bytes) -> None:
        if not dg_ws:
            return

        async def _send_chunk() -> None:
            try:
                await dg_ws.send(chunk)
            except Exception:
                pass

        try:
            asyncio.create_task(_send_chunk())
        except Exception:
            pass

    async def stop() -> None:
        leftover = " ".join(transcript_buffer).strip()
        if leftover:
            _record_spoken("user", leftover)
        elif last_rich_transcript:
            already_recorded = any(
                role == "user" and text == last_rich_transcript for role, text in spoken_turns
            )
            if not already_recorded:
                _record_spoken("user", last_rich_transcript)
        if greeting_prewarm and not greeting_prewarm.done():
            greeting_prewarm.cancel()
        if silence_task and not silence_task.done():
            silence_task.cancel()
        if max_duration_task and not max_duration_task.done():
            max_duration_task.cancel()
        if debounce_task and not debounce_task.done():
            debounce_task.cancel()
        if grok_task and not grok_task.done():
            grok_task.cancel()
        if dg_task and not dg_task.done():
            dg_task.cancel()
        keepalive_task = getattr(dg_ws, "_echodesk_keepalive_task", None) if dg_ws else None
        if keepalive_task and not keepalive_task.done():
            keepalive_task.cancel()
        if dg_ws:
            asyncio.create_task(dg_ws.close())
        transcript = assemble_call_transcript(
            spoken_turns,
            assistant_name=str(config.get("assistant_identity") or "Assistant"),
        )
        await persist_call_log_transcript(str(config.get("call_control_id") or ""), transcript)

    return send_audio, stop
