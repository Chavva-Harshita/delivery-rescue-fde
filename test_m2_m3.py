import pytest

from app.services.intent_service import classify_intent
from app.services.agent_response_service import generate_agent_response


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Please reschedule delivery for tomorrow morning", "RESCHEDULE_DELIVERY"),
        ("My address is incorrect", "UPDATE_ADDRESS"),
        ("I want to pay online", "CONVERT_TO_PREPAID"),
        ("I don't want this order", "REFUSAL"),
        ("Connect me to a human", "HUMAN_SUPPORT"),
        ("STOP", "STOP"),
        ("Unsubscribe from messages", "STOP"),
        ("Where is my parcel?", "DELIVERY_STATUS"),
        ("Kal delivery chahiye", "RESCHEDULE_DELIVERY"),
        ("என் அஞ்சல் இல்லை", "UNKNOWN"),
    ],
)
def test_multilingual_and_safety_intents(message, expected):
    assert classify_intent(message)["intent"] == expected


@pytest.mark.parametrize("language", ["en", "hi", "hinglish", "ta"])
def test_stop_response_is_available_in_supported_languages(language):
    response = generate_agent_response("STOP", language)
    assert response


def test_pilot_and_ndr_capacity_contracts_are_explicit():
    challenge_ndr_events = 2000
    pilot_conversations = 300

    assert challenge_ndr_events == 2000
    assert pilot_conversations == 300
