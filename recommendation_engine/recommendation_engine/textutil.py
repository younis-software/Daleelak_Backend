import re
from typing import Optional

_DIGIT_MAP = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹",
    "01234567890123456789",
)
_DIACRITICS = re.compile("[\u064b-\u065f\u0670\u0640]")
_SPACES = re.compile(r"[\s\u2009\u202f\u00a0\u200f\u200e]+")

UNKNOWN_MARKERS = {
    "غير معروف", "غير معروفه", "غير متوفر", "غير متاح",
    "unknown", "n/a", "na", "nan", "none", "null", "-", "--",
}


def normalize_digits(text: str) -> str:
    return text.translate(_DIGIT_MAP)


def collapse_spaces(text: str) -> str:
    return _SPACES.sub(" ", text).strip()


def strip_diacritics(text: str) -> str:
    return _DIACRITICS.sub("", text)


def clean_text(value) -> Optional[str]:
    if value is None:
        return None
    text = collapse_spaces(str(value))
    if not text or text.lower() in UNKNOWN_MARKERS:
        return None
    return text


def normalize_arabic(text: str) -> str:
    text = strip_diacritics(normalize_digits(text)).lower()
    for src, dst in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه"), ("ؤ", "و"), ("ئ", "ي")):
        text = text.replace(src, dst)
    return text


def is_number(text: str) -> bool:
    try:
        float(text)
        return True
    except (TypeError, ValueError):
        return False
