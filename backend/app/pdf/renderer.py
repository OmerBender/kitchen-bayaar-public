"""HTML -> PDF with headless Chromium (Playwright).

Chosen over WeasyPrint after a side-by-side test on the real delivery-note layout: Chromium's
bidi/RTL handling of mixed Hebrew, numbers and Latin inside tables was flawless, WeasyPrint
mangled the embedded Hebrew glyphs. Fonts (Heebo, OFL) are embedded as data URIs so the output
never depends on fonts installed on the host.

A fresh browser is launched per render (~1 s). The sync Playwright API is used from FastAPI's
sync endpoints (threadpool threads without an asyncio loop) and serialised with a lock.
"""

import base64
import threading
from functools import lru_cache
from pathlib import Path

FONT_DIR = Path(__file__).parent / "fonts"
_render_lock = threading.Lock()


@lru_cache
def font_face_css() -> str:
    faces = []
    for subset in ("hebrew", "latin"):
        for weight in (400, 700):
            data = base64.b64encode((FONT_DIR / f"heebo-{subset}-{weight}-normal.woff2").read_bytes()).decode()
            faces.append(
                "@font-face{font-family:'Heebo';font-style:normal;font-weight:%d;"
                "src:url(data:font/woff2;base64,%s) format('woff2');}" % (weight, data)
            )
    return "".join(faces)


LOCK_WAIT_SECONDS = 20
RENDER_TIMEOUT_MS = 15_000


class RendererBusy(Exception):
    """Could not obtain the renderer in time (another render is stuck or the server is swamped)."""


def render_pdf(html: str) -> bytes:
    from playwright.sync_api import sync_playwright

    if not _render_lock.acquire(timeout=LOCK_WAIT_SECONDS):
        raise RendererBusy()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(timeout=RENDER_TIMEOUT_MS)
            try:
                page = browser.new_page()
                page.set_default_timeout(RENDER_TIMEOUT_MS)
                page.set_content(html, wait_until="load")
                page.evaluate("document.fonts.ready")
                return page.pdf(
                    format="A4",
                    print_background=True,
                    margin={"top": "14mm", "bottom": "16mm", "left": "14mm", "right": "14mm"},
                    display_header_footer=False,
                )
            finally:
                browser.close()
    finally:
        _render_lock.release()
