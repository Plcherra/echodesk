"""Regressions from the Dec 30 launch test call: names, SMS recap, walk-in FAQ."""

from __future__ import annotations

import json

from telnyx.sms_delivery_registry import record_delivery_status
from voice.business_faq import (
    classify_business_info_topic,
    deterministic_business_info_reply,
)
from voice.pipeline_templates import (
    deterministic_post_booking_reply,
    template_from_tool_result,
    truth_aware_sms_line,
)
from voice.receptionist_booking import (
    capture_name_or_reask,
    extract_caller_name,
    guess_caller_name,
)


DEC31_2PM = "2026-12-31T14:00:00-05:00"


def test_explicit_qa_morning_is_accepted_despite_daypart_word():
    assert extract_caller_name("My name is QA Morning.") == "QA Morning"
    assert extract_caller_name("My name is QA Morning.", awaiting_name=True) == "QA Morning"
    assert extract_caller_name("QA Morning", awaiting_name=True) == "QA Morning"


def test_time_and_month_words_are_allowed_in_names():
    assert extract_caller_name("My name is Dawn") == "Dawn"
    assert extract_caller_name("My name is June April") == "June April"
    assert extract_caller_name("My name is Noon", awaiting_name=True) == "Noon"
    assert extract_caller_name("AJ", awaiting_name=True) == "AJ"
    assert extract_caller_name("QA", awaiting_name=True) == "QA"


def test_spelled_out_qa_morning_is_reconstructed():
    assert extract_caller_name("My name is QA Morning. Q-A Morning.", awaiting_name=True) == "QA Morning"
    assert (
        extract_caller_name(
            "QA Morning. That's Q as in Quebec, A as in Alpha, Morning.",
            awaiting_name=True,
        )
        == "QA Morning"
    )
    assert (
        extract_caller_name(
            "Um, it's QA Morning. Q-A, space, M-O-R-N-I-N-G.",
            awaiting_name=True,
        )
        == "QA Morning"
    )


def test_fillers_never_become_part_of_the_name():
    assert extract_caller_name("It's still QA Morning. I've said it a few times now.", awaiting_name=True) == "QA Morning"
    assert extract_caller_name("Um, it's QA Morning.", awaiting_name=True) == "QA Morning"
    assert extract_caller_name("That's QA Morning.", awaiting_name=True) == "QA Morning"
    guessed = guess_caller_name("It's still QA Morning.")
    assert guessed == "QA Morning"
    assert guessed != "Still QA"


def test_explicit_name_answer_wins_over_awaiting_heuristics():
    session = {"caller_name": "Calling To", "awaiting_caller_name": True, "name_ask_count": 1}
    named, reask = capture_name_or_reask("My name is QA Morning.", session)
    assert named == "QA Morning"
    assert reask is None
    assert session["caller_name"] == "QA Morning"


def test_name_question_is_asked_at_most_twice_then_best_guess():
    session = {"awaiting_caller_name": True, "name_ask_count": 1}
    named, reask = capture_name_or_reask("Yes, please.", session)
    assert named is None
    assert reask == "Can I have your name for the appointment?"
    named, reask = capture_name_or_reask("I already told you.", session)
    assert reask is None
    assert named
    assert session["awaiting_caller_name"] is False
    assert session["caller_name"] == named


def test_second_failed_name_attempt_keeps_salvaged_name():
    session = {"awaiting_caller_name": True, "name_ask_count": 1}
    capture_name_or_reask("hmm", session)
    named, reask = capture_name_or_reask("It's still QA Morning.", session)
    assert reask is None
    assert named == "QA Morning"


def test_sms_failure_does_not_repeat_full_recap_or_mention_texts():
    session = {
        "caller_name": "QA Morning",
        "booking_completed": True,
        "booked_start": DEC31_2PM,
        "sms": {
            "attempted": True,
            "api_accepted": True,
            "telnyx_message_id": "msg-launch-1",
        },
    }
    first = template_from_tool_result(
        "create_appointment",
        json.dumps({"success": True, "start": DEC31_2PM, "start_time": DEC31_2PM}),
        requested_date="Thursday, December 31st",
        requested_time="2 pm",
        voice_session=session,
    )
    assert first == "You're all set, QA Morning — Thursday, December 31st at 2 PM."
    assert "text" not in first.lower()
    session["booking_recap_spoken"] = True
    record_delivery_status("msg-launch-1", "delivery_failed")
    assert truth_aware_sms_line(session) == ""
    followup = deterministic_post_booking_reply("That recap looks right. Anything else?", session)
    # "anything else" is a post-booking follow-up; do not repeat the recap or SMS status.
    assert followup == "You're all set. Anything else I can help with?"
    assert "text" not in (followup or "").lower()
    assert "December 31st" not in (followup or "")


def test_sms_api_failure_is_silent_and_recap_is_spoken_once():
    line = truth_aware_sms_line({"sms": {"attempted": True, "api_accepted": False}})
    assert line == ""
    recap = template_from_tool_result(
        "create_appointment",
        json.dumps({"success": True, "start": DEC31_2PM}),
        requested_date=None,
        requested_time=None,
        voice_session={
            "caller_name": "QA Morning",
            "sms": {"attempted": True, "api_accepted": False},
        },
    )
    assert recap is not None
    assert recap.count("You're all set") == 1
    assert "text" not in recap.lower()
    assert "may not arrive" not in recap.lower()


def test_walk_in_question_is_not_classified_as_insurance():
    assert classify_business_info_topic("Do you take walk-ins?") == "walk_in"
    assert classify_business_info_topic("did you catch my question about walk-ins?") == "walk_in"
    assert (
        classify_business_info_topic(
            "I wasn't asking about insurance. I was just wondering if you accept walk-in patients."
        )
        == "walk_in"
    )
    assert classify_business_info_topic("Do you take insurance?") == "insurance"


def test_walk_in_faq_is_graceful_and_offers_a_message():
    reply = deterministic_business_info_reply("Do you take walk-ins?")
    assert reply is not None
    lower = reply.lower()
    assert "walk-in" in lower or "appointment" in lower
    assert "do not have" not in lower
    assert "on file" not in lower
    assert "insurance" not in lower
    assert "message" in lower
    followup = deterministic_business_info_reply(
        "I wasn't asking about insurance. I was just wondering if you accept walk-in patients."
    )
    assert followup is not None
    assert "insurance details" not in followup.lower()
    assert "appointment" in followup.lower()
    after_booking = deterministic_business_info_reply("That recap looks right. Do you take walk-ins?")
    assert after_booking is not None
    assert "You're all set" not in after_booking
    assert "confirmation text" not in after_booking.lower()


def test_configured_walk_in_policy_is_used():
    reply = deterministic_business_info_reply(
        "Do you take walk-ins?",
        {"walk_in_policy": "Walk-ins are welcome before 3 PM"},
    )
    assert reply is not None
    assert "Walk-ins are welcome before 3 PM" in reply
    assert "message" in reply.lower()
    fallback = deterministic_business_info_reply("Do you take walk-ins?", {})
    assert fallback == (
        "We work by appointment, but I can book you the next available time or take a message."
    )


def test_availability_open_question_is_not_treated_as_hours_faq():
    assert (
        deterministic_business_info_reply(
            "Monday, December twenty eighth, twenty twenty six. Could you check if that one's open?"
        )
        is None
    )


def test_unconfigured_refund_parking_insurance_pricing_offer_a_message():
    for question, banned in (
        ("Do you give refunds?", "refund details"),
        ("Is there parking?", "parking details"),
        ("Do you take insurance?", "insurance details"),
        ("How much does a visit cost?", "pricing details"),
    ):
        reply = deterministic_business_info_reply(question)
        assert reply is not None
        lower = reply.lower()
        assert "do not have" not in lower
        assert "on file" not in lower
        assert banned not in lower
        assert "message" in lower
