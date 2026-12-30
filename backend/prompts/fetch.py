"""Fetch receptionist prompt from cache or Supabase."""

from __future__ import annotations

import asyncio
import logging
from typing import NamedTuple, Optional

from prompts.builder import CUSTOM_PROMPT_GUARDRAILS, build_receptionist_prompt
from prompts.metrics import inspect_prompt
from prompts.personas import infer_persona_key_from_voice_preset
from voice.constants import DEFAULT_GREETING

logger = logging.getLogger(__name__)


class ReceptionistPrompt(NamedTuple):
    prompt: str
    greeting: str
    voice_id: Optional[str]
    voice_preset_key: Optional[str]
    greeting_source: str
    assistant_identity: str
    voice_clone_id: Optional[str] = None
    pocket_voice_path: Optional[str] = None
    walk_in_policy: Optional[str] = None


_prompt_cache: dict[str, ReceptionistPrompt] = {}
_MAX_PROMPT_CACHE = 1000

DEFAULT = ReceptionistPrompt(
    "You are an AI receptionist. Be helpful and concise.",
    DEFAULT_GREETING,
    None,
    None,
    "fallback",
    "Receptionist",
)


def set_prompt(
    call_control_id: str,
    prompt: str,
    greeting: str,
    voice_id: Optional[str] = None,
    voice_preset_key: Optional[str] = None,
    greeting_source: str = "custom",
    assistant_identity: str = "Receptionist",
    voice_clone_id: Optional[str] = None,
    pocket_voice_path: Optional[str] = None,
) -> None:
    cache_prompt(
        call_control_id,
        ReceptionistPrompt(
            prompt,
            greeting,
            voice_id,
            voice_preset_key,
            greeting_source,
            assistant_identity or "Receptionist",
            voice_clone_id,
            pocket_voice_path,
        ),
    )


def cache_prompt(call_control_id: str, data: ReceptionistPrompt) -> None:
    if call_control_id and len(_prompt_cache) >= _MAX_PROMPT_CACHE:
        try:
            oldest_key = next(iter(_prompt_cache.keys()))
            _prompt_cache.pop(oldest_key, None)
            logger.warning(
                "[CALL_DIAG] prompt_cache_evicted oldest_call_control_id=%s size=%s",
                oldest_key,
                len(_prompt_cache),
            )
        except Exception:
            _prompt_cache.clear()
            logger.warning("[CALL_DIAG] prompt_cache_cleared size_limit=%s", _MAX_PROMPT_CACHE)
    _prompt_cache[call_control_id] = data


def get_cached_prompt(call_control_id: str) -> ReceptionistPrompt | None:
    return _prompt_cache.get(call_control_id)


def clear_cached_prompt(call_control_id: str) -> None:
    """Best-effort cleanup hook (call lifetime)."""
    if not call_control_id:
        return
    _prompt_cache.pop(call_control_id, None)


async def fetch_prompt(receptionist_id: str, supabase) -> ReceptionistPrompt:
    """Fetch prompt for receptionist from Supabase."""
    if not receptionist_id or not receptionist_id.strip():
        return DEFAULT
    return await asyncio.to_thread(_build_from_supabase_sync, receptionist_id, supabase)


def _optional_walk_in_policy(rec: dict, receptionist_id: str, supabase) -> Optional[str]:
    """Read walk_in_policy when the receptionist/business context already has it.

    The column is added by a separate onboarding PR. If it is not present yet,
    keep going without failing the live call.
    """
    direct = rec.get("walk_in_policy")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    try:
        extra = (
            supabase.table("receptionists")
            .select("walk_in_policy")
            .eq("id", receptionist_id)
            .limit(1)
            .execute()
        )
        if extra.data and isinstance(extra.data[0], dict):
            value = extra.data[0].get("walk_in_policy")
            if isinstance(value, str) and value.strip():
                return value.strip()
    except Exception as err:
        logger.debug(
            "[receptionist config] walk_in_policy unavailable receptionist_id=%s error=%s",
            receptionist_id,
            err,
        )
    return None


def _build_from_supabase_sync(receptionist_id: str, supabase) -> ReceptionistPrompt:
    default = DEFAULT
    if not receptionist_id or not receptionist_id.strip():
        return default

    rec_res = supabase.table("receptionists").select(
        "id, name, user_id, phone_number, calendar_id, payment_settings, website_content, "
        "extra_instructions, system_prompt, greeting, voice_id, voice_preset_key, assistant_identity, mode, "
        "bookable_hours, voice_clone_id, business_id"
    ).eq("id", receptionist_id).execute()

    if not rec_res.data or len(rec_res.data) == 0:
        return default

    rec = rec_res.data[0]
    name = rec.get("name", "Receptionist")
    identity = (rec.get("assistant_identity") or "").strip() or name
    voice_preset_key = (rec.get("voice_preset_key") or "").strip() or None
    persona_key = infer_persona_key_from_voice_preset(voice_preset_key)
    is_business = (rec.get("mode") or "personal").strip().lower() == "business"

    from business_profile import (
        assistant_business_context,
        format_assistant_business_context_block,
        load_business_for_receptionist,
    )

    business_row = None
    try:
        business_row = load_business_for_receptionist(supabase, receptionist_id)
    except Exception as err:
        logger.warning("[receptionist config] business lookup failed receptionist_id=%s error=%s", receptionist_id, err)
    business_ctx = assistant_business_context(business_row)
    business_name = business_ctx.get("business_name")
    # Prefer the business sentence from migration 052. Fall back to any
    # receptionist-level value PR #19 already knows how to read.
    walk_in_policy = business_ctx.get("walk_in_policy") or _optional_walk_in_policy(
        rec, receptionist_id, supabase
    )
    business_ctx["walk_in_policy"] = walk_in_policy
    service_required = bool(business_ctx.get("service_required"))

    # Precedence: system_prompt if set, else generated
    custom_prompt = (rec.get("system_prompt") or "").strip()
    if custom_prompt:
        prompt = f"{CUSTOM_PROMPT_GUARDRAILS}\n\nBusiness prompt:\n{custom_prompt}"
        if rec.get("bookable_hours"):
            from scheduling.bookable_hours import format_bookable_hours_for_prompt

            prompt += f"\n\n{format_bookable_hours_for_prompt(rec.get('bookable_hours'))}"
        if (rec.get("extra_instructions") or "").strip():
            prompt += f"\n\nAdditional instructions from the business:\n{rec['extra_instructions'].strip()}"
        prompt += f"\n\n{format_assistant_business_context_block(business_ctx)}"
        if walk_in_policy:
            prompt += f"\n\nWalk-in policy: {walk_in_policy}"
    else:
        services_res = supabase.table("services").select("name, description, price_cents, duration_minutes, category, requires_location, default_location_type").eq("receptionist_id", receptionist_id).execute()
        promos_res = supabase.table("promos").select("description, code, discount_type, discount_value").eq("receptionist_id", receptionist_id).execute()
        rules_res = supabase.table("reminder_rules").select("type, content").eq("receptionist_id", receptionist_id).execute()

        # Solo/personal: staff/locations stay saved but are not used until Business mode.
        staff: list = []
        locations: list = []
        if is_business:
            staff_res = supabase.table("staff").select("name, role, specialties, calendar_id").eq("receptionist_id", receptionist_id).order("name").execute()
            locations_res = supabase.table("locations").select("name, address, notes, hours, calendar_id").eq("receptionist_id", receptionist_id).execute()
            staff = staff_res.data or []
            locations = locations_res.data or []

        services = services_res.data or []
        promos = promos_res.data or []
        reminder_rules = rules_res.data or []

        prompt = build_receptionist_prompt(
            name=identity,
            phone_number=rec.get("phone_number", ""),
            calendar_id=rec.get("calendar_id", "primary") or "primary",
            staff=staff,
            services=services,
            locations=locations,
            promos=promos,
            reminder_rules=reminder_rules,
            payment_settings=rec.get("payment_settings"),
            website_content=rec.get("website_content"),
            extra_instructions=rec.get("extra_instructions"),
            persona_key=persona_key,
            compact=True,
            bookable_hours=rec.get("bookable_hours"),
            business_name=business_name,
            walk_in_policy=walk_in_policy,
            service_required=service_required,
        )

    # Precedence: greeting if set, else default with identity
    custom_greeting = (rec.get("greeting") or "").strip()
    if custom_greeting:
        greeting = custom_greeting
        greeting_source = "custom"
    else:
        if business_name:
            greeting = f"Hello, thanks for calling {business_name}. How can I help you today?"
        else:
            greeting = DEFAULT_GREETING
        greeting_source = "fallback"

    # Precedence: voice_id if set, else None (caller uses env default)
    voice_id = (rec.get("voice_id") or "").strip() or None
    metrics = inspect_prompt(prompt)
    if metrics.violations:
        logger.warning(
            "[PROMPT_METRICS] receptionist_id=%s persona=%s violations=%s",
            receptionist_id,
            persona_key,
            ",".join(metrics.violations),
        )

    logger.info(
        "[receptionist config] receptionist_id=%s prompt_source=%s greeting_source=%s voice_id=%s persona=%s prompt_chars=%s estimated_tokens=%s booking_mentions=%s availability_mentions=%s",
        receptionist_id,
        "custom" if custom_prompt else "generated",
        greeting_source,
        "custom" if voice_id else "env_default",
        persona_key,
        metrics.chars,
        metrics.estimated_tokens,
        metrics.booking_mentions,
        metrics.availability_mentions,
    )
    voice_clone_id = (rec.get("voice_clone_id") or "").strip() or None
    pocket_voice_path = None
    if voice_clone_id:
        try:
            clone_res = (
                supabase.table("voice_clones")
                .select("embedding_path")
                .eq("id", voice_clone_id)
                .limit(1)
                .execute()
            )
            if clone_res.data:
                pocket_voice_path = (clone_res.data[0].get("embedding_path") or "").strip() or None
        except Exception as err:
            logger.warning(
                "[receptionist config] voice_clone lookup failed receptionist_id=%s clone_id=%s error=%s",
                receptionist_id,
                voice_clone_id,
                err,
            )

    return ReceptionistPrompt(
        prompt,
        greeting,
        voice_id,
        voice_preset_key,
        greeting_source,
        identity,
        voice_clone_id,
        pocket_voice_path,
        walk_in_policy,
    )
