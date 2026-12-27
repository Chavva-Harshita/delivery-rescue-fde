
from app.services.agent_response_service import generate_agent_response

test_cases = [
    ("RESCHEDULE_DELIVERY", "en"),
    ("UPDATE_ADDRESS", "hi"),
    ("CONVERT_TO_PREPAID", "hinglish"),
    ("HUMAN_SUPPORT", "ta"),
    ("UNKNOWN", "en"),
]

for intent, language in test_cases:
    response = generate_agent_response(intent, language)

    print(f"\nIntent: {intent}")
    print(f"Language: {language}")
    print(f"Agent: {response}")
