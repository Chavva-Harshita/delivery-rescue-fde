
from sqlalchemy import ( # type: ignore
    Column,
    String,
    Integer,
    Text,
    DateTime,
    func
)
from sqlalchemy.types import JSON # type: ignore

from app.database import Base
from sqlalchemy import Boolean, ForeignKey # type: ignore
from sqlalchemy.orm import relationship # type: ignore
import uuid


class NDR(Base):

    __tablename__ = "ndr_events"

    # Unique identifier prevents duplicate NDR records
    ndr_id = Column(String(50), primary_key=True)

    # Shipment information
    awb = Column(String(50), nullable=False, index=True)
    brand = Column(String(100))
    reason_code = Column(String(100), index=True)
    courier_remark = Column(Text)

    # Delivery attempt information
    attempt_no = Column(Integer)
    attempted_at = Column(String(50))

    # Payment information
    payment_mode = Column(String(30))
    cod_amount = Column(Integer)

    # Customer information
    customer_name = Column(String(150))
    customer_phone = Column(String(20))
    preferred_language = Column(String(20))

    # Address information
    address_line1 = Column(Text)
    city = Column(String(100))
    pincode = Column(String(10))

    # Product information
    items = Column(JSON)

    # Database timestamps
    ingested_at = Column(
        DateTime,
        server_default=func.now()
    )

    updated_at = Column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now()
    )
        # One NDR can have multiple conversations
    conversations = relationship(
        "Conversation",
        back_populates="ndr"
    )

class Conversation(Base):

    __tablename__ = "conversations"

    # Unique conversation identifier
    conversation_id = Column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    # Link conversation to an NDR record
    ndr_id = Column(
        String(50),
        ForeignKey("ndr_events.ndr_id"),
        nullable=False,
        index=True
    )

    # Conversation state
    status = Column(
        String(30),
        default="open",
        nullable=False
    )

    language = Column(
        String(20),
        default="en"
    )

    human_takeover = Column(
        Boolean,
        default=False,
        nullable=False
    )

    context = Column(JSON, nullable=False, default=dict)
    outcome = Column(String(50), nullable=False, default="open")
    opted_out = Column(Boolean, nullable=False, default=False)
    detected_intent = Column(String(50))

    started_at = Column(
        DateTime,
        server_default=func.now()
    )

    ended_at = Column(
        DateTime,
        nullable=True
    )

    # Relationships
    ndr = relationship(
        "NDR",
        back_populates="conversations"
    )

    messages = relationship(
        "Message",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Message.created_at"
    )

class ActionAudit(Base):

    __tablename__ = "action_audit"

    action_id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(
        String(36),
        ForeignKey("conversations.conversation_id"),
        nullable=False,
        index=True
    )
    awb = Column(String(50), nullable=False)
    action = Column(String(50), nullable=False)
    idempotency_key = Column(String(100), nullable=False, index=True)
    payload = Column(JSON)
    result_status = Column(String(30), nullable=False)
    created_at = Column(DateTime, server_default=func.now())

class Message(Base):

    __tablename__ = "messages"

    # Automatically generated message ID
    message_id = Column(
        Integer,
        primary_key=True,
        autoincrement=True
    )

    # Link message to its conversation
    conversation_id = Column(
        String(36),
        ForeignKey("conversations.conversation_id"),
        nullable=False,
        index=True
    )

    # Who sent the message?
    sender = Column(
        String(20),
        nullable=False
    )

    # Actual message content
    message_text = Column(
        Text,
        nullable=False
    )

    created_at = Column(
        DateTime,
        server_default=func.now()
    )

    conversation = relationship(
        "Conversation",
        back_populates="messages"
    )


class AuthSession(Base):

    __tablename__ = "auth_sessions"

    session_hash = Column(String(64), primary_key=True)
    username = Column(String(150), nullable=False)
    created_at = Column(DateTime, nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)
    revoked_at = Column(DateTime, nullable=True)


class LoginAttempt(Base):

    __tablename__ = "login_attempts"

    attempt_hash = Column(String(64), primary_key=True)
    failures = Column(Integer, nullable=False, default=0)
    window_started_at = Column(DateTime, nullable=False, index=True)
    locked_until = Column(DateTime, nullable=True)
