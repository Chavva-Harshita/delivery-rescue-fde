
import logging
import hmac
import os
import uuid
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Request # type: ignore
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from app.integrations.tms_client import TMSClient
from app.database import IS_VERCEL, initialize_database
from app.models import NDR, Conversation, ActionAudit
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
from app.authentication import (
    SESSION_COOKIE_NAME,
    SESSION_TTL,
    clear_login_failures,
    create_session,
    csrf_token,
    evaluation_auth_is_configured,
    evaluation_token_is_valid,
    get_active_session,
    get_auth_configuration,
    get_session_id,
    is_login_blocked,
    login_attempt_hashes,
    record_login_failure,
    revoke_session,
    same_origin_request,
    validate_csrf,
    validate_production_auth_configuration,
    verify_password,
)

logger = logging.getLogger(__name__)


def _safe_ndr_summary(event):
    allowed_fields = ("ndr_id", "reason_code", "attempt_no", "payment_mode")
    if not isinstance(event, dict):
        return {}
    return {field: event[field] for field in allowed_fields if field in event}


app = FastAPI(
    title="Dellivery Rescue AI",
    description="AI-powered NDR rescue platform",
    version="1.0.0"
)
STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
validate_production_auth_configuration()
if not IS_VERCEL:
    initialize_database()


@app.middleware("http")
async def protect_application(request: Request, call_next):
    path = request.url.path
    if (
        path in {"/health", "/login", "/auth/login"}
        or (path.startswith("/static/") and path != "/static/dashboard.html")
    ):
        return await call_next(request)

    if path.startswith("/api/eval/"):
        request.state.operation = "evaluation_authentication"
        if not evaluation_auth_is_configured():
            return JSONResponse(
                {"detail": "Evaluation API authentication is not configured"},
                status_code=503,
                headers={"Cache-Control": "no-store"},
            )
        if not evaluation_token_is_valid(request.headers.get("authorization")):
            return JSONResponse(
                {"detail": "Evaluation API authentication required"},
                status_code=401,
                headers={
                    "WWW-Authenticate": "Bearer",
                    "Cache-Control": "no-store",
                },
            )
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    configuration = get_auth_configuration()
    if configuration is None:
        return JSONResponse(
            {"detail": "Application authentication is not configured"},
            status_code=503,
            headers={"Cache-Control": "no-store"},
        )

    request.state.operation = "session_validation"
    session_id = get_session_id(request.cookies.get(SESSION_COOKIE_NAME))
    active_session = get_active_session(session_id) if session_id else None
    if active_session is None:
        if path in {"/", "/dashboard", "/static/dashboard.html"}:
            return RedirectResponse(
                "/login?next=/dashboard",
                status_code=303,
            )
        return JSONResponse(
            {"detail": "Authentication required"},
            status_code=401,
            headers={"Cache-Control": "no-store"},
        )

    request.state.operator = active_session["username"]
    request.state.session_id = session_id
    request.state.session_hash = active_session["session_hash"]

    if request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
        request.state.operation = "csrf_validation"
        if not same_origin_request(request):
            return JSONResponse(
                {"detail": "Cross-origin request rejected"},
                status_code=403,
                headers={"Cache-Control": "no-store"},
            )
        if not path.startswith("/api/eval/") and not validate_csrf(
            session_id,
            request.headers.get("x-csrf-token"),
        ):
            return JSONResponse(
                {"detail": "CSRF validation failed"},
                status_code=403,
                headers={"Cache-Control": "no-store"},
            )

    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.middleware("http")
async def correlate_request_failures(request: Request, call_next):
    request_id = uuid.uuid4().hex
    request.state.request_id = request_id
    request.state.operation = "request_dispatch"
    try:
        response = await call_next(request)
    except Exception as exc:
        operation = getattr(request.state, "operation", "request_dispatch")
        logger.exception(
            "Request failed operation=%s exception_type=%s request_id=%s",
            operation,
            type(exc).__name__,
            request_id,
        )
        response = JSONResponse(
            {"detail": "Internal server error", "request_id": request_id},
            status_code=500,
            headers={"Cache-Control": "no-store"},
        )
    response.headers["X-Request-ID"] = request_id
    return response


def _safe_login_redirect(next_path: str) -> str:
    if (
        not next_path.startswith("/")
        or next_path.startswith("//")
        or "\\" in next_path
        or any(ord(character) < 32 for character in next_path)
    ):
        return "/dashboard"
    return next_path


@app.get("/login", response_class=HTMLResponse)
def login_page(next: str = "/dashboard", error: str = ""):
    safe_next = escape(_safe_login_redirect(next), quote=True)
    error_message = escape(error)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#142c3a">
  <title>Sign in — Dellivery</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{ min-height: 100vh; display: grid; place-items: center; margin: 0; padding: 24px; color: #183344; background: #f6f6f1; font: 15px/1.5 "Segoe UI", sans-serif; }}
    main {{ width: min(100%, 420px); padding: 36px; border: 1px solid #e2e8e2; border-radius: 18px; background: #fff; box-shadow: 0 18px 50px rgba(24,47,56,.09); }}
    .brand {{ color: #173744; font-size: 21px; font-weight: 800; letter-spacing: -.7px; }}
    .brand small {{ display: block; margin-top: 3px; color: #75868c; font-size: 9px; letter-spacing: 1.5px; }}
    h1 {{ margin: 34px 0 5px; font-size: 25px; letter-spacing: -.6px; }}
    .intro {{ margin: 0 0 25px; color: #74858a; font-size: 13px; }}
    label {{ display: block; margin: 16px 0 6px; font-size: 12px; font-weight: 650; }}
    input {{ width: 100%; height: 44px; padding: 0 12px; border: 1px solid #dce4df; border-radius: 8px; color: #183344; background: #fff; font: inherit; }}
    input:focus {{ outline: 3px solid rgba(33,139,123,.15); border-color: #218b7b; }}
    button {{ width: 100%; min-height: 44px; margin-top: 22px; border: 0; border-radius: 8px; color: #fff; background: #1d4b50; font: 650 14px "Segoe UI", sans-serif; cursor: pointer; }}
    button:hover {{ background: #153c42; }}
    .error {{ min-height: 20px; margin-top: 12px; color: #a33c35; font-size: 12px; }}
    .foot {{ margin-top: 22px; color: #879492; font-size: 11px; text-align: center; }}
  </style>
</head>
<body><main>
  <div class="brand">dellivery<small>RESCUE OPERATIONS</small></div>
  <h1>Welcome back</h1>
  <p class="intro">Sign in to your delivery operations workspace.</p>
  <form method="post" action="/auth/login">
    <input type="hidden" name="next" value="{safe_next}">
    <label for="username">Username</label>
    <input id="username" name="username" autocomplete="username" required maxlength="150">
    <label for="password">Password</label>
    <input id="password" name="password" type="password" autocomplete="current-password" required maxlength="1024">
    <button type="submit">Sign in securely</button>
    <div class="error" role="alert">{error_message}</div>
  </form>
  <div class="foot">Dellivery Rescue Operations · Authorized operators only</div>
</main></body></html>"""


@app.post("/auth/login")
async def login(request: Request):
    request.state.operation = "login_request_validation"
    if not same_origin_request(request):
        return JSONResponse({"detail": "Cross-origin request rejected"}, status_code=403)

    configuration = get_auth_configuration()
    if configuration is None:
        return JSONResponse(
            {"detail": "Application authentication is not configured"},
            status_code=503,
        )

    try:
        content_length = int(request.headers.get("content-length", "0") or "0")
    except ValueError:
        return JSONResponse({"detail": "Invalid login request"}, status_code=400)
    if content_length < 0:
        return JSONResponse({"detail": "Invalid login request"}, status_code=400)
    if content_length > 4096:
        return JSONResponse({"detail": "Login request is too large"}, status_code=413)
    if "application/x-www-form-urlencoded" not in request.headers.get("content-type", ""):
        return JSONResponse({"detail": "Form-encoded login required"}, status_code=415)

    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 4096:
            return JSONResponse({"detail": "Login request is too large"}, status_code=413)
    try:
        form = parse_qs(
            body.decode("utf-8", errors="strict"),
            keep_blank_values=True,
            max_num_fields=10,
        )
    except (UnicodeDecodeError, ValueError):
        return JSONResponse({"detail": "Invalid login request"}, status_code=400)
    username = form.get("username", [""])[0]
    password = form.get("password", [""])[0]
    next_path = _safe_login_redirect(form.get("next", ["/dashboard"])[0])
    if not username or len(username) > 150:
        return HTMLResponse(
            login_page(next_path, "Username is required."),
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )
    if not password or len(password) > 1024:
        return HTMLResponse(
            login_page(next_path, "Password is required."),
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )
    client_ip = request.client.host if request.client else "unknown"
    attempt_hashes = login_attempt_hashes(configuration, client_ip)

    request.state.operation = "login_throttle_check"
    if is_login_blocked(attempt_hashes):
        return HTMLResponse(
            login_page(next_path, "Too many sign-in attempts. Try again in 15 minutes."),
            status_code=429,
            headers={"Retry-After": "900", "Cache-Control": "no-store"},
        )

    request.state.operation = "password_verification"
    username_valid = hmac.compare_digest(
        username.encode("utf-8"),
        configuration.username.encode("utf-8"),
    )
    password_valid = verify_password(password, configuration.password_hash)
    if not username_valid or not password_valid:
        request.state.operation = "login_failure_record"
        blocked = record_login_failure(attempt_hashes)
        if blocked:
            return HTMLResponse(
                login_page(next_path, "Too many sign-in attempts. Try again in 15 minutes."),
                status_code=429,
                headers={"Retry-After": "900", "Cache-Control": "no-store"},
            )
        return HTMLResponse(
            login_page(next_path, "Invalid username or password."),
            status_code=401,
            headers={"Cache-Control": "no-store"},
        )

    request.state.operation = "login_failure_clear"
    clear_login_failures(attempt_hashes)
    request.state.operation = "session_persist_and_sign"
    cookie_value, _session_id, expires_at = create_session(configuration.username)
    request.state.operation = "session_cookie_issue"
    response = RedirectResponse(next_path, status_code=303)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=cookie_value,
        max_age=int(SESSION_TTL.total_seconds()),
        expires=expires_at.replace(tzinfo=timezone.utc),
        httponly=True,
        secure=os.getenv("APP_ENV", "development").lower() != "development",
        samesite="lax",
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/auth/session")
def current_session(request: Request):
    return {"csrf_token": csrf_token(request.state.session_id)}


@app.post("/auth/logout", status_code=204)
def logout(request: Request):
    revoke_session(request.state.session_hash)
    response = Response(status_code=204)
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=os.getenv("APP_ENV", "development").lower() != "development",
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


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
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            data = {
                **data,
                "data": [_safe_ndr_summary(event) for event in data["data"]],
            }

        return {
            "message": "TMS connection successful!",
            "data": data
        }

    except Exception as exc:
        logger.error("TMS connectivity check failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail="TMS connectivity check failed"
        )
    
@app.get("/test-ingestion")
async def test_ingestion():
    try:
        tms = TMSClient()

        events = await tms.get_all_ndr_events(per_page=50)

        return {
            "message": "NDR ingestion successful!",
            "total_fetched": len(events),
            "sample_ndr": _safe_ndr_summary(events[0]) if events else None
        }

    except Exception as exc:
        logger.error("TMS ingestion preview failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=502, detail="TMS ingestion preview failed")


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

    except Exception as exc:
        logger.error("NDR ingestion failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail="NDR ingestion failed"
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

    except Exception as exc:
        logger.error("Evaluation conversation startup failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail="Unable to start evaluation conversation"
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
