
from fastapi import FastAPI, HTTPException # type: ignore
from app.integrations.tms_client import TMSClient
from app.database import Base, engine
from app.models import NDR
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
def eval_send_message(
    conversation_id: str,
    payload: EvalMessageCreate
):

    try:
        result = save_eval_customer_message(
            conversation_id=conversation_id,
            text=payload.text
        )

        return result

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e)
        )
