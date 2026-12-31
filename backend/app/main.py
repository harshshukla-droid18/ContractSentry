from __future__ import annotations

import base64
import hashlib
import hmac
import struct
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import SQLAlchemyError

from .engine import SpecificationError, compare_specs, parse_spec
from .ai import ai_status, generate_explanations

APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
PROJECT_ROOT = BACKEND_DIR.parent
STATIC_DIR = PROJECT_ROOT / "frontend" / "static"
SAMPLE_DIR = APP_DIR / "samples"
DEPLOYMENT_MODE = os.getenv("CONTRACTSENTRY_DEPLOYMENT_MODE", "local").strip().lower()
IS_HOSTED = DEPLOYMENT_MODE == "vercel" or bool(os.getenv("VERCEL"))
DATA_DIR = Path(os.getenv("CONTRACTSENTRY_DATA_DIR", "/tmp/contractsentry" if IS_HOSTED else str(PROJECT_ROOT / "data"))).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "contractsentry.sqlite3"
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
SESSION_COOKIE = "contractsentry_session"
SESSION_TTL_SECONDS = 8 * 60 * 60
PBKDF2_ITERATIONS = 600_000
MIN_PASSWORD_LENGTH = 12
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_REQUEST_BYTES = 5 * 1024 * 1024
_AUTH_LOCK = threading.Lock()
_LOGIN_FAILURES: dict[str, list[float]] = {}

if IS_HOSTED:
    required_env = ["DATABASE_URL", "CONTRACTSENTRY_SESSION_SECRET", "CONTRACTSENTRY_BOOTSTRAP_USERNAME", "CONTRACTSENTRY_BOOTSTRAP_PASSWORD"]
    missing_env = [key for key in required_env if not os.getenv(key)]
    if missing_env:
        raise RuntimeError("Hosted deployment is not configured. Set: " + ", ".join(missing_env))
    if not DATABASE_URL.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
        raise RuntimeError("Hosted deployment requires a PostgreSQL DATABASE_URL. SQLite is not persistent on serverless platforms.")


def _load_or_create_secret(filename: str, size: int = 32) -> bytes:
    """Persist local signing material outside source control."""
    path = DATA_DIR / filename
    try:
        value = path.read_bytes()
        if len(value) >= size:
            return value
    except OSError:
        pass
    value = secrets.token_bytes(size)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_bytes(value)
    try:
        os.chmod(temp, 0o600)
    except OSError:
        pass
    temp.replace(path)
    return value


if IS_HOSTED:
    _SESSION_SECRET = os.environ["CONTRACTSENTRY_SESSION_SECRET"]
    if len(_SESSION_SECRET) < 64:
        raise RuntimeError("CONTRACTSENTRY_SESSION_SECRET must contain at least 64 characters. Generate a unique secret with Python secrets.token_hex(48).")
else:
    _SESSION_SECRET = _load_or_create_secret("session_secret.bin", 48).hex()
_SESSION_SIGNER = URLSafeTimedSerializer(_SESSION_SECRET, salt="contractsentry-session-v2")
_MFA_ENCRYPTION_KEY = base64.urlsafe_b64encode(hmac.new(_SESSION_SECRET.encode("utf-8"), b"contractsentry-totp-encryption-v1", hashlib.sha256).digest())
_MFA_CIPHER = Fernet(_MFA_ENCRYPTION_KEY)

if DATABASE_URL:
    normalized_url = DATABASE_URL
    if normalized_url.startswith("postgres://"):
        normalized_url = "postgresql+psycopg://" + normalized_url[len("postgres://"):]
    elif normalized_url.startswith("postgresql://"):
        normalized_url = "postgresql+psycopg://" + normalized_url[len("postgresql://"):]
    DB_ENGINE = create_engine(normalized_url, pool_pre_ping=True, pool_size=1, max_overflow=0, pool_recycle=300, pool_timeout=10)
else:
    DB_ENGINE = create_engine(
        f"sqlite:///{DB_PATH.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 10},
        pool_pre_ping=True,
    )
    @event.listens_for(DB_ENGINE, "connect")
    def _configure_sqlite_connection(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()


class CompatibleRow(dict):
    """Mapping row that also supports sqlite3.Row-style positional access."""
    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class CompatibleResult:
    def __init__(self, result):
        self._result = result
        self.rowcount = result.rowcount

    @staticmethod
    def _convert(row):
        return CompatibleRow(dict(row._mapping)) if row is not None else None

    def fetchone(self):
        return self._convert(self._result.fetchone())

    def fetchall(self):
        return [self._convert(row) for row in self._result.fetchall()]


class CompatibleConnection:
    """Tiny DB adapter preserving the existing parameterized qmark query style."""
    def __init__(self, connection):
        self._connection = connection

    def execute(self, statement: str, parameters=()):
        values = tuple(parameters or ())
        position = 0

        def replace_placeholder(_match):
            nonlocal position
            token = f":p{position}"
            position += 1
            return token

        converted = re.sub(r"\?", replace_placeholder, statement)
        bindings = {f"p{index}": value for index, value in enumerate(values)}
        return CompatibleResult(self._connection.execute(text(converted), bindings))


@contextmanager
def get_connection():
    connection = DB_ENGINE.connect()
    transaction = connection.begin()
    try:
        yield CompatibleConnection(connection)
        transaction.commit()
    except Exception:
        transaction.rollback()
        raise
    finally:
        connection.close()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _password_record(password: str) -> tuple[str, str]:
    salt = secrets.token_bytes(24)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return salt.hex(), digest.hex()


def _password_valid(password: str) -> bool:
    if not MIN_PASSWORD_LENGTH <= len(password) <= 128:
        return False
    if password.strip() != password:
        return False
    if password.casefold() in {"password1234", "password12345", "harsh@123", "qwerty123456"}:
        return False
    return True


def _verify_secret(secret_value: str, salt_hex: str, digest_hex: str) -> bool:
    try:
        candidate = hashlib.pbkdf2_hmac("sha256", secret_value.encode("utf-8"), bytes.fromhex(salt_hex), PBKDF2_ITERATIONS).hex()
        return hmac.compare_digest(candidate, digest_hex)
    except (ValueError, TypeError):
        return False


def _get_account():
    with get_connection() as conn:
        return conn.execute("SELECT * FROM account WHERE id=?", (1,)).fetchone()


def _audit(event_name: str, detail: str = "") -> None:
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO security_events (id,created_at,event,detail) VALUES (?,?,?,?)",
            ("evt_" + uuid.uuid4().hex[:16], _utc_now(), event_name[:60], detail[:240]),
        )
        conn.execute("DELETE FROM security_events WHERE id NOT IN (SELECT id FROM security_events ORDER BY created_at DESC, id DESC LIMIT 250)")


def _session_payload_from_headers(headers: dict[str, str]) -> dict[str, Any] | None:
    cookie_header = headers.get("cookie", "")
    for item in cookie_header.split(";"):
        name, separator, value = item.strip().partition("=")
        if separator and name == SESSION_COOKIE:
            try:
                payload = _SESSION_SIGNER.loads(value, max_age=SESSION_TTL_SECONDS)
                account = _get_account()
                if (isinstance(payload, dict) and account
                        and payload.get("sub") == account["username"]
                        and payload.get("ver") == account["session_version"]):
                    return payload
            except (BadSignature, SignatureExpired, TypeError, ValueError, SQLAlchemyError):
                return None
    return None


def _auth_required_path(path: str) -> bool:
    if path == "/" or path.startswith("/static/"):
        return False
    if path in {"/api/auth/login", "/api/auth/status", "/api/auth/logout", "/api/auth/recovery-reset"}:
        return False
    return path.startswith("/api/") or path in {"/docs", "/redoc", "/openapi.json"}


app = FastAPI(
    title="ContractSentry API",
    version="1.6.0",
    description="Evidence-first OpenAPI compatibility analysis.",
    docs_url=None if IS_HOSTED else "/docs",
    redoc_url=None if IS_HOSTED else "/redoc",
    openapi_url=None if IS_HOSTED else "/openapi.json",
)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class LocalWorkspaceGuard:
    """Enforce local-only access in local mode and session protection in hosted mode."""
    def __init__(self, application):
        self.application = application

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.application(scope, receive, send)
            return

        headers = {key.decode("latin1").lower(): value.decode("latin1") for key, value in scope.get("headers", [])}
        method = scope.get("method", "GET").upper()
        host_header = headers.get("host", "")
        try:
            parsed_host = urlsplit("//" + host_header)
            host_name = (parsed_host.hostname or "").lower()
            _ = parsed_host.port
            host_syntax_valid = bool(host_name) and not parsed_host.username and not parsed_host.password and not parsed_host.path and not parsed_host.query and not parsed_host.fragment
        except ValueError:
            host_name, host_syntax_valid = "", False

        if not IS_HOSTED:
            client_host = (scope.get("client") or ("", 0))[0]
            try:
                is_loopback = ipaddress.ip_address(str(client_host).split("%", 1)[0]).is_loopback
            except ValueError:
                is_loopback = False
            if not is_loopback:
                await self._reject(send, 403, "This workspace only accepts connections from this computer.")
                return
            if not host_syntax_valid or host_name not in {"127.0.0.1", "localhost", "::1"}:
                await self._reject(send, 403, "This workspace only accepts local Host headers.")
                return
        else:
            allowed_hosts = {x.strip().lower().split(":", 1)[0] for x in os.getenv("CONTRACTSENTRY_ALLOWED_HOSTS", "").split(",") if x.strip()}
            for value in (os.getenv("VERCEL_URL", ""), os.getenv("VERCEL_PROJECT_PRODUCTION_URL", "")):
                if value.strip():
                    allowed_hosts.add(value.strip().lower().split(":", 1)[0])
            if not host_syntax_valid or host_name not in allowed_hosts:
                await self._reject(send, 403, "This Host header is not allowed for this deployment.")
                return

        if method in {"POST", "PUT", "PATCH", "DELETE"} and headers.get("origin"):
            try:
                origin = urlsplit(headers["origin"])
                host = host_header.lower()
                effective_scheme = headers.get("x-forwarded-proto", scope.get("scheme", "http")).split(",", 1)[0].strip().lower()
                same_origin = (
                    origin.scheme.lower() == effective_scheme
                    and origin.netloc.lower() == host
                    and not origin.username and not origin.password
                    and not origin.path and not origin.query and not origin.fragment
                )
            except ValueError:
                same_origin = False
            if not same_origin:
                await self._reject(send, 403, "Cross-origin state-changing requests are not allowed.")
                return

        if _auth_required_path(scope.get("path", "")) and _session_payload_from_headers(headers) is None:
            await self._reject(send, 401, "Authentication required. Please sign in to continue.")
            return

        if method in {"POST", "PUT", "PATCH", "DELETE"}:
            content_length = headers.get("content-length")
            if content_length:
                try:
                    if int(content_length) > MAX_REQUEST_BYTES:
                        await self._reject(send, 413, "Request body exceeds the 5 MB limit.")
                        return
                except ValueError:
                    await self._reject(send, 400, "Invalid Content-Length header.")
                    return
            original_receive = receive
            chunks, size = [], 0
            while True:
                message = await original_receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                size += len(chunk)
                if size > MAX_REQUEST_BYTES:
                    await self._reject(send, 413, "Request body exceeds the 5 MB limit.")
                    return
                chunks.append(chunk)
                if not message.get("more_body", False):
                    break
            body, sent = b"".join(chunks), False

            async def replay_receive():
                nonlocal sent
                if not sent:
                    sent = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return await original_receive()
            receive = replay_receive

        async def secure_send(message):
            if message["type"] == "http.response.start":
                response_headers = list(message.get("headers", []))
                names = {key.lower() for key, _ in response_headers}
                additions = [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                    (b"content-security-policy", b"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"),
                ]
                if IS_HOSTED:
                    additions.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
                if scope.get("path", "").startswith("/api/"):
                    additions.append((b"cache-control", b"no-store"))
                response_headers.extend((key, value) for key, value in additions if key not in names)
                message["headers"] = response_headers
            await send(message)
        await self.application(scope, receive, secure_send)

    @staticmethod
    async def _reject(send, status, detail):
        body = json.dumps({"detail": detail}).encode("utf-8")
        await send({"type": "http.response.start", "status": status, "headers": [
            (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode("ascii")),
            (b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"),
            (b"cache-control", b"no-store"),
        ]})
        await send({"type": "http.response.body", "body": body})


app.add_middleware(LocalWorkspaceGuard)


def init_db() -> None:
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS comparisons (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, baseline_name TEXT NOT NULL, candidate_name TEXT NOT NULL,
            created_at TEXT NOT NULL, release_gate TEXT NOT NULL, total INTEGER NOT NULL, breaking INTEGER NOT NULL,
            non_breaking INTEGER NOT NULL, needs_review INTEGER NOT NULL, report_json TEXT NOT NULL)""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_comparisons_created ON comparisons(created_at DESC)")
        conn.execute("""CREATE TABLE IF NOT EXISTS account (
            id INTEGER PRIMARY KEY, username TEXT NOT NULL, password_hash TEXT NOT NULL, password_salt TEXT NOT NULL,
            session_version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            last_login_at TEXT, password_changed_at TEXT, recovery_code_hash TEXT, recovery_code_created_at TEXT,
            failed_attempts INTEGER NOT NULL DEFAULT 0, locked_until REAL, last_failed_at REAL,
            mfa_secret_encrypted TEXT, mfa_pending_secret_encrypted TEXT, mfa_enabled_at TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS security_events (
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, event TEXT NOT NULL, detail TEXT NOT NULL)""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_security_events_created ON security_events(created_at DESC)")
        conn.execute("CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        # Forward-compatible account migrations for an existing local database.
        if DB_ENGINE.dialect.name == "sqlite":
            account_columns = {row["name"] for row in conn.execute("PRAGMA table_info(account)").fetchall()}
            for column in ("mfa_secret_encrypted", "mfa_pending_secret_encrypted", "mfa_enabled_at"):
                if column not in account_columns:
                    conn.execute(f"ALTER TABLE account ADD COLUMN {column} TEXT")
        else:
            # IF NOT EXISTS prevents concurrent cold starts racing the same migration.
            for column in ("mfa_secret_encrypted", "mfa_pending_secret_encrypted", "mfa_enabled_at"):
                conn.execute(f"ALTER TABLE account ADD COLUMN IF NOT EXISTS {column} TEXT")
    account = _get_account()
    if account is None:
        username = (os.getenv("CONTRACTSENTRY_BOOTSTRAP_USERNAME") or os.getenv("CONTRACTSENTRY_USERNAME") or ("Harsh18" if not IS_HOSTED else "")).strip()
        password = os.getenv("CONTRACTSENTRY_BOOTSTRAP_PASSWORD") or os.getenv("CONTRACTSENTRY_PASSWORD") or ("Harsh@123" if not IS_HOSTED else "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
            raise RuntimeError("Set a valid CONTRACTSENTRY_BOOTSTRAP_USERNAME (3-32 letters, digits, dot, underscore or hyphen).")
        temporary_local_credential = (not IS_HOSTED and not os.getenv("CONTRACTSENTRY_BOOTSTRAP_PASSWORD")
                                      and not os.getenv("CONTRACTSENTRY_PASSWORD"))
        if not _password_valid(password) and not (temporary_local_credential and password == "Harsh@123"):
            raise RuntimeError("Set CONTRACTSENTRY_BOOTSTRAP_PASSWORD to a unique password of at least 12 characters before first start.")
        salt, digest = _password_record(password)
        now = _utc_now()
        with get_connection() as conn:
            created = conn.execute("""INSERT INTO account
                (id,username,password_hash,password_salt,session_version,created_at,updated_at,password_changed_at)
                VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING""", (1, username, digest, salt, 1, now, now, now))
        if created.rowcount == 1:
            _audit("account_initialized", "Initial single-owner account created")


init_db()


def _totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _totp_secret_decode(secret: str) -> bytes:
    normalized = re.sub(r"\s+", "", secret).upper()
    normalized += "=" * ((8 - len(normalized) % 8) % 8)
    return base64.b32decode(normalized, casefold=True)


def _encrypt_totp_secret(secret: str) -> str:
    return _MFA_CIPHER.encrypt(secret.encode("ascii")).decode("ascii")


def _decrypt_totp_secret(encrypted: str | None) -> str | None:
    if not encrypted:
        return None
    try:
        return _MFA_CIPHER.decrypt(encrypted.encode("ascii")).decode("ascii")
    except (InvalidToken, ValueError, UnicodeDecodeError):
        return None


def _totp_code(secret: str, timestamp: float | None = None) -> str:
    counter = int((time.time() if timestamp is None else timestamp) // 30)
    digest = hmac.new(_totp_secret_decode(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 1_000_000:06d}"


def _verify_totp(encrypted_secret: str | None, supplied_code: str | None) -> bool:
    secret = _decrypt_totp_secret(encrypted_secret)
    code = str(supplied_code or "").strip()
    if not secret or not re.fullmatch(r"\d{6}", code):
        return False
    now = time.time()
    return any(hmac.compare_digest(_totp_code(secret, now + (step * 30)), code) for step in (-1, 0, 1))


def _verify_mfa_if_enabled(account, supplied_code: str | None) -> bool:
    return not account["mfa_secret_encrypted"] or _verify_totp(account["mfa_secret_encrypted"], supplied_code)


def _totp_uri(secret: str, username: str) -> str:
    from urllib.parse import quote
    label = quote(f"ContractSentry:{username}", safe="")
    return f"otpauth://totp/{label}?secret={secret}&issuer=ContractSentry&algorithm=SHA1&digits=6&period=30"


def _account_for_auth(username: str):
    account = _get_account()
    if not account or not hmac.compare_digest(str(account["username"]).casefold(), str(username).strip().casefold()):
        return None
    return account


def _issue_session(response: Response, request: Request, account) -> None:
    token = _SESSION_SIGNER.dumps({"sub": account["username"], "ver": account["session_version"], "jti": secrets.token_urlsafe(12)})
    response.set_cookie(
        key=SESSION_COOKIE, value=token, max_age=SESSION_TTL_SECONDS, httponly=True,
        secure=IS_HOSTED or request.url.scheme == "https", samesite="strict", path="/",
    )


def _clear_session(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE, path="/", httponly=True, samesite="strict")


def _validate_username(username: str) -> str:
    username = username.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
        raise HTTPException(status_code=422, detail="Username must be 3-32 characters and use only letters, numbers, dot, underscore or hyphen.")
    return username


def _validate_new_password(password: str, current: str | None = None) -> str:
    if not _password_valid(password):
        raise HTTPException(status_code=422, detail="Use a unique password between 12 and 128 characters, without leading or trailing spaces.")
    if current is not None and hmac.compare_digest(password, current):
        raise HTTPException(status_code=422, detail="Choose a password different from your current password.")
    return password


def _verify_current_password(account, candidate: str) -> bool:
    return _verify_secret(candidate, account["password_salt"], account["password_hash"])


def _normalize_recovery_code(code: str) -> str:
    return re.sub(r"[^A-Fa-f0-9]", "", code).lower()


def seed_prepared_workspace() -> None:
    """Seed only once per database, not once per serverless instance."""
    with get_connection() as conn:
        claim = conn.execute("INSERT INTO app_meta (key,value) VALUES (?,?) ON CONFLICT(key) DO NOTHING", ("prepared_workspace_seeded", _utc_now()))
        should_seed = claim.rowcount == 1
        existing = conn.execute("SELECT COUNT(*) FROM comparisons").fetchone()[0]
    if not should_seed or existing:
        return
    baseline_path, candidate_path = SAMPLE_DIR / "users-v1.yaml", SAMPLE_DIR / "users-v2.yaml"
    try:
        old_doc = parse_spec(baseline_path.read_bytes(), baseline_path.name)
        new_doc = parse_spec(candidate_path.read_bytes(), candidate_path.name)
        report = compare_specs(old_doc, new_doc, baseline_path.name, candidate_path.name)
        _store_report(report, "Prepared Users API comparison")
    except (OSError, SpecificationError):
        return


class LoginPayload(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=128)
    totp_code: str | None = Field(default=None, max_length=12)


class PasswordChangePayload(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)
    totp_code: str | None = Field(default=None, max_length=12)


class UsernameChangePayload(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_username: str = Field(min_length=3, max_length=32)
    totp_code: str | None = Field(default=None, max_length=12)


class RecoveryCodePayload(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    totp_code: str | None = Field(default=None, max_length=12)


class MfaSetupPayload(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)


class MfaCodePayload(BaseModel):
    totp_code: str = Field(min_length=6, max_length=12)


class MfaDisablePayload(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    totp_code: str = Field(min_length=6, max_length=12)


class ClearHistoryPayload(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    totp_code: str | None = Field(default=None, max_length=12)


class SessionRevokePayload(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    totp_code: str | None = Field(default=None, max_length=12)


class DeleteComparisonPayload(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    totp_code: str | None = Field(default=None, max_length=12)


class RecoveryResetPayload(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    recovery_code: str = Field(min_length=16, max_length=64)
    new_password: str = Field(min_length=1, max_length=128)


@app.get("/api/auth/status")
def auth_status(request: Request):
    headers = {"cookie": request.headers.get("cookie", "")}
    session = _session_payload_from_headers(headers)
    account = _get_account()
    return {
        "authenticated": session is not None,
        "username": account["username"] if session and account else None,
        "login_hint": account["username"] if account else "",
        "mfa_required": bool(account and account["mfa_secret_encrypted"]),
        "mode": "hosted" if IS_HOSTED else "local",
    }


@app.post("/api/auth/login")
def auth_login(payload: LoginPayload, request: Request, response: Response):
    account = _get_account()
    if not account:
        raise HTTPException(status_code=503, detail="The account store is not initialized.")
    now_epoch = time.time()
    locked_until = float(account["locked_until"] or 0)
    if locked_until > now_epoch:
        raise HTTPException(status_code=429, detail="Sign-in is temporarily locked. Wait five minutes and try again.")

    username_matches = hmac.compare_digest(str(account["username"]).casefold().encode("utf-8"), payload.username.strip().casefold().encode("utf-8"))
    password_matches = _verify_current_password(account, payload.password)
    mfa_matches = not account["mfa_secret_encrypted"] or _verify_totp(account["mfa_secret_encrypted"], payload.totp_code)
    if not (username_matches and password_matches and mfa_matches):
        last_failed_at = float(account["last_failed_at"] or 0)
        failures = int(account["failed_attempts"] or 0) + 1 if now_epoch - last_failed_at < 300 else 1
        new_lockout = now_epoch + 300 if failures >= 5 else None
        with get_connection() as conn:
            conn.execute("UPDATE account SET failed_attempts=?, locked_until=?, last_failed_at=? WHERE id=?", (failures, new_lockout, now_epoch, 1))
        _audit("login_failed", "Invalid credentials")
        raise HTTPException(status_code=401, detail="The username, password or authenticator code is incorrect.")

    now = _utc_now()
    with get_connection() as conn:
        conn.execute("UPDATE account SET failed_attempts=0, locked_until=NULL, last_failed_at=NULL, last_login_at=?, updated_at=? WHERE id=?", (now, now, 1))
    account = _get_account()
    _issue_session(response, request, account)
    _audit("login_succeeded", "Account signed in")
    return {"authenticated": True, "username": account["username"], "mfa_enabled": bool(account["mfa_secret_encrypted"]), "expires_in": SESSION_TTL_SECONDS}


@app.post("/api/auth/logout")
def auth_logout(response: Response):
    _clear_session(response)
    return {"authenticated": False}


@app.post("/api/auth/recovery-reset")
def auth_recovery_reset(payload: RecoveryResetPayload, request: Request, response: Response):
    account = _account_for_auth(payload.username)
    normalized = _normalize_recovery_code(payload.recovery_code)
    if not account or len(normalized) != 32 or not account["recovery_code_hash"]:
        _audit("recovery_failed", "Invalid account or recovery code")
        raise HTTPException(status_code=400, detail="The account or recovery code is invalid.")
    candidate_hash = hashlib.sha256(normalized.encode("ascii")).hexdigest()
    if not hmac.compare_digest(candidate_hash, account["recovery_code_hash"]):
        _audit("recovery_failed", "Invalid account or recovery code")
        raise HTTPException(status_code=400, detail="The account or recovery code is invalid.")
    _validate_new_password(payload.new_password)
    salt, digest = _password_record(payload.new_password)
    now = _utc_now()
    with get_connection() as conn:
        conn.execute("""UPDATE account SET password_hash=?, password_salt=?, password_changed_at=?, updated_at=?,
            recovery_code_hash=NULL, recovery_code_created_at=NULL, session_version=session_version+1,
            failed_attempts=0, locked_until=NULL, last_failed_at=NULL,
            mfa_secret_encrypted=NULL, mfa_pending_secret_encrypted=NULL, mfa_enabled_at=NULL WHERE id=?""", (digest, salt, now, now, 1))
    updated = _get_account()
    _issue_session(response, request, updated)
    _audit("password_recovered", "Password reset using one-time recovery code; prior sessions revoked")
    return {"authenticated": True, "username": updated["username"], "mfa_enabled": False, "message": "Password reset. The recovery code can no longer be used."}


@app.post("/api/settings/username")
def change_username(payload: UsernameChangePayload, request: Request, response: Response):
    account = _get_account()
    if not _verify_current_password(account, payload.current_password):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if not _verify_mfa_if_enabled(account, payload.totp_code):
        raise HTTPException(status_code=401, detail="A valid authenticator code is required.")
    username = _validate_username(payload.new_username)
    if username.casefold() == account["username"].casefold():
        raise HTTPException(status_code=422, detail="New username is the same as your current username.")
    now = _utc_now()
    with get_connection() as conn:
        conn.execute("UPDATE account SET username=?, updated_at=?, session_version=session_version+1 WHERE id=?", (username, now, 1))
    updated = _get_account()
    _issue_session(response, request, updated)
    _audit("username_changed", "Account username updated; previous sessions revoked")
    return {"username": updated["username"], "message": "Username updated. Other sessions were revoked."}


@app.post("/api/settings/password")
def change_password(payload: PasswordChangePayload, request: Request, response: Response):
    account = _get_account()
    if not _verify_current_password(account, payload.current_password):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if not _verify_mfa_if_enabled(account, payload.totp_code):
        raise HTTPException(status_code=401, detail="A valid authenticator code is required.")
    _validate_new_password(payload.new_password, payload.current_password)
    salt, digest = _password_record(payload.new_password)
    now = _utc_now()
    with get_connection() as conn:
        conn.execute("""UPDATE account SET password_hash=?, password_salt=?, password_changed_at=?, updated_at=?,
            session_version=session_version+1 WHERE id=?""", (digest, salt, now, now, 1))
    updated = _get_account()
    _issue_session(response, request, updated)
    _audit("password_changed", "Password updated; previous sessions revoked")
    return {"changed": True, "message": "Password changed. Other sessions were revoked."}


@app.post("/api/settings/mfa/setup")
def setup_mfa(payload: MfaSetupPayload):
    account = _get_account()
    if not _verify_current_password(account, payload.current_password):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if account["mfa_secret_encrypted"]:
        raise HTTPException(status_code=409, detail="Authenticator verification is already enabled.")
    secret = _totp_secret()
    encrypted = _encrypt_totp_secret(secret)
    with get_connection() as conn:
        conn.execute("UPDATE account SET mfa_pending_secret_encrypted=?, updated_at=? WHERE id=?", (encrypted, _utc_now(), 1))
    _audit("mfa_setup_started", "Authenticator setup started; no authenticator secret was written to the security log")
    return {"secret": secret, "otpauth_uri": _totp_uri(secret, account["username"]), "issuer": "ContractSentry", "period_seconds": 30, "digits": 6}


@app.post("/api/settings/mfa/confirm")
def confirm_mfa(payload: MfaCodePayload, request: Request, response: Response):
    account = _get_account()
    if not account["mfa_pending_secret_encrypted"]:
        raise HTTPException(status_code=409, detail="Start authenticator setup again before confirming it.")
    if not _verify_totp(account["mfa_pending_secret_encrypted"], payload.totp_code):
        _audit("mfa_setup_failed", "Authenticator verification code did not match")
        raise HTTPException(status_code=400, detail="The authenticator code is invalid or expired.")
    now = _utc_now()
    with get_connection() as conn:
        conn.execute("UPDATE account SET mfa_secret_encrypted=mfa_pending_secret_encrypted, mfa_pending_secret_encrypted=NULL, mfa_enabled_at=?, session_version=session_version+1, updated_at=? WHERE id=?", (now, now, 1))
    updated = _get_account()
    _issue_session(response, request, updated)
    _audit("mfa_enabled", "Authenticator verification enabled; previous sessions revoked")
    return {"enabled": True, "message": "Two-factor authentication is enabled."}


@app.post("/api/settings/mfa/disable")
def disable_mfa(payload: MfaDisablePayload, request: Request, response: Response):
    account = _get_account()
    if not _verify_current_password(account, payload.current_password):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if not account["mfa_secret_encrypted"] or not _verify_totp(account["mfa_secret_encrypted"], payload.totp_code):
        raise HTTPException(status_code=401, detail="The authenticator code is incorrect.")
    now = _utc_now()
    with get_connection() as conn:
        conn.execute("UPDATE account SET mfa_secret_encrypted=NULL, mfa_pending_secret_encrypted=NULL, mfa_enabled_at=NULL, session_version=session_version+1, updated_at=? WHERE id=?", (now, 1))
    updated = _get_account()
    _issue_session(response, request, updated)
    _audit("mfa_disabled", "Authenticator verification disabled after password and code verification; previous sessions revoked")
    return {"enabled": False, "message": "Two-factor authentication is disabled."}


@app.post("/api/settings/recovery-code")
def create_recovery_code(payload: RecoveryCodePayload):
    account = _get_account()
    if not _verify_current_password(account, payload.current_password):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if not _verify_mfa_if_enabled(account, payload.totp_code):
        raise HTTPException(status_code=401, detail="A valid authenticator code is required.")
    raw = secrets.token_hex(16).upper()
    recovery_code = "-".join(raw[index:index + 8] for index in range(0, len(raw), 8))
    digest = hashlib.sha256(raw.lower().encode("ascii")).hexdigest()
    now = _utc_now()
    with get_connection() as conn:
        conn.execute("UPDATE account SET recovery_code_hash=?, recovery_code_created_at=?, updated_at=? WHERE id=?", (digest, now, now, 1))
    _audit("recovery_code_created", "A new one-time recovery code was generated; previous code invalidated")
    return {"recovery_code": recovery_code, "created_at": now, "warning": "Shown once. Store it offline. It replaces any previous recovery code."}


@app.post("/api/settings/revoke-sessions")
def revoke_sessions(payload: SessionRevokePayload, response: Response):
    account = _get_account()
    if not _verify_current_password(account, payload.current_password):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if not _verify_mfa_if_enabled(account, payload.totp_code):
        raise HTTPException(status_code=401, detail="A valid authenticator code is required.")
    with get_connection() as conn:
        conn.execute("UPDATE account SET session_version=session_version+1, updated_at=? WHERE id=?", (_utc_now(), 1))
    _clear_session(response)
    _audit("sessions_revoked", "All browser sessions revoked after password re-authentication")
    return {"revoked": True, "message": "All sessions were revoked. Sign in again."}


class BackupPayload(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    totp_code: str | None = Field(default=None, max_length=12)


@app.post("/api/settings/backup.json")
def export_workspace_backup(payload: BackupPayload):
    account = _get_account()
    if not _verify_current_password(account, payload.current_password):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if not _verify_mfa_if_enabled(account, payload.totp_code):
        raise HTTPException(status_code=401, detail="A valid authenticator code is required.")
    with get_connection() as conn:
        rows = conn.execute("SELECT report_json FROM comparisons ORDER BY created_at ASC").fetchall()
    reports = [json.loads(row["report_json"]) for row in rows]
    backup = {
        "application": "ContractSentry",
        "backup_schema": "1.0",
        "created_at": _utc_now(),
        "record_count": len(reports),
        "comparisons": reports,
        "notice": "This backup contains API contract findings and may contain sensitive specification metadata. Store it securely.",
    }
    _audit("workspace_backup_exported", f"Exported {len(reports)} comparison record(s)")
    return Response(content=json.dumps(backup, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="contractsentry-workspace-backup.json"'})


@app.post("/api/settings/clear-history")
def clear_history(payload: ClearHistoryPayload):
    account = _get_account()
    if not _verify_current_password(account, payload.current_password):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if not _verify_mfa_if_enabled(account, payload.totp_code):
        raise HTTPException(status_code=401, detail="A valid authenticator code is required.")
    with get_connection() as conn:
        result = conn.execute("DELETE FROM comparisons")
    _audit("comparison_history_cleared", f"Deleted {result.rowcount} comparison record(s)")
    return {"deleted": result.rowcount}


@app.get("/api/settings/security-events")
def security_events():
    with get_connection() as conn:
        rows = conn.execute("SELECT created_at,event,detail FROM security_events ORDER BY created_at DESC LIMIT 20").fetchall()
    return {"items": [dict(row) for row in rows]}


def _safe_filename(name: str | None) -> str:
    value = (name or "uploaded.yaml").replace("\\", "/").split("/")[-1].strip()
    value = "".join(ch for ch in value if ch.isalnum() or ch in "._- ")[:100]
    return value or "uploaded.yaml"


async def _read_upload(file: UploadFile) -> tuple[str, bytes]:
    filename = _safe_filename(file.filename)
    if Path(filename).suffix.lower() not in {".yaml", ".yml", ".json"}:
        raise HTTPException(status_code=400, detail=f"{filename}: use a .yaml, .yml or .json file.")
    raw = await file.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail=f"{filename}: file exceeds the 2 MB limit.")
    return filename, raw


def _store_report(report: dict[str, Any], name: str) -> dict[str, Any]:
    report_id = "cmp_" + uuid.uuid4().hex[:12]
    created = _utc_now()
    report["comparison_id"] = report_id
    report["name"] = name[:100] or "Untitled comparison"
    report["created_at"] = created
    summary = report["summary"]
    with get_connection() as conn:
        conn.execute("""INSERT INTO comparisons
            (id,name,baseline_name,candidate_name,created_at,release_gate,total,breaking,non_breaking,needs_review,report_json)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (report_id, report["name"], report["baseline"]["file_name"], report["candidate"]["file_name"],
             created, report["release_gate"]["status"], summary["total"], summary["breaking"],
             summary["non_breaking"], summary["needs_review"], json.dumps(report, ensure_ascii=False)))
    return report


seed_prepared_workspace()


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health():
    try:
        with get_connection() as conn:
            conn.execute("SELECT 1").fetchone()
        db_status = "connected"
    except (SQLAlchemyError, sqlite3.Error):
        db_status = "unavailable"
    return {
        "status": "ok" if db_status == "connected" else "degraded",
        "application": "ContractSentry",
        "version": "1.6.0",
        "database": db_status,
        "engine": "deterministic-rules-1.2",
        "ai": "configured" if ai_status()["configured"] else "not_configured",
    }


@app.get("/api/dashboard")
def dashboard():
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM comparisons ORDER BY created_at DESC LIMIT 6").fetchall()
        aggregates = conn.execute("""SELECT COUNT(*) AS total, COALESCE(SUM(breaking),0) AS breaking,
            COALESCE(SUM(non_breaking),0) AS non_breaking, COALESCE(SUM(needs_review),0) AS needs_review
            FROM comparisons""").fetchone()
    return {
        "totals": dict(aggregates),
        "recent": [
            {"id": r["id"], "name": r["name"], "baseline_name": r["baseline_name"],
             "candidate_name": r["candidate_name"], "created_at": r["created_at"],
             "release_gate": r["release_gate"], "total": r["total"], "breaking": r["breaking"],
             "non_breaking": r["non_breaking"], "needs_review": r["needs_review"]}
            for r in rows
        ],
        "system": {"api": "operational", "database": DB_ENGINE.dialect.name, "ai": ai_status(), "access": "loopback-only" if not IS_HOSTED else "hosted"}
    }


@app.post("/api/comparisons")
async def create_comparison(
    baseline: UploadFile = File(...),
    candidate: UploadFile = File(...),
    comparison_name: str = Form(""),
):
    baseline_name, baseline_raw = await _read_upload(baseline)
    candidate_name, candidate_raw = await _read_upload(candidate)
    try:
        old_doc = parse_spec(baseline_raw, baseline_name)
        new_doc = parse_spec(candidate_raw, candidate_name)
        report = compare_specs(old_doc, new_doc, baseline_name, candidate_name)
    except SpecificationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        # Return a safe error without exposing local paths or stack traces.
        raise HTTPException(status_code=400, detail="The specifications could not be compared. Check the files and try again.") from exc
    default_name = f"{old_doc.get('info', {}).get('title', 'API')} comparison"
    return _store_report(report, comparison_name.strip() or default_name)


@app.post("/api/comparisons/prepared")
def run_demo():
    baseline_path = SAMPLE_DIR / "users-v1.yaml"
    candidate_path = SAMPLE_DIR / "users-v2.yaml"
    try:
        old_doc = parse_spec(baseline_path.read_bytes(), baseline_path.name)
        new_doc = parse_spec(candidate_path.read_bytes(), candidate_path.name)
        report = compare_specs(old_doc, new_doc, baseline_path.name, candidate_path.name)
    except SpecificationError as exc:
        raise HTTPException(status_code=500, detail=f"The bundled example files are invalid: {exc}") from exc
    return _store_report(report, "Users API · v1 → v2 (prepared comparison)")


@app.get("/api/comparisons")
def list_comparisons(q: str = ""):
    query = f"%{q.strip()}%"
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT id,name,baseline_name,candidate_name,created_at,release_gate,total,breaking,non_breaking,needs_review
            FROM comparisons WHERE name LIKE ? OR baseline_name LIKE ? OR candidate_name LIKE ?
            ORDER BY created_at DESC LIMIT 100""", (query, query, query)
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@app.get("/api/comparisons/{comparison_id}")
def get_comparison(comparison_id: str):
    with get_connection() as conn:
        row = conn.execute("SELECT report_json FROM comparisons WHERE id=?", (comparison_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Comparison not found.")
    return json.loads(row["report_json"])


@app.post("/api/comparisons/{comparison_id}/explanations")
def refresh_explanations(comparison_id: str):
    report = get_comparison(comparison_id)
    return generate_explanations(report)


@app.get("/api/comparisons/{comparison_id}/export.json")
def export_json(comparison_id: str):
    report = get_comparison(comparison_id)
    filename = f"contractsentry-{comparison_id}.json"
    return Response(
        content=json.dumps(report, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@app.delete("/api/comparisons/{comparison_id}")
def delete_comparison(comparison_id: str, payload: DeleteComparisonPayload):
    account = _get_account()
    if not _verify_current_password(account, payload.current_password):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if not _verify_mfa_if_enabled(account, payload.totp_code):
        raise HTTPException(status_code=401, detail="A valid authenticator code is required.")
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM comparisons WHERE id=?", (comparison_id,))
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Comparison not found.")
    return {"deleted": True, "comparison_id": comparison_id}


@app.get("/api/settings")
def settings():
    account = _get_account()
    with get_connection() as conn:
        events = conn.execute("SELECT created_at,event,detail FROM security_events ORDER BY created_at DESC LIMIT 8").fetchall()
    return {
        "application": "ContractSentry",
        "version": "1.6.0",
        "mode": "hosted-single-owner" if IS_HOSTED else "local-single-user",
        "account": {
            "username": account["username"],
            "created_at": account["created_at"],
            "updated_at": account["updated_at"],
            "last_login_at": account["last_login_at"],
            "password_changed_at": account["password_changed_at"],
            "recovery_code_configured": bool(account["recovery_code_hash"]),
            "mfa_enabled": bool(account["mfa_secret_encrypted"]),
            "mfa_enabled_at": account["mfa_enabled_at"],
        },
        "security_events": [dict(row) for row in events],
        "ai": ai_status(),
        "storage": {"type": "PostgreSQL" if DB_ENGINE.dialect.name == "postgresql" else "SQLite", "location": "configured database", "uploaded_specs_retained": False},
        "limits": {"max_upload_mb": 2, "max_request_mb": 5, "supported_openapi": ["3.0.x", "3.1.x"], "remote_refs": "disabled"},
        "security": {
            "authentication": "Single-owner account with PBKDF2 password hashing and signed sessions",
            "session_lifetime_hours": SESSION_TTL_SECONDS // 3600,
            "session_cookie": "HttpOnly; SameSite=Strict; Secure on hosted HTTPS",
            "password_min_length": MIN_PASSWORD_LENGTH,
            "recovery": "One-time offline recovery code; no email provider required. Password recovery clears MFA, which must then be re-enrolled.",
            "multi_factor": "Optional time-based one-time password (TOTP) authenticator; encrypted secret at rest; no SMS/email service",
            "session_revocation": "Password, username or revoke-all action invalidates previous sessions",
            "rate_limit": "Five failed attempts trigger a five-minute account lockout",
            "remote_access": "hosted" if IS_HOSTED else "loopback-only",
            "cross_origin_mutations": "blocked when Origin is present",
            "request_body_limit_mb": MAX_REQUEST_BYTES // (1024 * 1024),
            "remote_ref_fetching": False,
            "file_retention": "uploaded specifications are parsed in memory and not stored",
        },
    }
