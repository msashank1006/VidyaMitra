"""Local developer utility to read non-expired test OTPs when SMS_PROVIDER=test_local."""

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.services.sms_service import SMSProviderError, read_dev_outbox  # noqa: E402


def main() -> None:
    settings = get_settings()
    try:
        records = read_dev_outbox(settings=settings)
    except SMSProviderError as exc:
        print(f"[BLOCKED] {exc}")
        sys.exit(1)

    if not records:
        print("No active (unexpired) test OTP messages in local dev outbox.")
        return

    latest = records[-1]
    print("=== VidyaMitra Local Dev OTP Outbox (Latest) ===")
    print(f"Purpose    : {latest['purpose']}")
    print(f"Mobile     : {latest['mobile_e164']}")
    print(f"Message    : {latest['message']}")
    print(f"Expires At : {latest['expires_at']}")


if __name__ == "__main__":
    main()
