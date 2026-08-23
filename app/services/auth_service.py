import base64
import hashlib
import hmac
import json
import secrets
from datetime import timedelta
from uuid import uuid4

from sqlalchemy.orm import Session

from app.domain.roles import Role
from app.models import User
from app.services.errors import BusinessError
from app.utils.time import utc_now

_PBKDF2_ROUNDS = 600_000
_ALG = "HS256"


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${_PBKDF2_ROUNDS}${_b64url_encode(salt)}${_b64url_encode(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, rounds_text, salt_b64, hash_b64 = stored.split("$")
        salt = _b64url_decode(salt_b64)
        expected = _b64url_decode(hash_b64)
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, int(rounds_text)
        )
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False


def _sign(header_b64: str, payload_b64: str, secret: str) -> str:
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    return _b64url_encode(
        hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    )


def create_token(
    *,
    sub: str,
    role: Role,
    token_type: str,
    secret: str,
    expires_in: timedelta,
    now=None,
) -> str:
    current = now or utc_now()
    header = {"alg": _ALG, "typ": "JWT"}
    payload = {
        "sub": sub,
        "role": role.value,
        "typ": token_type,
        "iat": int(current.timestamp()),
        "exp": int((current + expires_in).timestamp()),
        "jti": uuid4().hex,
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    )
    return f"{header_b64}.{payload_b64}.{_sign(header_b64, payload_b64, secret)}"


def _unauthorized(code: str, message: str) -> BusinessError:
    return BusinessError(code, message, http_status=401)


def decode_token(token: str, secret: str, *, expected_type: str) -> dict:
    try:
        header_b64, payload_b64, signature = token.split(".")
    except ValueError:
        raise _unauthorized("TOKEN_INVALID", "令牌格式错误") from None
    expected = _sign(header_b64, payload_b64, secret)
    if not hmac.compare_digest(expected, signature):
        raise _unauthorized("TOKEN_INVALID", "令牌签名无效")
    try:
        payload = json.loads(_b64url_decode(payload_b64))
    except (ValueError, TypeError):
        raise _unauthorized("TOKEN_INVALID", "令牌内容无效") from None
    if payload.get("typ") != expected_type:
        raise _unauthorized("TOKEN_TYPE_MISMATCH", "令牌类型不匹配")
    exp = payload.get("exp")
    if not isinstance(exp, int) or int(utc_now().timestamp()) >= exp:
        raise _unauthorized("TOKEN_EXPIRED", "令牌已过期")
    return payload


def authenticate(session: Session, username: str, password: str) -> User:
    user = session.get(User, username)
    if user is None or not user.enabled or not verify_password(password, user.password_hash):
        raise BusinessError("INVALID_CREDENTIALS", "用户名或密码错误", http_status=401)
    return user


DEMO_USERS = (
    ("demo_pm", Role.PM, "demo-pm-pass"),
    ("demo_trader", Role.TRADER, "demo-trader-pass"),
)


def seed_demo_users(session: Session) -> None:
    for username, role, password in DEMO_USERS:
        if session.get(User, username) is None:
            session.add(
                User(
                    username=username,
                    password_hash=hash_password(password),
                    role=role,
                    enabled=True,
                )
            )
