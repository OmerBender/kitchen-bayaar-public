"""Validation of hand-drawn signature images (PNG from an HTML canvas)."""

import base64
import io
import re

from PIL import Image, ImageChops, UnidentifiedImageError

from app.core import errors

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MIN_WIDTH, MAX_WIDTH = 150, 4000
MIN_HEIGHT, MAX_HEIGHT = 60, 2000
# Decompression-bomb guard: Pillow raises before allocating anything larger than this.
Image.MAX_IMAGE_PIXELS = MAX_WIDTH * MAX_HEIGHT
MIN_INK_PIXELS = 150  # absolute floor
MIN_INK_RATIO = 0.002  # 0.2 % of the canvas must carry ink
MIN_INK_SPAN_RATIO = 0.08  # the stroke must span at least 8 % of the canvas width
_DATA_URL = re.compile(r"^data:image/png;base64,(?P<b64>[A-Za-z0-9+/=\s]+)$")


def _invalid(message: str) -> errors.ApiError:
    return errors.unprocessable("invalid_signature", message)


def decode_signature_payload(payload: str, *, max_bytes: int) -> bytes:
    """Accept a `data:image/png;base64,...` URL or bare base64; return raw PNG bytes."""
    payload = payload.strip()
    m = _DATA_URL.match(payload)
    b64 = m.group("b64") if m else payload
    if len(b64) > max_bytes * 4 // 3 + 1024:
        raise _invalid("קובץ החתימה גדול מדי")
    try:
        raw = base64.b64decode("".join(b64.split()), validate=True)
    except (ValueError, TypeError):
        raise _invalid("קובץ החתימה אינו תקין") from None
    if len(raw) > max_bytes:
        raise _invalid("קובץ החתימה גדול מדי")
    return raw


def validate_signature_png(raw: bytes, *, max_bytes: int) -> bytes:
    """Validate and normalise a signature image. Returns re-encoded PNG bytes (metadata stripped)."""
    if len(raw) > max_bytes:
        raise _invalid("קובץ החתימה גדול מדי")
    if not raw.startswith(PNG_MAGIC):
        raise _invalid("החתימה חייבת להיות תמונת PNG")
    try:
        # Header only: dimensions are known before any pixel data is decoded.
        with Image.open(io.BytesIO(raw)) as probe:
            if probe.format != "PNG":
                raise _invalid("החתימה חייבת להיות תמונת PNG")
            w, h = probe.size
            if not (MIN_WIDTH <= w <= MAX_WIDTH and MIN_HEIGHT <= h <= MAX_HEIGHT):
                raise _invalid("מידות תמונת החתימה אינן תקינות")
            probe.verify()
        img = Image.open(io.BytesIO(raw))
        img.load()
    except Image.DecompressionBombError:
        raise _invalid("מידות תמונת החתימה אינן תקינות") from None
    except (UnidentifiedImageError, OSError, ValueError):
        raise _invalid("לא ניתן לקרוא את תמונת החתימה") from None

    ink = _ink_mask(img.convert("RGBA"))
    if ink["count"] < max(MIN_INK_PIXELS, int(w * h * MIN_INK_RATIO)):
        raise _invalid("החתימה ריקה, יש לחתום לפני האישור")
    if ink["span"] < w * MIN_INK_SPAN_RATIO:
        raise _invalid("החתימה קצרה מדי, יש לחתום באופן ברור")

    out = io.BytesIO()
    img.convert("RGBA").save(out, format="PNG", optimize=True)
    return out.getvalue()


def _ink_mask(img: Image.Image) -> dict:
    """Count 'ink' pixels: opaque enough and dark enough to be a pen stroke (vectorised in Pillow)."""
    opaque = img.getchannel("A").point(lambda v: 255 if v > 40 else 0)
    dark = img.convert("L").point(lambda v: 255 if v < 180 else 0)
    ink = ImageChops.multiply(opaque, dark)  # 255 only where both hold
    count = ink.histogram()[255]
    bbox = ink.getbbox()
    span = (bbox[2] - bbox[0]) if bbox else 0
    return {"count": count, "span": span}
