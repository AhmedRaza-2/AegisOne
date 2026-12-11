"""End-to-end chat keys: one key per user, backed up encrypted with the user's password (api/routers/communication.py).
No database needed: the endpoint functions are called with a stand-in session."""
import asyncio
import json

import pytest
from fastapi import HTTPException

from api.auth.password import hash_password
from api.database.models import User
from api.routers import communication as comm

PUB = json.dumps({"kty": "EC", "crv": "P-256", "x": "x" * 43, "y": "y" * 43}, separators=(",", ":"))
BACKUP = json.dumps({"v": 1, "it": 210000, "s": "c2FsdA==", "iv": "aXY=", "ct": "Y3Q="})


class _Result:
    def __init__(self, obj): self.obj = obj
    def scalars(self): return self
    def first(self): return self.obj


class _Session:
    def __init__(self, user): self.user, self.commits = user, 0
    async def execute(self, *_a, **_k): return _Result(self.user)
    async def commit(self): self.commits += 1


def _user(uid=1, password="Correct-horse-9"):
    return User(id=uid, email=f"u{uid}@example.test", password_hash=hash_password(password), role="employee")


def _put(user, db, **over):
    body = comm.ChatKeyIn(**{"public_key": PUB, "backup": BACKUP, "password": "Correct-horse-9", **over})
    return asyncio.run(comm.publish_chat_key(body, current_user=user, db=db))


@pytest.fixture(autouse=True)
def _reset_limits():
    comm._pw_fails.clear()
    yield
    comm._pw_fails.clear()


def test_key_is_stored_with_its_backup_when_the_password_is_right():
    u = _user(); db = _Session(u)
    assert _put(u, db) == {"status": "ok"}
    assert u.chat_public_key == PUB and u.chat_key_backup == BACKUP and db.commits == 1
    me = asyncio.run(comm.my_chat_key(current_user=u))
    assert me == {"user_id": 1, "public_key": PUB, "backup": BACKUP}


def test_wrong_password_never_stores_a_backup_it_cannot_open():
    u = _user(); db = _Session(u)
    with pytest.raises(HTTPException) as e:
        _put(u, db, password="typo")
    assert e.value.status_code == 403 and u.chat_key_backup is None and db.commits == 0


@pytest.mark.parametrize("bad", ["not json", json.dumps({"v": 2}), json.dumps({"v": 1, "it": 1000, "s": "a", "iv": "b", "ct": "c"})])
def test_malformed_or_weak_backups_are_rejected(bad):
    u = _user()
    with pytest.raises(HTTPException) as e:
        _put(u, _Session(u), backup=bad)
    assert e.value.status_code == 400


def test_private_key_material_is_rejected():
    u = _user()
    with pytest.raises(HTTPException) as e:
        _put(u, _Session(u), public_key=json.dumps({"kty": "EC", "crv": "P-256", "x": "a", "y": "b", "d": "secret"}))
    assert e.value.status_code == 400


def test_old_per_browser_keys_without_a_backup_are_not_offered_to_senders():
    legacy = _user(2); legacy.chat_public_key = PUB
    assert comm._chat_key(legacy) is None
    legacy.chat_key_backup = BACKUP
    assert comm._chat_key(legacy) == PUB


def test_password_guessing_is_limited_per_user():
    u = _user(3)
    for _ in range(comm._PW_MAX_FAILS):
        assert asyncio.run(comm.verify_chat_password(comm.ChatPasswordIn(password="guess"), current_user=u)) == {"valid": False}
    with pytest.raises(HTTPException) as e:
        asyncio.run(comm.verify_chat_password(comm.ChatPasswordIn(password="Correct-horse-9"), current_user=u))
    assert e.value.status_code == 429
    other = _user(4)   # another account is unaffected
    assert asyncio.run(comm.verify_chat_password(comm.ChatPasswordIn(password="Correct-horse-9"), current_user=other)) == {"valid": True}
