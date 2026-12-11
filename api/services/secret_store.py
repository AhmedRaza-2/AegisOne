"""
AegisOne API — Persistent server secrets
=========================================
The token-signing key lives in the database when it is not supplied through AEGIS_JWT_SECRET.
Generated once, reused on every start, so users stay signed in across restarts and re-deployments
of the containers. Deleting the database volume (docker compose down -v) naturally starts afresh.
"""
import secrets
import logging

from sqlalchemy.future import select

from api import config
from api.database.db import get_background_db
from api.database.models import AppSecret

logger = logging.getLogger("aegisone.secrets")

JWT_KEY_NAME = "jwt_signing_key"
SETUP_KEY_NAME = "setup_wizard_key"
PSEUDONYM_KEY_NAME = "sender_pseudonym_key"
INSTANCE_KEY_NAME = "instance_signing_key"

# Per-deployment key used to pseudonymize WhatsApp sender identifiers (HMAC-SHA256).
_pseudonym_key: bytes = b""


def get_pseudonym_key() -> bytes:
    """Never a hard-coded constant: derived from the deployment's own stored/env secret."""
    if _pseudonym_key:
        return _pseudonym_key
    import hashlib
    return hashlib.sha256(b"aegisone-pseudonym|" + str(config.JWT_SECRET_KEY).encode("utf-8")).digest()


async def ensure_pseudonym_key() -> None:
    global _pseudonym_key
    import os
    env_val = os.environ.get("AEGIS_PSEUDONYM_KEY")
    if env_val:
        _pseudonym_key = env_val.encode("utf-8")
        return
    db = await get_background_db()
    try:
        row = (await db.execute(select(AppSecret).where(AppSecret.key == PSEUDONYM_KEY_NAME))).scalar_one_or_none()
        if row is None:
            row = AppSecret(key=PSEUDONYM_KEY_NAME, value=secrets.token_urlsafe(48))
            db.add(row)
            await db.commit()
            logger.info("Sender pseudonymization key: generated and stored in the database (first start)")
        _pseudonym_key = row.value.encode("utf-8")
    finally:
        await db.close()


# ── Server identity key ───────────────────────────────────────────────────────
# An ECDSA P-256 key pair generated once per deployment. Extensions keep its public half (from the
# downloaded package, or learned from the server they were set up with). When their server's address
# changes, they can try other addresses and move only to one that signs their random challenge with
# this key, so no web page or other machine can redirect them to an imposter server.
_instance_key = None


async def ensure_instance_key() -> None:
    global _instance_key
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    db = await get_background_db()
    try:
        row = (await db.execute(select(AppSecret).where(AppSecret.key == INSTANCE_KEY_NAME))).scalar_one_or_none()
        if row is None:
            pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
            row = AppSecret(key=INSTANCE_KEY_NAME, value=pem)
            db.add(row)
            await db.commit()
            logger.info("Server identity key: generated and stored in the database (first start)")
        _instance_key = serialization.load_pem_private_key(row.value.encode(), password=None)
    finally:
        await db.close()


def _b64url(b: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def instance_public_jwk() -> dict | None:
    if _instance_key is None:
        return None
    n = _instance_key.public_key().public_numbers()
    return {"kty": "EC", "crv": "P-256", "x": _b64url(n.x.to_bytes(32, "big")), "y": _b64url(n.y.to_bytes(32, "big"))}


def instance_proof(nonce: str) -> str | None:
    """Signature over "aegisone-discovery|<nonce>" in the r||s form WebCrypto verifies (base64url)."""
    if _instance_key is None:
        return None
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    r, s = decode_dss_signature(_instance_key.sign(f"aegisone-discovery|{nonce}".encode(), ec.ECDSA(hashes.SHA256())))
    return _b64url(r.to_bytes(32, "big") + s.to_bytes(32, "big"))


async def ensure_jwt_secret() -> None:
    if config.JWT_SECRET_FROM_ENV:
        logger.info("Token signing key: from AEGIS_JWT_SECRET")
        return
    db = await get_background_db()
    try:
        row = (await db.execute(select(AppSecret).where(AppSecret.key == JWT_KEY_NAME))).scalar_one_or_none()
        if row is None:
            row = AppSecret(key=JWT_KEY_NAME, value=secrets.token_urlsafe(48))
            db.add(row)
            await db.commit()
            logger.info("Token signing key: generated and stored in the database (first start)")
        else:
            logger.info("Token signing key: loaded from the database")
        config.JWT_SECRET_KEY = row.value
    finally:
        await db.close()


async def ensure_setup_key() -> None:
    """Same pattern as the JWT secret, for the one-time setup wizard's bootstrap key."""
    if config.SETUP_KEY_FROM_ENV:
        logger.info("Setup wizard key: from server-only SETUP_KEY")
        return
    db = await get_background_db()
    try:
        row = (await db.execute(select(AppSecret).where(AppSecret.key == SETUP_KEY_NAME))).scalar_one_or_none()
        if row is None:
            row = AppSecret(key=SETUP_KEY_NAME, value=secrets.token_urlsafe(24))
            db.add(row)
            await db.commit()
            # Printed loudly and once: this is the only way the person doing the on-prem
            # install can learn it (they have shell/log access to their own server; nobody
            # else does). Mirrors how tools like Jenkins hand over a first-run admin secret.
            logger.warning("=" * 60)
            logger.warning("SETUP WIZARD KEY (first start - save this, it will not be shown again):")
            logger.warning(f"  {row.value}")
            logger.warning("Or configure the server-only SETUP_KEY environment variable.")
            logger.warning("=" * 60)
        else:
            logger.info("Setup wizard key: loaded from the database")
        config.SETUP_KEY = row.value
    finally:
        await db.close()
