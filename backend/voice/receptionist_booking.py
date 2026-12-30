"""Smart-receptionist booking helpers: spoken dates, holidays, names, recap."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Optional

_RELATIVE_DATE_RE = re.compile(
    r"\b("
    r"today|tonight|tomorrow|"
    r"(?:in\s+)?(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+days?\s+from\s+now|"
    r"in\s+(?:\d+|one|two|three|four|five|six|seven)\s+days?|"
    r"next\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
    r"this\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
    r")\b",
    re.IGNORECASE,
)

_NAME_STOPWORDS = frozenset({
    "yes", "yeah", "yep", "yup", "no", "nope", "ok", "okay", "sure", "please",
    "thanks", "thank", "you", "hi", "hello", "hey", "book", "booking",
    "appointment", "that", "this", "it", "works", "good", "fine", "great",
    "calling", "looking", "trying", "wondering", "checking", "interested",
    "just", "here", "a", "an", "the", "not", "to", "for", "with", "from",
    "about", "need", "want", "wanted", "gonna", "going", "hoping", "available",
    "availability", "schedule", "scheduling", "reschedule", "cancel",
    "speaking", "said", "few", "times", "now", "again", "already",
})

_NAME_FILLERS = frozenset({
    "um", "uh", "hmm", "er", "ah", "well", "so", "like",
    "it's", "its", "it", "is", "that's", "thats", "that", "this",
    "still", "just", "actually", "yeah", "yes", "please",
    "my", "name", "i'm", "im", "i", "am", "i've", "ive",
    "the", "a", "an",
})

_NON_NAME_GERUNDS = frozenset({
    "calling", "looking", "trying", "wondering", "checking",
    "hoping", "booking", "scheduling", "going", "coming", "saying",
})

_NAME_TOKEN_RE = re.compile(r"^[A-Za-z][A-Za-z'\-]*$")
_MAX_NAME_TOKENS = 3
MAX_NAME_QUESTION_ASKS = 2

_NATO_ALPHABET = {
    "alpha": "A", "bravo": "B", "charlie": "C", "delta": "D", "echo": "E",
    "foxtrot": "F", "golf": "G", "hotel": "H", "india": "I", "juliet": "J",
    "juliett": "J", "kilo": "K", "lima": "L", "mike": "M", "november": "N",
    "oscar": "O", "papa": "P", "quebec": "Q", "romeo": "R", "sierra": "S",
    "tango": "T", "uniform": "U", "victor": "V", "whiskey": "W", "xray": "X",
    "x-ray": "X", "yankee": "Y", "zulu": "Z",
}

_MY_NAME_RE = re.compile(
    r"\b(?:my name is|name's|name is)\s+(.+)$",
    re.IGNORECASE,
)
_THIS_IS_NAME_RE = re.compile(
    r"\bthis is\s+(.+)$",
    re.IGNORECASE,
)
_AWAITING_SELF_ID_RE = re.compile(
    r"\b(?:i am|i'm|it's|it is|that's|that is)\s+(.+)$",
    re.IGNORECASE,
)
_ASKED_FOR_NAME_RE = re.compile(
    r"\b(?:your name|what(?:'s| is) your name|may i have your name|"
    r"can i have your name|who(?:'s| is) this for)\b",
    re.IGNORECASE,
)
_AS_IN_RE = re.compile(r"\b([A-Za-z])\s+as\s+in\s+[A-Za-z\-]+\b", re.IGNORECASE)
_HYPHEN_LETTERS_RE = re.compile(r"\b[A-Za-z](?:\s*-\s*[A-Za-z])+\b")
_SPELLED_SPACE_RE = re.compile(r"\bspace\b", re.IGNORECASE)

_AFFIRM_RE = re.compile(
    r"\b(yes|yeah|yep|yup|sure|ok|okay|please|still want|book it|that works|sounds good|go ahead)\b",
    re.IGNORECASE,
)
_DECLINE_RE = re.compile(
    r"\b(no|nope|don't|do not|another day|different day|other day|not that day)\b",
    re.IGNORECASE,
)


def _ordinal_suffix(day: int) -> str:
    if day % 10 == 1 and day != 11:
        return "st"
    if day % 10 == 2 and day != 12:
        return "nd"
    if day % 10 == 3 and day != 13:
        return "rd"
    return "th"


def parse_slot_datetime(slot: str | None) -> Optional[datetime]:
    raw = (slot or "").strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def spoken_weekday_date(value: datetime | date | str | None) -> str:
    """Speak a concrete calendar date with weekday, e.g. 'Friday, January 1st'."""
    dt: Optional[datetime] = None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        dt = datetime(value.year, value.month, value.day)
    elif isinstance(value, str):
        dt = parse_slot_datetime(value)
        if dt is None:
            try:
                parsed = date.fromisoformat(value.strip()[:10])
                dt = datetime(parsed.year, parsed.month, parsed.day)
            except (ValueError, TypeError):
                return ""
    if dt is None:
        return ""
    return f"{dt.strftime('%A')}, {dt.strftime('%B')} {dt.day}{_ordinal_suffix(dt.day)}"


def spoken_clock_time(value: datetime | str | None) -> str:
    dt = value if isinstance(value, datetime) else parse_slot_datetime(value if isinstance(value, str) else None)
    if dt is None:
        return ""
    hour = dt.hour % 12 or 12
    meridiem = "AM" if dt.hour < 12 else "PM"
    if dt.minute:
        return f"{hour}:{dt.minute:02d} {meridiem}"
    return f"{hour} {meridiem}"


def spoken_slot_datetime(slot: str | None) -> str:
    dt = parse_slot_datetime(slot)
    if dt is None:
        return ""
    day = spoken_weekday_date(dt)
    clock = spoken_clock_time(dt)
    if day and clock:
        return f"{day} at {clock}"
    return day or clock


def first_slot_datetime(slots: list[str] | None) -> Optional[datetime]:
    for slot in slots or []:
        dt = parse_slot_datetime(str(slot))
        if dt is not None:
            return dt
    return None


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    if month == 12:
        last = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        last = date(year, month + 1, 1) - timedelta(days=1)
    offset = (last.weekday() - weekday) % 7
    return last - timedelta(days=offset)


def us_holiday_name(value: datetime | date | str | None) -> Optional[str]:
    """Return a major US holiday name for the resolved calendar date, if any."""
    d: Optional[date] = None
    if isinstance(value, datetime):
        d = value.date()
    elif isinstance(value, date):
        d = value
    elif isinstance(value, str):
        dt = parse_slot_datetime(value)
        if dt is not None:
            d = dt.date()
        else:
            try:
                d = date.fromisoformat(value.strip()[:10])
            except (ValueError, TypeError):
                d = None
    if d is None:
        return None
    if d.month == 1 and d.day == 1:
        return "New Year's Day"
    if d.month == 7 and d.day == 4:
        return "July 4th"
    if d.month == 12 and d.day == 25:
        return "Christmas"
    if d == _last_weekday(d.year, 5, 0):
        return "Memorial Day"
    if d == _nth_weekday(d.year, 9, 0, 1):
        return "Labor Day"
    if d == _nth_weekday(d.year, 11, 3, 4):
        return "Thanksgiving"
    return None


def holiday_mention(value: datetime | date | str | None) -> str:
    name = us_holiday_name(value)
    if not name:
        return ""
    return f"That's {name} — still want it?"


def spoken_slot_list(slots: list[str] | None) -> str:
    """Speak up to three clock times, e.g. '8 AM, 9 AM, or 10 AM'."""
    spoken: list[str] = []
    for slot in (slots or [])[:3]:
        clock = spoken_clock_time(slot)
        if clock:
            spoken.append(clock)
    if not spoken:
        return ""
    if len(spoken) == 1:
        return spoken[0]
    if len(spoken) == 2:
        return f"{spoken[0]} or {spoken[1]}"
    return f"{spoken[0]}, {spoken[1]}, or {spoken[2]}"


def first_availability_offer_reply(
    *,
    slots: list[str],
    suggested_slots: list[str] | None = None,
    periods: list[str] | None = None,
) -> str:
    """Natural first availability offer with weekday, date, and holiday if any."""
    day = spoken_weekday_date(first_slot_datetime(slots) or first_slot_datetime(suggested_slots))
    times = spoken_slot_list(suggested_slots or slots)
    holiday = us_holiday_name(first_slot_datetime(slots) or first_slot_datetime(suggested_slots))
    period_set = {p.lower() for p in (periods or []) if isinstance(p, str)}
    if holiday and day:
        if {"morning", "afternoon"}.issubset(period_set) or len(period_set) >= 2:
            openings = "morning and afternoon openings"
        elif len(period_set) == 1:
            openings = f"{next(iter(period_set))} openings"
        else:
            openings = "openings"
        time_bit = f": {times}" if times else ""
        return f"{day} is {holiday} — I have {openings}{time_bit}. Which works?"
    if day and times:
        return f"On {day} I have {times}. Which works?"
    if day:
        return f"On {day} I have some openings. Which time works?"
    if times:
        return f"I have {times}. Which works?"
    return "What time works for you?"


def is_relative_date_phrase(text: str | None) -> bool:
    raw = " ".join((text or "").split())
    if not raw:
        return False
    if not _RELATIVE_DATE_RE.search(raw):
        return False
    return not re.search(
        r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\b",
        raw,
        re.IGNORECASE,
    )


def rewrite_relative_dates_in_reply(text: str, slots: list[str] | None) -> str:
    """Replace relative date phrases in an LLM reply with the resolved weekday + date."""
    spoken = (text or "").strip()
    concrete = spoken_weekday_date(first_slot_datetime(slots))
    if not spoken or not concrete:
        return spoken
    if concrete.lower() in spoken.lower():
        return spoken

    def _replace(match: re.Match[str]) -> str:
        phrase = match.group(0)
        return f"{phrase}, {concrete}"

    rewritten, n = _RELATIVE_DATE_RE.subn(_replace, spoken, count=3)
    if n:
        return rewritten
    return spoken


def assistant_asked_for_name(text: str | None) -> bool:
    return bool(_ASKED_FOR_NAME_RE.search(text or ""))


def reconstruct_spelled_name(text: str) -> str:
    """Turn letter-spelling asides into name tokens: 'Q-A Morning' -> 'QA Morning'."""
    raw = " ".join((text or "").split())
    if not raw:
        return ""
    raw = _AS_IN_RE.sub(r"\1", raw)

    def _join_hyphen_letters(match: re.Match[str]) -> str:
        parts = [p for p in re.split(r"\s*-\s*", match.group(0)) if p]
        if parts and all(len(p) == 1 and p.isalpha() for p in parts):
            return "".join(parts)
        return match.group(0)

    raw = _HYPHEN_LETTERS_RE.sub(_join_hyphen_letters, raw)
    raw = _SPELLED_SPACE_RE.sub(" ", raw)
    nato_bits: list[str] = []
    rebuilt: list[str] = []
    for word in raw.split():
        key = re.sub(r"[^A-Za-z\-]", "", word).lower()
        letter = _NATO_ALPHABET.get(key)
        if letter:
            nato_bits.append(letter)
            continue
        if nato_bits:
            rebuilt.append("".join(nato_bits))
            nato_bits = []
        rebuilt.append(word)
    if nato_bits:
        rebuilt.append("".join(nato_bits))
    joined: list[str] = []
    letter_run: list[str] = []
    for word in rebuilt:
        token = re.sub(r"[^A-Za-z]", "", word)
        if len(token) == 1 and token.isalpha():
            letter_run.append(token.upper())
            continue
        if letter_run:
            joined.append("".join(letter_run))
            letter_run = []
        joined.append(word)
    if letter_run:
        joined.append("".join(letter_run))
    return " ".join(joined)


def extract_caller_name(text: str, *, awaiting_name: bool = False) -> Optional[str]:
    raw = " ".join((text or "").split()).strip(" .,!?")
    if not raw:
        return None
    spelled = reconstruct_spelled_name(raw)
    # Explicit self-introductions always win over later spelling asides or heuristics.
    for source in (raw, spelled):
        my_name = _MY_NAME_RE.search(source)
        if my_name:
            named = _clean_person_name(my_name.group(1), allow_skip=True)
            if named:
                return named
        this_is = _THIS_IS_NAME_RE.search(source)
        if this_is:
            named = _clean_person_name(this_is.group(1), allow_skip=True)
            if named:
                return named
    if awaiting_name:
        for source in (raw, spelled):
            self_id = _AWAITING_SELF_ID_RE.search(source)
            if self_id:
                named = _clean_person_name(self_id.group(1), allow_skip=True)
                if named:
                    return named
        return _clean_person_name(spelled or raw, allow_skip=True)
    # Opening / mid-call: do not infer from "I'm calling to..." or similar.
    return None


def guess_caller_name(text: str) -> Optional[str]:
    """Best-effort name after failed strict capture; never keep filler words."""
    named = extract_caller_name(text, awaiting_name=True)
    if named:
        return named
    return _clean_person_name(reconstruct_spelled_name(text or ""), allow_skip=True)


def note_name_question_asked(session: dict[str, Any] | None) -> None:
    if not isinstance(session, dict):
        return
    session["name_ask_count"] = int(session.get("name_ask_count") or 0) + 1
    session["awaiting_caller_name"] = True


def capture_name_or_reask(user_text: str, session: dict[str, Any]) -> tuple[Optional[str], Optional[str]]:
    """Accept an explicit name, re-ask once, then keep the best guess or 'Caller'."""
    named = extract_caller_name(user_text or "", awaiting_name=True)
    if named:
        session["caller_name"] = named
        session["awaiting_caller_name"] = False
        return named, None
    if not session.get("name_ask_count"):
        session["name_ask_count"] = 1
    fails = int(session.get("name_fail_count") or 0) + 1
    session["name_fail_count"] = fails
    asks = int(session.get("name_ask_count") or 1)
    if fails >= MAX_NAME_QUESTION_ASKS or asks >= MAX_NAME_QUESTION_ASKS:
        guess = guess_caller_name(user_text or "") or "Caller"
        session["caller_name"] = guess
        session["awaiting_caller_name"] = False
        return guess, None
    note_name_question_asked(session)
    return None, ask_caller_name_reply()


def _title_name_token(token: str) -> str:
    letters = re.sub(r"[^A-Za-z]", "", token)
    if letters.lower() == "qa":
        return "QA"
    if letters.isupper() and 1 < len(letters) <= 3:
        return letters.upper()
    if "-" in token:
        return "-".join(_title_name_token(part) for part in token.split("-") if part)
    return token[:1].upper() + token[1:].lower()


def _clean_person_name(value: str, *, allow_skip: bool = False) -> Optional[str]:
    reconstructed = reconstruct_spelled_name(value)
    first_clause = re.split(r"[.!?]", reconstructed or "", maxsplit=1)[0]
    words = [w for w in re.split(r"\s+", first_clause.strip(" .,!?")) if w]
    if not words:
        words = [w for w in re.split(r"\s+", (reconstructed or "").strip(" .,!?")) if w]
    if not words:
        return None
    cleaned: list[str] = []
    for word in words:
        token = re.sub(r"[^A-Za-z'\-]", "", word)
        if not token:
            if allow_skip:
                continue
            return None
        compact = token.replace("-", "")
        if not compact or not _NAME_TOKEN_RE.match(compact):
            if allow_skip:
                continue
            return None
        lower = compact.lower()
        if lower in _NAME_FILLERS or lower in _NAME_STOPWORDS or lower in _NON_NAME_GERUNDS:
            if allow_skip:
                continue
            return None
        titled = _title_name_token(compact if "-" not in token else token)
        if cleaned and cleaned[-1].lower() == titled.lower():
            continue
        cleaned.append(titled)
        if len(cleaned) >= _MAX_NAME_TOKENS:
            break
    if not cleaned:
        return None
    # Drop a repeated trailing spelling of the same name: "QA Morning QA Morning".
    if len(cleaned) >= 2 and len(cleaned) % 2 == 0:
        half = len(cleaned) // 2
        if [t.lower() for t in cleaned[:half]] == [t.lower() for t in cleaned[half:]]:
            cleaned = cleaned[:half]
    return " ".join(cleaned)


def appointment_summary_for_name(name: str | None) -> str:
    cleaned = (name or "").strip()
    if not cleaned:
        return "Appointment"
    return f"Appointment – {cleaned}"


def format_price_cents(price_cents: Any) -> str | None:
    try:
        cents = int(price_cents)
    except (TypeError, ValueError):
        return None
    if cents <= 0:
        return None
    dollars = cents / 100
    if cents % 100 == 0:
        return f"${int(dollars)}"
    return f"${dollars:.2f}"


def booking_confirmation_reply(
    *,
    start: str | None,
    caller_name: str | None = None,
    sms_line: str = "",
    service_name: str | None = None,
    price_cents: Any = None,
) -> str:
    when = spoken_slot_datetime(start)
    name = (caller_name or "").strip()
    if name and when:
        base = f"You're all set, {name} — {when}."
    elif when:
        base = f"You're all set — {when}."
    elif name:
        base = f"You're all set, {name}."
    else:
        base = "You're all set."
    service = (service_name or "").strip()
    price = format_price_cents(price_cents)
    if service and price:
        base = f"{base} That's {service} for {price}."
    elif service:
        base = f"{base} That's {service}."
    extra = (sms_line or "").strip()
    if extra:
        return f"{base} {extra}"
    return base


def ask_caller_name_reply() -> str:
    return "Can I have your name for the appointment?"


def holiday_confirm_reply(start: str | None) -> str:
    mention = holiday_mention(start)
    when = spoken_slot_datetime(start) or spoken_weekday_date(start)
    if mention and when:
        return f"{when} is available. {mention}"
    if mention:
        return mention
    if when:
        return f"{when} is available. Would you like me to book it?"
    return "Would you like me to book it?"


def is_affirmative_reply(text: str) -> bool:
    return bool(_AFFIRM_RE.search(text or ""))


def is_declining_reply(text: str) -> bool:
    return bool(_DECLINE_RE.search(text or "")) and not is_affirmative_reply(text)


def booking_start_from_result(parsed: dict[str, Any] | None) -> str:
    data = parsed or {}
    for key in ("start_time", "start"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, dict):
            nested = (value.get("dateTime") or value.get("date") or "").strip()
            if nested:
                return nested
    return ""


def apply_caller_name_to_booking_args(args: dict[str, Any], caller_name: str | None) -> dict[str, Any]:
    name = (caller_name or "").strip()
    if not name:
        return args
    updated = dict(args)
    updated["summary"] = appointment_summary_for_name(name)
    notes = (updated.get("notes") or "").strip()
    caller_note = f"Caller: {name}"
    if caller_note.lower() not in notes.lower():
        updated["notes"] = f"{caller_note}. {notes}".strip() if notes else caller_note
    return updated
