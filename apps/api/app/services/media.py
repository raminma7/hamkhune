"""Checking uploaded files. The type comes from the bytes, never from the name or the browser's claim.

Images (JPEG, PNG, WebP) are decoded with Pillow, limited in pixel count (decompression bombs), and re-encoded, which
drops EXIF (including GPS location) and anything hidden after the image data. PDFs must look like PDFs and must not
contain active content (JavaScript, launch actions, embedded files); they are always served as downloads.
"""

import io
import re
import unicodedata
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.errors import ApiError

MAX_PIXELS = 40_000_000
IMAGE_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
PDF_ACTIVE = re.compile(
    rb"/(JavaScript|JS|Launch|EmbeddedFile|EmbeddedFiles|OpenAction|AA|RichMedia|XFA|SubmitForm|ImportData)(?![A-Za-z])"
)
# Direction overrides could disguise a name ("gpj.exe"); the zero-width non-joiner of Persian words is kept.
BIDI_CONTROLS = frozenset("\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\u061c")
PDF_HEX_NAME = re.compile(rb"/[A-Za-z]*#[0-9A-Fa-f]{2}")


@dataclass
class Checked:
    kind: str  # image | document
    mime: str
    data: bytes
    width: int | None = None
    height: int | None = None


def unsupported() -> ApiError:
    return ApiError(422, "unsupported_file", "This file type isn't accepted.", field="file")


def sniff(head: bytes) -> str | None:
    if head.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "WEBP"
    if head.startswith(b"%PDF-"):
        return "PDF"
    return None


def _image(data: bytes, fmt: str) -> Checked:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as probe:
                if probe.format != fmt:
                    raise unsupported()
                if probe.width * probe.height > MAX_PIXELS:
                    raise ApiError(422, "image_too_large", "The image has too many pixels.", field="file")
                probe.verify()
            with Image.open(io.BytesIO(data)) as im:
                im.load()
                im = ImageOps.exif_transpose(im)
                if fmt == "JPEG" and im.mode not in ("RGB", "L"):
                    im = im.convert("RGB")
                if fmt in ("PNG", "WEBP") and im.mode not in ("RGB", "RGBA", "L", "LA", "P"):
                    im = im.convert("RGBA")
                out = io.BytesIO()
                if fmt == "JPEG":
                    im.save(out, "JPEG", quality=90, optimize=True)
                elif fmt == "PNG":
                    im.save(out, "PNG", optimize=True)
                else:
                    im.save(out, "WEBP", quality=90)
                return Checked("image", IMAGE_TYPES[fmt], out.getvalue(), im.width, im.height)
    except ApiError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning, OSError, SyntaxError, ValueError):
        raise unsupported() from None


def _pdf(data: bytes) -> Checked:
    if b"%%EOF" not in data[-2048:]:
        raise unsupported()
    if PDF_ACTIVE.search(data) or PDF_HEX_NAME.search(data):
        raise ApiError(422, "unsafe_file", "This PDF contains active content and can't be accepted.", field="file")
    return Checked("document", "application/pdf", data)


def check(data: bytes) -> Checked:
    """Runs in a worker thread (CPU-bound)."""
    fmt = sniff(data[:16])
    if fmt is None:
        raise unsupported()
    if fmt == "PDF":
        return _pdf(data)
    return _image(data, fmt)


def clean_name(name: str | None) -> str:
    """A display-only version of the uploader's file name: no paths, control characters or direction overrides."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = "".join(ch for ch in unicodedata.normalize("NFC", base) if unicodedata.category(ch) != "Cc" and ch not in BIDI_CONTROLS)
    return base.strip()[:200]
