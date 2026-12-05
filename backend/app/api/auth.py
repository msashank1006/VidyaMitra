import logging
from typing import Any, Dict
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.api.dependencies import (
    ACCESS_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    get_client_ip,
    get_current_user,
    require_csrf,
)
from app.config import Settings, get_settings
from app.database.auth_repository import (
    AuthConflictError,
    OTPVerificationError,
    PasswordResetError,
    RateLimitExceededError,
    SessionSecurityError,
    check_and_increment_rate_limit,
    clear_rate_limit,
    consume_reset_token_and_update_password,
    create_auth_session,
    create_or_update_pending_user,
    create_otp_challenge,
    get_otp_challenge_by_id,
    revoke_session_by_id,
    rotate_auth_session,
    update_otp_delivery_status,
    update_user_password_hash,
    verify_and_consume_otp,
)
from app.database.repository import get_user_by_email, get_user_by_id
from app.schemas.auth import (
    AuthSessionResponse,
    CsrfResponse,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    RegisterResponse,
    ResetPasswordRequest,
    SendOTPRequest,
    SendOTPResponse,
    UserPublic,
    VerifyOTPRequest,
    VerifyOTPResponse,
)
from app.services.security import (
    AuthValidationError,
    TokenValidationError,
    create_access_token,
    decode_access_token,
    generate_csrf_token,
    hash_password,
    hash_password_async,
    mask_mobile_number,
    normalize_and_validate_email,
    normalize_mobile_e164,
    validate_password_policy,
    verify_password_async,
)
from app.services.sms_service import SMSProviderError, get_sms_provider

logger = logging.getLogger("vidyamitra.auth")
router = APIRouter(prefix="/auth", tags=["Authentication"])

# Pre-computed Argon2id hash for constant-time dummy verification on unknown emails
_DUMMY_PASSWORD_HASH = hash_password("VidyaMitra!Dummy#Timing2026")


def _to_public_user(user: Dict[str, Any]) -> UserPublic:
    return UserPublic(
        id=int(user["id"]),
        full_name=user["full_name"],
        email=user["email"],
        mobile_masked=mask_mobile_number(user["mobile_number"]),
        is_mobile_verified=bool(user["is_mobile_verified"]),
        account_status=user["account_status"],
    )


def _set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
    settings: Settings,
) -> None:
    domain = settings.COOKIE_DOMAIN or None
    samesite = settings.COOKIE_SAMESITE.lower()

    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=samesite,
        path="/api",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        domain=domain,
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=samesite,
        path="/api/auth",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        domain=domain,
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=settings.COOKIE_SECURE,
        samesite=samesite,
        path="/",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        domain=domain,
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    domain = settings.COOKIE_DOMAIN or None
    response.delete_cookie(key=ACCESS_COOKIE_NAME, path="/api", domain=domain)
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/api/auth", domain=domain)


@router.get("/csrf", response_model=CsrfResponse, summary="Issue CSRF Token")
def get_csrf_token(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> CsrfResponse:
    """Issue or return a CSRF cookie token for browser state-changing requests."""
    token = request.cookies.get(CSRF_COOKIE_NAME) or generate_csrf_token()
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=token,
        httponly=False,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE.lower(),
        path="/",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        domain=settings.COOKIE_DOMAIN or None,
    )
    return CsrfResponse(csrf_token=token)


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register Student Account",
)
async def register(
    payload: RegisterRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> RegisterResponse:
    """Register a pending student account and send a mobile verification OTP."""
    client_ip = get_client_ip(request, settings)
    try:
        check_and_increment_rate_limit(
            f"register:ip:{client_ip}",
            max_attempts=10,
            window_seconds=900,
        )
        full_name = payload.full_name.strip()
        if len(full_name) < 2:
            raise AuthValidationError("Full name must be at least 2 characters.")
        norm_email = normalize_and_validate_email(payload.email)
        mobile_e164 = normalize_mobile_e164(payload.mobile_number)
        validate_password_policy(payload.password)
    except RateLimitExceededError as exc:
        logger.warning("Registration rate limit exceeded for ip=%s", client_ip)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    except AuthValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    password_hash = await hash_password_async(payload.password)

    try:
        user_id = create_or_update_pending_user(
            full_name=full_name,
            email=norm_email,
            mobile_e164=mobile_e164,
            password_hash=password_hash,
            pending_ttl_hours=settings.PENDING_REGISTRATION_TTL_HOURS,
        )
        challenge_id, raw_otp, expires_in, cooldown = create_otp_challenge(
            user_id=user_id,
            mobile_e164=mobile_e164,
            purpose="registration",
            otp_secret=settings.OTP_HMAC_SECRET,
            expire_minutes=settings.OTP_EXPIRE_MINUTES,
            max_attempts=settings.OTP_MAX_ATTEMPTS,
            cooldown_seconds=settings.OTP_RESEND_COOLDOWN_SECONDS,
            resend_limit_15m=settings.OTP_RESEND_LIMIT_15M,
            is_resend=False,
        )
    except AuthConflictError as exc:
        logger.info("Registration conflict for email/mobile")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc

    # External SMS dispatch happens outside any SQLite write transaction
    try:
        provider = get_sms_provider(settings)
        delivery = provider.send_otp(
            mobile_e164=mobile_e164,
            message=f"Your VidyaMitra verification code is {raw_otp}. Valid for {settings.OTP_EXPIRE_MINUTES} minutes.",
            purpose="registration",
            idempotency_key=challenge_id,
        )
        update_otp_delivery_status(challenge_id, delivery.status)
    except SMSProviderError as exc:
        update_otp_delivery_status(challenge_id, "failed")
        logger.error("SMS provider failed during registration for challenge=%s", challenge_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to send verification SMS right now. Please try again shortly.",
        ) from exc

    logger.info("Pending registration created user_id=%s challenge=%s", user_id, challenge_id)
    return RegisterResponse(
        message="Registration created. Please verify your mobile number with the OTP sent.",
        challenge_id=challenge_id,
        expires_in_seconds=expires_in,
        resend_cooldown_seconds=cooldown,
        masked_mobile=mask_mobile_number(mobile_e164),
    )


@router.post("/send-otp", response_model=SendOTPResponse, summary="Resend Verification OTP")
def send_otp(
    payload: SendOTPRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> SendOTPResponse:
    """Resend an OTP for registration or password reset respecting cooldown and limits."""
    client_ip = get_client_ip(request, settings)
    try:
        check_and_increment_rate_limit(
            f"otp_send:ip:{client_ip}",
            max_attempts=settings.AUTH_OTP_SEND_MAX_PER_HOUR,
            window_seconds=3600,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc

    user = None
    if payload.challenge_id:
        existing = get_otp_challenge_by_id(payload.challenge_id)
        if existing and existing["purpose"] == payload.purpose and existing["user_id"]:
            user = get_user_by_id(int(existing["user_id"]))
    elif payload.email:
        try:
            norm_email = normalize_and_validate_email(payload.email)
            user = get_user_by_email(norm_email)
        except AuthValidationError:
            user = None

    if user is None:
        return SendOTPResponse(
            message="If an eligible account exists, a verification code has been dispatched.",
            challenge_id=None,
            expires_in_seconds=settings.OTP_EXPIRE_MINUTES * 60,
            resend_cooldown_seconds=settings.OTP_RESEND_COOLDOWN_SECONDS,
        )

    if payload.purpose == "registration" and user["account_status"] != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This account is not eligible for registration OTP.",
        )
    if payload.purpose == "password_reset" and (
        user["account_status"] != "active" or user["is_mobile_verified"] != 1
    ):
        return SendOTPResponse(
            message="If an eligible account exists, a verification code has been dispatched.",
            challenge_id=None,
            expires_in_seconds=settings.OTP_EXPIRE_MINUTES * 60,
            resend_cooldown_seconds=settings.OTP_RESEND_COOLDOWN_SECONDS,
        )

    try:
        challenge_id, raw_otp, expires_in, cooldown = create_otp_challenge(
            user_id=int(user["id"]),
            mobile_e164=user["mobile_number"],
            purpose=payload.purpose,
            otp_secret=settings.OTP_HMAC_SECRET,
            expire_minutes=settings.OTP_EXPIRE_MINUTES,
            max_attempts=settings.OTP_MAX_ATTEMPTS,
            cooldown_seconds=settings.OTP_RESEND_COOLDOWN_SECONDS,
            resend_limit_15m=settings.OTP_RESEND_LIMIT_15M,
            is_resend=True,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc

    try:
        provider = get_sms_provider(settings)
        delivery = provider.send_otp(
            mobile_e164=user["mobile_number"],
            message=f"Your VidyaMitra verification code is {raw_otp}. Valid for {settings.OTP_EXPIRE_MINUTES} minutes.",
            purpose=payload.purpose,
            idempotency_key=challenge_id,
        )
        update_otp_delivery_status(challenge_id, delivery.status)
    except SMSProviderError as exc:
        update_otp_delivery_status(challenge_id, "failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to send verification SMS right now.",
        ) from exc

    return SendOTPResponse(
        message="A new verification code has been dispatched.",
        challenge_id=challenge_id,
        expires_in_seconds=expires_in,
        resend_cooldown_seconds=cooldown,
    )


@router.post("/verify-otp", response_model=VerifyOTPResponse, summary="Verify Mobile OTP")
def verify_otp(
    payload: VerifyOTPRequest,
    settings: Settings = Depends(get_settings),
) -> VerifyOTPResponse:
    """Verify a 6-digit OTP for registration activation or password recovery."""
    try:
        result = verify_and_consume_otp(
            challenge_id=payload.challenge_id,
            purpose=payload.purpose,
            otp_code=payload.otp,
            otp_secret=settings.OTP_HMAC_SECRET,
            reset_token_expire_minutes=settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES,
        )
    except OTPVerificationError as exc:
        logger.warning("OTP verification failed for challenge=%s", payload.challenge_id)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if payload.purpose == "registration":
        logger.info("Registration OTP verified for user_id=%s", result["user_id"])
        return VerifyOTPResponse(
            message="Mobile number verified. Your account is now active.",
            verified=True,
            purpose="registration",
        )

    logger.info("Password reset OTP verified for user_id=%s", result["user_id"])
    return VerifyOTPResponse(
        message="OTP verified. You may now set a new password.",
        verified=True,
        purpose="password_reset",
        reset_token=result.get("reset_token"),
        reset_expires_in_seconds=result.get("reset_expires_in_seconds"),
    )


@router.post("/login", response_model=AuthSessionResponse, summary="Login with Email & Password")
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    """Authenticate an active, mobile-verified student and issue HttpOnly cookies."""
    client_ip = get_client_ip(request, settings)
    try:
        norm_email = normalize_and_validate_email(payload.email)
    except AuthValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    try:
        check_and_increment_rate_limit(
            f"login:ip:{client_ip}",
            max_attempts=settings.AUTH_LOGIN_MAX_ATTEMPTS * 3,
            window_seconds=settings.AUTH_LOGIN_WINDOW_SECONDS,
        )
        check_and_increment_rate_limit(
            f"login:email:{norm_email}",
            max_attempts=settings.AUTH_LOGIN_MAX_ATTEMPTS,
            window_seconds=settings.AUTH_LOGIN_WINDOW_SECONDS,
        )
    except RateLimitExceededError as exc:
        logger.warning("Login rate limit exceeded for ip=%s", client_ip)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc

    user = get_user_by_email(norm_email)
    if user is None:
        # Constant-time mitigation against account enumeration
        await verify_password_async(_DUMMY_PASSWORD_HASH, payload.password)
        logger.info("Login failed (unknown email) ip=%s", client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    is_valid, needs_rehash = await verify_password_async(
        user["password_hash"], payload.password
    )
    if not is_valid:
        logger.info("Login failed (bad password) user_id=%s ip=%s", user["id"], client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if user["account_status"] == "pending" or user["is_mobile_verified"] != 1:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Mobile verification is required before signing in.",
        )
    if user["account_status"] != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is currently unavailable.",
        )

    if needs_rehash:
        new_hash = await hash_password_async(payload.password)
        update_user_password_hash(int(user["id"]), new_hash)

    clear_rate_limit(f"login:email:{norm_email}")
    session_id, raw_refresh = create_auth_session(
        user_id=int(user["id"]),
        refresh_expire_days=settings.REFRESH_TOKEN_EXPIRE_DAYS,
    )
    access_token = create_access_token(
        user_id=int(user["id"]),
        session_id=session_id,
        settings=settings,
    )
    csrf_token = request.cookies.get(CSRF_COOKIE_NAME) or generate_csrf_token()
    _set_auth_cookies(response, access_token, raw_refresh, csrf_token, settings)

    logger.info("Login succeeded user_id=%s", user["id"])
    return AuthSessionResponse(message="Login successful.", user=_to_public_user(user))


@router.post("/refresh", response_model=AuthSessionResponse, summary="Rotate Refresh Session")
def refresh_session(
    request: Request,
    response: Response,
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    """Rotate refresh token and issue a fresh short-lived access token."""
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh session missing.",
        )

    try:
        user_id, new_session_id, new_refresh = rotate_auth_session(
            raw_refresh_token=raw_refresh,
            refresh_expire_days=settings.REFRESH_TOKEN_EXPIRE_DAYS,
        )
    except SessionSecurityError as exc:
        _clear_auth_cookies(response, settings)
        logger.warning("Refresh failed/revoked: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    user = get_user_by_id(user_id)
    if user is None:
        _clear_auth_cookies(response, settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found.",
        )

    access_token = create_access_token(user_id=user_id, session_id=new_session_id, settings=settings)
    csrf_token = request.cookies.get(CSRF_COOKIE_NAME) or generate_csrf_token()
    _set_auth_cookies(response, access_token, new_refresh, csrf_token, settings)
    return AuthSessionResponse(message="Session refreshed.", user=_to_public_user(user))


@router.post("/logout", response_model=MessageResponse, summary="Logout & Revoke Session")
def logout(
    request: Request,
    response: Response,
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    """Revoke the current session in SQLite and clear authentication cookies."""
    access_cookie = request.cookies.get(ACCESS_COOKIE_NAME)
    if access_cookie:
        try:
            payload = decode_access_token(access_cookie, settings)
            revoke_session_by_id(str(payload["sid"]), reason="logout")
            logger.info("Session revoked on logout user_id=%s", payload.get("sub"))
        except TokenValidationError:
            pass

    _clear_auth_cookies(response, settings)
    return MessageResponse(message="Logged out successfully.")


@router.post(
    "/forgot-password",
    response_model=ForgotPasswordResponse,
    summary="Request Password Recovery OTP",
)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> ForgotPasswordResponse:
    """Send a password recovery OTP to the registered mobile without revealing account existence."""
    client_ip = get_client_ip(request, settings)
    try:
        check_and_increment_rate_limit(
            f"forgot:ip:{client_ip}",
            max_attempts=8,
            window_seconds=900,
        )
        norm_email = normalize_and_validate_email(payload.email)
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    except AuthValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    generic_response = ForgotPasswordResponse(
        message="If an eligible account exists for this email, a recovery OTP has been sent to its registered mobile number.",
        challenge_id=None,
        expires_in_seconds=settings.OTP_EXPIRE_MINUTES * 60,
        resend_cooldown_seconds=settings.OTP_RESEND_COOLDOWN_SECONDS,
    )

    user = get_user_by_email(norm_email)
    if (
        user is None
        or user["account_status"] != "active"
        or user["is_mobile_verified"] != 1
    ):
        return generic_response

    try:
        challenge_id, raw_otp, expires_in, cooldown = create_otp_challenge(
            user_id=int(user["id"]),
            mobile_e164=user["mobile_number"],
            purpose="password_reset",
            otp_secret=settings.OTP_HMAC_SECRET,
            expire_minutes=settings.OTP_EXPIRE_MINUTES,
            max_attempts=settings.OTP_MAX_ATTEMPTS,
            cooldown_seconds=settings.OTP_RESEND_COOLDOWN_SECONDS,
            resend_limit_15m=settings.OTP_RESEND_LIMIT_15M,
            is_resend=False,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc

    try:
        provider = get_sms_provider(settings)
        delivery = provider.send_otp(
            mobile_e164=user["mobile_number"],
            message=f"Your VidyaMitra password reset code is {raw_otp}. Valid for {settings.OTP_EXPIRE_MINUTES} minutes.",
            purpose="password_reset",
            idempotency_key=challenge_id,
        )
        update_otp_delivery_status(challenge_id, delivery.status)
    except SMSProviderError as exc:
        update_otp_delivery_status(challenge_id, "failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to send recovery SMS right now.",
        ) from exc

    return ForgotPasswordResponse(
        message=generic_response.message,
        challenge_id=challenge_id,
        expires_in_seconds=expires_in,
        resend_cooldown_seconds=cooldown,
    )


@router.post("/reset-password", response_model=MessageResponse, summary="Reset Password")
async def reset_password(
    payload: ResetPasswordRequest,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    """Consume single-use reset authorization, update password, and revoke all sessions."""
    try:
        validate_password_policy(payload.new_password)
    except AuthValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    new_hash = await hash_password_async(payload.new_password)
    try:
        user_id = consume_reset_token_and_update_password(
            raw_reset_token=payload.reset_token,
            new_password_hash=new_hash,
        )
    except PasswordResetError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    _clear_auth_cookies(response, settings)
    logger.info("Password reset completed and all sessions revoked user_id=%s", user_id)
    return MessageResponse(
        message="Password reset successful. Please sign in with your new password."
    )


@router.get("/me", response_model=UserPublic, summary="Current Authenticated User")
def read_current_user(current_user: Dict[str, Any] = Depends(get_current_user)) -> UserPublic:
    """Return the authenticated student's safe profile summary."""
    return _to_public_user(current_user)
