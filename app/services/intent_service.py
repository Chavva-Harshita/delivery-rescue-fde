
import re


def classify_intent(message: str) -> dict:
    """
    Identify what a customer wants using their message.

    Returns:
        A dictionary containing the detected intent.
    """

    # Normalize the message
    text = message.lower().strip()
    text = re.sub(r"\s+", " ", text)

    # Intent patterns
    intent_patterns = {
        "STOP": [
            "stop", "unsubscribe", "opt out", "opt-out", "do not message",
            "don't message", "no more calls", "no more messages", "band karo",
            "sandesh band", "சந்தேகம்"
        ],
        "HUMAN_SUPPORT": [
            "human",
            "real person",
            "customer care",
            "talk to someone",
            "talk to an agent",
            "representative",
            "person se baat",
            "insaan se baat"
        ],

        "REFUSAL": [
            "don't want",
            "do not want",
            "cancel my order",
            "reject the order",
            "return the order",
            "not interested",
            "nahi chahiye",
            "order cancel"
        ],

        "CONVERT_TO_PREPAID": [
            "pay online",
            "online payment",
            "prepaid",
            "pay digitally",
            "upi",
            "online pay"
        ],

        "ADD_LANDMARK": [
            "landmark",
            "near the temple",
            "near the school",
            "near the hospital",
            "nearby landmark"
        ],

        "UPDATE_ADDRESS": [
            "wrong address",
            "change address",
            "update address",
            "address is incorrect",
            "new address",
            "address galat",
            "pata galat"
        ],

        "RESCHEDULE_DELIVERY": [
            "deliver tomorrow",
            "come tomorrow",
            "deliver today",
            "reschedule",
            "another day",
            "different date",
            "not at home",
            "was not home",
            "ghar pe nahi",
            "kal deliver",
            "kal bhej"
        ],

        "DELIVERY_STATUS": [
            "where is my order",
            "track my order",
            "delivery status",
            "where is my parcel",
            "order location",
            "mera order kahan",
            "parcel kahan"
        ]
    }

    # Check each intent
    for intent, keywords in intent_patterns.items():

        for keyword in keywords:

            if keyword in text:
                return {
                    "intent": intent,
                    "confidence": 0.90,
                    "original_message": message
                }

    # No matching intent
    return {
        "intent": "UNKNOWN",
        "confidence": 0.0,
        "original_message": message
    }
