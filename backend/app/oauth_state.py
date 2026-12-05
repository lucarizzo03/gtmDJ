"""Signed, expiring OAuth `state` values that bind a callback to the user who started it."""

import secrets
from datetime import datetime, timedelta

import jwt

STATE_TTL = timedelta(minutes=15)


def make_state(secret: str, user_id: str, provider: str, now: datetime) -> str:
    payload = {
        "sub": user_id,
        "prv": provider,
        "nonce": secrets.token_urlsafe(8),
        "exp": int((now + STATE_TTL).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def read_state(secret: str, state: str, provider: str, now: datetime) -> str:
    """Return the user id in a valid state for this provider, else raise ValueError.

    Expiry is checked against `now` (the app clock), the same clock make_state used.
    """
    try:
        payload = jwt.decode(state, secret, algorithms=["HS256"],
                             options={"verify_exp": False, "require": ["exp", "sub"]})
    except jwt.PyJWTError as e:
        raise ValueError("invalid oauth state") from e
    if int(payload["exp"]) <= int(now.timestamp()):
        raise ValueError("oauth state expired")
    if payload.get("prv") != provider:
        raise ValueError("oauth state provider mismatch")
    return payload["sub"]
