from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import hmac
import secrets
from uuid import uuid4

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings


class InvalidTokenError(Exception):
    pass


_hasher = PasswordHasher(
    type=Type.ID,
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(password: str) -> str:
    if not password:
        raise ValueError("Senha não pode ser vazia")
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    if not password_hash or not password:
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return False


@dataclass(frozen=True)
class AccessTokenPayload:
    sub: str
    role: str
    sid: str
    exp: int
    iat: int


def create_access_token(
    *,
    user_id: str,
    role: str,
    session_id: str,
    settings: Settings,
) -> str:
    now = utcnow()
    expires = now + timedelta(minutes=settings.access_token_minutes)
    payload = {
        "sub": user_id,
        "role": role,
        "sid": session_id,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
        "jti": str(uuid4()),
    }
    return jwt.encode(
        payload,
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str, settings: Settings) -> AccessTokenPayload:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat", "sid", "role", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise InvalidTokenError("Token expirado") from exc
    except jwt.InvalidTokenError as exc:
        raise InvalidTokenError("Token inválido") from exc

    if payload.get("type") != "access":
        raise InvalidTokenError("Tipo de token inválido")
    try:
        return AccessTokenPayload(
            sub=str(payload["sub"]),
            role=str(payload["role"]),
            sid=str(payload["sid"]),
            exp=int(payload["exp"]),
            iat=int(payload["iat"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidTokenError("Payload de token inválido") from exc


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def refresh_expiry(settings: Settings) -> datetime:
    return utcnow() + timedelta(days=settings.refresh_token_days)


def validate_password_strength(password: str, min_length: int = 10) -> None:
    if len(password) < min_length:
        raise ValueError(
            f"A senha deve ter pelo menos {min_length} caracteres"
        )
    if not any(ch.isalpha() for ch in password):
        raise ValueError("A senha deve conter pelo menos uma letra")
    if not any(ch.isdigit() for ch in password):
        raise ValueError("A senha deve conter pelo menos um número")
    if password.lower() in {"12345678", "password", "senha123"}:
        raise ValueError("Senha muito fraca")


def generate_verification_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_verification_code(code: str, *, user_id: str, secret: str) -> str:
    return hmac.new(
        secret.encode("utf-8"),
        f"email-code:{user_id}:{code}".encode("utf-8"),
        sha256,
    ).hexdigest()


def verify_verification_code(
    code: str, *, user_id: str, secret: str, expected_hash: str
) -> bool:
    calculated = hash_verification_code(code, user_id=user_id, secret=secret)
    return hmac.compare_digest(calculated, expected_hash)


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def hash_csrf_token(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def verify_csrf_token(token: str | None, expected_hash: str | None) -> bool:
    if not token or not expected_hash:
        return False
    return hmac.compare_digest(hash_csrf_token(token), expected_hash)

