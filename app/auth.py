"""Password hashing and signed, revocable session tokens."""
import base64
import hashlib
import hmac
import secrets
import time
import uuid

import jwt
from fastapi import HTTPException, Request

COOKIE = "tripdesk_session"
ISSUER = "tripdesk"
AUDIENCE = "tripdesk-api"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64*1024**2)
    return base64.b64encode(salt + digest).decode()


def verify_password(password: str, encoded: str) -> bool:
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) != 80:
            return False
        digest = hashlib.scrypt(password.encode(), salt=raw[:16], n=2**15, r=8, p=3, maxmem=64*1024**2)
        return hmac.compare_digest(digest, raw[16:])
    except (ValueError, TypeError):
        return False


# Use a dummy hash for unknown users to avoid a cheap username enumeration path.
DUMMY_HASH = base64.b64encode(bytes(80)).decode()


def issue(store, settings, user_id):
    now = int(time.time())
    jti = uuid.uuid4().hex
    exp = now + settings.session_seconds
    token = jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "sub": user_id,
                        "jti": jti, "iat": now, "exp": exp}, settings.jwt_secret, algorithm="HS256")
    store.add_session(user_id, jti, exp)
    return token


def authenticate(request: Request):
    settings, store = request.app.state.settings, request.app.state.store
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Sign in to continue.")
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"],
                            issuer=ISSUER, audience=AUDIENCE,
                            options={"require": ["exp", "iat", "sub", "jti", "iss", "aud"]})
        row = store.session(claims["sub"], claims["jti"])
    except (jwt.InvalidTokenError, TypeError, ValueError):
        row = None
    if row is None:
        raise HTTPException(401, "Sign in to continue.")
    return dict(row), claims["jti"]
