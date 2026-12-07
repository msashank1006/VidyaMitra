from io import BytesIO
from pathlib import Path
from typing import Tuple
import uuid
from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_AVATAR_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_AVATAR_MIMES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
ALLOWED_PIL_FORMATS = {"JPEG", "PNG", "WEBP"}
MIN_DIMENSION = 32
MAX_DIMENSION = 6000
TARGET_SIZE = 512


class AvatarValidationError(ValueError):
    """Raised when an uploaded profile picture fails validation or security checks."""


def process_and_store_avatar(
    raw_bytes: bytes,
    filename: str,
    content_type: str,
    user_id: int,
    avatar_dir: Path,
    max_size_mb: int = 5,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    zoom: float = 1.0,
) -> Tuple[str, Path]:
    """
    Validate, decode, strip EXIF metadata, square-crop, resize to <= 512px,
    and re-encode as WebP using a server-controlled UUID filename.
    """
    if not raw_bytes:
        raise AvatarValidationError("Selected image file is empty.")

    max_bytes = max(1, max_size_mb) * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        raise AvatarValidationError(f"Profile picture exceeds the {max_size_mb} MB upload limit.")

    safe_name = Path(filename or "").name
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_AVATAR_EXTENSIONS:
        raise AvatarValidationError("Unsupported image type. Allowed formats: JPEG, PNG, and WebP.")

    mime_clean = (content_type or "").split(";")[0].strip().lower()
    if mime_clean and mime_clean not in ALLOWED_AVATAR_MIMES:
        raise AvatarValidationError("Unsupported image MIME type. Allowed formats: JPEG, PNG, and WebP.")

    # Explicitly reject SVG/XML text payloads even if renamed
    head_sample = raw_bytes[:512].lstrip().lower()
    if head_sample.startswith(b"<svg") or b"<script" in head_sample or head_sample.startswith(b"<?xml"):
        raise AvatarValidationError("SVG and markup files are not allowed for profile pictures.")

    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise AvatarValidationError("Invalid or corrupted image file.") from exc

    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            if (img.format or "").upper() not in ALLOWED_PIL_FORMATS:
                raise AvatarValidationError("Unsupported decoded image format. Use JPEG, PNG, or WebP.")

            width, height = img.size
            if width < MIN_DIMENSION or height < MIN_DIMENSION:
                raise AvatarValidationError(f"Image dimensions must be at least {MIN_DIMENSION}x{MIN_DIMENSION} pixels.")
            if width > MAX_DIMENSION or height > MAX_DIMENSION:
                raise AvatarValidationError(f"Image dimensions cannot exceed {MAX_DIMENSION}x{MAX_DIMENSION} pixels.")

            # Correct phone orientation, convert to RGBA/RGB stripping all EXIF/GPS metadata
            transposed = ImageOps.exif_transpose(img)
            mode = "RGBA" if transposed.mode in ("RGBA", "LA", "P") else "RGB"
            clean = transposed.convert(mode)

            w, h = clean.size
            clamped_zoom = max(1.0, min(float(zoom or 1.0), 3.0))
            base_side = min(w, h)
            crop_side = max(MIN_DIMENSION, int(round(base_side / clamped_zoom)))

            cx = w / 2.0 + max(-1.0, min(1.0, float(offset_x or 0.0))) * (w - crop_side) / 2.0
            cy = h / 2.0 + max(-1.0, min(1.0, float(offset_y or 0.0))) * (h - crop_side) / 2.0
            left = int(max(0, min(w - crop_side, round(cx - crop_side / 2.0))))
            top = int(max(0, min(h - crop_side, round(cy - crop_side / 2.0))))
            cropped = clean.crop((left, top, left + crop_side, top + crop_side))

            if cropped.width > TARGET_SIZE:
                cropped = cropped.resize((TARGET_SIZE, TARGET_SIZE), Image.Resampling.LANCZOS)

            # Re-encode cleanly into WebP with zero EXIF chunks
            out_buf = BytesIO()
            cropped.save(out_buf, format="WEBP", quality=88, method=4)
            encoded_bytes = out_buf.getvalue()
    except AvatarValidationError:
        raise
    except Exception as exc:
        raise AvatarValidationError("Unable to process uploaded image safely.") from exc

    avatar_dir.mkdir(parents=True, exist_ok=True)
    new_filename = f"avatar_{user_id}_{uuid.uuid4().hex}.webp"
    target_path = (avatar_dir / new_filename).resolve()
    if target_path.parent != avatar_dir.resolve():
        raise AvatarValidationError("Invalid storage path.")
    target_path.write_bytes(encoded_bytes)
    return new_filename, target_path


def delete_avatar_file(avatar_dir: Path, filename: str) -> None:
    """Safely remove a stored avatar file inside avatar_dir without path traversal."""
    if not filename:
        return
    safe_name = Path(filename).name
    if safe_name != filename:
        return
    target = (avatar_dir / safe_name).resolve()
    try:
        if target.parent == avatar_dir.resolve() and target.is_file():
            target.unlink()
    except OSError:
        pass
