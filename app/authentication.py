import base64
import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Request

from app.database import SessionLocal
from app.models import AuthSession, LoginAttempt


SESSION_COOKIE_NAME = "dellivery_session"
SESSION_TTL = timedelta(hours=8)
LOGIN_WINDOW = timedelta(minutes=15)
LOGIN_FAILURE_LIMIT = 5
LOGIN_LOCKOUT = timedelta(minutes=15)
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1


@dataclass(frozen=True)
class AuthConfiguration:
    username: str
    password_hash: str
    session_secret: str


def hash_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < 12 or len(password) > 1024:
        raise ValueError("Password must be between 12 and 1024 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=32,
    )
    return "$".join((
        "scrypt",
        str(SCRYPT_N),
        str(SCRYPT_R),
        str(SCRYPT_P),
        _b64encode(salt),
        _b64encode(digest),
    ))


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _parse_password_hash(password_hash: str):
    try:
        algorithm, n, r, p, salt, digest = password_hash.split("$")
        n, r, p = int(n), int(r), int(p)
        salt_bytes = _b64decode(salt)
        digest_bytes = _b64decode(digest)
    except (AttributeError, TypeError, ValueError):
        return None

    if (
        algorithm != "scrypt"
        or n != SCRYPT_N
        or r != SCRYPT_R
        or p != SCRYPT_P
        or len(salt_bytes) != 16
        or len(digest_bytes) != 32
    ):
        return None
    return salt_bytes, digest_bytes


def verify_password(password: str, password_hash: str) -> bool:
    parsed = _parse_password_hash(password_hash)
    if parsed is None or not isinstance(password, str) or len(password) > 1024:
        return False
    salt, expected_digest = parsed
    actual_digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=len(expected_digest),
    )
    return hmac.compare_digest(actual_digest, expected_digest)


def get_auth_configuration():
    username = os.getenv("ADMIN_USERNAME", "")
    password_hash = os.getenv("ADMIN_PASSWORD_HASH", "")
    session_secret = os.getenv("SESSION_SECRET", "")
    if (
        not username
        or len(username) > 150
        or _parse_password_hash(password_hash) is None
        or len(session_secret.encode("utf-8")) < 32
    ):
        return None
    return AuthConfiguration(username, password_hash, session_secret)


def validate_production_auth_configuration():
    if os.getenv("APP_ENV", "development").lower() == "production":
        if get_auth_configuration() is None:
            raise RuntimeError(
                "Production authentication configuration is incomplete"
            )


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _session_hash(session_id: str) -> str:
    return hashlib.sha256(session_id.encode("ascii")).hexdigest()


def _login_attempt_hash(configuration, scope: str, value: str) -> str:
    message = f"login-attempt:{scope}:{value.casefold()}".encode("utf-8")
    return hmac.new(
        configuration.session_secret.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()


def login_attempt_hashes(configuration, client_ip: str):
    return (
        _login_attempt_hash(configuration, "username", configuration.username),
        _login_attempt_hash(configuration, "address", client_ip),
    )


def is_login_blocked(attempt_hashes) -> bool:
    now = _utcnow()
    db = SessionLocal()
    try:
        db.query(LoginAttempt).filter(
            LoginAttempt.window_started_at < now - LOGIN_WINDOW
        ).delete(synchronize_session=False)
        db.commit()
        for attempt_hash in attempt_hashes:
            attempt = db.get(LoginAttempt, attempt_hash)
            if attempt and attempt.locked_until and attempt.locked_until > now:
                return True
        return False
    finally:
        db.close()


def record_login_failure(attempt_hashes):
    now = _utcnow()
    db = SessionLocal()
    try:
        blocked = False
        for attempt_hash in attempt_hashes:
            attempt = db.get(LoginAttempt, attempt_hash)
            if attempt is None:
                attempt = LoginAttempt(
                    attempt_hash=attempt_hash,
                    failures=0,
                    window_started_at=now,
                )
                db.add(attempt)
                db.flush()
            elif now - attempt.window_started_at >= LOGIN_WINDOW:
                attempt.failures = 0
                attempt.window_started_at = now
                attempt.locked_until = None

            if attempt.locked_until and attempt.locked_until > now:
                blocked = True
                continue

            attempt.failures += 1
            if attempt.failures >= LOGIN_FAILURE_LIMIT:
                attempt.locked_until = now + LOGIN_LOCKOUT
                blocked = True

        db.commit()
        return blocked
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def clear_login_failures(attempt_hashes):
    db = SessionLocal()
    try:
        db.query(LoginAttempt).filter(
            LoginAttempt.attempt_hash.in_(attempt_hashes)
        ).delete(synchronize_session=False)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def create_session(username: str):
    configuration = get_auth_configuration()
    if configuration is None:
        raise RuntimeError("Authentication is not configured")

    session_id = secrets.token_urlsafe(32)
    now = _utcnow()
    expires_at = now + SESSION_TTL
    db = SessionLocal()
    try:
        db.query(AuthSession).filter(AuthSession.expires_at <= now).delete(
            synchronize_session=False
        )
        db.add(AuthSession(
            session_hash=_session_hash(session_id),
            username=username,
            created_at=now,
            expires_at=expires_at,
        ))
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    signature = hmac.new(
        configuration.session_secret.encode("utf-8"),
        f"session:{session_id}".encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{session_id}.{_b64encode(signature)}", session_id, expires_at


def get_session_id(cookie_value: str | None):
    configuration = get_auth_configuration()
    if configuration is None or not cookie_value or len(cookie_value) > 512:
        return None

    try:
        session_id, signature = cookie_value.split(".", 1)
        expected = _b64encode(hmac.new(
            configuration.session_secret.encode("utf-8"),
            f"session:{session_id}".encode("ascii"),
            hashlib.sha256,
        ).digest())
    except (ValueError, UnicodeEncodeError):
        return None

    if not hmac.compare_digest(signature.encode("utf-8"), expected.encode("ascii")):
        return None
    return session_id


def get_active_session(session_id: str):
    now = _utcnow()
    db = SessionLocal()
    try:
        session = db.get(AuthSession, _session_hash(session_id))
        if (
            session is None
            or session.revoked_at is not None
            or session.expires_at <= now
        ):
            return None
        return {
            "session_hash": session.session_hash,
            "username": session.username,
        }
    finally:
        db.close()


def csrf_token(session_id: str):
    configuration = get_auth_configuration()
    if configuration is None:
        raise RuntimeError("Authentication is not configured")
    return _b64encode(hmac.new(
        configuration.session_secret.encode("utf-8"),
        f"csrf:{session_id}".encode("ascii"),
        hashlib.sha256,
    ).digest())


def validate_csrf(session_id: str, submitted_token: str | None) -> bool:
    if not submitted_token or len(submitted_token) > 256:
        return False
    return hmac.compare_digest(
        csrf_token(session_id).encode("ascii"),
        submitted_token.encode("utf-8"),
    )


def evaluation_token_is_valid(authorization: str | None) -> bool:
    configured_token = os.getenv("EVALUATION_API_TOKEN", "")
    if not configured_token or not authorization:
        return False
    scheme, separator, token = authorization.partition(" ")
    return (
        separator == " "
        and scheme.lower() == "bearer"
        and hmac.compare_digest(
            token.encode("utf-8"),
            configured_token.encode("utf-8"),
        )
    )


def evaluation_auth_is_configured() -> bool:
    return len(os.getenv("EVALUATION_API_TOKEN", "").encode("utf-8")) >= 32


def same_origin_request(request: Request) -> bool:
    origin = request.headers.get("origin")
    if origin:
        from urllib.parse import urlsplit

        parsed = urlsplit(origin)
        request_host = request.headers.get("host", "").lower()
        return parsed.scheme in {"http", "https"} and parsed.netloc.lower() == request_host

    fetch_site = request.headers.get("sec-fetch-site", "").lower()
    return fetch_site not in {"cross-site", "none"}


def revoke_session(session_hash: str):
    db = SessionLocal()
    try:
        session = db.get(AuthSession, session_hash)
        if session and session.revoked_at is None:
            session.revoked_at = _utcnow()
            db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
