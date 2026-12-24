
from app.database import SessionLocal
from app.models import NDR, Conversation, Message


def start_eval_conversation(ndr_event):

    db = SessionLocal()

    try:
        ndr_id = ndr_event["ndr_id"]

        # Check whether this NDR is already stored
        ndr = db.get(NDR, ndr_id)

        if not ndr:
            customer = ndr_event.get("customer") or {}
            address = ndr_event.get("address") or {}

            ndr = NDR(
                ndr_id=ndr_id,
                awb=ndr_event.get("awb"),
                brand=ndr_event.get("brand"),
                reason_code=ndr_event.get("reason_code"),
                courier_remark=ndr_event.get("courier_remark"),
                attempt_no=ndr_event.get("attempt_no"),
                attempted_at=ndr_event.get("attempted_at"),
                payment_mode=ndr_event.get("payment_mode"),
                cod_amount=ndr_event.get("cod_amount"),
                customer_name=customer.get("name"),
                customer_phone=customer.get("phone"),
                preferred_language=customer.get("preferred_language"),
                address_line1=address.get("line1"),
                city=address.get("city"),
                pincode=address.get("pincode"),
                items=ndr_event.get("items", [])
            )

            db.add(ndr)
            db.flush()

        # Create a new conversation
        language = (
            ndr.preferred_language
            or "en"
        )

        conversation = Conversation(
            ndr_id=ndr_id,
            language=language,
            status="open",
            human_takeover=False
        )

        db.add(conversation)
        db.flush()

        # Initial customer-facing greeting
        greeting = Message(
            conversation_id=conversation.conversation_id,
            sender="agent",
            message_text=(
                f"Hello! We noticed a delivery attempt "
                f"for your {ndr.brand or 'order'} was unsuccessful. "
                "Would you like us to help arrange another delivery?"
            )
        )

        db.add(greeting)
        db.commit()
        db.refresh(conversation)

        return {
            "conversation_id": conversation.conversation_id,
            "messages": [
                {"text": greeting.message_text}
            ]
        }

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


def save_eval_customer_message(conversation_id, text):

    db = SessionLocal()

    try:
        conversation = db.get(
            Conversation,
            conversation_id
        )

        if not conversation:
            raise ValueError("Conversation not found")

        if conversation.status != "open":
            raise ValueError("Conversation is not open")

        if conversation.human_takeover:
            raise ValueError("Conversation is assigned to a human")

        message = Message(
            conversation_id=conversation_id,
            sender="customer",
            message_text=text
        )

        db.add(message)
        db.commit()

        return {
            "conversation_id": conversation_id,
            "customer_message": text,
            "saved": True
        }

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()
