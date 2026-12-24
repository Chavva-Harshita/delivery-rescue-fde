
from datetime import datetime, timezone

from app.database import SessionLocal
from app.models import NDR, Conversation, Message


def create_conversation(ndr_id, language="en"):

    db = SessionLocal()

    try:
        # Verify that the NDR exists
        ndr = db.get(NDR, ndr_id)

        if not ndr:
            raise ValueError("NDR not found")

        conversation = Conversation(
            ndr_id=ndr_id,
            language=language,
            status="open",
            human_takeover=False
        )

        db.add(conversation)
        db.commit()
        db.refresh(conversation)

        return {
            "conversation_id": conversation.conversation_id,
            "ndr_id": conversation.ndr_id,
            "status": conversation.status,
            "language": conversation.language
        }

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


def add_message(conversation_id, sender, message_text):

    db = SessionLocal()

    try:
        conversation = db.get(Conversation, conversation_id)

        if not conversation:
            raise ValueError("Conversation not found")

        if conversation.status != "open":
            raise ValueError("Conversation is not open")

        if conversation.human_takeover:
            raise ValueError("Conversation is currently handled by a human")

        message = Message(
            conversation_id=conversation_id,
            sender=sender,
            message_text=message_text
        )

        db.add(message)
        db.commit()
        db.refresh(message)

        return {
            "message_id": message.message_id,
            "conversation_id": message.conversation_id,
            "sender": message.sender,
            "message_text": message.message_text,
            "created_at": message.created_at.isoformat()
        }

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


def get_conversation_history(conversation_id):

    db = SessionLocal()

    try:
        conversation = db.get(Conversation, conversation_id)

        if not conversation:
            raise ValueError("Conversation not found")

        messages = (
            db.query(Message)
            .filter(Message.conversation_id == conversation_id)
            .order_by(Message.message_id.asc())
            .all()
        )

        return {
            "conversation_id": conversation.conversation_id,
            "ndr_id": conversation.ndr_id,
            "status": conversation.status,
            "language": conversation.language,
            "human_takeover": conversation.human_takeover,
            "messages": [
                {
                    "message_id": msg.message_id,
                    "sender": msg.sender,
                    "message_text": msg.message_text,
                    "created_at": (
                        msg.created_at.isoformat()
                        if msg.created_at else None
                    )
                }
                for msg in messages
            ]
        }

    finally:
        db.close()
