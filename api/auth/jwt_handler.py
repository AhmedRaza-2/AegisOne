"""
AegisOne API — JWT Token Handler

Access and refresh tokens are cryptographically distinct by their `token_type` claim and
each decoder only accepts its own kind, so a 30-day refresh token can never be replayed as
a bearer credential. `iss_ts` records when a token was minted so every session issued
before a password change can be rejected.
"""
import time
from datetime import datetime, timedelta, timezone

# PyJWT, not python-jose: python-jose <= 3.5.0 has no fix for PYSEC-2026-4298 (HMAC accepts DER public keys, forged
# HS256 tokens when algorithms are not pinned) and pulls in ecdsa (PYSEC-2026-1325, Minerva timing attack). We always
# pinned the algorithm, so we were not exploitable, but an unmaintained crypto dependency has no place in the product.
# Tokens are standard HS256 JWTs either way, so sessions issued before the switch stay valid.
import jwt
from jwt import PyJWTError as JWTError
from api import config
from api.config import JWT_ALGORITHM, JWT_EXPIRY_MINUTES

REFRESH_TOKEN_MINUTES = 60 * 24 * 30


def create_access_token(data: dict) -> str:
    return create_token(data, JWT_EXPIRY_MINUTES, "access")


def create_refresh_token(data: dict) -> str:
    return create_token(data, REFRESH_TOKEN_MINUTES, "refresh")


def create_token(data: dict, expiry_minutes: int, token_type: str) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=expiry_minutes)
    to_encode["exp"] = expire
    to_encode["token_type"] = token_type
    to_encode["iss_ts"] = time.time()
    return jwt.encode(to_encode, config.JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def _decode(token: str) -> dict | None:
    if not config.JWT_SECRET_KEY:
        return None
    try:
        return jwt.decode(token, config.JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except JWTError:
        return None


def decode_access_token(token: str) -> dict | None:
    payload = _decode(token)
    if not payload or payload.get("token_type") != "access":
        return None
    return payload


def decode_refresh_token(token: str) -> dict | None:
    payload = _decode(token)
    if not payload or payload.get("token_type") != "refresh":
        return None
    return payload
