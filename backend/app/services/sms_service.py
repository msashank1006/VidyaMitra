from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
from typing import Dict, List, Literal, Optional

from app.config import BACKEND_ROOT, Settings, get_settings

logger = logging.getLogger("vidyamitra.sms")

DEV_OUTBOX_FILE = BACKEND_ROOT / ".dev_otp_outbox.json"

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


class SMSProvider:
    """Provider-independent interface for OTP SMS delivery."""

    name: str = "base"

    def send_otp(
        self,
        mobile_e164: str,
        message: str,
        purpose: str,
        idempotency_key: str,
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


_local_test_provider = LocalTestSMSProvider()
_override_provider: Optional[SMSProvider] = None


def set_sms_provider_override(provider: Optional[SMSProvider]) -> None:
    """Allow automated tests to inject an isolated FakeSMSProvider."""
    global _override_provider
    _override_provider = provider


def get_sms_provider(settings: Optional[Settings] = None) -> SMSProvider:
    """Resolve the active SMS provider while blocking test providers in production."""
    if _override_provider is not None:
        return _override_provider

    cfg = settings or get_settings()
    if cfg.APP_ENV.lower() == "production" and cfg.SMS_PROVIDER in ("test_local", "fake"):
        raise SMSProviderError("Test SMS providers are forbidden in production.")

    if cfg.SMS_PROVIDER == "test_local":
        return _local_test_provider

    raise SMSProviderError(
        f"Live SMS provider '{cfg.SMS_PROVIDER}' is not yet activated. Configure credentials after provider approval."
    )
