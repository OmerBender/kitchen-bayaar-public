import base64

import pytest

from app.core.errors import ApiError
from app.services.signatures import decode_signature_payload, validate_signature_png
from tests.signature_helpers import blank_signature, data_url, dot_signature, drawn_signature, jpeg_bytes

MAX = 512 * 1024


def test_valid_signature_is_normalised_png():
    out = validate_signature_png(drawn_signature(), max_bytes=MAX)
    assert out.startswith(b"\x89PNG")


def test_decode_data_url_and_bare_base64():
    png = drawn_signature()
    assert decode_signature_payload(data_url(png), max_bytes=MAX) == png
    assert decode_signature_payload(base64.b64encode(png).decode(), max_bytes=MAX) == png


@pytest.mark.parametrize(
    "raw, expected_fragment",
    [
        (blank_signature(), "ריקה"),
        (blank_signature(white_bg=True), "ריקה"),
        (dot_signature(), "ריקה"),
        (jpeg_bytes(), "PNG"),
        (b"\x89PNG\r\n\x1a\n" + b"garbage" * 20, "לקרוא"),
        (drawn_signature(100, 40), "מידות"),
        (drawn_signature(5000, 200), "מידות"),
    ],
)
def test_invalid_signatures(raw, expected_fragment):
    with pytest.raises(ApiError) as exc:
        validate_signature_png(raw, max_bytes=MAX)
    assert exc.value.status_code == 422 and exc.value.code == "invalid_signature"
    assert expected_fragment in exc.value.message


def test_too_large_rejected():
    with pytest.raises(ApiError) as exc:
        validate_signature_png(drawn_signature(3000, 1500), max_bytes=20_000)
    assert "גדול" in exc.value.message
    with pytest.raises(ApiError):
        decode_signature_payload(data_url(drawn_signature(3000, 1500)), max_bytes=20_000)


def test_short_scribble_rejected():
    from PIL import Image, ImageDraw
    import io

    img = Image.new("RGBA", (600, 200), (0, 0, 0, 0))
    ImageDraw.Draw(img).rectangle([(290, 60), (310, 140)], fill=(0, 0, 0, 255))  # ink, but 20px wide
    out = io.BytesIO()
    img.save(out, format="PNG")
    with pytest.raises(ApiError) as exc:
        validate_signature_png(out.getvalue(), max_bytes=MAX)
    assert "קצרה" in exc.value.message


def test_invalid_base64():
    with pytest.raises(ApiError):
        decode_signature_payload("data:image/png;base64,@@@not-base64@@@", max_bytes=MAX)
