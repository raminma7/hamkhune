"""Text normalization for search, in Persian and English.

People type Persian with Arabic keyboards (ي، ك), with or without the zero-width non-joiner (می‌خواهم, میخواهم,
می خواهم), with diacritics, with Persian, Arabic or Latin digits. Indexed text and queries go through the same
`normalize()` so that all of these meet. Business and event names are never changed for display: only the search
copy is normalized.
"""

import re
import unicodedata

ZWNJ = "‌"

# Arabic letter forms → the Persian ones; hamza carriers and alef variants → plain letters.
_LETTERS = str.maketrans(
    {
        "ي": "ی",
        "ى": "ی",
        "ئ": "ی",
        "ك": "ک",
        "ة": "ه",
        "ۀ": "ه",
        "أ": "ا",
        "إ": "ا",
        "ٱ": "ا",
        "آ": "ا",
        "ؤ": "و",
        "ء": "",
    }
)
# Persian (۰–۹) and Arabic-Indic (٠–٩) digits → 0–9.
_DIGITS = str.maketrans({**{chr(0x06F0 + i): str(i) for i in range(10)}, **{chr(0x0660 + i): str(i) for i in range(10)}})
# Harakat, superscript alef, tatweel; bidi and other invisible format controls (but not ZWNJ, handled below).
_DROP = re.compile("[ً-ٰٟـ​‍-‏‪-‮⁦-⁩﻿]")
_PUNCT = re.compile(r"[^\w‌]+")
_SPACE = re.compile(r"\s+")


def _base(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "")
    # NFKC turns the Arabic presentation forms into letters; then fold Arabic variants into Persian.
    t = t.translate(_LETTERS).translate(_DIGITS)
    t = _DROP.sub("", t)
    t = t.lower()
    # Latin accents (é → e) are removed, Persian letters are left alone.
    t = "".join(c for c in unicodedata.normalize("NFKD", t) if not (unicodedata.combining(c) and ord(c) < 0x0600))
    t = _PUNCT.sub(" ", t.replace("_", " "))
    return t


def normalize(text: str) -> str:
    """The search form of `text`: one space between words, ZWNJ treated as a space."""
    return _SPACE.sub(" ", _base(text).replace(ZWNJ, " ")).strip()


def joined(text: str) -> str:
    """The same as `normalize`, but with ZWNJ removed, so "می‌خواهم" also matches "میخواهم"."""
    return _SPACE.sub(" ", _base(text).replace(ZWNJ, "")).strip()


def variants(*texts: str | None) -> str:
    """Everything an indexed item should be found by: each text in its spaced and joined forms, once each."""
    out: list[str] = []
    for t in texts:
        if not t:
            continue
        for v in (normalize(t), joined(t)):
            if v and v not in out:
                out.append(v)
    return " ".join(out)
