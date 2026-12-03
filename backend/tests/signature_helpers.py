"""Synthetic signature PNGs for tests (what an HTML canvas would upload)."""

import base64
import io
import math

from PIL import Image, ImageDraw


def drawn_signature(width: int = 600, height: int = 200, *, color=(20, 20, 60, 255)) -> bytes:
    """A wavy pen stroke across most of the canvas, transparent background (like a canvas export)."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pts = [(int(width * 0.08 + x), int(height / 2 + math.sin(x / 25) * height * 0.25)) for x in range(0, int(width * 0.84))]
    d.line(pts, fill=color, width=4)
    d.line([(int(width * 0.3), int(height * 0.7)), (int(width * 0.7), int(height * 0.75))], fill=color, width=3)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def blank_signature(width: int = 600, height: int = 200, *, white_bg: bool = False) -> bytes:
    bg = (255, 255, 255, 255) if white_bg else (0, 0, 0, 0)
    img = Image.new("RGBA", (width, height), bg)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def dot_signature(width: int = 600, height: int = 200) -> bytes:
    """A tiny accidental tap: a few dark pixels only."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse([(300, 100), (306, 106)], fill=(0, 0, 0, 255))
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def jpeg_bytes() -> bytes:
    img = Image.new("RGB", (600, 200), (255, 255, 255))
    ImageDraw.Draw(img).line([(50, 100), (550, 120)], fill=(0, 0, 0), width=4)
    out = io.BytesIO()
    img.save(out, format="JPEG")
    return out.getvalue()


def data_url(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode()
