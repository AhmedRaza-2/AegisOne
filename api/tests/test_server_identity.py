"""Server identity proof used by extensions to find their own server after an address change
(api/services/secret_store.py, GET /discovery?nonce=...). No database needed."""
import asyncio
import base64

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from fastapi import HTTPException

from api.routers import server_address
from api.services import secret_store


def _unb64url(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


@pytest.fixture
def identity(monkeypatch):
    monkeypatch.setattr(secret_store, "_instance_key", ec.generate_private_key(ec.SECP256R1()))


def _verify(jwk: dict, nonce: str, proof: str) -> bool:
    pub = ec.EllipticCurvePublicNumbers(int.from_bytes(_unb64url(jwk["x"]), "big"), int.from_bytes(_unb64url(jwk["y"]), "big"),
                                        ec.SECP256R1()).public_key()
    raw = _unb64url(proof)
    assert len(raw) == 64   # r||s, the form WebCrypto's ECDSA verify expects
    sig = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    try:
        pub.verify(sig, f"aegisone-discovery|{nonce}".encode(), ec.ECDSA(hashes.SHA256()))
        return True
    except Exception:
        return False


def test_discovery_signs_the_extensions_challenge(identity):
    nonce = "abcDEF123_-abcDEF123_-xyz"
    d = asyncio.run(server_address.discovery(nonce=nonce))
    assert d["service"] == "aegisone" and d["instance_key"]["crv"] == "P-256"
    assert _verify(d["instance_key"], nonce, d["proof"])
    assert not _verify(d["instance_key"], nonce + "x", d["proof"])   # a replayed proof fails for any other challenge


def test_discovery_without_a_challenge_carries_no_proof(identity):
    d = asyncio.run(server_address.discovery(nonce=None))
    assert "proof" not in d and d["instance_key"]["kty"] == "EC"


@pytest.mark.parametrize("bad", ["short", "has space in it 1234567", "x" * 200])
def test_malformed_challenges_are_rejected(identity, bad):
    with pytest.raises(HTTPException) as e:
        asyncio.run(server_address.discovery(nonce=bad))
    assert e.value.status_code == 400


def test_host_name_is_reported_when_configured(identity, monkeypatch):
    monkeypatch.setenv("AEGIS_HOST_NAME", "OFFICE-SERVER")
    assert asyncio.run(server_address.discovery(nonce=None))["host_name"] == "OFFICE-SERVER"
