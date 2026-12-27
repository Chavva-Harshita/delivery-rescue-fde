import hashlib
import os
import sys
import tempfile
import uuid
from pathlib import Path

import pytest


TEST_PASSWORD = "test-password-only"
TEST_DATABASE = Path(tempfile.gettempdir()) / f"dellivery-tests-{uuid.uuid4().hex}.db"
TEST_SALT = b"dellivery-test!!"
TEST_DIGEST = hashlib.scrypt(
    TEST_PASSWORD.encode("utf-8"),
    salt=TEST_SALT,
    n=2**14,
    r=8,
    p=1,
    dklen=32,
)
encode_hash = lambda value: __import__("base64").urlsafe_b64encode(value).rstrip(b"=").decode("ascii")

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DATABASE.as_posix()}"
os.environ.pop("VERCEL", None)
os.environ["ADMIN_USERNAME"] = "test-operator"
os.environ["ADMIN_PASSWORD_HASH"] = "$".join((
    "scrypt",
    str(2**14),
    "8",
    "1",
    encode_hash(TEST_SALT),
    encode_hash(TEST_DIGEST),
))
os.environ["SESSION_SECRET"] = "test-only-session-secret-keep-out-of-production"
os.environ["EVALUATION_API_TOKEN"] = "test-only-evaluation-token-for-tests"
os.environ["APP_ENV"] = "development"


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def authenticated_client(client):
    response = client.post(
        "/auth/login",
        data={
            "username": os.environ["ADMIN_USERNAME"],
            "password": TEST_PASSWORD,
            "next": "/dashboard",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    session_response = client.get("/auth/session")
    assert session_response.status_code == 200
    client.headers.update({"X-CSRF-Token": session_response.json()["csrf_token"]})
    return client


@pytest.fixture(autouse=True)
def clear_auth_tables():
    from app.database import SessionLocal
    from app.models import AuthSession, LoginAttempt

    db = SessionLocal()
    try:
        db.query(AuthSession).delete()
        db.query(LoginAttempt).delete()
        db.commit()
    finally:
        db.close()
    yield


def pytest_sessionfinish(session, exitstatus):
    database = sys.modules.get("app.database")
    if database is not None:
        database.engine.dispose()
    for suffix in ("", "-wal", "-shm"):
        path = Path(f"{TEST_DATABASE}{suffix}")
        if path.exists():
            path.unlink()
