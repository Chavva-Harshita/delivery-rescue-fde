
from fastapi import FastAPI, HTTPException # type: ignore
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from datetime import datetime, timezone
from pathlib import Path
from app.integrations.tms_client import TMSClient
from app.database import Base, engine, ensure_backward_compatible_schema
from app.models import NDR, Conversation, Message, ActionAudit
from app.database import SessionLocal
from app.services.ndr_ingestion import save_ndr_events 
from app.schemas import ConversationCreate, MessageCreate

from app.services.conversation_service import (
    create_conversation,
    add_message,
    get_conversation_history
)
from app.schemas import EvalConversationStart, EvalMessageCreate

from app.services.eval_services import (
    start_eval_conversation,
    save_eval_customer_message
)

app = FastAPI(
    title="Dellivery Rescue AI",
    description="AI-powered NDR rescue platform",
    version="1.0.0"
)
STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
ensure_backward_compatible_schema()
Base.metadata.create_all(bind=engine)

@app.get("/")
def home():
    return {
        "message": "Dellivery Rescue AI Backend Running!"
    }


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/test-tms")
async def test_tms():
    try:
        tms = TMSClient()
        data = await tms.get_ndr_events(page=1, per_page=5)

        return {
            "message": "TMS connection successful!",
            "data": data
        }

    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail=str(e)
        )
    
@app.get("/test-ingestion")
async def test_ingestion():
    try:
        tms = TMSClient()

        events = await tms.get_all_ndr_events(per_page=50)

        return {
            "message": "NDR ingestion successful!",
            "total_fetched": len(events),
            "sample_ndr": events[0] if events else None
        }

    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))


@app.post("/ingest-ndr")
async def ingest_ndr():
    try:
        # Step 1: Create TMS client
        tms = TMSClient()

        # Step 2: Fetch all NDR records
        events = await tms.get_all_ndr_events(
            per_page=50
        )

        # Step 3: Save records into SQLite
        result = save_ndr_events(events)

        # Step 4: Return ingestion report
        return {
            "message": "NDR database ingestion successful!",
            **result
        }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=str(e)
        )

    
@app.post("/conversations")
def start_conversation(payload: ConversationCreate):

    try:
        return create_conversation(
            ndr_id=payload.ndr_id,
            language=payload.language
        )

    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/conversations/{conversation_id}/messages")
def send_message(
    conversation_id: str,
    payload: MessageCreate
):

    try:
        return add_message(
            conversation_id=conversation_id,
            sender=payload.sender,
            message_text=payload.message_text
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/conversations/{conversation_id}")
def conversation_history(conversation_id: str):

    try:
        return get_conversation_history(conversation_id)

    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/api/eval/conversations")
async def eval_start_conversation(
    payload: EvalConversationStart
):

    try:
        # Use the API key supplied by the evaluation harness
        tms = TMSClient(api_key=payload.tms_api_key)

        # Find the shipment's open NDR
        ndr_event = await tms.get_ndr_by_awb(payload.awb)

        if not ndr_event:
            raise HTTPException(
                status_code=404,
                detail="No open NDR found for this AWB"
            )

        # Create the conversation
        return start_eval_conversation(ndr_event)

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail=str(e)
        )


@app.post("/api/eval/conversations/{conversation_id}/messages")
async def eval_send_message(
    conversation_id: str,
    payload: EvalMessageCreate
):

    try:
        result = await save_eval_customer_message(
            conversation_id=conversation_id,
            text=payload.text,
            tms_api_key=payload.tms_api_key
        )

        return result

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e)
        )


@app.post("/api/conversations/{conversation_id}/takeover")
def take_over_conversation(conversation_id: str):
    db = SessionLocal()
    try:
        conversation = db.get(Conversation, conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        conversation.human_takeover = True
        conversation.outcome = "human_takeover"
        db.commit()
        return {"conversation_id": conversation_id, "human_takeover": True}
    finally:
        db.close()


@app.post("/api/conversations/{conversation_id}/resume")
def resume_conversation(conversation_id: str):
    db = SessionLocal()
    try:
        conversation = db.get(Conversation, conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if conversation.status != "open":
            raise HTTPException(status_code=400, detail="Closed conversations cannot be resumed")
        conversation.human_takeover = False
        conversation.outcome = "open"
        db.commit()
        return {"conversation_id": conversation_id, "human_takeover": False}
    finally:
        db.close()


@app.post("/api/conversations/{conversation_id}/close")
def close_conversation(conversation_id: str):
    db = SessionLocal()
    try:
        conversation = db.get(Conversation, conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        conversation.status = "closed"
        conversation.human_takeover = False
        conversation.ended_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.commit()
        return {"conversation_id": conversation_id, "status": "closed"}
    finally:
        db.close()


@app.get("/api/overview")
def operations_overview():
    db = SessionLocal()
    try:
        ndrs = db.query(NDR).all()
        conversations = db.query(Conversation).all()
        audits = db.query(ActionAudit).all()

        successful = lambda action: sum(
            1 for audit in audits
            if audit.action == action and audit.result_status == "success"
        )
        open_count = sum(1 for conversation in conversations if conversation.status == "open")
        resolved_count = sum(1 for conversation in conversations if conversation.status == "closed")
        rescued_count = sum(
            1 for conversation in conversations
            if conversation.outcome in {"rescheduled", "address_corrected", "converted_prepaid"}
        )
        resolution_rate = round((resolved_count / len(conversations) * 100), 1) if conversations else 0.0

        return {
            "total_ndr_events": len(ndrs),
            "open_conversations": open_count,
            "resolved_conversations": resolved_count,
            "successful_reattempts": successful("reschedule"),
            "address_corrections": successful("address_update"),
            "prepaid_conversions": successful("convert_prepaid"),
            "rto_refusal_cases": successful("rto"),
            "human_takeover_count": sum(1 for conversation in conversations if conversation.human_takeover),
            "resolution_rate_percent": resolution_rate,
            "estimated_rto_cost_saved_inr": rescued_count * 175,
            "estimated_savings_note": "Estimated at INR 175 per successfully rescued shipment (INR 150-200 range); this is not an actual cost report.",
        }
    finally:
        db.close()


@app.get("/api/ndr")
def list_ndr_events(
    awb: str | None = None,
    brand: str | None = None,
    status: str | None = None,
    reason: str | None = None,
    payment_mode: str | None = None,
):
    db = SessionLocal()
    try:
        query = db.query(NDR)
        if awb:
            query = query.filter(NDR.awb.ilike(f"%{awb}%"))
        if brand:
            query = query.filter(NDR.brand.ilike(f"%{brand}%"))
        if reason:
            query = query.filter(NDR.reason_code.ilike(f"%{reason}%"))
        if payment_mode:
            query = query.filter(NDR.payment_mode.ilike(f"%{payment_mode}%"))

        events = query.limit(2000).all()
        response = []
        for event in events:
            phone = event.customer_phone or ""
            masked_phone = phone[-4:].rjust(len(phone), "*") if phone else None
            response.append({
                "ndr_id": event.ndr_id,
                "awb": event.awb,
                "brand": event.brand,
                "reason_code": event.reason_code,
                "courier_partner": None,
                "courier_remark": event.courier_remark,
                "payment_mode": event.payment_mode,
                "cod_amount": event.cod_amount,
                "attempt_no": event.attempt_no,
                "attempted_at": event.attempted_at,
                "customer_name": event.customer_name,
                "customer_phone_masked": masked_phone,
                "address": {
                    "line1": event.address_line1,
                    "city": event.city,
                    "pincode": event.pincode,
                },
            })
        return {"events": response, "count": len(response)}
    finally:
        db.close()


@app.get("/api/conversations")
def list_conversations():
    db = SessionLocal()
    try:
        conversations = db.query(Conversation).order_by(Conversation.started_at.desc()).limit(300).all()
        items = []
        for conversation in conversations:
            ndr = db.get(NDR, conversation.ndr_id)
            items.append({
                "conversation_id": conversation.conversation_id,
                "ndr_id": conversation.ndr_id,
                "status": conversation.status,
                "language": conversation.language,
                "human_takeover": conversation.human_takeover,
                "detected_intent": conversation.detected_intent,
                "outcome": conversation.outcome,
                "awb": ndr.awb if ndr else None,
                "customer_name": ndr.customer_name if ndr else None,
                "brand": ndr.brand if ndr else None,
                "payment_mode": ndr.payment_mode if ndr else None,
            })
        return {
            "conversations": items
        }
    finally:
        db.close()


@app.get("/dashboard")
def dashboard():
    return FileResponse(STATIC_DIR / "dashboard.html")
