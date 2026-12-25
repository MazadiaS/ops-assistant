"""Passwords, tokens, encryption at rest and signatures for webhooks."""

import asyncio
import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings

ISSUER = "ops-assistant"
DEVICE_TTL_SECONDS = 365 * 24 * 3600
_hasher = PasswordHasher()


@lru_cache
def _derived_key(purpose: str) -> bytes:
    """One SECRET_KEY in the environment, a separate key for every purpose."""
    secret = get_settings().secret_key.get_secret_value().encode()
    return HKDF(algorithm=SHA256(), length=32, salt=None, info=purpose.encode()).derive(secret)


# --- Passwords ---------------------------------------------------------------


async def hash_password(password: str) -> str:
    # Argon2 is slow by design; keep it off the event loop.
    return await asyncio.to_thread(_hasher.hash, password)


async def verify_password(password: str, password_hash: str) -> bool:
    try:
        return await asyncio.to_thread(_hasher.verify, password_hash, password)
    except (Argon2Error, InvalidHashError):
        return False


@lru_cache
def _placeholder_hash() -> str:
    return _hasher.hash(secrets.token_urlsafe(16))


async def burn_password_check(password: str) -> None:
    """Spend the same time as a real check, so timing does not reveal which emails exist."""
    placeholder = await asyncio.to_thread(_placeholder_hash)
    await verify_password(password, placeholder)


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


# --- Signed tokens (JWT) -----------------------------------------------------


def create_signed_token(kind: str, claims: dict[str, Any], ttl_seconds: int) -> str:
    now = datetime.now(UTC)
    payload = {
        **claims,
        "iss": ISSUER,
        "aud": kind,
        "iat": now,
        "exp": now + timedelta(seconds=ttl_seconds),
        "jti": uuid4().hex,
    }
    return jwt.encode(payload, _derived_key(f"jwt:{kind}"), algorithm="HS256")


def read_signed_token(kind: str, token: str) -> dict[str, Any] | None:
    """Return the claims, or None when the token is forged, expired or of another kind."""
    try:
        return jwt.decode(
            token,
            _derived_key(f"jwt:{kind}"),
            algorithms=["HS256"],
            audience=kind,
            issuer=ISSUER,
            options={"require": ["exp", "iat", "aud", "iss"]},
        )
    except jwt.PyJWTError:
        return None


def create_access_token(user_id: UUID, session_id: UUID) -> str:
    """Says who, not what they may do: the role is read from the database on every request."""
    claims = {"sub": str(user_id), "sid": str(session_id)}
    return create_signed_token("access", claims, get_settings().access_token_ttl_seconds)


def create_password_reset_token(user_id: UUID, password_hash: str, made_by: UUID) -> str:
    claims = {"sub": str(user_id), "by": str(made_by), "for": _fingerprint("password", password_hash)}
    return create_signed_token("password-reset", claims, get_settings().password_reset_ttl_hours * 3600)


def is_reset_of(claims: dict[str, Any], password_hash: str) -> bool:
    """The link replaces exactly the password it was made for, so it stops working once it has been used."""
    return hmac.compare_digest(str(claims.get("for", "")), _fingerprint("password", password_hash))


def create_device_token(email: str) -> str:
    """Says that somebody has signed in to this account from here before. It opens nothing."""
    return create_signed_token("device", {"sub": _fingerprint("email", email)}, DEVICE_TTL_SECONDS)


def known_device(token: str | None, email: str) -> str | None:
    """Which one of this person's devices it is, or None if they have never signed in from there."""
    claims = read_signed_token("device", token) if token else None
    if claims is None or not hmac.compare_digest(str(claims.get("sub", "")), _fingerprint("email", email)):
        return None
    return str(claims["jti"])


def _fingerprint(purpose: str, value: str) -> str:
    return hmac.new(_derived_key(f"{purpose}-fingerprint"), value.encode(), hashlib.sha256).hexdigest()[:32]


# --- Opaque tokens (refresh tokens, invitations) -----------------------------


def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def hash_opaque_token(token: str) -> str:
    """The token has 256 random bits, so a plain fast hash is enough here."""
    return hashlib.sha256(token.encode()).hexdigest()


# --- Encryption at rest ------------------------------------------------------


def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(_derived_key("encryption")))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


# --- Webhook signatures ------------------------------------------------------


def sign_webhook(secret: str, timestamp: int, body: bytes) -> str:
    """`t` is signed together with the body so receivers can reject replays."""
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"
