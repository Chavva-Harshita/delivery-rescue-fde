
from app.services.intent_service import classify_intent


test_messages = [
    "Please deliver tomorrow",
    "My address is incorrect",
    "I want to pay online",
    "Where is my order?",
    "Connect me to a human",
    "Mujhe kal delivery chahiye",
    "I don't want this order"
]


for message in test_messages:

    result = classify_intent(message)

    print("\nCustomer:", message)
    print("Detected intent:", result["intent"])
