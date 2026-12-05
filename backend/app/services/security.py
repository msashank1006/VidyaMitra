from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Any, Dict, Tuple
import anyio
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from email_validator import EmailNotValidError, validate_email
import jwt
from jwt import InvalidTokenError
import phonenumbers
from phonenumbers.phonenumberutil import NumberParseException

from app.config import Settings

# Argon2id with argon2-cffi maintained defaults (time_cost=3, memory_cost=65536 KiB, parallelism=4)
_password_hasher = PasswordHasher()
_hashing_limiter = anyio.CapacityLimiter(4)

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 128

_COMMON_PASSWORDS = frozenset(
    {
        "123456789012",
        "password1234",
        "qwertyuiop12",
        "letmein12345",
        "admin1234567",
        "welcome12345",
        "vidyamitra12",
        "passw0rd1234",
        "iloveyou1234",
        "000000000000",
        "111111111111",
    }
)


class AuthValidationError(ValueError):
    """Raised when user-supplied authentication input fails validation."""


class TokenValidationError(ValueError):
    """Raised when a JWT or opaque token fails cryptographic or claim validation."""


def normalize_and_validate_email(raw_email: str) -> str:
    """Validate and normalize an email address."""
    try:
        info = validate_email(raw_email.strip(), check_deliverability=False)
        return info.normalized.lower()
    except EmailNotValidError as exc:
        raise AuthValidationError("Please enter a valid email address.") from exc


def normalize_mobile_e164(raw_mobile: str, default_region: str = "IN") -> str:
    """Parse and normalize a mobile number to E.164 format (supports +91)."""
    cleaned = raw_mobile.strip()
    if not cleaned:
        raise AuthValidationError("Mobile number is required.")
    try:
        parsed = phonenumbers.parse(cleaned, default_region)
    except NumberParseException as exc:
        raise AuthValidationError("Please enter a valid mobile number with country code.") from exc

    if not phonenumbers.is_valid_number(parsed):
        raise AuthValidationError("Mobile number is not valid.")

    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def mask_mobile_number(mobile_e164: str) -> str:
    """Return a masked mobile hint (e.g., +91******3210) without exposing full number."""
    if len(mobile_e164) <= 6:
        return "******"
    return f"{mobile_e164[:3]}******{mobile_e164[-4:]}"


def validate_password_policy(password: str) -> None:
    """Enforce length and common-password checks without truncating or arbitrary rules."""
    if len(password) < PASSWORD_MIN_LENGTH:
        raise AuthValidationError(
            f"Password must be at least {PASSWORD_MIN_LENGTH} characters long."
        )
    if len(password) > PASSWORD_MAX_LENGTH:
        raise AuthValidationError(
            f"Password must not exceed {PASSWORD_MAX_LENGTH} characters."
        )
    if password.strip().lower() in _COMMON_PASSWORDS:
        raise AuthValidationError("Please choose a less common password.")


def hash_password(password: str) -> str:
    """Hash a password synchronously using Argon2id."""
    validate_password_policy(password)
    return _password_hasher.hash(password)


def verify_password(stored_hash: str, password: str) -> Tuple[bool, bool]:
    """Verify a password against an Argon2id hash; returns (is_valid, needs_rehash)."""
    if not stored_hash or not password or len(password) > PASSWORD_MAX_LENGTH:
        return False, False
    try:
        _password_hasher.verify(stored_hash, password)
        return True, _password_hasher.check_needs_rehash(stored_hash)
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False, False


async def hash_password_async(password: str) -> str:
    """Hash a password in a bounded worker thread so the event loop stays responsive."""
    return await anyio.to_thread.run_sync(
        hash_password, password, limiter=_hashing_limiter
    )


async def verify_password_async(stored_hash: str, password: str) -> Tuple[bool, bool]:
    """Verify a password in a bounded worker thread."""
    return await anyio.to_thread.run_sync(
        verify_password, stored_hash, password, limiter=_hashing_limiter
    )


def generate_six_digit_otp() -> str:
    """Generate a cryptographically secure 6-digit OTP preserving leading zeroes."""
    return f"{secrets.randbelow(1_000_000):06d}"


def compute_otp_digest(
    secret: str,
    challenge_id: str,
    purpose: str,
    subject_id: str,
    mobile_e164: str,
    otp: str,
) -> str:
    """Compute a context-bound keyed HMAC-SHA256 digest for an OTP."""
    message = f"{challenge_id}|{purpose}|{subject_id}|{mobile_e164}|{otp}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_otp_digest(
    expected_digest: str,
    secret: str,
    challenge_id: str,
    purpose: str,
    subject_id: str,
    mobile_e164: str,
    otp: str,
) -> bool:
    """Constant-time verification of a context-bound OTP HMAC-SHA256 digest."""
    candidate = compute_otp_digest(
        secret, challenge_id, purpose, subject_id, mobile_e164, otp
    )
    return hmac.compare_digest(expected_digest, candidate)


def generate_opaque_token() -> str:
    """Generate a 384-bit URL-safe random token."""
    return secrets.token_urlsafe(48)


def hash_opaque_token(raw_token: str) -> str:
    """Hash a high-entropy opaque token with SHA-256 for database storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    """Generate a cryptographically random CSRF token."""
    return secrets.token_urlsafe(32)


def create_access_token(
    user_id: int,
    session_id: str,
    settings: Settings,
    now: datetime | None = None,
) -> str:
    """Create a signed HS256 JWT access token with strict claims."""
    issued_at = now or datetime.now(timezone.utc)
    expires_at = issued_at + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload: Dict[str, Any] = {
        "sub": str(user_id),
        "sid": session_id,
        "jti": secrets.token_urlsafe(16),
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "type": "access",
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm="HS256")


def decode_access_token(token: str, settings: Settings) -> Dict[str, Any]:
    """Decode and strictly validate an HS256 JWT access token."""
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=["HS256"],
            issuer=settings.JWT_ISSUER,
            audience=settings.JWT_AUDIENCE,
            options={"require": ["exp", "iat", "sub", "sid", "jti", "type"]},
        )
    except InvalidTokenError as exc:
        raise TokenValidationError("Invalid or expired authentication token.") from exc

    if payload.get("type") != "access":
        raise TokenValidationError("Invalid token type.")
    return payload
