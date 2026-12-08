from datetime import datetime, timedelta, timezone
import secrets
import sqlite3
from typing import Any, Dict, Optional, Tuple

from app.database.connection import db_connection, db_transaction, execute_batch
from app.services.security import (
    compute_otp_digest,
    generate_opaque_token,
    generate_six_digit_otp,
    hash_opaque_token,
    normalize_and_validate_email,
    verify_otp_digest,
)


class AuthConflictError(Exception):
    """Raised when an email or mobile number already belongs to a verified account."""


class RateLimitExceededError(Exception):
    """Raised when an authentication rate limit or cooldown is active."""

    def __init__(self, message: str, retry_after_seconds: int = 60) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class OTPVerificationError(Exception):
    """Raised when an OTP challenge is invalid, expired, locked, or mismatched."""


class SessionSecurityError(Exception):
    """Raised when a session or refresh token is invalid, expired, or reused."""


class PasswordResetError(Exception):
    """Raised when a password reset authorization is invalid, expired, or already used."""


def _utc_now(now: Optional[datetime] = None) -> datetime:
    return now or datetime.now(timezone.utc)


def check_and_increment_rate_limit(
    bucket_key: str,
    max_attempts: int,
    window_seconds: int,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
) -> None:
    """Enforce a persistent SQLite rate limit bucket."""
    current = _utc_now(now)
    now_iso = current.isoformat()

    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM auth_rate_limits WHERE bucket_key = ?;",
            (bucket_key,),
        ).fetchone()

        if row is None:
            conn.execute(
                """
                INSERT INTO auth_rate_limits (
                    bucket_key, attempt_count, window_started_at, blocked_until, updated_at
                ) VALUES (?, 1, ?, NULL, ?);
                """,
                (bucket_key, now_iso, now_iso),
            )
            return

        if row["blocked_until"]:
            blocked_until = datetime.fromisoformat(row["blocked_until"])
            if current < blocked_until:
                retry_after = max(int((blocked_until - current).total_seconds()), 1)
                raise RateLimitExceededError(
                    "Too many attempts. Please try again later.",
                    retry_after_seconds=retry_after,
                )

        window_start = datetime.fromisoformat(row["window_started_at"])
        if (current - window_start).total_seconds() >= window_seconds:
            conn.execute(
                """
                UPDATE auth_rate_limits
                SET attempt_count = 1, window_started_at = ?, blocked_until = NULL, updated_at = ?
                WHERE bucket_key = ?;
                """,
                (now_iso, now_iso, bucket_key),
            )
            return

        new_count = int(row["attempt_count"]) + 1
        if new_count > max_attempts:
            blocked_until_dt = current + timedelta(seconds=window_seconds)
            conn.execute(
                """
                UPDATE auth_rate_limits
                SET attempt_count = ?, blocked_until = ?, updated_at = ?
                WHERE bucket_key = ?;
                """,
                (new_count, blocked_until_dt.isoformat(), now_iso, bucket_key),
            )
            raise RateLimitExceededError(
                "Too many attempts. Please try again later.",
                retry_after_seconds=window_seconds,
            )

        conn.execute(
            """
            UPDATE auth_rate_limits
            SET attempt_count = ?, updated_at = ?
            WHERE bucket_key = ?;
            """,
            (new_count, now_iso, bucket_key),
        )


def clear_rate_limit(bucket_key: str, db_path: Optional[str] = None) -> None:
    """Reset a rate-limit bucket after a successful authentication."""
    with db_transaction(db_path) as conn:
        conn.execute("DELETE FROM auth_rate_limits WHERE bucket_key = ?;", (bucket_key,))


def create_or_update_pending_user(
    full_name: str,
    email: str,
    mobile_e164: str,
    password_hash: str,
    pending_ttl_hours: int = 24,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
) -> int:
    """Create a pending user or safely replace an unverified pending registration."""
    current = _utc_now(now)
    now_iso = current.isoformat()
    norm_email = normalize_and_validate_email(email)

    with db_transaction(db_path) as conn:
        by_email = conn.execute(
            "SELECT * FROM users WHERE email = ?;",
            (norm_email,),
        ).fetchone()
        by_mobile = conn.execute(
            "SELECT * FROM users WHERE mobile_number = ?;",
            (mobile_e164,),
        ).fetchone()

        # Never overwrite an active or suspended (already verified) account
        for existing in (by_email, by_mobile):
            if existing and (
                existing["account_status"] != "pending" or existing["is_mobile_verified"] == 1
            ):
                raise AuthConflictError(
                    "An account with these details already exists or cannot be registered."
                )

        # Clean up a separate expired/pending mobile conflict if email & mobile point to different pending rows
        if by_email and by_mobile and by_email["id"] != by_mobile["id"]:
            conn.execute("DELETE FROM users WHERE id = ? AND account_status = 'pending';", (by_mobile["id"],))
            by_mobile = None

        target = by_email or by_mobile
        if target is not None:
            conn.execute(
                """
                UPDATE users
                SET full_name = ?, email = ?, mobile_number = ?, password_hash = ?,
                    is_mobile_verified = 0, account_status = 'pending', updated_at = ?
                WHERE id = ? AND account_status = 'pending' AND is_mobile_verified = 0;
                """,
                (full_name.strip(), norm_email, mobile_e164, password_hash, now_iso, target["id"]),
            )
            return int(target["id"])

        cursor = conn.execute(
            """
            INSERT INTO users (
                full_name, email, mobile_number, password_hash,
                is_mobile_verified, account_status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 0, 'pending', ?, ?);
            """,
            (full_name.strip(), norm_email, mobile_e164, password_hash, now_iso, now_iso),
        )
        return int(cursor.lastrowid)


def create_otp_challenge(
    user_id: int,
    mobile_e164: str,
    purpose: str,
    otp_secret: str,
    expire_minutes: int = 5,
    max_attempts: int = 5,
    cooldown_seconds: int = 60,
    resend_limit_15m: int = 3,
    is_resend: bool = False,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
) -> Tuple[str, str, int, int]:
    """Create a context-bound OTP challenge atomically; returns (challenge_id, raw_otp, expires_in, cooldown)."""
    current = _utc_now(now)
    now_iso = current.isoformat()
    expires_at = (current + timedelta(minutes=expire_minutes)).isoformat()
    challenge_id = secrets.token_urlsafe(24)
    raw_otp = generate_six_digit_otp()
    otp_digest = compute_otp_digest(
        otp_secret,
        challenge_id,
        purpose,
        str(user_id),
        mobile_e164,
        raw_otp,
    )

    with db_transaction(db_path) as conn:
        latest = conn.execute(
            """
            SELECT * FROM otp_verifications
            WHERE mobile_number = ? AND purpose = ?
              AND delivery_status NOT IN ('widget_pending', 'failed')
            ORDER BY id DESC LIMIT 1;
            """,
            (mobile_e164, purpose),
        ).fetchone()

        window_cutoff = current - timedelta(minutes=15)
        unconfirmed_row = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM otp_verifications
            WHERE mobile_number = ? AND purpose = ?
              AND delivery_status IN ('widget_pending', 'failed')
              AND created_at >= ?;
            """,
            (mobile_e164, purpose, window_cutoff.isoformat()),
        ).fetchone()
        unconfirmed_count = int(unconfirmed_row["cnt"]) if unconfirmed_row else 0
        if unconfirmed_count >= 5:
            raise RateLimitExceededError(
                "Too many failed OTP dispatch attempts. Please try again after 15 minutes.",
                retry_after_seconds=900,
            )

        cumulative_resends = 0
        if latest is not None:
            last_sent = datetime.fromisoformat(latest["last_sent_at"])
            elapsed = (current - last_sent).total_seconds()
            if elapsed < cooldown_seconds:
                retry_after = max(int(cooldown_seconds - elapsed), 1)
                raise RateLimitExceededError(
                    f"Please wait {retry_after} seconds before requesting another OTP.",
                    retry_after_seconds=retry_after,
                )

            recent_row = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM otp_verifications
                WHERE mobile_number = ? AND purpose = ?
                  AND delivery_status NOT IN ('widget_pending', 'failed')
                  AND created_at >= ?;
                """,
                (mobile_e164, purpose, window_cutoff.isoformat()),
            ).fetchone()
            recent_count = int(recent_row["cnt"]) if recent_row else 0
            if recent_count >= (resend_limit_15m + 1):
                raise RateLimitExceededError(
                    "OTP resend limit reached. Please try again after 15 minutes.",
                    retry_after_seconds=900,
                )
            cumulative_resends = int(latest["resend_count"]) + (1 if is_resend else 0)

        # Invalidate any previously active unconsumed OTPs for this mobile & purpose
        conn.execute(
            """
            UPDATE otp_verifications
            SET is_consumed = 1
            WHERE mobile_number = ? AND purpose = ? AND is_consumed = 0;
            """,
            (mobile_e164, purpose),
        )

        conn.execute(
            """
            INSERT INTO otp_verifications (
                user_id, mobile_number, purpose, otp_hash, expires_at,
                attempt_count, max_attempts, resend_count, last_sent_at,
                is_consumed, created_at, challenge_id, delivery_status
            ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, 0, ?, ?, 'pending');
            """,
            (
                user_id,
                mobile_e164,
                purpose,
                otp_digest,
                expires_at,
                max_attempts,
                cumulative_resends,
                now_iso,
                now_iso,
                challenge_id,
            ),
        )

    return challenge_id, raw_otp, expire_minutes * 60, cooldown_seconds


def update_otp_delivery_status(
    challenge_id: str,
    delivery_status: str,
    db_path: Optional[str] = None,
) -> None:
    """Update the provider delivery status on an OTP challenge."""
    with db_transaction(db_path) as conn:
        conn.execute(
            "UPDATE otp_verifications SET delivery_status = ? WHERE challenge_id = ?;",
            (delivery_status, challenge_id),
        )


def mark_widget_otp_dispatched(
    challenge_id: str,
    purpose: str,
    cooldown_seconds: int = 60,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Confirm widget SMS dispatch, recording last_sent_at for cooldown enforcement."""
    current = _utc_now(now)
    now_iso = current.isoformat()
    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM otp_verifications WHERE challenge_id = ?;",
            (challenge_id,),
        ).fetchone()
        if row is None or row["purpose"] != purpose or row["is_consumed"] == 1:
            raise OTPVerificationError("Invalid or expired verification challenge.")
        expires_at = datetime.fromisoformat(row["expires_at"])
        remaining_seconds = max(int((expires_at - current).total_seconds()), 0)
        if remaining_seconds == 0:
            conn.execute(
                "UPDATE otp_verifications SET is_consumed = 1 WHERE id = ?;",
                (row["id"],),
            )
            conn.commit()
            raise OTPVerificationError("This OTP has expired. Please request a new code.")

        if row["delivery_status"] == "submitted":
            return {
                "challenge_id": challenge_id,
                "expires_in_seconds": remaining_seconds,
                "resend_cooldown_seconds": cooldown_seconds,
            }
        if row["delivery_status"] != "widget_pending":
            raise OTPVerificationError("Challenge is not awaiting OTP dispatch.")

        conn.execute(
            """
            UPDATE otp_verifications
            SET delivery_status = 'submitted', last_sent_at = ?
            WHERE id = ? AND delivery_status = 'widget_pending';
            """,
            (now_iso, row["id"]),
        )
        return {
            "challenge_id": challenge_id,
            "expires_in_seconds": remaining_seconds,
            "resend_cooldown_seconds": cooldown_seconds,
        }


def mark_widget_otp_dispatch_failed(
    challenge_id: str,
    purpose: str,
    db_path: Optional[str] = None,
) -> bool:
    """Mark an unconfirmed widget challenge as failed so cooldown does not block retry."""
    with db_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE otp_verifications
            SET delivery_status = 'failed', is_consumed = 1
            WHERE challenge_id = ? AND purpose = ?
              AND is_consumed = 0 AND delivery_status = 'widget_pending';
            """,
            (challenge_id, purpose),
        )
        return cursor.rowcount == 1


def get_otp_challenge_by_id(
    challenge_id: str,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieve an OTP challenge metadata record by opaque challenge_id."""
    with db_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM otp_verifications WHERE challenge_id = ?;",
            (challenge_id,),
        ).fetchone()
        return dict(row) if row else None


def verify_and_consume_otp(
    challenge_id: str,
    purpose: str,
    otp_code: str,
    otp_secret: str,
    reset_token_expire_minutes: int = 10,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Verify and consume an OTP atomically, activating registration or issuing reset token."""
    current = _utc_now(now)
    now_iso = current.isoformat()

    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM otp_verifications WHERE challenge_id = ?;",
            (challenge_id,),
        ).fetchone()

        if row is None or row["purpose"] != purpose:
            raise OTPVerificationError("Invalid or expired verification challenge.")
        if row["is_consumed"] == 1:
            raise OTPVerificationError("This OTP has already been used or invalidated.")
        if int(row["attempt_count"]) >= int(row["max_attempts"]):
            raise OTPVerificationError("Maximum OTP verification attempts exceeded.")

        expires_at = datetime.fromisoformat(row["expires_at"])
        if current >= expires_at:
            conn.execute(
                "UPDATE otp_verifications SET is_consumed = 1 WHERE id = ?;",
                (row["id"],),
            )
            conn.commit()
            raise OTPVerificationError("This OTP has expired. Please request a new code.")

        is_valid = verify_otp_digest(
            expected_digest=row["otp_hash"],
            secret=otp_secret,
            challenge_id=challenge_id,
            purpose=purpose,
            subject_id=str(row["user_id"]),
            mobile_e164=row["mobile_number"],
            otp=otp_code.strip(),
        )

        if not is_valid:
            new_attempts = int(row["attempt_count"]) + 1
            consume_flag = 1 if new_attempts >= int(row["max_attempts"]) else 0
            conn.execute(
                """
                UPDATE otp_verifications
                SET attempt_count = ?, is_consumed = ?
                WHERE id = ? AND is_consumed = 0;
                """,
                (new_attempts, consume_flag, row["id"]),
            )
            conn.commit()
            remaining = max(int(row["max_attempts"]) - new_attempts, 0)
            if remaining == 0:
                raise OTPVerificationError("Maximum OTP verification attempts exceeded.")
            raise OTPVerificationError(
                f"Invalid OTP code. {remaining} attempt(s) remaining."
            )

        # Atomic single-use consumption guard
        cursor = conn.execute(
            """
            UPDATE otp_verifications
            SET is_consumed = 1
            WHERE id = ? AND is_consumed = 0;
            """,
            (row["id"],),
        )
        if cursor.rowcount != 1:
            raise OTPVerificationError("This OTP has already been consumed.")

        user_id = int(row["user_id"])
        return _complete_otp_verification(
            conn=conn,
            user_id=user_id,
            purpose=purpose,
            now_iso=now_iso,
            current=current,
            reset_token_expire_minutes=reset_token_expire_minutes,
        )


def _complete_otp_verification(
    conn: sqlite3.Connection,
    user_id: int,
    purpose: str,
    now_iso: str,
    current: datetime,
    reset_token_expire_minutes: int,
) -> Dict[str, Any]:
    """Activate a verified student account or issue a single-use password reset token."""
    result: Dict[str, Any] = {"user_id": user_id, "purpose": purpose}
    if purpose == "registration":
        conn.execute(
            """
            UPDATE users
            SET is_mobile_verified = 1, account_status = 'active', updated_at = ?
            WHERE id = ?;
            """,
            (now_iso, user_id),
        )
    elif purpose == "password_reset":
        raw_reset_token = generate_opaque_token()
        token_id = secrets.token_urlsafe(16)
        reset_expires = (
            current + timedelta(minutes=reset_token_expire_minutes)
        ).isoformat()
        conn.execute(
            """
            INSERT INTO password_reset_tokens (
                token_id, user_id, token_hash, expires_at, is_consumed, created_at
            ) VALUES (?, ?, ?, ?, 0, ?);
            """,
            (
                token_id,
                user_id,
                hash_opaque_token(raw_reset_token),
                reset_expires,
                now_iso,
            ),
        )
        result["reset_token"] = raw_reset_token
        result["reset_expires_in_seconds"] = reset_token_expire_minutes * 60
    return result


def validate_widget_challenge_precheck(
    challenge_id: str,
    purpose: str,
    token_hash: str,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Verify challenge status and reject replayed widget tokens before calling MSG91."""
    current = _utc_now(now)
    with db_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM otp_verifications WHERE challenge_id = ?;",
            (challenge_id,),
        ).fetchone()
        if row is None or row["purpose"] != purpose:
            raise OTPVerificationError("Invalid or expired verification challenge.")
        if row["is_consumed"] == 1:
            raise OTPVerificationError("This OTP has already been used or invalidated.")
        if int(row["attempt_count"]) >= int(row["max_attempts"]):
            raise OTPVerificationError("Maximum OTP verification attempts exceeded.")
        if current >= datetime.fromisoformat(row["expires_at"]):
            raise OTPVerificationError("This OTP has expired. Please request a new code.")

        replayed = conn.execute(
            "SELECT 1 FROM consumed_widget_tokens WHERE token_hash = ?;",
            (token_hash,),
        ).fetchone()
        if replayed is not None:
            raise OTPVerificationError("This verification token has already been used.")
        return dict(row)


def record_failed_otp_attempt(
    challenge_id: str,
    purpose: str,
    db_path: Optional[str] = None,
) -> int:
    """Increment attempt count on an unconsumed challenge and return remaining attempts."""
    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM otp_verifications WHERE challenge_id = ?;",
            (challenge_id,),
        ).fetchone()
        if row is None or row["purpose"] != purpose or row["is_consumed"] == 1:
            return 0
        new_attempts = int(row["attempt_count"]) + 1
        consume_flag = 1 if new_attempts >= int(row["max_attempts"]) else 0
        conn.execute(
            """
            UPDATE otp_verifications
            SET attempt_count = ?, is_consumed = ?
            WHERE id = ? AND is_consumed = 0;
            """,
            (new_attempts, consume_flag, row["id"]),
        )
        return max(int(row["max_attempts"]) - new_attempts, 0)


def verify_and_consume_widget_challenge(
    challenge_id: str,
    purpose: str,
    token_hash: str,
    verified_mobile_e164: str,
    reset_token_expire_minutes: int = 10,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Atomically verify mobile match, prevent token replay, consume challenge, and activate/issue reset."""
    current = _utc_now(now)
    now_iso = current.isoformat()

    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM otp_verifications WHERE challenge_id = ?;",
            (challenge_id,),
        ).fetchone()

        if row is None or row["purpose"] != purpose:
            raise OTPVerificationError("Invalid or expired verification challenge.")
        if row["is_consumed"] == 1:
            raise OTPVerificationError("This OTP has already been used or invalidated.")
        if int(row["attempt_count"]) >= int(row["max_attempts"]):
            raise OTPVerificationError("Maximum OTP verification attempts exceeded.")

        if current >= datetime.fromisoformat(row["expires_at"]):
            conn.execute(
                "UPDATE otp_verifications SET is_consumed = 1 WHERE id = ?;",
                (row["id"],),
            )
            conn.commit()
            raise OTPVerificationError("This OTP has expired. Please request a new code.")

        if row["mobile_number"] != verified_mobile_e164:
            new_attempts = int(row["attempt_count"]) + 1
            consume_flag = 1 if new_attempts >= int(row["max_attempts"]) else 0
            conn.execute(
                """
                UPDATE otp_verifications
                SET attempt_count = ?, is_consumed = ?
                WHERE id = ? AND is_consumed = 0;
                """,
                (new_attempts, consume_flag, row["id"]),
            )
            conn.commit()
            raise OTPVerificationError(
                "Verified mobile number does not match this challenge."
            )

        try:
            conn.execute(
                """
                INSERT INTO consumed_widget_tokens (
                    token_hash, challenge_id, purpose, mobile_number, consumed_at
                ) VALUES (?, ?, ?, ?, ?);
                """,
                (token_hash, challenge_id, purpose, verified_mobile_e164, now_iso),
            )
        except sqlite3.IntegrityError as exc:
            raise OTPVerificationError("This verification token has already been used.") from exc

        cursor = conn.execute(
            """
            UPDATE otp_verifications
            SET is_consumed = 1
            WHERE id = ? AND is_consumed = 0;
            """,
            (row["id"],),
        )
        if cursor.rowcount != 1:
            raise OTPVerificationError("This OTP has already been consumed.")

        return _complete_otp_verification(
            conn=conn,
            user_id=int(row["user_id"]),
            purpose=purpose,
            now_iso=now_iso,
            current=current,
            reset_token_expire_minutes=reset_token_expire_minutes,
        )


def create_auth_session(
    user_id: int,
    refresh_expire_days: int = 7,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
) -> Tuple[str, str]:
    """Create a new session family and return (session_id, raw_refresh_token)."""
    current = _utc_now(now)
    now_iso = current.isoformat()
    session_id = secrets.token_urlsafe(24)
    family_id = secrets.token_urlsafe(16)
    raw_refresh = generate_opaque_token()
    expires_at = (current + timedelta(days=refresh_expire_days)).isoformat()

    with db_transaction(db_path) as conn:
        conn.execute(
            """
            INSERT INTO auth_sessions (
                session_id, user_id, family_id, refresh_token_hash,
                expires_at, revoked_at, revoke_reason, last_used_at, created_at
            ) VALUES (?, ?, ?, ?, ?, NULL, '', ?, ?);
            """,
            (
                session_id,
                user_id,
                family_id,
                hash_opaque_token(raw_refresh),
                expires_at,
                now_iso,
                now_iso,
            ),
        )
    return session_id, raw_refresh


def rotate_auth_session(
    raw_refresh_token: str,
    refresh_expire_days: int = 7,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
) -> Tuple[int, str, str]:
    """Rotate a refresh token atomically; revokes entire session family on reuse."""
    current = _utc_now(now)
    now_iso = current.isoformat()
    token_hash = hash_opaque_token(raw_refresh_token)

    with db_transaction(db_path) as conn:
        session = conn.execute(
            "SELECT * FROM auth_sessions WHERE refresh_token_hash = ?;",
            (token_hash,),
        ).fetchone()

        if session is None:
            raise SessionSecurityError("Invalid refresh session.")

        if session["revoked_at"] is not None:
            # Refresh token reuse detected -> revoke entire family
            conn.execute(
                """
                UPDATE auth_sessions
                SET revoked_at = ?, revoke_reason = 'reuse_detected'
                WHERE family_id = ? AND revoked_at IS NULL;
                """,
                (now_iso, session["family_id"]),
            )
            raise SessionSecurityError("Session reuse detected. Please log in again.")

        expires_at = datetime.fromisoformat(session["expires_at"])
        if current >= expires_at:
            conn.execute(
                """
                UPDATE auth_sessions
                SET revoked_at = ?, revoke_reason = 'expired'
                WHERE id = ? AND revoked_at IS NULL;
                """,
                (now_iso, session["id"]),
            )
            raise SessionSecurityError("Session expired. Please log in again.")

        user = conn.execute(
            "SELECT id, account_status, is_mobile_verified FROM users WHERE id = ?;",
            (session["user_id"],),
        ).fetchone()
        if (
            user is None
            or user["account_status"] != "active"
            or user["is_mobile_verified"] != 1
        ):
            raise SessionSecurityError("Account is not active.")

        cursor = conn.execute(
            """
            UPDATE auth_sessions
            SET revoked_at = ?, revoke_reason = 'rotated', last_used_at = ?
            WHERE id = ? AND revoked_at IS NULL;
            """,
            (now_iso, now_iso, session["id"]),
        )
        if cursor.rowcount != 1:
            raise SessionSecurityError("Concurrent refresh rejected.")

        new_session_id = secrets.token_urlsafe(24)
        new_raw_refresh = generate_opaque_token()
        new_expires = (current + timedelta(days=refresh_expire_days)).isoformat()

        conn.execute(
            """
            INSERT INTO auth_sessions (
                session_id, user_id, family_id, refresh_token_hash,
                expires_at, revoked_at, revoke_reason, last_used_at, created_at
            ) VALUES (?, ?, ?, ?, ?, NULL, '', ?, ?);
            """,
            (
                new_session_id,
                int(session["user_id"]),
                session["family_id"],
                hash_opaque_token(new_raw_refresh),
                new_expires,
                now_iso,
                now_iso,
            ),
        )
        return int(session["user_id"]), new_session_id, new_raw_refresh


def get_active_session_user(
    session_id: str,
    user_id: int,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Fetch user and session status in a single DB query; returns None if session is inactive."""
    current = _utc_now(now)
    with db_connection(db_path) as conn:
        (cursor,) = execute_batch(
            conn,
            (
                (
                    """
                    SELECT u.*, s.expires_at AS _session_expires_at, s.revoked_at AS _session_revoked_at
                    FROM auth_sessions s
                    JOIN users u ON u.id = s.user_id
                    WHERE s.session_id = ? AND s.user_id = ?;
                    """,
                    (session_id, user_id),
                ),
            ),
            auto_close=True,
        )
        row = cursor.fetchone()
        if row is None:
            return None
        if row["_session_revoked_at"] is not None:
            return None
        if row["account_status"] != "active" or row["is_mobile_verified"] != 1:
            return None
        if current >= datetime.fromisoformat(row["_session_expires_at"]):
            return None
        user = dict(row)
        user.pop("_session_expires_at", None)
        user.pop("_session_revoked_at", None)
        return user


def is_session_active(
    session_id: str,
    user_id: int,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
) -> bool:
    """Verify an auth session is unrevoked, unexpired, and belongs to an active user."""
    current = _utc_now(now)
    with db_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT s.expires_at, s.revoked_at, u.account_status, u.is_mobile_verified
            FROM auth_sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.session_id = ? AND s.user_id = ?;
            """,
            (session_id, user_id),
        ).fetchone()
        if row is None:
            return False
        if row["revoked_at"] is not None:
            return False
        if row["account_status"] != "active" or row["is_mobile_verified"] != 1:
            return False
        return current < datetime.fromisoformat(row["expires_at"])


def revoke_session_by_id(
    session_id: str,
    reason: str = "logout",
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
) -> None:
    """Revoke a specific session."""
    now_iso = _utc_now(now).isoformat()
    with db_transaction(db_path) as conn:
        conn.execute(
            """
            UPDATE auth_sessions
            SET revoked_at = ?, revoke_reason = ?
            WHERE session_id = ? AND revoked_at IS NULL;
            """,
            (now_iso, reason, session_id),
        )


def consume_reset_token_and_update_password(
    raw_reset_token: str,
    new_password_hash: str,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
) -> int:
    """Consume a password reset authorization, update password, and revoke all sessions."""
    current = _utc_now(now)
    now_iso = current.isoformat()
    token_hash = hash_opaque_token(raw_reset_token)

    with db_transaction(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM password_reset_tokens WHERE token_hash = ?;",
            (token_hash,),
        ).fetchone()
        if row is None or row["is_consumed"] == 1:
            raise PasswordResetError("Invalid or already used password reset authorization.")

        if current >= datetime.fromisoformat(row["expires_at"]):
            conn.execute(
                "UPDATE password_reset_tokens SET is_consumed = 1, consumed_at = ? WHERE id = ?;",
                (now_iso, row["id"]),
            )
            raise PasswordResetError("Password reset authorization has expired.")

        cursor = conn.execute(
            """
            UPDATE password_reset_tokens
            SET is_consumed = 1, consumed_at = ?
            WHERE id = ? AND is_consumed = 0;
            """,
            (now_iso, row["id"]),
        )
        if cursor.rowcount != 1:
            raise PasswordResetError("Password reset authorization was already consumed.")

        user_id = int(row["user_id"])
        conn.execute(
            "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?;",
            (new_password_hash, now_iso, user_id),
        )
        conn.execute(
            """
            UPDATE auth_sessions
            SET revoked_at = ?, revoke_reason = 'password_reset'
            WHERE user_id = ? AND revoked_at IS NULL;
            """,
            (now_iso, user_id),
        )
        return user_id


def update_user_password_hash(
    user_id: int,
    new_password_hash: str,
    db_path: Optional[str] = None,
) -> None:
    """Rehash an existing user's password in place after Argon2id verification."""
    now_iso = _utc_now().isoformat()
    with db_transaction(db_path) as conn:
        conn.execute(
            "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?;",
            (new_password_hash, now_iso, user_id),
        )
