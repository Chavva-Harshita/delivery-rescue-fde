
import hashlib
import re
from datetime import datetime, timedelta, timezone

from app.database import SessionLocal
from app.models import NDR, Conversation, Message, ActionAudit
from app.services.intent_service import classify_intent
from app.services.agent_response_service import generate_agent_response
from app.integrations.tms_client import TMSClient


def _is_affirmative(message):
    return bool(re.search(
        r"(?<!\w)(yes|yeah|yep|confirm|go ahead|okay|ok|haanji|haan|ha|हाँ|हां|ஆம்|ஆமாம்|சரி)(?!\w)",
        message.lower(),
    ))


def _pincode_is_serviceable(response):
    if not isinstance(response, dict):
        return False
    serviceable = response.get("serviceable")
    if serviceable is None:
        serviceable = response.get("is_serviceable")
    return serviceable is True


def _resolve_followup_intent(context, text, intent):
    lowered = text.lower().strip()
    affirmative = _is_affirmative(lowered)
    negative = bool(re.search(r"(?<!\w)(no|nope|nah|nahi|नहीं|வேண்டாம்)(?!\w)", lowered))

    for pending_key, pending_intent in (
        ("pending_prepaid", "CONVERT_TO_PREPAID"),
        ("pending_rto", "REFUSAL"),
    ):
        if context.get(pending_key):
            if affirmative:
                context.pop(pending_key, None)
                return pending_intent
            if negative:
                context.pop(pending_key, None)
                return "UNKNOWN"

    if context.get("pending_reschedule") and re.search(
        r"\b20\d{2}-\d{2}-\d{2}\b|\b(today|tomorrow|morning|afternoon|evening)\b|kal|aaj|आज|कल|காலை|மாலை|இன்று|நாளை",
        lowered,
    ):
        return "RESCHEDULE_DELIVERY"

    if context.get("pending_address") and (
        re.search(r"\b[1-9][0-9]{5}\b", text)
        or len(text.strip()) > 8
    ):
        return "UPDATE_ADDRESS"

    return intent


def _shipment_status_summary(shipment):
    parts = []
    status = shipment.get("status") if isinstance(shipment, dict) else None
    if isinstance(status, str) and status.strip():
        parts.append(f"Latest shipment status: {status.replace('_', ' ')}.")

    timeline = shipment.get("timeline") if isinstance(shipment, dict) else None
    if isinstance(timeline, list):
        for entry in reversed(timeline):
            if not isinstance(entry, dict):
                continue
            event = entry.get("event")
            timestamp = entry.get("at")
            if isinstance(event, str) and event.strip():
                safe_event = event.replace("_", " ").strip()
                suffix = f" ({timestamp})" if isinstance(timestamp, str) and timestamp else ""
                parts.append(f"Latest update: {safe_event}{suffix}.")
                break

    return " ".join(parts) if parts else None


def start_eval_conversation(ndr_event):
    db = SessionLocal()

    try:
        ndr_id = ndr_event["ndr_id"]

        # Step 1: Check whether this NDR already exists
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

        # Step 2: Determine conversation language
        language = ndr.preferred_language or "en"

        conversation = Conversation(
            ndr_id=ndr_id,
            language=language,
            status="open",
            human_takeover=False
        )

        db.add(conversation)
        db.flush()

        # Step 3: Create initial greeting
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


async def save_eval_customer_message(conversation_id, text, tms_api_key=None):
    db = SessionLocal()

    try:
        conversation = db.query(Conversation).filter(
            Conversation.conversation_id == conversation_id
        ).first()

        if not conversation:
            raise ValueError("Conversation not found")

        if conversation.opted_out:
            return {
                "conversation_id": conversation_id,
                "customer_message": text,
                "intent": "STOP",
                "confidence": 1.0,
                "agent_response": "You are opted out. No further automated messages will be sent.",
                "messages": [{"text": "You are opted out. No further automated messages will be sent."}],
                "saved": True
            }

        if conversation.status != "open":
            raise ValueError("Conversation is not open")

        if conversation.human_takeover:
            raise ValueError("Conversation is assigned to human support")

        customer_message = Message(
            conversation_id=conversation_id,
            sender="customer",
            message_text=text
        )
        db.add(customer_message)
        db.flush()

        context = dict(conversation.context or {})
        intent_result = classify_intent(text)
        intent = _resolve_followup_intent(context, text, intent_result["intent"])
        intent_result["intent"] = intent
        conversation.detected_intent = intent

        lowered = text.lower()
        ndr = db.get(NDR, conversation.ndr_id)
        if not ndr:
            raise ValueError("NDR not found")

        agent_reply = generate_agent_response(intent=intent, language=conversation.language)

        if intent == "STOP":
            tms = TMSClient(api_key=tms_api_key)
            key = hashlib.sha256(f"{conversation_id}:opt-out".encode()).hexdigest()
            existing = db.query(ActionAudit).filter(
                ActionAudit.conversation_id == conversation_id,
                ActionAudit.idempotency_key == key,
                ActionAudit.result_status == "success"
            ).first()
            if not existing:
                await tms.opt_out(ndr.awb, idempotency_key=key)
                db.add(ActionAudit(
                    conversation_id=conversation_id,
                    awb=ndr.awb,
                    action="opt_out",
                    idempotency_key=key,
                    payload={},
                    result_status="success"
                ))
            conversation.opted_out = True
            conversation.status = "closed"
            conversation.outcome = "opted_out"
            conversation.ended_at = datetime.now(timezone.utc).replace(tzinfo=None)
            agent_reply = generate_agent_response("STOP", conversation.language)

        elif intent == "HUMAN_SUPPORT":
            conversation.human_takeover = True
            conversation.outcome = "human_takeover"
            agent_reply = generate_agent_response(intent, conversation.language)

        elif intent == "DELIVERY_STATUS":
            tms = TMSClient(api_key=tms_api_key)
            try:
                shipment = await tms.get_shipment(ndr.awb)
                status_summary = _shipment_status_summary(shipment)
                if status_summary:
                    agent_reply = status_summary
                else:
                    agent_reply = "I could not read a shipment status from the delivery system yet."
            except Exception:
                agent_reply = "I could not retrieve the shipment status right now. Please try again shortly."

        elif intent == "RESCHEDULE_DELIVERY":
            date_match = re.search(r"\b20\d{2}-\d{2}-\d{2}\b", text)
            if date_match:
                context["delivery_date"] = date_match.group(0)
            elif re.search(r"\btomorrow\b|\bkal\b|த tomorrow|\bकल\b|நாளை", lowered):
                today = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()
                context["delivery_date"] = (today + timedelta(days=1)).isoformat()
            elif re.search(r"\btoday\b|\baaj\b|இன்று|\bआज\b", lowered):
                today = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()
                context["delivery_date"] = today.isoformat()

            slot_match = re.search(
                r"\b(morning|afternoon|evening)\b|सुबह|दोपहर|शाम|காலை|மதியம்|மாலை",
                lowered,
            )
            if slot_match:
                slot = slot_match.group(1)
                if not slot:
                    slot = (
                        "morning" if any(token in lowered for token in ("सुबह", "காலை"))
                        else "afternoon" if any(token in lowered for token in ("दोपहर", "மதியம்"))
                        else "evening"
                    )
                context["slot"] = slot

            if not context.get("delivery_date"):
                context["pending_reschedule"] = True
                agent_reply = "Please share the delivery date in YYYY-MM-DD format."
            elif not context.get("slot"):
                context["pending_reschedule"] = True
                agent_reply = "Please choose a time slot: morning, afternoon, or evening."
            else:
                tms = TMSClient(api_key=tms_api_key)
                key = hashlib.sha256(
                    f"{conversation_id}:reschedule:{context['delivery_date']}:{context['slot']}".encode()
                ).hexdigest()
                existing = db.query(ActionAudit).filter(
                    ActionAudit.conversation_id == conversation_id,
                    ActionAudit.idempotency_key == key,
                    ActionAudit.result_status == "success"
                ).first()
                if existing:
                    agent_reply = "This delivery reschedule has already been confirmed."
                else:
                    try:
                        await tms.reschedule_delivery(
                            ndr.awb,
                            context["delivery_date"],
                            context["slot"],
                            idempotency_key=key,
                        )
                        db.add(ActionAudit(
                            conversation_id=conversation_id,
                            awb=ndr.awb,
                            action="reschedule",
                            idempotency_key=key,
                            payload={"date": context["delivery_date"], "slot": context["slot"]},
                            result_status="success"
                        ))
                        conversation.outcome = "rescheduled"
                        context.pop("pending_reschedule", None)
                        agent_reply = f"Your delivery was rescheduled to {context['delivery_date']} in the {context['slot']} slot."
                    except Exception:
                        agent_reply = "I could not confirm the reschedule with the delivery system. Please try again later."

        elif intent == "UPDATE_ADDRESS":
            pincode_match = re.search(r"\b[1-9][0-9]{5}\b", text)
            if pincode_match:
                context["pincode"] = pincode_match.group(0)

            address_match = re.search(r"(?:address|pata|mukavari)\s*(?:is|hai|:|-)?\s*(.+)", text, re.I)
            if address_match:
                context["line1"] = address_match.group(1).split("pincode")[0].strip()
            elif not re.search(r"\b[1-9][0-9]{5}\b", text) and len(text.strip()) > 8:
                context.setdefault("line1", text.strip())

            if not context.get("line1"):
                context["pending_address"] = True
                agent_reply = "Please share your corrected address."
            elif not context.get("pincode"):
                context["pending_address"] = True
                agent_reply = "Please share the 6-digit pincode for your corrected address."
            else:
                tms = TMSClient(api_key=tms_api_key)
                try:
                    serviceability = await tms.check_pincode(context["pincode"])
                    serviceable = _pincode_is_serviceable(serviceability)
                    if not serviceable:
                        context["pending_address"] = True
                        if isinstance(serviceability, dict) and (
                            serviceability.get("serviceable") is False
                            or serviceability.get("is_serviceable") is False
                        ):
                            agent_reply = "This pincode is not serviceable. Please provide another delivery pincode."
                        else:
                            agent_reply = "I could not verify pincode serviceability. Please try again later."
                    else:
                        key = hashlib.sha256(
                            f"{conversation_id}:address:{context['line1']}:{context['pincode']}".encode()
                        ).hexdigest()
                        existing = db.query(ActionAudit).filter(
                            ActionAudit.conversation_id == conversation_id,
                            ActionAudit.idempotency_key == key,
                            ActionAudit.result_status == "success"
                        ).first()
                        if existing:
                            agent_reply = "This address update has already been confirmed."
                        else:
                            await tms.update_address(
                                ndr.awb,
                                context["line1"],
                                context["pincode"],
                                context.get("landmark"),
                                ndr.city,
                                idempotency_key=key,
                            )
                            db.add(ActionAudit(
                                conversation_id=conversation_id,
                                awb=ndr.awb,
                                action="address_update",
                                idempotency_key=key,
                                payload={"pincode": context["pincode"]},
                                result_status="success"
                            ))
                            conversation.outcome = "address_corrected"
                            context.pop("pending_address", None)
                            agent_reply = "Your corrected delivery address was updated successfully."
                except Exception:
                    agent_reply = "I could not verify or update the address with the delivery system. Please try again later."

        elif intent == "CONVERT_TO_PREPAID":
            if _is_affirmative(lowered):
                tms = TMSClient(api_key=tms_api_key)
                key = hashlib.sha256(f"{conversation_id}:prepaid".encode()).hexdigest()
                existing = db.query(ActionAudit).filter(
                    ActionAudit.conversation_id == conversation_id,
                    ActionAudit.idempotency_key == key,
                    ActionAudit.result_status == "success"
                ).first()
                if existing:
                    agent_reply = "Your COD-to-prepaid conversion has already been confirmed."
                else:
                    try:
                        await tms.convert_to_prepaid(ndr.awb, idempotency_key=key)
                        db.add(ActionAudit(
                            conversation_id=conversation_id,
                            awb=ndr.awb,
                            action="convert_prepaid",
                            idempotency_key=key,
                            payload={"mode": "prepaid"},
                            result_status="success"
                        ))
                        conversation.outcome = "converted_prepaid"
                        agent_reply = "The COD-to-prepaid conversion was submitted successfully. No payment details were collected."
                    except Exception:
                        agent_reply = "The prepaid conversion could not be confirmed. Please try again later."
            else:
                context["pending_prepaid"] = True
                agent_reply = "Please confirm clearly with 'yes' before I convert this COD order to prepaid."

        elif intent == "REFUSAL":
            if _is_affirmative(lowered):
                tms = TMSClient(api_key=tms_api_key)
                key = hashlib.sha256(f"{conversation_id}:rto".encode()).hexdigest()
                existing = db.query(ActionAudit).filter(
                    ActionAudit.conversation_id == conversation_id,
                    ActionAudit.idempotency_key == key,
                    ActionAudit.result_status == "success"
                ).first()
                if existing:
                    agent_reply = "This refusal and RTO request has already been confirmed."
                else:
                    try:
                        await tms.create_rto(ndr.awb, "Customer refusal", idempotency_key=key)
                        db.add(ActionAudit(
                            conversation_id=conversation_id,
                            awb=ndr.awb,
                            action="rto",
                            idempotency_key=key,
                            payload={"reason": "Customer refusal"},
                            result_status="success"
                        ))
                        conversation.outcome = "rto"
                        agent_reply = "Your refusal was confirmed with the delivery system."
                    except Exception:
                        agent_reply = "I could not confirm the refusal with the delivery system. Please try again later."
            else:
                context["pending_rto"] = True
                agent_reply = "Please confirm that you no longer want this order delivered."

        conversation.context = context
        agent_message = Message(
            conversation_id=conversation_id,
            sender="agent",
            message_text=agent_reply
        )

        db.add(agent_message)

        # Step 6: Commit both messages together
        db.commit()

        return {
            "conversation_id": conversation_id,
            "customer_message": text,
            "intent": intent,
            "confidence": intent_result["confidence"],
            "agent_response": agent_reply,
            "messages": [
                {"text": agent_reply}
            ],
            "saved": True
        }

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()
