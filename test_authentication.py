import os
import hashlib
import logging
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import app.main as main
import app.authentication as authentication
import pytest
from app.authentication import SESSION_COOKIE_NAME, get_session_id
from app.database import SessionLocal, resolve_database_url
from app.models import AuthSession, Conversation, NDR
from conftest import TEST_DATABASE, TEST_PASSWORD


def login(client, password=TEST_PASSWORD, username=None):
    return client.post(
        "/auth/login",
        data={
            "username": os.environ["ADMIN_USERNAME"] if username is None else username,
            "password": password,
            "next": "/dashboard",
        },
        follow_redirects=False,
    )


def test_public_health_and_unauthenticated_dashboard_redirect(client):
    assert client.get("/health").status_code == 200
    assert client.get("/", follow_redirects=False).status_code == 303
    response = client.get("/dashboard", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login?next=/dashboard"
    assert client.get("/static/dashboard.html", follow_redirects=False).status_code == 303


def test_unauthenticated_sensitive_routes_are_denied(client):
    for path in (
        "/api/overview",
        "/api/ndr",
        "/api/conversations",
        "/conversations",
        "/test-tms",
        "/test-ingestion",
        "/openapi.json",
        "/docs",
    ):
        assert client.get(path).status_code == 401
    assert client.post("/ingest-ndr").status_code == 401
    assert client.post("/api/conversations/missing/takeover").status_code == 401


def test_sensitive_routes_fail_closed_without_admin_configuration(client, monkeypatch):
    monkeypatch.delenv("ADMIN_PASSWORD_HASH")

    response = client.get("/api/overview")

    assert response.status_code == 503


def test_production_auth_configuration_fails_closed(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("ADMIN_USERNAME", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD_HASH", raising=False)
    monkeypatch.delenv("SESSION_SECRET", raising=False)

    with pytest.raises(RuntimeError, match="authentication configuration is incomplete"):
        authentication.validate_production_auth_configuration()


def test_vercel_requires_a_persistent_postgresql_url(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError, match="persistent PostgreSQL"):
        resolve_database_url()

    monkeypatch.setenv("DATABASE_URL", "sqlite:///./ndr_rescue.db")
    with pytest.raises(RuntimeError, match="cannot use SQLite"):
        resolve_database_url()


def test_vercel_normalizes_postgres_provider_url(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("DATABASE_URL", "postgres://example:secret@db.example/app")

    assert resolve_database_url().startswith("postgresql://")


@pytest.mark.parametrize(
    ("username", "password", "expected_error"),
    [
        ("", TEST_PASSWORD, "Username is required."),
        ("test-operator", "", "Password is required."),
    ],
)
def test_missing_login_fields_are_rejected(client, username, password, expected_error):
    response = login(client, password=password, username=username)

    assert response.status_code == 400
    assert expected_error in response.text


def test_successful_login_uses_httponly_expiring_session_cookie(client, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    response = login(client)

    assert response.status_code == 303
    assert response.headers["location"] == "/dashboard"
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "secure" in cookie
    assert "samesite=lax" in cookie
    assert "max-age=28800" in cookie
    client.cookies.clear()
    monkeypatch.setenv("APP_ENV", "development")
    assert login(client).status_code == 303
    assert client.get("/api/overview").status_code == 200


def test_incorrect_password_is_rejected_without_disclosing_which_field_failed(client):
    response = login(client, password="wrong-password")

    assert response.status_code == 401
    assert "Invalid username or password." in response.text
    assert "test-operator" not in response.text
    assert SESSION_COOKIE_NAME not in client.cookies


def test_expired_server_side_session_is_rejected(authenticated_client):
    session_id = get_session_id(authenticated_client.cookies.get(SESSION_COOKIE_NAME))
    db = SessionLocal()
    try:
        session_hash = hashlib.sha256(session_id.encode("ascii")).hexdigest()
        session = db.get(AuthSession, session_hash)
        session.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()

    assert authenticated_client.get("/api/overview").status_code == 401


def test_session_is_valid_from_a_separate_process(authenticated_client):
    cookie = authenticated_client.cookies.get(SESSION_COOKIE_NAME)
    environment = os.environ.copy()
    environment["DELLIVERY_TEST_SESSION_COOKIE"] = cookie
    script = (
        "import os; "
        "from app.authentication import get_active_session, get_session_id; "
        "sid = get_session_id(os.environ['DELLIVERY_TEST_SESSION_COOKIE']); "
        "print('active' if sid and get_active_session(sid) else 'inactive')"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=Path(__file__).resolve().parent,
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stdout.strip() == "active"


def test_tampered_signed_cookie_is_rejected(authenticated_client):
    cookie = authenticated_client.cookies.get(SESSION_COOKIE_NAME)
    authenticated_client.cookies.set(SESSION_COOKIE_NAME, f"{cookie}tampered")

    assert authenticated_client.get("/api/overview").status_code == 401


def test_logout_revokes_session_and_clears_cookie(authenticated_client):
    response = authenticated_client.post("/auth/logout")

    assert response.status_code == 204
    assert "dellivery_session" in response.headers["set-cookie"]
    assert authenticated_client.get("/api/overview").status_code == 401


def test_state_changing_operator_request_requires_csrf(client):
    assert login(client).status_code == 303
    response = client.post("/api/conversations/missing/takeover")

    assert response.status_code == 403
    assert response.json()["detail"] == "CSRF validation failed"


def test_state_changing_request_rejects_another_origin(authenticated_client):
    response = authenticated_client.post(
        "/api/conversations/missing/takeover",
        headers={"Origin": "https://attacker.example"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Cross-origin request rejected"


def test_readonly_sqlite_login_failure_is_logged_and_correlated(
    client,
    monkeypatch,
    caplog,
):
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    readonly_engine = create_engine(f"sqlite:///{TEST_DATABASE.as_posix()}")

    @event.listens_for(readonly_engine, "connect")
    def enable_query_only(connection, _record):
        connection.execute("PRAGMA query_only=ON")

    monkeypatch.setattr(
        authentication,
        "SessionLocal",
        sessionmaker(bind=readonly_engine),
    )
    with caplog.at_level(logging.ERROR, logger="app.main"):
        response = login(client)

    readonly_engine.dispose()
    assert response.status_code == 500
    assert response.json()["detail"] == "Internal server error"
    assert response.headers["x-request-id"] == response.json()["request_id"]
    assert "operation=login_throttle_check" in caplog.text
    assert "OperationalError" in caplog.text
    assert "attempt to write a readonly database" not in response.text


def test_login_is_rate_limited_after_repeated_failures(client):
    for _ in range(4):
        assert login(client, password="incorrect-password").status_code == 401
    response = login(client, password="incorrect-password")

    assert response.status_code == 429
    assert response.headers["retry-after"] == "900"


def test_evaluation_api_requires_its_own_bearer_token(client, monkeypatch):
    async def fake_save(conversation_id, text, tms_api_key):
        return {"conversation_id": conversation_id, "saved": True}

    monkeypatch.setattr(main, "save_eval_customer_message", fake_save)
    path = "/api/eval/conversations/eval-id/messages"
    body = {"text": "Hello"}

    assert client.post(path, json=body).status_code == 401
    assert login(client).status_code == 303
    assert client.post(path, json=body).status_code == 401
    response = client.post(
        path,
        json=body,
        headers={"Authorization": f"Bearer {os.environ['EVALUATION_API_TOKEN']}"},
    )

    assert response.status_code == 200
    assert response.json() == {"conversation_id": "eval-id", "saved": True}


def test_evaluation_api_fails_closed_when_token_is_unconfigured(client, monkeypatch):
    monkeypatch.delenv("EVALUATION_API_TOKEN")
    response = client.post(
        "/api/eval/conversations",
        json={"awb": "AWB-1", "tms_api_key": "test"},
    )

    assert response.status_code == 503


def test_authenticated_dashboard_and_live_data_routes_remain_available(authenticated_client):
    dashboard = authenticated_client.get("/dashboard")
    assert dashboard.status_code == 200
    assert 'id="logoutButton"' in dashboard.text
    assert authenticated_client.get("/api/overview").status_code == 200
    assert authenticated_client.get("/api/ndr").status_code == 200
    assert authenticated_client.get("/api/conversations").status_code == 200


def test_authorized_operator_controls_still_update_conversation(authenticated_client):
    db = SessionLocal()
    try:
        db.add(NDR(ndr_id="auth-test-ndr", awb="AUTH-AWB-1"))
        db.add(Conversation(conversation_id="auth-test-conversation", ndr_id="auth-test-ndr"))
        db.commit()
    finally:
        db.close()

    response = authenticated_client.post(
        "/api/conversations/auth-test-conversation/takeover"
    )

    assert response.status_code == 200
    assert response.json()["human_takeover"] is True

    response = authenticated_client.post(
        "/api/conversations/auth-test-conversation/resume"
    )
    assert response.status_code == 200
    assert response.json()["human_takeover"] is False

    response = authenticated_client.post(
        "/api/conversations/auth-test-conversation/close"
    )
    assert response.status_code == 200
    assert response.json()["status"] == "closed"
