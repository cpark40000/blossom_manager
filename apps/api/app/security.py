from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

from app.config import auth_secret

PASSWORD_HASH = PasswordHash.recommended()
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return PASSWORD_HASH.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return PASSWORD_HASH.verify(password, password_hash)


def create_access_token(member_id: str) -> str:
    payload = {"sub": member_id, "exp": datetime.now(timezone.utc) + timedelta(hours=12)}
    return jwt.encode(payload, auth_secret(), algorithm=ALGORITHM)


def read_access_token(token: str) -> str:
    payload = jwt.decode(token, auth_secret(), algorithms=[ALGORITHM])
    member_id = payload.get("sub")
    if not isinstance(member_id, str):
        raise jwt.InvalidTokenError("missing subject")
    return member_id
