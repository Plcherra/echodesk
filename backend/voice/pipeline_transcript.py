"""Transcript normalization, guards, and spoken-intent heuristics for the voice pipeline.

Pure functions only — keeps turn-taking logic testable without Deepgram/Grok.
"""

from __future__ import annotations

import re
from typing import Optional

FILLER_WORDS = frozenset({"um", "uh", "hmm", "eh", "er", "ah", "like", "well", "so"})

# Normalized for matching: lowercase, strip punctuation, collapse spaces (e.g. "9 am" -> "9am").
SHORT_UTTERANCE_WHITELIST = frozenset({
    "hello", "hi", "hey", "yes", "yeah", "yup", "no", "okay", "ok",
    "book", "booking", "pricing", "price", "tomorrow", "today",
    # Daypart preference after availability offer (often low STT confidence).
    "morning", "mornings", "afternoon", "afternoons", "evening", "evenings",
    "the morning", "the afternoon", "the evening",
    "in the morning", "in the afternoon", "in the evening",
    "9am", "9 am", "10am", "10 am", "11am", "11 am", "8am", "8 am",
    "noon", "12 noon", "at noon", "midnight",
    "can you hear me", "you there", "anybody there",
    "book that", "book it", "the first one", "first one", "the second one",
    "second one", "yes that works", "that works", "sounds good",
})

INCOMPLETE_PHRASE_ENDINGS = (
    " to",
    " for",
    " at",
    " on",
    " i want",
    " i wanna",
    " i need",
    " can you",
    " could you",
    " tomorrow at",
    " today at",
)
INCOMPLETE_SINGLE_WORDS = frozenset({"to", "for", "at", "on"})
INTENT_HINTS = (
    "book",
    "appointment",
    "availability",
    "available",
    "spot",
    "tomorrow",
    "today",
    "reschedule",
    "cancel",
    "price",
    "pricing",
)


def normalize_for_whitelist(text: str) -> str:
    """Normalize transcript for whitelist matching: lowercase, strip punctuation, collapse spaces."""
    if not text:
        return ""
    s = (text or "").strip().lower()
    s = re.sub(r"[?!.,;:]+", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def passes_transcript_guard(text: str) -> bool:
    """Allow transcripts that are long enough, in whitelist, or substantive. Reject filler-only."""
    s = (text or "").strip()
    if len(s) < 2:
        return False
    norm = normalize_for_whitelist(s)
    if norm in SHORT_UTTERANCE_WHITELIST:
        return True
    if len(s) == 2 and norm not in SHORT_UTTERANCE_WHITELIST:
        return False
    words = s.lower().split()
    if len(words) == 1 and words[0] in FILLER_WORDS:
        return False
    if len(words) <= 2 and all(w in FILLER_WORDS for w in words):
        return False
    return True


def is_incomplete_transcript(text: str) -> bool:
    """Return True if transcript ends in a dangling phrase and caller likely has more to say."""
    s = (text or "").strip().lower()
    if not s:
        return False
    if s in INCOMPLETE_SINGLE_WORDS:
        return True
    return any(s.endswith(ending) or s == ending.strip() for ending in INCOMPLETE_PHRASE_ENDINGS)


def is_whitelisted_short_utterance(text: str) -> bool:
    """Return True if transcript is a known short complete utterance that should trigger immediately."""
    norm = normalize_for_whitelist(text)
    if not norm:
        return False
    if norm in SHORT_UTTERANCE_WHITELIST:
        return True
    collapsed = norm.replace(" ", "")
    return collapsed in SHORT_UTTERANCE_WHITELIST


def is_farewell_courtesy_intent(text: str) -> bool:
    """Terminal courtesy / goodbye — should dispatch immediately, not sit behind debounce."""
    norm = normalize_for_whitelist(text)
    if not norm:
        return False
    # Avoid matching "good morning" as a booking daypart
    if norm in ("good morning", "morning"):
        return False
    if any(
        p in norm
        for p in (
            "goodbye",
            "bye bye",
            "talk to you later",
            "see you later",
            "take care",
            "have a good one",
        )
    ):
        return True
    if re.search(r"\bbye\b", norm) and len(norm.split()) <= 12:
        return True
    if ("thank" in norm or "thanks" in norm) and any(
        x in norm for x in ("night", "day", "bye", "great", "appreciate")
    ):
        return True
    if "have a great" in norm or "have a good" in norm:
        return True
    return False


def is_caller_done_intent(text: str) -> bool:
    """Caller is wrapping up, including phrases the farewell matcher does not catch."""
    if is_farewell_courtesy_intent(text):
        return True
    norm = normalize_for_whitelist(text)
    if not norm:
        return False
    return any(
        p in norm
        for p in (
            "that's all",
            "thats all",
            "that is all",
            "that's it",
            "thats it",
            "nothing else",
            "no that's all",
            "i'm done",
            "im done",
            "we're done",
            "were done",
            "end the call",
            "hang up",
        )
    )


def is_assistant_closing_reply(text: str) -> bool:
    """Assistant clearly ending the call after a goodbye."""
    norm = normalize_for_whitelist(text)
    if not norm:
        return False
    return any(
        p in norm
        for p in (
            "goodbye",
            "good bye",
            "bye bye",
            "take care",
            "have a great",
            "have a good",
            "talk soon",
            "talk to you later",
        )
    ) or bool(re.search(r"\bbye\b", norm))


def should_hangup_after_assistant_reply(user_text: str, assistant_text: str) -> bool:
    """Hang up when the caller said goodbye or the assistant clearly closed the call."""
    if is_farewell_courtesy_intent(user_text) or is_caller_done_intent(user_text):
        return True
    return is_assistant_closing_reply(assistant_text) and is_caller_done_intent(user_text)


def is_post_booking_followup_message(text: str) -> bool:
    """Common follow-up after booking; should not sit in debounce limbo."""
    norm = normalize_for_whitelist(text)
    if not norm:
        return False
    return any(
        p in norm
        for p in (
            "anything else",
            "any thing else",
            "need to know",
            "is that all",
            "that all",
            "something else",
            "what else",
            "one more thing",
            "anything i should",
        )
    )


def contains_clear_intent(text: str) -> bool:
    """True when transcript clearly expresses booking/help intent."""
    norm = normalize_for_whitelist(text)
    if not norm:
        return False
    if is_post_booking_followup_message(text):
        return True
    # Bare daypart after an availability offer ("afternoons") — treat as intent so
    # debounce / low-confidence guards do not drop the turn into silence.
    if extract_daypart(text) is not None:
        return True
    if extract_time_hint(text) is not None and any(
        h in norm
        for h in (
            "have",
            "available",
            "availability",
            "opening",
            "openings",
            "slot",
            "spot",
            "book",
            "schedule",
        )
    ):
        return True
    if re.search(
        r"\b(do you have|any|anything|anytime|any time)\b.*\b(today|tomorrow|morning|afternoon|evening|time|times)\b",
        norm,
    ):
        return True
    if re.search(r"\bcan you (do|make|book|schedule)\s+(?:me\s+)?(?:for\s+)?\d{1,2}\b", norm):
        return True
    if re.search(r"\b(book|take|pick|choose)\s+(that|it|this|the first|the second|the third)\b", norm):
        return True
    if re.search(r"\b(the )?(first|second|third|fourth) one\b", norm):
        return True
    if any(p in norm for p in ("yes that works", "that works", "works for me", "sounds good", "perfect book it")):
        return True
    if "?" in (text or "") and any(h in norm for h in INTENT_HINTS):
        return True
    return any(h in norm for h in INTENT_HINTS)


_WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
_MONTHS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)
_ORDINAL_ONES = (
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
)
_SPELLED_DAY = (
    r"(?:(?:(?:twenty|thirty)\s+)?(?:"
    + "|".join(_ORDINAL_ONES)
    + r")|tenth|eleventh|twelfth|thirteenth|fourteenth|fifteenth|sixteenth|"
    r"seventeenth|eighteenth|nineteenth|twentieth|thirtieth)"
)
_NUMERIC_ORDINAL_DAY = r"(?:[1-9]|[12]\d|3[01])(?:st|nd|rd|th)"
_NUMERIC_DAY = r"(?:[1-9]|[12]\d|3[01])"
_DAY = rf"(?:{_NUMERIC_ORDINAL_DAY}|{_SPELLED_DAY}|{_NUMERIC_DAY})"
_WEEKDAY_RE = r"\b(?:" + "|".join(_WEEKDAYS) + r")\b"
_MONTH_RE = r"\b(?:" + "|".join(_MONTHS) + r")\b"
_MONTH_DAY_RE = re.compile(rf"{_MONTH_RE}(?:\s+the)?\s+{_DAY}\b")
_WEEKDAY_MONTH_RE = re.compile(rf"{_WEEKDAY_RE}(?:\s*,)?\s+{_MONTH_RE}(?:\s+the)?(?:\s+{_DAY})?")
_THE_DAY_RE = re.compile(rf"\bthe\s+(?:{_NUMERIC_ORDINAL_DAY}|{_SPELLED_DAY})\b(?!\s+one\b)")
_SLASH_DATE_RE = re.compile(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b")
_IN_MONTH_RE = re.compile(rf"\b(?:in|of|for)\s+{_MONTH_RE}\b")


def _normalize_date_text(text: str) -> str:
    """Lowercase, drop punctuation, and split hyphenated ordinals (twenty-eighth)."""
    norm = normalize_for_whitelist(text)
    if not norm:
        return ""
    norm = norm.replace("-", " ")
    return re.sub(r"\s+", " ", norm).strip()


def extract_date_text_hint(text: str) -> Optional[str]:
    """Return a spoken date hint when the caller named a day, including spelled-out ordinals."""
    norm = _normalize_date_text(text)
    if not norm:
        return None
    if "tomorrow" in norm:
        return "tomorrow"
    if "today" in norm:
        return "today"
    relative = re.search(
        r"\b(?:(?:in\s+)?(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+days?\s+from\s+now|"
        r"in\s+(?:\d+|one|two|three|four|five|six|seven)\s+days?)\b",
        norm,
    )
    if relative:
        return relative.group(0)

    for pattern in (
        _WEEKDAY_MONTH_RE,
        _MONTH_DAY_RE,
        _SLASH_DATE_RE,
        _THE_DAY_RE,
        _IN_MONTH_RE,
    ):
        match = pattern.search(norm)
        if match:
            return match.group(0).strip(" ,")

    weekday = re.search(_WEEKDAY_RE, norm)
    if weekday:
        return weekday.group(0)

    # Bare month names except "may", which is also a modal verb ("may I book 10 AM").
    month = re.search(r"\b(?:january|february|march|april|june|july|august|september|october|november|december)\b", norm)
    if month:
        return month.group(0)

    # "the 28th" is handled above; keep a numeric ordinal even without "the".
    ordinal = re.search(rf"\b{_NUMERIC_ORDINAL_DAY}\b", norm)
    if ordinal:
        return ordinal.group(0)

    # Spelled ordinals only count as dates with a month/"the" (handled above) so
    # slot phrases like "the first one" do not look like calendar dates.
    return None


def assemble_call_transcript(
    turns: list[tuple[str, str]],
    *,
    assistant_name: str = "Assistant",
) -> str:
    """Format spoken turns as a readable call transcript."""
    speaker_assistant = (assistant_name or "Assistant").strip() or "Assistant"
    lines: list[str] = []
    for role, content in turns:
        text = " ".join((content or "").split())
        if not text:
            continue
        if role == "user":
            speaker = "Caller"
        elif role == "assistant":
            speaker = speaker_assistant
        else:
            continue
        lines.append(f"{speaker}: {text}")
    return "\n".join(lines)


def extract_daypart(text: str) -> Optional[str]:
    """Return 'morning' | 'afternoon' | 'evening' when the caller names a daypart
    (e.g. 'mornings', 'in the morning', 'the afternoon'). Excludes 'good morning'
    style greetings so pleasantries are not treated as a time-of-day choice."""
    norm = normalize_for_whitelist(text)
    if not norm:
        return None
    if any(g in norm for g in ("good morning", "good afternoon", "good evening")):
        return None
    for daypart in ("morning", "afternoon", "evening"):
        if re.search(rf"\b{daypart}s?\b", norm):
            return daypart
    return None


_NOON_MISHEAR_RE = re.compile(
    r"\b(?:a\s+new|know\s+n|known|noone|noo+n|new)\b",
    re.IGNORECASE,
)
_TIME_SLOT_CONTEXT_RE = re.compile(
    r"\b(?:have|available|availability|opening|openings|slot|slots|book|time|times|"
    r"noon|midnight|do you|how about|what about|around|about)\b",
    re.IGNORECASE,
)


def looks_like_noon_mishearing(text: str) -> bool:
    """True for likely STT mistakes of 'noon' such as 'a new', 'new', or 'know n'."""
    norm = normalize_for_whitelist(text)
    if not norm:
        return False
    if re.search(r"\bnoon\b", norm):
        return False
    return bool(_NOON_MISHEAR_RE.search(norm))


def in_time_slot_context(text: str, *, slot_context: bool = False) -> bool:
    if slot_context:
        return True
    norm = normalize_for_whitelist(text)
    return bool(norm) and bool(_TIME_SLOT_CONTEXT_RE.search(norm))


def extract_time_hint(text: str, *, slot_context: bool = False) -> Optional[str]:
    norm = normalize_for_whitelist(text)
    if not norm:
        return None
    if re.search(r"\bmidnight\b", norm):
        return "12 am"
    if re.search(r"\b(?:noon|12\s*noon)\b", norm):
        return "12 pm"
    if looks_like_noon_mishearing(text) and in_time_slot_context(text, slot_context=slot_context):
        # Bare "new" is too weak unless we already offered slots or the caller asked about a time.
        if slot_context or re.search(r"\b(?:a\s+new|know\s+n|known|noone)\b", norm) or "have" in norm:
            return "12 pm"
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", norm, flags=re.IGNORECASE)
    if m:
        hh = m.group(1)
        mm = m.group(2)
        ampm = m.group(3).lower()
        return f"{hh}:{mm} {ampm}" if mm else f"{hh} {ampm}"
    words = {
        "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
        "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    }
    m2 = re.search(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s*(am|pm)\b", norm)
    if m2:
        return f"{words[m2.group(1)]} {m2.group(2)}"
    m3 = re.search(r"\b(?:twelve|12)\s*(?:pm|p m)?\b", norm)
    if m3 and re.search(r"\b(?:pm|p m|twelve pm|12 pm)\b", norm):
        return "12 pm"
    return None


def is_booking_confirmation_intent(text: str) -> bool:
    norm = normalize_for_whitelist(text)
    if not norm:
        return False
    has_time = extract_time_hint(text) is not None
    wants_booking = any(k in norm for k in ("book", "please", "that works", "works", "schedule"))
    return has_time and wants_booking


def is_availability_intent(text: str) -> bool:
    norm = normalize_for_whitelist(text)
    return any(
        k in norm
        for k in (
            "availability",
            "available",
            "opening",
            "openings",
            "slot",
            "slots",
            "spot",
            "spots",
            "time",
            "times",
            "have",
            "book",
            "tomorrow",
            "today",
        )
    )


# Pleasantries that should get a warm, immediate reply instead of a calendar lookup.
_SMALLTALK_HOW_ARE_YOU = (
    "how are you",
    "how are ya",
    "how you doing",
    "how are things",
    "how's it going",
    "hows it going",
    "how is it going",
    "how have you been",
    "how do you do",
    "hope you are well",
    "hope youre well",
    "hope you're well",
)

# Any of these present means it is a real request, not just a greeting.
_SMALLTALK_BOOKING_CUES = (
    "book",
    "appointment",
    "schedule",
    "availability",
    "available",
    "opening",
    "slot",
    "spot",
    "reschedule",
    "cancel",
    "price",
    "pricing",
    "cost",
    "quote",
    "check",
    "free",
)


def is_courtesy_how_are_you(text: str) -> bool:
    """True when the caller asks a 'how are you' style pleasantry."""
    norm = normalize_for_whitelist(text)
    return bool(norm) and any(p in norm for p in _SMALLTALK_HOW_ARE_YOU)


def is_smalltalk_greeting(text: str) -> bool:
    """True for a pure greeting / pleasantry with no booking or time intent.

    Example: "hi Eve, how are you today" — must NOT trigger a calendar lookup.
    Conservative by design: any concrete time or booking cue makes this False so
    genuine requests still reach the calendar fast path.
    """
    norm = normalize_for_whitelist(text)
    if not norm:
        return False
    # A concrete time (e.g. "9am") or booking cue means this is a real request.
    if extract_time_hint(text) is not None:
        return False
    if any(cue in norm for cue in _SMALLTALK_BOOKING_CUES):
        return False
    # "how are you" style pleasantries are smalltalk even if they contain a date word.
    if is_courtesy_how_are_you(text):
        return True
    # A short greeting opener with no date word (e.g. "hi eve", "hello there").
    words = norm.split()
    if not words:
        return False
    starts_greeting = words[0] in (
        "hi",
        "hello",
        "hey",
        "heya",
        "howdy",
        "yo",
    ) or norm.startswith(("good morning", "good afternoon", "good evening"))
    return starts_greeting and len(words) <= 4 and extract_date_text_hint(text) is None


_BUSINESS_INFO_PHRASES = (
    "walk in",
    "walk-in",
    "walkins",
    "walk ins",
    "refund",
    "refunds",
    "price",
    "prices",
    "pricing",
    "how much",
    "how long",
    "hours",
    "address",
    "located",
    "location",
    "parking",
    "insurance",
    "cancel policy",
    "cancellation",
)


def asks_business_info_question(text: str) -> bool:
    """True when the caller asks about business policy or off-menu details."""
    raw = text or ""
    norm = normalize_for_whitelist(raw)
    if not norm:
        return False
    if any(phrase in norm for phrase in _BUSINESS_INFO_PHRASES):
        return True
    if "?" in raw and any(
        cue in norm
        for cue in (
            "do you",
            "can i",
            "could i",
            "what is",
            "what's",
            "whats",
            "where is",
            "where's",
            "wheres",
            "are you",
        )
    ):
        # Availability questions like "do you have Tuesday at 2?" are scheduling, not policy.
        if any(
            sched in norm
            for sched in (
                "have",
                "available",
                "availability",
                "opening",
                "slot",
                "book",
                "appointment",
            )
        ) and not any(phrase in norm for phrase in _BUSINESS_INFO_PHRASES):
            return False
        return True
    return False


def asks_for_time_list(text: str) -> bool:
    norm = normalize_for_whitelist(text)
    if not norm:
        return False
    return any(
        p in norm
        for p in (
            "what time",
            "what times",
            "which time",
            "which times",
            "what slots",
            "which slots",
            "what openings",
            "which openings",
            "times do you have",
            "time do you have",
        )
    )
