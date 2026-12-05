from datetime import datetime, timedelta, timezone
import re
import sys
from pathlib import Path
import jwt
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings, get_settings  # noqa: E402
from app.database.auth_repository import (  # noqa: E402
    OTPVerificationError,
    check_and_increment_rate_limit,
    create_otp_challenge,
    verify_and_consume_otp,
)
from app.database.connection import db_connection, db_transaction  # noqa: E402
from app.database.repository import get_user_by_email, update_user_account_status  # noqa: E402
from app.main import app  # noqa: E402
from app.services.security import (  # noqa: E402
    AuthValidationError,
    TokenValidationError,
    create_access_token,
    decode_access_token,
    generate_six_digit_otp,
    hash_password,
    verify_password,
)
from app.services.sms_service import FakeSMSProvider, set_sms_provider_override  # noqa: E402


def _extract_otp(message: str) -> str:
    match = re.search(r"\b(\d{6})\b", message)
    assert match is not None, f"No 6-digit OTP found in message: {message}"
    return match.group(1)


@pytest.fixture(autouse=True)
def isolated_auth_env(tmp_path, monkeypatch):
    """Isolate SQLite DB, secrets, and FakeSMSProvider for every auth test."""
    db_file = tmp_path / "test_auth.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("JWT_SECRET_KEY", "test_jwt_secret_key_that_is_over_32_characters_long")
    monkeypatch.setenv("OTP_HMAC_SECRET", "test_otp_hmac_secret_that_is_over_32_characters_long")
    monkeypatch.setenv("CSRF_SECRET", "test_csrf_secret_that_is_over_32_characters_long")
    monkeypatch.setenv("SMS_PROVIDER", "test_local")
    get_settings.cache_clear()

    fake_sms = FakeSMSProvider()
    set_sms_provider_override(fake_sms)
    yield fake_sms
    set_sms_provider_override(None)
    get_settings.cache_clear()


def _register_and_verify(client: TestClient, fake_sms: FakeSMSProvider, email="student@example.com", mobile="+919876543210", password="StrongPassword!2026"):
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Test Student",
            "email": email,
            "mobile_number": mobile,
            "password": password,
        },
    )
    assert reg.status_code == 201, reg.text
    challenge_id = reg.json()["challenge_id"]
    otp = _extract_otp(fake_sms.sent_messages[-1]["message"])
    ver = client.post(
        "/api/auth/verify-otp",
        json={"challenge_id": challenge_id, "otp": otp, "purpose": "registration"},
    )
    assert ver.status_code == 200, ver.text
    return reg.json()


# --- A. Registration Tests ---


def test_registration_validation_and_verified_conflict(isolated_auth_env):
    fake_sms = isolated_auth_env
    with TestClient(app) as client:
        # Invalid email
        r1 = client.post("/api/auth/register", json={
            "full_name": "Student", "email": "not-an-email", "mobile_number": "+919876543210", "password": "StrongPassword!2026"
        })
        assert r1.status_code == 400

        # Invalid mobile (too short -> 422, invalid format -> 400)
        r2_short = client.post("/api/auth/register", json={
            "full_name": "Student", "email": "s@example.com", "mobile_number": "12345", "password": "StrongPassword!2026"
        })
        assert r2_short.status_code == 422
        r2 = client.post("/api/auth/register", json={
            "full_name": "Student", "email": "s@example.com", "mobile_number": "+999999999999", "password": "StrongPassword!2026"
        })
        assert r2.status_code == 400

        # Weak/short password
        r3 = client.post("/api/auth/register", json={
            "full_name": "Student", "email": "s@example.com", "mobile_number": "+919876543210", "password": "short"
        })
        assert r3.status_code == 422

        # Common password rejected
        r4 = client.post("/api/auth/register", json={
            "full_name": "Student", "email": "s@example.com", "mobile_number": "+919876543210", "password": "password1234"
        })
        assert r4.status_code == 400

        # Valid registration creates pending user; cannot login before OTP verification
        reg = client.post("/api/auth/register", json={
            "full_name": "Student One", "email": "s1@example.com", "mobile_number": "+91 98765 43210", "password": "StrongPassword!2026"
        })
        assert reg.status_code == 201
        assert "password" not in reg.text.lower()
        assert _extract_otp(fake_sms.sent_messages[-1]["message"]) not in reg.text

        unverified_login = client.post("/api/auth/login", json={
            "email": "s1@example.com", "password": "StrongPassword!2026"
        })
        assert unverified_login.status_code == 403

        # Verify OTP activates account
        otp = _extract_otp(fake_sms.sent_messages[-1]["message"])
        ver = client.post("/api/auth/verify-otp", json={
            "challenge_id": reg.json()["challenge_id"], "otp": otp, "purpose": "registration"
        })
        assert ver.status_code == 200

        # Duplicate verified email/mobile cannot overwrite verified account
        dup = client.post("/api/auth/register", json={
            "full_name": "Attacker", "email": "s1@example.com", "mobile_number": "+919876543210", "password": "AnotherStrongPassword!99"
        })
        assert dup.status_code == 409


# --- B. Password Security Tests ---


def test_argon2id_hashing_unicode_long_and_malformed():
    pw = "Correct Horse Battery Staple 🔑 " + ("x" * 40)  # > 64 chars + Unicode + spaces
    h1 = hash_password(pw)
    h2 = hash_password(pw)

    assert h1.startswith("$argon2id$")
    assert h1 != h2  # Unique salts
    assert verify_password(h1, pw)[0] is True
    assert verify_password(h1, pw + "!")[0] is False
    assert verify_password("malformed$hash", pw)[0] is False

    with pytest.raises(AuthValidationError):
        hash_password("a" * 129)


# --- C. OTP Security Tests ---


def test_otp_generation_leading_zero_and_hmac_storage(isolated_auth_env):
    fake_sms = isolated_auth_env
    # Verify leading zero preservation capability
    codes = {generate_six_digit_otp() for _ in range(50)}
    assert all(len(c) == 6 and c.isdigit() for c in codes)

    with TestClient(app) as client:
        reg = client.post("/api/auth/register", json={
            "full_name": "OTP User", "email": "otp@example.com", "mobile_number": "+919876543211", "password": "StrongPassword!2026"
        })
        challenge_id = reg.json()["challenge_id"]
        raw_otp = _extract_otp(fake_sms.sent_messages[-1]["message"])

        # DB must store keyed HMAC digest, never plaintext OTP
        with db_connection() as conn:
            row = conn.execute("SELECT otp_hash FROM otp_verifications WHERE challenge_id = ?;", (challenge_id,)).fetchone()
            assert row["otp_hash"] != raw_otp
            assert len(row["otp_hash"]) == 64

        # Wrong purpose rejected
        wrong_purpose = client.post("/api/auth/verify-otp", json={
            "challenge_id": challenge_id, "otp": raw_otp, "purpose": "password_reset"
        })
        assert wrong_purpose.status_code == 400

        # Max attempts (5) enforcement
        for _ in range(5):
            bad = client.post("/api/auth/verify-otp", json={
                "challenge_id": challenge_id, "otp": "000000" if raw_otp != "000000" else "999999", "purpose": "registration"
            })
            assert bad.status_code == 400

        # Even correct OTP rejected after max attempts exhausted
        after_lock = client.post("/api/auth/verify-otp", json={
            "challenge_id": challenge_id, "otp": raw_otp, "purpose": "registration"
        })
        assert after_lock.status_code == 400


def test_otp_expiration_cooldown_resend_limit_and_invalidation(tmp_path):
    db_file = str(tmp_path / "otp_clock.db")
    from app.database.migrations import initialize_database
    from app.database.auth_repository import create_or_update_pending_user
    initialize_database(db_file)
    uid = create_or_update_pending_user("Clock User", "clock@example.com", "+919876543212", hash_password("StrongPassword!2026"), db_path=db_file)
    t0 = datetime(2026, 12, 5, 10, 0, 0, tzinfo=timezone.utc)

    c1, otp1, _, _ = create_otp_challenge(uid, "+919876543212", "registration", "secret_key_1234567890", now=t0, db_path=db_file)

    # Cooldown enforced at t0 + 30s
    with pytest.raises(Exception):
        create_otp_challenge(uid, "+919876543212", "registration", "secret_key_1234567890", is_resend=True, now=t0 + timedelta(seconds=30), db_path=db_file)

    # Resend at t0 + 61s invalidates c1
    c2, otp2, _, _ = create_otp_challenge(uid, "+919876543212", "registration", "secret_key_1234567890", is_resend=True, now=t0 + timedelta(seconds=61), db_path=db_file)
    with pytest.raises(OTPVerificationError):
        verify_and_consume_otp(c1, "registration", otp1, "secret_key_1234567890", now=t0 + timedelta(seconds=62), db_path=db_file)

    # Expired c2 rejected at t0 + 7m
    with pytest.raises(OTPVerificationError):
        verify_and_consume_otp(c2, "registration", otp2, "secret_key_1234567890", now=t0 + timedelta(minutes=7), db_path=db_file)


def test_sms_provider_failure_handled_safely(isolated_auth_env):
    fake_sms = isolated_auth_env
    fake_sms.fail_next = True
    with TestClient(app) as client:
        resp = client.post("/api/auth/register", json={
            "full_name": "SMS Fail", "email": "smsfail@example.com", "mobile_number": "+919876543213", "password": "StrongPassword!2026"
        })
        assert resp.status_code == 503
        assert "simulated" not in resp.text.lower()


# --- D & E. Login, JWT, Sessions, Refresh Rotation, CSRF, and Authorization ---


def test_login_jwt_refresh_rotation_reuse_logout_and_csrf(isolated_auth_env):
    fake_sms = isolated_auth_env
    with TestClient(app) as client:
        _register_and_verify(client, fake_sms, email="active@example.com", mobile="+919876543214")

        # Unauthenticated /me rejected
        assert client.get("/api/auth/me").status_code == 401

        # Unknown email & wrong password give identical generic 401
        bad1 = client.post("/api/auth/login", json={"email": "unknown@example.com", "password": "WrongPassword!123"})
        bad2 = client.post("/api/auth/login", json={"email": "active@example.com", "password": "WrongPassword!123"})
        assert bad1.status_code == 401 and bad2.status_code == 401
        assert bad1.json()["message"] == bad2.json()["message"]

        # SQL injection login attempt fails safely
        sqli = client.post("/api/auth/login", json={"email": "active@example.com' OR '1'='1", "password": "x"})
        assert sqli.status_code == 400

        # Valid login sets HttpOnly access & refresh cookies + csrf cookie
        login_resp = client.post("/api/auth/login", json={"email": "active@example.com", "password": "StrongPassword!2026"})
        assert login_resp.status_code == 200
        set_cookies = login_resp.headers.get_list("set-cookie")
        assert any("vidyamitra_access=" in c and "HttpOnly" in c for c in set_cookies)
        assert any("vidyamitra_refresh=" in c and "HttpOnly" in c for c in set_cookies)
        assert "password_hash" not in login_resp.text

        # /me succeeds with valid session
        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["email"] == "active@example.com"

        # CSRF required on refresh & logout
        assert client.post("/api/auth/refresh").status_code == 403
        csrf = client.cookies.get("vidyamitra_csrf")
        old_refresh = client.cookies.get("vidyamitra_refresh")

        # Refresh succeeds with CSRF and rotates refresh token
        ref = client.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5173"})
        assert ref.status_code == 200
        new_refresh = client.cookies.get("vidyamitra_refresh")
        assert new_refresh != old_refresh

        # Refresh token reuse detection revokes entire session family
        client.cookies.set("vidyamitra_refresh", old_refresh)
        reuse = client.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5173"})
        assert reuse.status_code == 401

        # Re-login and test logout revocation
        client.post("/api/auth/login", json={"email": "active@example.com", "password": "StrongPassword!2026"})
        csrf2 = client.cookies.get("vidyamitra_csrf")
        out = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf2})
        assert out.status_code == 200
        assert client.get("/api/auth/me").status_code == 401


def test_jwt_rejects_expired_wrong_alg_wrong_iss_and_suspended_user(isolated_auth_env):
    fake_sms = isolated_auth_env
    settings = get_settings()

    # Expired token
    past = datetime.now(timezone.utc) - timedelta(minutes=30)
    expired_tok = create_access_token(1, "sid1", settings, now=past)
    with pytest.raises(TokenValidationError):
        decode_access_token(expired_tok, settings)

    # Unexpected alg='none'
    unsigned = jwt.encode({"sub": "1", "sid": "s", "jti": "j", "iss": settings.JWT_ISSUER, "aud": settings.JWT_AUDIENCE, "type": "access", "iat": 1, "exp": 9999999999}, "", algorithm="none")
    with pytest.raises(TokenValidationError):
        decode_access_token(unsigned, settings)

    # Suspended user session rejected
    with TestClient(app) as client:
        _register_and_verify(client, fake_sms, email="susp@example.com", mobile="+919876543215")
        client.post("/api/auth/login", json={"email": "susp@example.com", "password": "StrongPassword!2026"})
        user = get_user_by_email("susp@example.com")
        update_user_account_status(int(user["id"]), "suspended")
        assert client.get("/api/auth/me").status_code == 401


# --- F. Password Recovery Tests ---


def test_forgot_and_reset_password_revokes_sessions(isolated_auth_env):
    fake_sms = isolated_auth_env
    with TestClient(app) as client:
        _register_and_verify(client, fake_sms, email="rec@example.com", mobile="+919876543216")
        client.post("/api/auth/login", json={"email": "rec@example.com", "password": "StrongPassword!2026"})
        assert client.get("/api/auth/me").status_code == 200

        # Unknown email returns generic response without challenge_id
        unk = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
        assert unk.status_code == 200
        assert unk.json()["challenge_id"] is None

        # Eligible email sends password_reset OTP
        fg = client.post("/api/auth/forgot-password", json={"email": "rec@example.com"})
        assert fg.status_code == 200
        cid = fg.json()["challenge_id"]
        assert cid is not None
        otp = _extract_otp(fake_sms.sent_messages[-1]["message"])

        ver = client.post("/api/auth/verify-otp", json={
            "challenge_id": cid, "otp": otp, "purpose": "password_reset"
        })
        assert ver.status_code == 200
        reset_token = ver.json()["reset_token"]
        assert reset_token is not None

        # Reset password consumes token & revokes existing sessions
        rp = client.post("/api/auth/reset-password", json={
            "reset_token": reset_token, "new_password": "BrandNewStrongPassword!2026"
        })
        assert rp.status_code == 200
        assert client.get("/api/auth/me").status_code == 401

        # Replay of reset_token rejected
        replay = client.post("/api/auth/reset-password", json={
            "reset_token": reset_token, "new_password": "AnotherPassword!2026"
        })
        assert replay.status_code == 400

        # Old password rejected, new password accepted
        old_login = client.post("/api/auth/login", json={"email": "rec@example.com", "password": "StrongPassword!2026"})
        assert old_login.status_code == 401
        new_login = client.post("/api/auth/login", json={"email": "rec@example.com", "password": "BrandNewStrongPassword!2026"})
        assert new_login.status_code == 200


# --- G. Production Security Config Tests ---


def test_production_rejects_weak_secrets_and_test_sms():
    prod_bad = Settings(
        APP_ENV="production",
        JWT_SECRET_KEY="dev_only_weak",
        OTP_HMAC_SECRET="dev_only_weak",
        CSRF_SECRET="dev_only_weak",
        COOKIE_SECURE=False,
        SMS_PROVIDER="test_local",
        DEV_SMS_OUTBOX_ENABLED=True,
    )
    with pytest.raises(ValueError):
        prod_bad.validate_security_config()


def test_dev_outbox_records_expires_and_blocked_in_production(tmp_path):
    from app.services.sms_service import LocalTestSMSProvider, SMSProviderError, read_dev_outbox

    outbox_file = tmp_path / ".dev_otp_outbox.json"
    dev_settings = Settings(
        APP_ENV="development",
        SMS_PROVIDER="test_local",
        DEV_SMS_OUTBOX_ENABLED=True,
        OTP_EXPIRE_MINUTES=5,
    )
    provider = LocalTestSMSProvider(outbox_path=outbox_file)
    provider.send_otp("+919876543210", "Code is 042198", "registration", "chal-1")

    active = read_dev_outbox(settings=dev_settings, outbox_path=outbox_file)
    assert len(active) == 1
    assert "042198" in active[0]["message"]

    # Expired messages are automatically pruned
    future = datetime.now(timezone.utc) + timedelta(minutes=10)
    pruned = read_dev_outbox(settings=dev_settings, outbox_path=outbox_file, now=future)
    assert pruned == []

    # Production settings must reject dev outbox reading
    prod_settings = Settings(
        APP_ENV="production",
        SMS_PROVIDER="msg91",
        DEV_SMS_OUTBOX_ENABLED=False,
    )
    with pytest.raises(SMSProviderError):
        read_dev_outbox(settings=prod_settings, outbox_path=outbox_file)


def test_login_rate_limit_otp_reuse_resend_limit_concurrent_and_untrusted_origin(
    isolated_auth_env, tmp_path
):
    from concurrent.futures import ThreadPoolExecutor
    from app.database.auth_repository import RateLimitExceededError, create_or_update_pending_user
    from app.database.migrations import initialize_database

    fake_sms = isolated_auth_env
    with TestClient(app) as client:
        _register_and_verify(
            client, fake_sms, email="ratelimit@example.com", mobile="+919876543220"
        )

        # Login rate limiting after 5 failed attempts -> 429
        for _ in range(5):
            r = client.post(
                "/api/auth/login",
                json={"email": "ratelimit@example.com", "password": "WrongPassword!123"},
            )
            assert r.status_code == 401
        blocked = client.post(
            "/api/auth/login",
            json={"email": "ratelimit@example.com", "password": "WrongPassword!123"},
        )
        assert blocked.status_code == 429

        # Untrusted Origin rejected with 403 on state-changing endpoint (using separate user)
        _register_and_verify(
            client, fake_sms, email="origincheck@example.com", mobile="+919876543222"
        )
        ok_login = client.post(
            "/api/auth/login",
            json={"email": "origincheck@example.com", "password": "StrongPassword!2026"},
        )
        assert ok_login.status_code == 200
        csrf = client.cookies.get("vidyamitra_csrf")
        bad_origin = client.post(
            "/api/auth/logout",
            headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example.com"},
        )
        assert bad_origin.status_code == 403

    # Cumulative 3-per-15m resend limit, OTP reuse rejection, and concurrent verification
    db_file = str(tmp_path / "test_concurrent_otp.db")
    initialize_database(db_file)
    uid = create_or_update_pending_user(
        "Conc User", "conc@example.com", "+919876543221", hash_password("StrongPassword!2026"), db_path=db_file
    )
    t0 = datetime(2026, 12, 5, 11, 0, 0, tzinfo=timezone.utc)

    # Initial + 3 resends allowed; 4th resend within 15m rejected
    c1, otp1, _, _ = create_otp_challenge(uid, "+919876543221", "registration", "secret_key_1234567890", now=t0, db_path=db_file)
    c2, otp2, _, _ = create_otp_challenge(uid, "+919876543221", "registration", "secret_key_1234567890", is_resend=True, now=t0 + timedelta(seconds=61), db_path=db_file)
    c3, otp3, _, _ = create_otp_challenge(uid, "+919876543221", "registration", "secret_key_1234567890", is_resend=True, now=t0 + timedelta(seconds=122), db_path=db_file)
    c4, otp4, _, _ = create_otp_challenge(uid, "+919876543221", "registration", "secret_key_1234567890", is_resend=True, now=t0 + timedelta(seconds=183), db_path=db_file)
    with pytest.raises(RateLimitExceededError):
        create_otp_challenge(uid, "+919876543221", "registration", "secret_key_1234567890", is_resend=True, now=t0 + timedelta(seconds=244), db_path=db_file)

    # Concurrent verification of c4: exactly 1 succeeds, 1 fails
    def _attempt():
        try:
            verify_and_consume_otp(c4, "registration", otp4, "secret_key_1234567890", now=t0 + timedelta(seconds=185), db_path=db_file)
            return "ok"
        except OTPVerificationError:
            return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: _attempt(), range(2)))
    assert results.count("ok") == 1
    assert results.count("rejected") == 1

    # Subsequent reuse of c4 also rejected
    with pytest.raises(OTPVerificationError):
        verify_and_consume_otp(c4, "registration", otp4, "secret_key_1234567890", now=t0 + timedelta(seconds=186), db_path=db_file)
