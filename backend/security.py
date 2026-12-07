import hashlib
import hmac
import logging
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from threading import BoundedSemaphore
from typing import Annotated
from uuid import uuid4

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, StringConstraints
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from . import db
from .config import DEMO, EXAMPLE_AVAILABLE, LOOPBACK, MAX_JSON, MAX_UPLOAD, ORIGINS, PRODUCTION, REGISTRATION, SECURE
from .storage import key_bytes

logger = logging.getLogger("ortolab.security")
auth = APIRouter(prefix="/auth")
COOKIE = "__Host-ortolab_session" if SECURE else "ortolab_session"
LEGACY_COOKIE = "ortolab_session"
TTL = 7 * 24 * 60 * 60
PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1, type=Type.ID)
DUMMY = PASSWORD_HASHER.hash(secrets.token_urlsafe(32))
PASSWORD_SLOTS = BoundedSemaphore(3)


class Guard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        method = scope["method"]
        path = scope["path"]
        is_api = path == "/api" or path.startswith("/api/")
        limit = MAX_UPLOAD if method == "POST" and path == "/api/experiments" else MAX_JSON
        if path.startswith("/api/auth/"):
            limit = 16384

        async def secure_send(message):
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                out["X-Content-Type-Options"] = "nosniff"
                out["Referrer-Policy"] = "no-referrer"
                out["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
                out["Cross-Origin-Resource-Policy"] = "same-origin"
                out["X-Frame-Options"] = "DENY"
                out["Content-Security-Policy"] = (
                    "default-src 'self'; script-src 'self'; style-src 'self'; "
                    "style-src-attr 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; "
                    "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
                )
                if PRODUCTION:
                    out["Strict-Transport-Security"] = "max-age=31536000"
                if is_api:
                    out["Cache-Control"] = "no-store"
            await send(message)

        if PRODUCTION and scope["scheme"] != "https":
            await JSONResponse({"error": "HTTPS bağlantısı gerekli."}, 400)(scope, receive, secure_send)
            return
        if is_api and method not in {"GET", "HEAD", "OPTIONS"}:
            if headers.get("content-encoding", "identity").lower() != "identity":
                await JSONResponse({"error": "İstek kodlaması desteklenmiyor."}, 415)(scope, receive, secure_send)
                return
            origin = headers.get("origin")
            if (
                headers.get("x-ortolab-request") != "1" or headers.get("sec-fetch-site") == "cross-site"
                or (origin is not None and origin not in ORIGINS)
            ):
                await JSONResponse({"error": "İstek kaynağı doğrulanamadı."}, 403)(scope, receive, secure_send)
                return
        lengths = headers.getlist("content-length")
        if lengths and (len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,10}", lengths[0]) or int(lengths[0]) > limit):
            await JSONResponse({"error": "İstek boyutu aşıldı."}, 413)(scope, receive, secure_send)
            return
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise HTTPException(413, "İstek boyutu aşıldı.")
            return message

        await self.app(scope, limited_receive, secure_send)


def fail(status, detail):
    raise HTTPException(status, detail)


def id_arg(value):
    if not isinstance(value, str) or not re.fullmatch(r"[1-9]\d{0,18}", value, re.ASCII) or int(value) > 9223372036854775807:
        fail(404, "Kayıt bulunamadı.")
    return int(value)


def clean_text(value, max_length, label, empty=False):
    if not isinstance(value, str) or "\x00" in value or len(value) > max_length or (not empty and not value.strip()):
        fail(400, label + " alanını kontrol et.")
    return value.strip()


def email_address(value):
    email = clean_text(value, 254, "E-posta").lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        fail(400, "Geçerli bir e-posta adresi gir.")
    return email


def fingerprint(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def token_from(request):
    token = request.cookies.get(COOKIE)
    if token and re.fullmatch(r"[a-f0-9]{64}", token):
        return token
    return None


def public_user(row):
    return {**row, "id": str(row["id"])}


def current_user(request: Request):
    token = token_from(request)
    if not token:
        return None
    row = db.one("""
        SELECT u.id, u.display_name AS name, u.email, u.auth_issuer = 'demo' AS demo
        FROM app_sessions s JOIN app_users u ON u.id = s.user_id
        WHERE s.token_hash = $1 AND s.expires_at > now() AND ($2 OR u.auth_issuer <> 'demo')
    """, (fingerprint(token), DEMO))
    return public_user(row) if row else None


def signed_in(user=Depends(current_user)):
    if not user:
        fail(401, "Oturum açman gerekiyor.")
    return user


def make_session(request, response, user):
    token = secrets.token_hex(32)
    previous = token_from(request)
    with db.transaction() as conn:
        db.run("DELETE FROM app_sessions WHERE expires_at <= now() OR token_hash = $1",
               (fingerprint(previous) if previous else None,), conn)
        db.run("INSERT INTO app_sessions (token_hash,user_id,expires_at) VALUES ($1,$2,$3)",
               (fingerprint(token), user["id"], datetime.now(timezone.utc) + timedelta(seconds=TTL)), conn)
    response.set_cookie(COOKIE, token, max_age=TTL, secure=SECURE, httponly=True, samesite="strict", path="/")
    if SECURE:
        response.delete_cookie(LEGACY_COOKIE, path="/")
    return session_payload(user)


def session_payload(user):
    return {"user": user, "demoAvailable": DEMO, "exampleAvailable": EXAMPLE_AVAILABLE, "registrationAvailable": REGISTRATION}


def throttle(scope, identity, limit, interval=900):
    bucket = hmac.digest(key_bytes(), f"{scope}:{identity}".encode(), "sha256").hex()
    with db.transaction() as conn:
        db.run("""
            DELETE FROM auth_rate_windows WHERE bucket IN (
                SELECT bucket FROM auth_rate_windows WHERE expires_at < now() ORDER BY expires_at LIMIT 25
            )
        """, conn=conn)
        row = db.one("""
            INSERT INTO auth_rate_windows (bucket, attempts, expires_at)
            VALUES ($1, 1, now() + make_interval(secs => $2))
            ON CONFLICT (bucket) DO UPDATE SET
                attempts = CASE WHEN auth_rate_windows.expires_at <= now() THEN 1 ELSE auth_rate_windows.attempts + 1 END,
                expires_at = CASE WHEN auth_rate_windows.expires_at <= now() THEN EXCLUDED.expires_at ELSE auth_rate_windows.expires_at END
            RETURNING attempts
        """, (bucket, interval), conn)
    if row["attempts"] > limit:
        logger.info("auth_rate_limited scope=%s", scope)
        raise HTTPException(429, "Çok sayıda istek geldi. Daha sonra tekrar dene.",
                            headers={"Retry-After": str(interval)})


def client_host(request):
    return request.client.host if request.client else "unknown"


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: Annotated[str, StringConstraints(max_length=254)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class Register(Login):
    name: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    password: Annotated[str, StringConstraints(min_length=15, max_length=128)]


@contextmanager
def password_slot():
    if not PASSWORD_SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Çok sayıda oturum isteği geldi. Daha sonra tekrar dene.", headers={"Retry-After": "2"})
    try:
        yield
    finally:
        PASSWORD_SLOTS.release()


@auth.get("/session")
def session(user=Depends(current_user)):
    return session_payload(user)


@auth.post("/register")
def register(data: Register, request: Request, response: Response):
    if not REGISTRATION:
        fail(403, "Açık kayıt kapalı.")
    throttle("register", client_host(request), 8)
    with password_slot():
        user = create_account(data)
    return make_session(request, response, user)


def create_account(data: Register):
    email = email_address(data.email)
    name = clean_text(data.name, 80, "Ad soyad")
    hashed = PASSWORD_HASHER.hash(data.password)
    try:
        with db.transaction() as conn:
            user = db.one("""
                INSERT INTO app_users (auth_issuer,auth_subject,display_name,email)
                VALUES ('local',$1,$2,$3) RETURNING id,display_name AS name,email
            """, (str(uuid4()), name, email), conn)
            db.run("INSERT INTO auth_credentials (user_id,email,password_hash) VALUES ($1,$2,$3)",
                   (user["id"], email, hashed), conn)
    except UniqueViolation:
        fail(409, "Bu e-posta adresiyle bir hesap var.")
    logger.info("account_created user=%s", user["id"])
    return public_user(user)


def check_password(password, stored):
    try:
        if stored.startswith("$argon2id$"):
            return PASSWORD_HASHER.verify(stored, password), PASSWORD_HASHER.check_needs_rehash(stored)
        if re.fullmatch(r"[a-f0-9]{32}:[a-f0-9]{128}", stored):
            salt, expected = stored.split(":")
            computed = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1, dklen=64)
            return hmac.compare_digest(computed, bytes.fromhex(expected)), True
    except (VerificationError, InvalidHashError, ValueError):
        pass
    return False, False


@auth.post("/login")
def login(data: Login, request: Request, response: Response):
    email = email_address(data.email)
    throttle("login-ip", client_host(request), 35)
    throttle("login-account", email, 10)
    user = db.one("""
        SELECT u.id,u.display_name AS name,u.email,c.password_hash
        FROM auth_credentials c JOIN app_users u ON u.id = c.user_id WHERE c.email = $1
    """, (email,))
    with password_slot():
        valid, needs_update = check_password(data.password, user["password_hash"] if user else DUMMY)
        if not valid or not user:
            logger.info("login_failed")
            fail(401, "E-posta veya parola hatalı.")
        new_hash = PASSWORD_HASHER.hash(data.password) if needs_update else None
    old_hash = user.pop("password_hash")
    if new_hash:
        db.run("UPDATE auth_credentials SET password_hash = $1 WHERE user_id = $2 AND password_hash = $3",
               (new_hash, user["id"], old_hash))
    logger.info("login_succeeded user=%s", user["id"])
    return make_session(request, response, public_user(user))


@auth.post("/demo")
def demo(request: Request, response: Response):
    if not DEMO or client_host(request) not in LOOPBACK:
        fail(404, "Demo oturumu kapalı.")
    throttle("demo", client_host(request), 20)
    user = db.one("""
        INSERT INTO app_users (auth_issuer,auth_subject,display_name) VALUES ('demo',$1,'Örnek Kullanıcı')
        RETURNING id,display_name AS name,true AS demo
    """, (str(uuid4()),))
    return make_session(request, response, public_user(user))


@auth.post("/logout", status_code=204)
def logout(request: Request):
    token = token_from(request)
    if token:
        db.run("DELETE FROM app_sessions WHERE token_hash = $1", (fingerprint(token),))
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, path="/", secure=SECURE, httponly=True, samesite="strict")
    return response
