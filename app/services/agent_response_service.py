
RESPONSES = {
    "en": {
        "STOP": "You are opted out. No further automated messages or calls will be sent.",
        "RESCHEDULE_DELIVERY": (
            "Sure! I can help reschedule your delivery. "
            "Which date and time slot would work for you: morning, afternoon, or evening?"
        ),
        "UPDATE_ADDRESS": (
            "No problem! Please share your corrected delivery address "
            "and 6-digit PIN code so I can check serviceability."
        ),
        "ADD_LANDMARK": (
            "Please share a nearby landmark, such as a school, temple, "
            "or shop, to help our delivery partner locate you."
        ),
        "CONVERT_TO_PREPAID": (
            "You can switch your Cash on Delivery order to prepaid. "
            "Would you like me to help you with that?"
        ),
        "HUMAN_SUPPORT": (
            "Of course! I'll arrange for our support team to assist you."
        ),
        "REFUSAL": (
            "I understand. Could you confirm that you no longer want this order delivered?"
        ),
        "DELIVERY_STATUS": (
            "I can help you check your delivery status. "
            "Let me retrieve the latest shipment update."
        ),
        "UNKNOWN": (
            "I'm here to help with your delivery. "
            "Would you like to reschedule, update your address, or check your order status?"
        )
    },

    "hi": {
        "STOP": "Aapko opt out kar diya gaya hai. Ab koi automated message ya call nahi bheja jayega.",
        "RESCHEDULE_DELIVERY": (
            "Bilkul! Main aapki delivery reschedule kar sakta hoon. "
            "Aapko kaunsi date aur time slot convenient rahegi?"
        ),
        "UPDATE_ADDRESS": (
            "Koi baat nahi! Apna correct address aur 6-digit PIN code share kijiye."
        ),
        "ADD_LANDMARK": (
            "Please apne ghar ke paas ka koi landmark share kijiye, "
            "jaise school, mandir ya shop."
        ),
        "CONVERT_TO_PREPAID": (
            "Aap apne Cash on Delivery order ko prepaid mein change kar sakte hain. "
            "Kya aap aisa karna chahenge?"
        ),
        "HUMAN_SUPPORT": (
            "Bilkul! Main aapko hamari support team se connect karne mein help karta hoon."
        ),
        "REFUSAL": (
            "Samajh gaya. Kya aap confirm karte hain ki aap ab ye order deliver nahi karwana chahte?"
        ),
        "DELIVERY_STATUS": (
            "Main aapke order ka latest delivery status check karne mein help karta hoon."
        ),
        "UNKNOWN": (
            "Main aapki delivery mein help kar sakta hoon. "
            "Kya aap delivery reschedule, address update ya order status check karna chahenge?"
        )
    },

    "hinglish": {
        "STOP": "Aapko opt out kar diya gaya hai. Ab koi automated message ya call nahi aayegi.",
        "RESCHEDULE_DELIVERY": (
            "Sure! Aapko delivery kis date aur time slot mein chahiye — morning, afternoon ya evening?"
        ),
        "UPDATE_ADDRESS": (
            "No worries! Apna correct address aur 6-digit pincode share kar do."
        ),
        "ADD_LANDMARK": (
            "Aapke ghar ke paas koi landmark hai? Please share kar do."
        ),
        "CONVERT_TO_PREPAID": (
            "Aap COD ko prepaid mein convert kar sakte ho. Kya aap proceed karna chahoge?"
        ),
        "HUMAN_SUPPORT": (
            "Sure! Main aapko hamari support team se connect karwata hoon."
        ),
        "REFUSAL": (
            "Okay, bas confirm kar do: kya aap ab ye order receive nahi karna chahte?"
        ),
        "DELIVERY_STATUS": (
            "Sure! Main aapke order ka latest delivery status check karta hoon."
        ),
        "UNKNOWN": (
            "Hey! Main aapki delivery mein help kar sakta hoon. "
            "Reschedule karni hai, address update karna hai ya order track karna hai?"
        )
    },

    "ta": {
        "STOP": "உங்களை opt-out செய்யப்பட்டுள்ளது. இனி தானியங்கி செய்திகள் அல்லது அழைப்புகள் அனுப்பப்படாது.",
        "RESCHEDULE_DELIVERY": (
            "நிச்சயமாக! உங்கள் டெலிவரியை மாற்ற உதவுகிறேன். "
            "எந்த தேதி மற்றும் நேரம் உங்களுக்கு வசதியாக இருக்கும்?"
        ),
        "UPDATE_ADDRESS": (
            "பரவாயில்லை! உங்கள் சரியான முகவரி மற்றும் 6 இலக்க PIN குறியீட்டைப் பகிரவும்."
        ),
        "ADD_LANDMARK": (
            "உங்கள் வீட்டிற்கு அருகிலுள்ள அடையாள இடத்தைப் பகிரவும்."
        ),
        "CONVERT_TO_PREPAID": (
            "உங்கள் Cash on Delivery ஆர்டரை prepaid ஆக மாற்றலாம். "
            "அதைச் செய்ய விரும்புகிறீர்களா?"
        ),
        "HUMAN_SUPPORT": (
            "நிச்சயமாக! எங்கள் வாடிக்கையாளர் ஆதரவுக் குழுவுடன் உங்களை இணைக்கிறேன்."
        ),
        "REFUSAL": (
            "புரிகிறது. இந்த ஆர்டரை இனி பெற விரும்பவில்லை என்பதை உறுதிப்படுத்துகிறீர்களா?"
        ),
        "DELIVERY_STATUS": (
            "உங்கள் ஆர்டரின் சமீபத்திய டெலிவரி நிலையைச் சரிபார்க்க உதவுகிறேன்."
        ),
        "UNKNOWN": (
            "உங்கள் டெலிவரிக்கு உதவ நான் இங்கே இருக்கிறேன். "
            "டெலிவரியை மாற்ற வேண்டுமா அல்லது ஆர்டர் நிலையைச் சரிபார்க்க வேண்டுமா?"
        )
    }
}


def generate_agent_response(intent: str, language: str = "en") -> str:
    language = (language or "en").lower().strip()

    if language.startswith("ta"):
        language = "ta"
    elif language.startswith("hi"):
        language = "hi"
    elif language.startswith("hinglish"):
        language = "hinglish"
    else:
        language = "en"

    language_responses = RESPONSES.get(language, RESPONSES["en"])

    return language_responses.get(
        intent,
        language_responses["UNKNOWN"]
    )
