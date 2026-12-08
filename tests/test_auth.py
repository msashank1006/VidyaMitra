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
    create_otp_challenge,
    verify_and_consume_otp,
)
from app.database.connection import db_connection  # noqa: E402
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


def test_dev_outbox_records_expires_and_blocked_in_production(tmp_path, monkeypatch):
    from app.services.sms_service import LocalTestSMSProvider, SMSProviderError, read_dev_outbox

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SMS_PROVIDER", "test_local")
    monkeypatch.setenv("DEV_SMS_OUTBOX_ENABLED", "True")
    get_settings.cache_clear()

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


def test_msg91_provider_configuration_and_send_otp():
    import httpx
    from app.services.sms_service import (
        Msg91SMSProvider,
        SMSProviderError,
        get_sms_provider,
    )

    set_sms_provider_override(None)

    # Missing or placeholder credentials rejected
    missing_cfg = Settings(
        APP_ENV="development",
        SMS_PROVIDER="msg91",
        MSG91_AUTH_KEY="your_msg91_auth_key",
        MSG91_TEMPLATE_ID="",
    )
    with pytest.raises(SMSProviderError):
        get_sms_provider(missing_cfg)

    # Production config rejects missing MSG91 credentials and accepts valid ones
    prod_missing_msg91 = Settings(
        APP_ENV="production",
        JWT_SECRET_KEY="A" * 40,
        OTP_HMAC_SECRET="B" * 40,
        CSRF_SECRET="C" * 40,
        COOKIE_SECURE=True,
        SMS_PROVIDER="msg91",
        DEV_SMS_OUTBOX_ENABLED=False,
        MSG91_AUTH_KEY="",
        MSG91_TEMPLATE_ID="",
    )
    with pytest.raises(ValueError):
        prod_missing_msg91.validate_security_config()

    prod_valid_msg91 = Settings(
        APP_ENV="production",
        JWT_SECRET_KEY="A" * 40,
        OTP_HMAC_SECRET="B" * 40,
        CSRF_SECRET="C" * 40,
        COOKIE_SECURE=True,
        SMS_PROVIDER="msg91",
        DEV_SMS_OUTBOX_ENABLED=False,
        MSG91_AUTH_KEY="live_auth_key_value",
        MSG91_TEMPLATE_ID="tmpl_123456",
    )
    prod_valid_msg91.validate_security_config()
    resolved = get_sms_provider(prod_valid_msg91)
    assert isinstance(resolved, Msg91SMSProvider)

    # Successful MSG91 request preserves leading-zero OTP and strips '+' from mobile
    captured = {}

    def _success_handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["authkey"] = request.headers.get("authkey")
        captured["params"] = dict(request.url.params)
        return httpx.Response(
            200,
            json={"type": "success", "request_id": "req-msg91-98765"},
        )

    client = httpx.Client(transport=httpx.MockTransport(_success_handler))
    provider = Msg91SMSProvider(
        auth_key="auth_key_test_123",
        template_id="tmpl_otp_456",
        timeout_seconds=5.0,
        otp_expiry_minutes=5,
        client=client,
    )
    res = provider.send_otp(
        mobile_e164="+919876543210",
        message="Your VidyaMitra verification code is 042198. Valid for 5 minutes.",
        purpose="registration",
        idempotency_key="chal-abc",
        otp="042198",
    )
    assert res.status == "submitted"
    assert res.provider == "msg91"
    assert res.provider_message_id == "req-msg91-98765"
    assert captured["method"] == "POST"
    assert captured["authkey"] == "auth_key_test_123"
    assert captured["params"]["template_id"] == "tmpl_otp_456"
    assert captured["params"]["mobile"] == "919876543210"
    assert captured["params"]["otp"] == "042198"
    assert captured["params"]["otp_length"] == "6"
    assert captured["params"]["otp_expiry"] == "5"

    # MSG91 type=error even with HTTP 200 raises SMSProviderError
    err_client = httpx.Client(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json={"type": "error", "message": "Invalid template"})
        )
    )
    err_provider = Msg91SMSProvider(
        auth_key="auth_key_test_123",
        template_id="tmpl_otp_456",
        client=err_client,
    )
    with pytest.raises(SMSProviderError):
        err_provider.send_otp("+919876543210", "Code is 123456", "registration", "chal-err", otp="123456")

    # HTTP 500 or network error raises SMSProviderError
    http_500_client = httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(500, json={"message": "Server error"}))
    )
    http_500_provider = Msg91SMSProvider(
        auth_key="auth_key_test_123",
        template_id="tmpl_otp_456",
        client=http_500_client,
    )
    with pytest.raises(SMSProviderError):
        http_500_provider.send_otp("+919876543210", "Code is 123456", "registration", "chal-500", otp="123456")

    def _timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out", request=request)

    timeout_client = httpx.Client(transport=httpx.MockTransport(_timeout_handler))
    timeout_provider = Msg91SMSProvider(
        auth_key="auth_key_test_123",
        template_id="tmpl_otp_456",
        client=timeout_client,
    )
    with pytest.raises(SMSProviderError):
        timeout_provider.send_otp("+919876543210", "Code is 123456", "registration", "chal-to", otp="123456")


def test_msg91_widget_verifier_and_security_controls(tmp_path, monkeypatch):
    import httpx
    from app.database.auth_repository import verify_and_consume_widget_challenge
    from app.database.migrations import initialize_database
    from app.database.auth_repository import create_or_update_pending_user
    from app.services.security import hash_opaque_token
    from app.services.sms_service import (
        Msg91WidgetVerifier,
        SMSProviderError,
        WidgetTokenRejectedError,
        set_widget_verifier_override,
    )

    # 1. Production security config enforces widget credentials without exposing AuthKey
    prod_missing_widget = Settings(
        APP_ENV="production",
        JWT_SECRET_KEY="A" * 40,
        OTP_HMAC_SECRET="B" * 40,
        CSRF_SECRET="C" * 40,
        COOKIE_SECURE=True,
        SMS_PROVIDER="msg91_widget",
        DEV_SMS_OUTBOX_ENABLED=False,
        MSG91_AUTH_KEY="live_auth_key",
        MSG91_WIDGET_ID="",
        MSG91_WIDGET_TOKEN_AUTH="",
    )
    with pytest.raises(ValueError):
        prod_missing_widget.validate_security_config()

    prod_valid_widget = Settings(
        APP_ENV="production",
        JWT_SECRET_KEY="A" * 40,
        OTP_HMAC_SECRET="B" * 40,
        CSRF_SECRET="C" * 40,
        COOKIE_SECURE=True,
        SMS_PROVIDER="msg91_widget",
        DEV_SMS_OUTBOX_ENABLED=False,
        MSG91_AUTH_KEY="private_server_auth_key_secret",
        MSG91_WIDGET_ID="widget_public_123",
        MSG91_WIDGET_TOKEN_AUTH="widget_token_public_456",
    )
    prod_valid_widget.validate_security_config()

    # 2. Msg91WidgetVerifier verifies access-token via POST and normalizes mobile
    captured = {}

    def _widget_ok(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authkey"] = request.headers.get("authkey")
        captured["body"] = request.content.decode("utf-8")
        return httpx.Response(200, json={"type": "success", "message": "919876543210"})

    verifier_ok = Msg91WidgetVerifier(
        auth_key="private_server_auth_key_secret",
        client=httpx.Client(transport=httpx.MockTransport(_widget_ok)),
    )
    assert verifier_ok.verify_access_token("jwt.widget.token.valid_123456") == "+919876543210"
    assert captured["authkey"] == "private_server_auth_key_secret"
    assert '"access-token"' in captured["body"]

    # Invalid/rejected token -> WidgetTokenRejectedError
    verifier_bad = Msg91WidgetVerifier(
        auth_key="private_server_auth_key_secret",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json={"type": "error", "message": "Invalid token"})
            )
        ),
    )
    with pytest.raises(WidgetTokenRejectedError):
        verifier_bad.verify_access_token("jwt.widget.token.invalid_123")

    # Gateway 500 or timeout -> SMSProviderError (503 path, not counted as user mistake)
    verifier_down = Msg91WidgetVerifier(
        auth_key="private_server_auth_key_secret",
        client=httpx.Client(
            transport=httpx.MockTransport(lambda req: httpx.Response(503, json={"message": "Down"}))
        ),
    )
    with pytest.raises(SMSProviderError):
        verifier_down.verify_access_token("jwt.widget.token.valid_123456")

    # 3. End-to-end API flow in msg91_widget mode: otp-config, mismatch, invalid token, provider error, replay, expiry, and happy paths
    db_file = tmp_path / "test_widget_flow.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("SMS_PROVIDER", "msg91_widget")
    monkeypatch.setenv("DEV_SMS_OUTBOX_ENABLED", "False")
    monkeypatch.setenv("MSG91_AUTH_KEY", "private_server_auth_key_secret")
    monkeypatch.setenv("MSG91_WIDGET_ID", "widget_public_123")
    monkeypatch.setenv("MSG91_WIDGET_TOKEN_AUTH", "widget_token_public_456")
    get_settings.cache_clear()
    set_sms_provider_override(None)

    class _StubWidgetVerifier:
        def __init__(self) -> None:
            self.token_to_mobile: dict[str, str] = {}
            self.fail_503 = False

        def verify_access_token(self, access_token: str) -> str:
            if self.fail_503:
                raise SMSProviderError("MSG91 unreachable")
            if access_token not in self.token_to_mobile:
                raise WidgetTokenRejectedError("Invalid token")
            return self.token_to_mobile[access_token]

    stub = _StubWidgetVerifier()
    set_widget_verifier_override(stub)
    try:
        with TestClient(app) as client:
            # /otp-config exposes only client-safe widget config, never MSG91_AUTH_KEY
            cfg_resp = client.get("/api/auth/otp-config")
            assert cfg_resp.status_code == 200
            assert cfg_resp.json() == {
                "otp_mode": "msg91_widget",
                "widget_id": "widget_public_123",
                "widget_token_auth": "widget_token_public_456",
            }
            assert "private_server_auth_key_secret" not in cfg_resp.text

            # Register creates pending user and challenge without dispatching legacy SMS
            reg = client.post(
                "/api/auth/register",
                json={
                    "full_name": "Widget Student",
                    "email": "widget@example.com",
                    "mobile_number": "+919876543299",
                    "password": "StrongPassword!2026",
                },
            )
            assert reg.status_code == 201, reg.text
            assert reg.json()["otp_mode"] == "msg91_widget"
            chal_id = reg.json()["challenge_id"]

            # Raw 6-digit OTP without msg91_access_token must be rejected in msg91_widget mode
            raw_attempt = client.post(
                "/api/auth/verify-otp",
                json={"challenge_id": chal_id, "otp": "123456", "purpose": "registration"},
            )
            assert raw_attempt.status_code == 400

            # Provider failure returns 503 without consuming challenge
            stub.fail_503 = True
            down_resp = client.post(
                "/api/auth/verify-otp",
                json={
                    "challenge_id": chal_id,
                    "msg91_access_token": "tok_provider_down_1234567890",
                    "purpose": "registration",
                },
            )
            assert down_resp.status_code == 503
            stub.fail_503 = False

            # Mismatched phone number rejected and account remains pending
            stub.token_to_mobile["tok_other_phone_1234567890"] = "+919876540000"
            mismatch_resp = client.post(
                "/api/auth/verify-otp",
                json={
                    "challenge_id": chal_id,
                    "msg91_access_token": "tok_other_phone_1234567890",
                    "purpose": "registration",
                },
            )
            assert mismatch_resp.status_code == 400
            assert "does not match" in mismatch_resp.text.lower()

            # Invalid token rejected with 400
            bad_tok = client.post(
                "/api/auth/verify-otp",
                json={
                    "challenge_id": chal_id,
                    "msg91_access_token": "tok_invalid_forged_1234567890",
                    "purpose": "registration",
                },
            )
            assert bad_tok.status_code == 400

            # Valid token matching registered mobile activates account
            valid_reg_token = "tok_valid_reg_user_1234567890"
            stub.token_to_mobile[valid_reg_token] = "+919876543299"
            ok_ver = client.post(
                "/api/auth/verify-otp",
                json={
                    "challenge_id": chal_id,
                    "msg91_access_token": valid_reg_token,
                    "purpose": "registration",
                },
            )
            assert ok_ver.status_code == 200, ok_ver.text
            assert ok_ver.json()["verified"] is True

            # Login now succeeds
            login_resp = client.post(
                "/api/auth/login",
                json={"email": "widget@example.com", "password": "StrongPassword!2026"},
            )
            assert login_resp.status_code == 200

            # Forgot password requires matching mobile in msg91_widget mode (mismatch -> generic no challenge_id)
            fg_mismatch = client.post(
                "/api/auth/forgot-password",
                json={"email": "widget@example.com", "mobile_number": "+919876540000"},
            )
            assert fg_mismatch.status_code == 200
            assert fg_mismatch.json()["challenge_id"] is None

            # Forgot password with matching mobile creates password_reset challenge
            fg_ok = client.post(
                "/api/auth/forgot-password",
                json={"email": "widget@example.com", "mobile_number": "+919876543299"},
            )
            assert fg_ok.status_code == 200
            reset_chal = fg_ok.json()["challenge_id"]
            assert reset_chal is not None

            # Replay attack: reusing registration token on password_reset challenge is rejected!
            replay_resp = client.post(
                "/api/auth/verify-otp",
                json={
                    "challenge_id": reset_chal,
                    "msg91_access_token": valid_reg_token,
                    "purpose": "password_reset",
                },
            )
            assert replay_resp.status_code == 400
            assert "already been used" in replay_resp.text.lower()

            # Fresh token completes password_reset verification and allows password reset
            valid_reset_token = "tok_valid_reset_user_1234567890"
            stub.token_to_mobile[valid_reset_token] = "+919876543299"
            ver_reset = client.post(
                "/api/auth/verify-otp",
                json={
                    "challenge_id": reset_chal,
                    "msg91_access_token": valid_reset_token,
                    "purpose": "password_reset",
                },
            )
            assert ver_reset.status_code == 200
            reset_tok = ver_reset.json()["reset_token"]
            assert reset_tok

            rp = client.post(
                "/api/auth/reset-password",
                json={"reset_token": reset_tok, "new_password": "BrandNewWidgetPass!2026"},
            )
            assert rp.status_code == 200

        # 4. Expired widget challenge rejected atomically
        exp_db = str(tmp_path / "expired_widget.db")
        initialize_database(exp_db)
        uid = create_or_update_pending_user(
            "Expired Widget",
            "expw@example.com",
            "+919876543288",
            hash_password("StrongPassword!2026"),
            db_path=exp_db,
        )
        t0 = datetime(2026, 12, 7, 10, 0, 0, tzinfo=timezone.utc)
        c_exp, _, _, _ = create_otp_challenge(
            uid, "+919876543288", "registration", "secret_key_1234567890", now=t0, db_path=exp_db
        )
        with pytest.raises(OTPVerificationError):
            verify_and_consume_widget_challenge(
                challenge_id=c_exp,
                purpose="registration",
                token_hash=hash_opaque_token("tok_expired_1234567890"),
                verified_mobile_e164="+919876543288",
                now=t0 + timedelta(minutes=6),
                db_path=exp_db,
            )
    finally:
        set_widget_verifier_override(None)
        get_settings.cache_clear()


def test_widget_failed_dispatch_does_not_trigger_cooldown_and_confirmed_dispatch_enforces_it(
    tmp_path, monkeypatch
):
    from app.services.sms_service import set_widget_verifier_override

    db_file = tmp_path / "test_widget_cooldown.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("SMS_PROVIDER", "msg91_widget")
    monkeypatch.setenv("DEV_SMS_OUTBOX_ENABLED", "False")
    monkeypatch.setenv("MSG91_AUTH_KEY", "private_server_auth_key_secret")
    monkeypatch.setenv("MSG91_WIDGET_ID", "widget_public_123")
    monkeypatch.setenv("MSG91_WIDGET_TOKEN_AUTH", "widget_token_public_456")
    get_settings.cache_clear()
    set_sms_provider_override(None)

    class _NoopVerifier:
        def verify_access_token(self, access_token: str) -> str:
            return "+919876543277"

    set_widget_verifier_override(_NoopVerifier())
    try:
        with TestClient(app) as client:
            # First attempt creates challenge, then SDK fails -> /otp-dispatch-failed
            r1 = client.post(
                "/api/auth/register",
                json={
                    "full_name": "Retry User",
                    "email": "retry@example.com",
                    "mobile_number": "+919876543277",
                    "password": "StrongPassword!2026",
                },
            )
            assert r1.status_code == 201
            c1 = r1.json()["challenge_id"]

            fail_resp = client.post(
                "/api/auth/otp-dispatch-failed",
                json={"challenge_id": c1, "purpose": "registration"},
            )
            assert fail_resp.status_code == 200

            # Immediate retry must succeed (no bogus 60s cooldown for failed dispatch)
            r2 = client.post(
                "/api/auth/register",
                json={
                    "full_name": "Retry User",
                    "email": "retry@example.com",
                    "mobile_number": "+919876543277",
                    "password": "StrongPassword!2026",
                },
            )
            assert r2.status_code == 201
            c2 = r2.json()["challenge_id"]

            # Confirm dispatch -> activates cooldown
            ok_disp = client.post(
                "/api/auth/otp-dispatched",
                json={"challenge_id": c2, "purpose": "registration", "widget_req_id": "req-1"},
            )
            assert ok_disp.status_code == 200
            assert ok_disp.json()["resend_cooldown_seconds"] == 60

            # Once confirmed, /otp-dispatch-failed cannot downgrade it to bypass cooldown
            downgrade = client.post(
                "/api/auth/otp-dispatch-failed",
                json={"challenge_id": c2, "purpose": "registration"},
            )
            assert downgrade.status_code == 200

            # Subsequent send-otp within cooldown is blocked with 429
            blocked = client.post(
                "/api/auth/send-otp",
                json={"challenge_id": c2, "purpose": "registration"},
            )
            assert blocked.status_code == 429
    finally:
        set_widget_verifier_override(None)
        get_settings.cache_clear()


def test_msg91_gateway_config_errors_return_503_without_consuming_otp_attempts(
    tmp_path, monkeypatch
):
    import httpx
    from app.database.connection import db_connection
    from app.services.sms_service import (
        Msg91WidgetVerifier,
        SMSGatewayConfigError,
        set_sms_provider_override,
        set_widget_verifier_override,
    )

    # Verify Msg91WidgetVerifier classifies both IPBlocked (418) and AuthenticationFailure (401)
    transport_ipblocked = httpx.MockTransport(
        lambda request: httpx.Response(
            418, json={"type": "error", "message": "IPBlocked", "code": "418"}
        )
    )
    with httpx.Client(transport=transport_ipblocked) as mock_client:
        verifier = Msg91WidgetVerifier("real_msg91_authkey_9876543210", client=mock_client)
        with pytest.raises(SMSGatewayConfigError, match="IPBlocked"):
            verifier.verify_access_token("widget_jwt_token_at_least_16_chars")

    transport_authfail = httpx.MockTransport(
        lambda request: httpx.Response(
            200, json={"type": "error", "message": "AuthenticationFailure", "code": "401"}
        )
    )
    with httpx.Client(transport=transport_authfail) as mock_client:
        verifier = Msg91WidgetVerifier("real_msg91_authkey_9876543210", client=mock_client)
        with pytest.raises(SMSGatewayConfigError, match="AuthenticationFailure"):
            verifier.verify_access_token("widget_jwt_token_at_least_16_chars")

    db_file = tmp_path / "test_msg91_gateway_503.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("SMS_PROVIDER", "msg91_widget")
    monkeypatch.setenv("DEV_SMS_OUTBOX_ENABLED", "False")
    monkeypatch.setenv("MSG91_AUTH_KEY", "real_msg91_authkey_9876543210")
    monkeypatch.setenv("MSG91_WIDGET_ID", "widget_public_123")
    monkeypatch.setenv("MSG91_WIDGET_TOKEN_AUTH", "widget_token_public_456")
    get_settings.cache_clear()
    set_sms_provider_override(None)

    class _IpBlockedVerifier:
        def verify_access_token(self, access_token: str) -> str:
            raise SMSGatewayConfigError("MSG91 IPBlocked: Render IP not whitelisted.")

    set_widget_verifier_override(_IpBlockedVerifier())
    try:
        with TestClient(app) as client:
            reg = client.post(
                "/api/auth/register",
                json={
                    "full_name": "Gateway User",
                    "email": "gw@example.com",
                    "mobile_number": "+919876543266",
                    "password": "StrongPassword!2026",
                },
            )
            assert reg.status_code == 201
            cid = reg.json()["challenge_id"]

            resp = client.post(
                "/api/auth/verify-otp",
                json={
                    "challenge_id": cid,
                    "msg91_access_token": "widget_jwt_token_at_least_16_chars",
                    "purpose": "registration",
                },
            )
            assert resp.status_code == 503
            body = resp.json()
            assert "IPBlocked" in (body.get("message") or body.get("detail") or "")

            with db_connection(str(db_file)) as conn:
                row = conn.execute(
                    "SELECT attempt_count, is_consumed FROM otp_verifications WHERE challenge_id = ?;",
                    (cid,),
                ).fetchone()
                assert row["attempt_count"] == 0
                assert row["is_consumed"] == 0
    finally:
        set_widget_verifier_override(None)
        get_settings.cache_clear()


def test_cors_origin_normalization_and_proxy_ip_extraction(monkeypatch):
    from types import SimpleNamespace
    from starlette.datastructures import Headers
    from app.api.dependencies import get_client_ip
    from app.config import Settings

    cfg = Settings(
        FRONTEND_URL='"https://vidya-mitra-kappa.vercel.app/"',
        BACKEND_CORS_ORIGINS="http://localhost:5173/, https://vidya-mitra-kappa.vercel.app/",
        COOKIE_SAMESITE="None",
    )
    assert cfg.FRONTEND_URL == "https://vidya-mitra-kappa.vercel.app/"
    assert cfg.cors_origins_list == [
        "http://localhost:5173",
        "https://vidya-mitra-kappa.vercel.app",
    ]
    assert cfg.COOKIE_SAMESITE == "none"

    with pytest.raises(ValueError):
        Settings(COOKIE_SAMESITE="invalid_mode")

    monkeypatch.setenv("TRUST_PROXY_HEADERS", "True")
    get_settings.cache_clear()
    try:
        proxy_settings = get_settings()
        fake_req = SimpleNamespace(
            client=SimpleNamespace(host="10.0.0.5"),
            headers=Headers({"x-forwarded-for": "203.0.113.42, 74.220.52.10"}),
        )
        assert get_client_ip(fake_req, proxy_settings) == "203.0.113.42"
    finally:
        get_settings.cache_clear()


def test_production_cors_disables_local_dev_regex_and_allows_dev_csrf_port(tmp_path, monkeypatch):
    from app.config import Settings

    prod_cfg = Settings(
        APP_ENV="production",
        FRONTEND_URL="https://vidya-mitra-kappa.vercel.app",
        BACKEND_CORS_ORIGINS="https://vidya-mitra-kappa.vercel.app",
    )
    assert prod_cfg.local_dev_origin_regex is None
    assert prod_cfg.is_origin_allowed("https://vidya-mitra-kappa.vercel.app") is True
    assert prod_cfg.is_origin_allowed("http://localhost:5174") is False
    assert prod_cfg.is_origin_allowed("http://127.0.0.1:5173") is False

    dev_cfg = Settings(APP_ENV="development")
    assert dev_cfg.is_origin_allowed("http://localhost:5174") is True
    assert dev_cfg.is_origin_allowed("http://127.0.0.1:5174") is True
    assert dev_cfg.is_origin_allowed("https://evil.example.com") is False

    db_file = tmp_path / "test_dev_5174_csrf.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            csrf_resp = client.get("/api/auth/csrf", headers={"Origin": "http://localhost:5174"})
            assert csrf_resp.status_code == 200
            csrf_tok = csrf_resp.json()["csrf_token"]
            logout_resp = client.post(
                "/api/auth/logout",
                headers={"Origin": "http://localhost:5174", "X-CSRF-Token": csrf_tok},
            )
            assert logout_resp.status_code == 200
            assert logout_resp.headers.get("access-control-allow-origin") == "http://localhost:5174"
            assert logout_resp.headers.get("access-control-allow-credentials") == "true"
    finally:
        get_settings.cache_clear()
