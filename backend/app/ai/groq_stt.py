import asyncio
from dataclasses import dataclass, field
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid
import httpx

from app.ai.groq_client import AIProviderError
from app.config import Settings, get_settings

logger = logging.getLogger("vidyamitra.ai.stt")

GROQ_TRANSCRIPTIONS_URL = "https://api.groq.com/openai/v1/audio/transcriptions"

SUPPORTED_AUDIO_EXTENSIONS = {
    ".webm": "audio/webm",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".mpga": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
}

SUPPORTED_AUDIO_MIME_PREFIXES = (
    "audio/webm",
    "video/webm",
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "audio/mpeg",
    "audio/mp3",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/ogg",
    "application/ogg",
    "audio/flac",
    "audio/x-flac",
)

SUPPORTED_LANGUAGES = ("en", "hi", "ta", "te", "kn", "ml", "bn", "mr", "gu")


class AudioValidationError(ValueError):
    """Raised when uploaded audio fails format, magic-byte, or size validation."""


@dataclass
class TranscriptionResult:
    text: str
    language: str
    duration_seconds: float
    segments: List[Dict[str, Any]] = field(default_factory=list)
    model_used: str = ""
    provider: str = "groq_whisper"


def validate_audio_upload(
    filename: str,
    content_type: str,
    raw_bytes: bytes,
    max_size_mb: int = 15,
) -> str:
    """Validate audio extension, MIME type, non-empty payload, size limit, and basic magic bytes."""
    if not raw_bytes or len(raw_bytes) < 32:
        raise AudioValidationError("Audio recording is empty or too short to process.")

    max_bytes = max(1, max_size_mb) * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        raise AudioValidationError(f"Audio file exceeds the {max_size_mb} MB upload limit.")

    safe_name = Path(filename or "answer.webm").name
    ext = Path(safe_name).suffix.lower()
    if ext not in SUPPORTED_AUDIO_EXTENSIONS:
        raise AudioValidationError(
            "Unsupported audio format. Supported formats: webm, wav, mp3, m4a, ogg, flac."
        )

    mime_clean = (content_type or "").split(";")[0].strip().lower()
    if mime_clean and mime_clean not in SUPPORTED_AUDIO_MIME_PREFIXES:
        raise AudioValidationError(f"Unsupported audio MIME type: {mime_clean}.")

    # Basic container signature checks to prevent arbitrary non-audio file uploads
    header = raw_bytes[:16]
    if ext == ".wav" and not (header.startswith(b"RIFF") and b"WAVE" in header):
        raise AudioValidationError("Invalid WAV audio file header.")
    if ext == ".ogg" and not header.startswith(b"OggS"):
        raise AudioValidationError("Invalid OGG audio file header.")
    if ext == ".flac" and not header.startswith(b"fLaC"):
        raise AudioValidationError("Invalid FLAC audio file header.")
    if ext == ".webm" and not header.startswith(b"\x1a\x45\xdf\xa3"):
        raise AudioValidationError("Invalid WebM audio container header.")
    if ext in (".m4a", ".mp4") and b"ftyp" not in header:
        raise AudioValidationError("Invalid MP4/M4A audio container header.")

    return ext


class BaseSTTClient:
    async def transcribe(
        self,
        raw_bytes: bytes,
        filename: str,
        content_type: str,
        language: str = "en",
    ) -> TranscriptionResult:
        raise NotImplementedError


class GroqSTTClient(BaseSTTClient):
    """GroqCloud Whisper Speech-to-Text client using temporary file isolation and cleanup."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def transcribe(
        self,
        raw_bytes: bytes,
        filename: str,
        content_type: str,
        language: str = "en",
    ) -> TranscriptionResult:
        api_key = self.settings.GROQ_API_KEY.strip()
        if not api_key or "your_groq" in api_key.lower():
            raise AIProviderError(
                "GroqCloud API key is not configured. Set GROQ_API_KEY in backend/.env."
            )

        ext = validate_audio_upload(
            filename=filename,
            content_type=content_type,
            raw_bytes=raw_bytes,
            max_size_mb=self.settings.MAX_AUDIO_UPLOAD_SIZE_MB,
        )
        lang_code = language.strip().lower() if language else "en"
        if lang_code not in SUPPORTED_LANGUAGES:
            lang_code = "en"

        temp_dir = self.settings.resolved_temp_audio_dir
        temp_path = temp_dir / f"stt_{uuid.uuid4().hex}{ext}"
        try:
            temp_path.write_bytes(raw_bytes)
            model_id = self.settings.GROQ_STT_MODEL_ID.strip() or "whisper-large-v3-turbo"
            mime = SUPPORTED_AUDIO_EXTENSIONS.get(ext, "audio/webm")
            headers = {"Authorization": f"Bearer {api_key}"}
            max_attempts = max(self.settings.GROQ_MAX_RETRIES, 0) + 1
            last_error = "Speech transcription request failed."

            async with httpx.AsyncClient(timeout=self.settings.GROQ_STT_TIMEOUT_SECONDS) as client:
                for attempt in range(max_attempts):
                    try:
                        with temp_path.open("rb") as audio_fh:
                            files = {"file": (f"answer{ext}", audio_fh, mime)}
                            data = {
                                "model": model_id,
                                "language": lang_code,
                                "response_format": "verbose_json",
                                "temperature": "0",
                            }
                            resp = await client.post(
                                GROQ_TRANSCRIPTIONS_URL,
                                headers=headers,
                                data=data,
                                files=files,
                            )

                        if resp.status_code == 200:
                            payload = resp.json()
                            segments = [
                                {
                                    "start": float(seg.get("start", 0.0)),
                                    "end": float(seg.get("end", 0.0)),
                                    "text": str(seg.get("text", "")).strip(),
                                }
                                for seg in (payload.get("segments") or [])
                                if isinstance(seg, dict)
                            ]
                            duration = float(payload.get("duration") or 0.0)
                            if duration <= 0 and segments:
                                duration = max(float(s["end"]) for s in segments)
                            return TranscriptionResult(
                                text=str(payload.get("text") or "").strip(),
                                language=str(payload.get("language") or lang_code),
                                duration_seconds=round(max(duration, 0.0), 2),
                                segments=segments,
                                model_used=model_id,
                                provider="groq_whisper",
                            )
                        if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_attempts - 1:
                            await asyncio.sleep(0.5 * (2**attempt))
                            continue
                        if resp.status_code == 401:
                            raise AIProviderError("GroqCloud authentication failed for speech transcription.")
                        if resp.status_code == 429:
                            raise AIProviderError("GroqCloud transcription rate limit exceeded. Please retry shortly.")
                        raise AIProviderError(f"GroqCloud transcription returned status {resp.status_code}.")
                    except (httpx.TimeoutException, httpx.NetworkError) as exc:
                        last_error = "Transcription request timed out or encountered a network error."
                        if attempt < max_attempts - 1:
                            await asyncio.sleep(0.5 * (2**attempt))
                            continue
                        raise AIProviderError(last_error) from exc
                    except (KeyError, TypeError, ValueError) as exc:
                        raise AIProviderError("Unexpected transcription response format from GroqCloud.") from exc

            raise AIProviderError(last_error)
        finally:
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                logger.warning("Failed to delete temporary audio file %s", temp_path.name)


_stt_override: Optional[BaseSTTClient] = None


def set_stt_client_override(client: Optional[BaseSTTClient]) -> None:
    """Inject a mocked STT client during automated tests."""
    global _stt_override
    _stt_override = client


def get_stt_client(settings: Optional[Settings] = None) -> BaseSTTClient:
    if _stt_override is not None:
        return _stt_override
    return GroqSTTClient(settings or get_settings())
