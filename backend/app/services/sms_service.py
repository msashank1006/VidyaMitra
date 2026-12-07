from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import re
from typing import Dict, List, Literal, Optional
import httpx

from app.config import BACKEND_ROOT, Settings, get_settings
from app.services.security import AuthValidationError, normalize_mobile_e164

logger = logging.getLogger("vidyamitra.sms")

DEV_OUTBOX_FILE = BACKEND_ROOT / ".dev_otp_outbox.json"
MSG91_WIDGET_VERIFY_DEFAULT_URL = "https://control.msg91.com/api/v5/widget/verifyAccessToken"

DeliveryStatus = Literal[
    "accepted",
    "submitted",
    "delivered",
    "failed",
    "unknown",
]


@dataclass
class SMSDeliveryResult:
    """Structured result returned by an SMS provider adapter."""

    status: DeliveryStatus
    provider: str
    provider_message_id: str = ""
    error_message: str = ""


class SMSProviderError(Exception):
    """Raised when an SMS provider fails or rejects a request."""


class SMSGatewayConfigError(SMSProviderError):
    """Raised when MSG91 rejects requests due to AuthKey or IP Security configuration."""


class WidgetTokenRejectedError(SMSProviderError):
    """Raised when MSG91 rejects a widget verification access token as invalid or expired."""


class SMSProvider:
    """Provider-independent interface for OTP SMS delivery."""

    name: str = "base"

    def send_otp(
        self,
        mobile_e164: str,
        message: str,
        purpose: str,
        idempotency_key: str,
        otp: Optional[str] = None,
    ) -> SMSDeliveryResult:
        raise NotImplementedError


class FakeSMSProvider(SMSProvider):
    """Isolated in-memory SMS provider for automated pytest runs."""

    name = "fake"

    def __init__(self) -> None:
        self.sent_messages: List[Dict[str, str]] = []
        self.fail_next: bool = False

    def send_otp(
        self,
        mobile_e164: str,
        message: str,
        purpose: str,
        idempotency_key: str,
        otp: Optional[str] = None,
    ) -> SMSDeliveryResult:
        if self.fail_next:
            self.fail_next = False
            raise SMSProviderError("Simulated SMS provider failure.")
        record = {
            "mobile_e164": mobile_e164,
            "message": message,
            "purpose": purpose,
            "idempotency_key": idempotency_key,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self.sent_messages.append(record)
        return SMSDeliveryResult(
            status="accepted",
            provider=self.name,
            provider_message_id=f"fake-{len(self.sent_messages)}",
        )


def _prune_expired_records(
    records: List[Dict[str, str]],
    now: Optional[datetime] = None,
) -> List[Dict[str, str]]:
    current = now or datetime.now(timezone.utc)
    active: List[Dict[str, str]] = []
    for item in records:
        try:
            exp = datetime.fromisoformat(item["expires_at"])
            if current < exp:
                active.append(item)
        except (KeyError, ValueError):
            continue
    return active


def read_dev_outbox(
    settings: Optional[Settings] = None,
    outbox_path: Optional[Path] = None,
    now: Optional[datetime] = None,
) -> List[Dict[str, str]]:
    """Read non-expired dev OTP records strictly in local development mode."""
    cfg = settings or get_settings()
    if (
        cfg.APP_ENV.lower() != "development"
        or cfg.SMS_PROVIDER != "test_local"
        or not cfg.DEV_SMS_OUTBOX_ENABLED
    ):
        raise SMSProviderError("Development OTP outbox is disabled outside local development.")

    target = outbox_path or DEV_OUTBOX_FILE
    if not target.exists():
        return []

    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return []
    except (OSError, json.JSONDecodeError):
        return []

    active = _prune_expired_records(raw, now=now)
    if len(active) != len(raw):
        target.write_text(json.dumps(active, indent=2), encoding="utf-8")
    return active


class LocalTestSMSProvider(SMSProvider):
    """Development-only SMS provider; writes expiring test records to local gitignored outbox."""

    name = "test_local"

    def __init__(self, outbox_path: Optional[Path] = None) -> None:
        self._outbox_path = outbox_path or DEV_OUTBOX_FILE

    def send_otp(
        self,
        mobile_e164: str,
        message: str,
        purpose: str,
        idempotency_key: str,
        otp: Optional[str] = None,
    ) -> SMSDeliveryResult:
        cfg = get_settings()
        if (
            cfg.APP_ENV.lower() != "development"
            or cfg.SMS_PROVIDER != "test_local"
            or not cfg.DEV_SMS_OUTBOX_ENABLED
        ):
            raise SMSProviderError("Local test SMS provider is disabled.")

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(minutes=cfg.OTP_EXPIRE_MINUTES)

        existing: List[Dict[str, str]] = []
        if self._outbox_path.exists():
            try:
                loaded = json.loads(self._outbox_path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    existing = _prune_expired_records(loaded, now=now)
            except (OSError, json.JSONDecodeError):
                existing = []

        existing.append(
            {
                "mobile_e164": mobile_e164,
                "message": message,
                "purpose": purpose,
                "challenge_id": idempotency_key,
                "created_at": now.isoformat(),
                "expires_at": expires_at.isoformat(),
            }
        )
        if len(existing) > 25:
            existing = existing[-25:]

        self._outbox_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
        logger.info("Local test SMS recorded for purpose=%s (OTP not logged)", purpose)
        return SMSDeliveryResult(
            status="accepted",
            provider=self.name,
            provider_message_id=f"local-{idempotency_key[:12]}",
        )


def _is_placeholder_value(value: str) -> bool:
    cleaned = value.strip()
    if not cleaned:
        return True
    lowered = cleaned.lower()
    return lowered.startswith("your_") or "replace_with" in lowered


def is_valid_config_value(value: str) -> bool:
    """Return True when a credential or config value is non-empty and not a placeholder."""
    return not _is_placeholder_value(value)


class Msg91SMSProvider(SMSProvider):
    """Live SMS OTP delivery provider using the MSG91 v5 SendOTP API."""

    name = "msg91"

    def __init__(
        self,
        auth_key: str,
        template_id: str,
        sender_id: str = "",
        timeout_seconds: float = 5.0,
        otp_expiry_minutes: int = 5,
        api_url: str = "https://control.msg91.com/api/v5/otp",
        client: Optional[httpx.Client] = None,
    ) -> None:
        if _is_placeholder_value(auth_key) or _is_placeholder_value(template_id):
            raise SMSProviderError(
                "MSG91 credentials are not configured. Set MSG91_AUTH_KEY and MSG91_TEMPLATE_ID."
            )
        cleaned_url = api_url.strip()
        if not cleaned_url.startswith("https://"):
            raise SMSProviderError("MSG91_OTP_API_URL must use HTTPS.")

        self._auth_key = auth_key.strip()
        self._template_id = template_id.strip()
        self._sender_id = sender_id.strip()
        self._timeout_seconds = max(float(timeout_seconds), 1.0)
        self._otp_expiry_minutes = max(int(otp_expiry_minutes), 1)
        self._api_url = cleaned_url
        self._client = client

    @staticmethod
    def _resolve_otp(otp: Optional[str], message: str) -> str:
        if otp is not None:
            candidate = otp.strip()
            if candidate.isdigit() and 4 <= len(candidate) <= 9:
                return candidate
            raise SMSProviderError("OTP must be a 4 to 9 digit numeric code for MSG91.")

        match = re.search(r"\b(\d{6})\b", message)
        if not match:
            raise SMSProviderError("Unable to extract 6-digit OTP for MSG91 dispatch.")
        return match.group(1)

    @staticmethod
    def _format_mobile(mobile_e164: str) -> str:
        digits = mobile_e164.strip().lstrip("+")
        if not digits.isdigit() or not (8 <= len(digits) <= 15):
            raise SMSProviderError("Invalid recipient mobile number format for MSG91.")
        return digits

    def send_otp(
        self,
        mobile_e164: str,
        message: str,
        purpose: str,
        idempotency_key: str,
        otp: Optional[str] = None,
    ) -> SMSDeliveryResult:
        otp_code = self._resolve_otp(otp, message)
        mobile_digits = self._format_mobile(mobile_e164)

        params = {
            "template_id": self._template_id,
            "mobile": mobile_digits,
            "otp": otp_code,
            "otp_length": str(len(otp_code)),
            "otp_expiry": str(self._otp_expiry_minutes),
            "realTimeResponse": "1",
        }
        headers = {
            "authkey": self._auth_key,
            "content-type": "application/json",
            "accept": "application/json",
        }

        try:
            if self._client is not None:
                response = self._client.post(
                    self._api_url,
                    params=params,
                    headers=headers,
                    json={},
                )
            else:
                with httpx.Client(timeout=self._timeout_seconds) as client:
                    response = client.post(
                        self._api_url,
                        params=params,
                        headers=headers,
                        json={},
                    )
        except httpx.HTTPError as exc:
            logger.error(
                "MSG91 transport failure purpose=%s error=%s",
                purpose,
                type(exc).__name__,
            )
            raise SMSProviderError("Failed to reach MSG91 SMS gateway.") from exc

        try:
            data = response.json()
            if not isinstance(data, dict):
                data = {}
        except ValueError:
            data = {}

        if response.status_code >= 400:
            err_msg = str(data.get("message") or response.reason_phrase or "HTTP error")
            logger.error(
                "MSG91 HTTP error status=%s purpose=%s message=%s",
                response.status_code,
                purpose,
                err_msg,
            )
            raise SMSProviderError(f"MSG91 API returned HTTP {response.status_code}.")

        if str(data.get("type", "")).lower() != "success":
            err_msg = str(data.get("message") or "Unknown MSG91 rejection")
            logger.error("MSG91 API rejected OTP purpose=%s message=%s", purpose, err_msg)
            raise SMSProviderError("MSG91 rejected the OTP delivery request.")

        request_id = str(data.get("request_id") or data.get("message") or idempotency_key)
        logger.info("MSG91 OTP submitted purpose=%s request_id=%s", purpose, request_id)
        return SMSDeliveryResult(
            status="submitted",
            provider=self.name,
            provider_message_id=request_id,
        )


_local_test_provider = LocalTestSMSProvider()
_override_provider: Optional[SMSProvider] = None
_override_widget_verifier: Optional["Msg91WidgetVerifier"] = None


def _normalize_verified_mobile(raw_identifier: str) -> str:
    """Normalize MSG91 verified identifier (e.g. 919876543210 or +919876543210) to E.164."""
    cleaned = raw_identifier.strip()
    if not cleaned:
        raise WidgetTokenRejectedError("MSG91 verification response did not include a mobile number.")
    candidate = f"+{cleaned}" if cleaned.isdigit() and len(cleaned) > 10 else cleaned
    try:
        return normalize_mobile_e164(candidate)
    except AuthValidationError as exc:
        raise WidgetTokenRejectedError("MSG91 verified identifier is not a valid mobile number.") from exc


class Msg91WidgetVerifier:
    """Server-side verifier for MSG91 OTP Widget JWT access tokens."""

    def __init__(
        self,
        auth_key: str,
        verify_url: str = MSG91_WIDGET_VERIFY_DEFAULT_URL,
        timeout_seconds: float = 5.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        if _is_placeholder_value(auth_key):
            raise SMSProviderError(
                "MSG91_AUTH_KEY is not configured for OTP Widget verification."
            )
        cleaned_url = verify_url.strip() or MSG91_WIDGET_VERIFY_DEFAULT_URL
        if not cleaned_url.startswith("https://"):
            raise SMSProviderError("MSG91_WIDGET_VERIFY_URL must use HTTPS.")
        self._auth_key = auth_key.strip()
        self._verify_url = cleaned_url
        self._timeout_seconds = max(float(timeout_seconds), 1.0)
        self._client = client

    def verify_access_token(self, access_token: str) -> str:
        """Verify an OTP Widget access-token with MSG91 and return normalized E.164 mobile."""
        token = access_token.strip()
        if len(token) < 16:
            raise WidgetTokenRejectedError("Invalid MSG91 verification token.")

        headers = {
            "authkey": self._auth_key,
            "content-type": "application/json",
            "accept": "application/json",
        }
        payload = {"access-token": token}

        try:
            if self._client is not None:
                response = self._client.post(
                    self._verify_url,
                    headers=headers,
                    json=payload,
                )
            else:
                with httpx.Client(timeout=self._timeout_seconds) as client:
                    response = client.post(
                        self._verify_url,
                        headers=headers,
                        json=payload,
                    )
        except httpx.HTTPError as exc:
            logger.error("MSG91 widget verifyAccessToken transport failure (%s)", type(exc).__name__)
            raise SMSProviderError("Unable to reach MSG91 verification gateway.") from exc

        try:
            data = response.json()
            if not isinstance(data, dict):
                data = {}
        except ValueError:
            data = {}

        if response.status_code >= 500:
            logger.error("MSG91 widget verifyAccessToken server error status=%s", response.status_code)
            raise SMSProviderError(f"MSG91 verification gateway returned HTTP {response.status_code}.")

        err_msg = str(data.get("message") or response.reason_phrase or "")
        err_lower = err_msg.lower()
        msg_code = str(data.get("code") or "").strip()

        if "ipblocked" in err_lower or "ip blocked" in err_lower or response.status_code == 418:
            logger.error("MSG91 IPBlocked on verifyAccessToken (status=%s)", response.status_code)
            raise SMSGatewayConfigError(
                "MSG91 IPBlocked: Render's current outbound IP is not whitelisted in MSG91 AuthKey IP Security."
            )

        if (
            "authenticationfailure" in err_lower
            or "authentication failure" in err_lower
            or "invalid authkey" in err_lower
            or msg_code in ("401", "418")
            or response.status_code in (401, 403)
        ):
            logger.error("MSG91 AuthenticationFailure on verifyAccessToken (status=%s)", response.status_code)
            raise SMSGatewayConfigError(
                "MSG91 AuthenticationFailure: Server MSG91_AUTH_KEY is invalid, mismatched, or lacks OTP Widget permissions."
            )

        if response.status_code >= 400 or str(data.get("type", "")).lower() != "success":
            logger.warning("MSG91 widget token rejected status=%s reason=%s", response.status_code, err_msg or "Token rejected")
            raise WidgetTokenRejectedError("Invalid or expired verification token.")

        return _normalize_verified_mobile(str(data.get("message") or ""))


def set_sms_provider_override(provider: Optional[SMSProvider]) -> None:
    """Allow automated tests to inject an isolated FakeSMSProvider."""
    global _override_provider
    _override_provider = provider


def has_sms_provider_override() -> bool:
    """Return True when an automated test override SMS provider is active."""
    return _override_provider is not None


def set_widget_verifier_override(verifier: Optional[Msg91WidgetVerifier]) -> None:
    """Allow automated tests to inject an isolated Msg91WidgetVerifier."""
    global _override_widget_verifier
    _override_widget_verifier = verifier


def get_widget_verifier(settings: Optional[Settings] = None) -> Msg91WidgetVerifier:
    """Resolve the active MSG91 OTP Widget server-side token verifier."""
    if _override_widget_verifier is not None:
        return _override_widget_verifier
    cfg = settings or get_settings()
    return Msg91WidgetVerifier(
        auth_key=cfg.MSG91_AUTH_KEY,
        verify_url=cfg.MSG91_WIDGET_VERIFY_URL,
        timeout_seconds=cfg.SMS_TIMEOUT_SECONDS,
    )


def get_sms_provider(settings: Optional[Settings] = None) -> SMSProvider:
    """Resolve the active SMS provider while blocking test providers in production."""
    if _override_provider is not None:
        return _override_provider

    cfg = settings or get_settings()
    provider_name = cfg.SMS_PROVIDER.strip().lower()
    if cfg.APP_ENV.lower() == "production" and provider_name in ("test_local", "fake"):
        raise SMSProviderError("Test SMS providers are forbidden in production.")

    if provider_name == "test_local":
        return _local_test_provider

    if provider_name == "msg91":
        return Msg91SMSProvider(
            auth_key=cfg.MSG91_AUTH_KEY,
            template_id=cfg.MSG91_TEMPLATE_ID,
            sender_id=cfg.MSG91_SENDER_ID,
            timeout_seconds=cfg.SMS_TIMEOUT_SECONDS,
            otp_expiry_minutes=cfg.OTP_EXPIRE_MINUTES,
            api_url=cfg.MSG91_OTP_API_URL,
        )

    raise SMSProviderError(
        f"Unsupported SMS provider '{cfg.SMS_PROVIDER}'. Supported providers: test_local, msg91."
    )
