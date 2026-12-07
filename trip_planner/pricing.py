import re
from dataclasses import dataclass
from typing import Optional

from .hours import _ARABIC_DIGITS, _DIACRITICS


def _clean(raw) -> str:
    if raw is None:
        return ""
    text = str(raw).translate(_ARABIC_DIGITS)
    text = _DIACRITICS.sub("", text)
    return re.sub(r"\s+", " ", text).strip()


def _is_unknown(text: str) -> bool:
    return text == "" or text == "غير معروف" or text.lower() == "unknown"


@dataclass(frozen=True)
class FeeInfo:
    status: str
    amount_jod: Optional[float] = None
    raw: Optional[str] = None

    def to_dict(self):
        return {"status": self.status, "amount_jod": self.amount_jod, "raw": self.raw}


@dataclass(frozen=True)
class SpendInfo:
    status: str
    amount_jod: Optional[float] = None
    qualifier: Optional[str] = None
    basis: Optional[str] = None
    raw: Optional[str] = None

    def to_dict(self):
        return {
            "status": self.status,
            "amount_jod": self.amount_jod,
            "qualifier": self.qualifier,
            "basis": self.basis,
            "raw": self.raw,
        }


_NUMBER = r"(\d+(?:\.\d+)?)"
_FEE_NUMERIC = re.compile(rf"^{_NUMBER} ?(?:دينار|دنانير|jd|jod)?$", re.IGNORECASE)
_SPEND_AMOUNT = re.compile(rf"{_NUMBER} ?(?:دينار|دنانير|jd|jod)", re.IGNORECASE)


def parse_entry_fee(raw) -> FeeInfo:
    text = _clean(raw)
    original = None if raw is None or str(raw).strip() == "" else str(raw).strip()
    if _is_unknown(text):
        return FeeInfo("unknown", None, original)
    if text == "مجاني":
        return FeeInfo("free", 0.0, original)
    if text.startswith("لا يوجد عادة") or text == "لا يوجد":
        return FeeInfo("usually_none", None, original)
    m = _FEE_NUMERIC.match(text)
    if m:
        return FeeInfo("known", float(m.group(1)), original)
    return FeeInfo("unparsed", None, original)


def parse_estimated_spend(raw) -> SpendInfo:
    text = _clean(raw)
    original = None if raw is None or str(raw).strip() == "" else str(raw).strip()
    if _is_unknown(text):
        return SpendInfo("unknown", raw=original)
    if text == "مجاني":
        return SpendInfo("free", 0.0, raw=original)
    m = _SPEND_AMOUNT.search(text)
    if m:
        qualifier = "from" if text.startswith("من ") else ("approx" if ("حوالي" in text or "تقريب" in text) else None)
        if "للدخول" in text and "إضافة" in text:
            basis = "entry_plus_extras"
        elif "للشخص" in text:
            basis = "per_person"
        else:
            basis = None
        return SpendInfo("estimated", float(m.group(1)), qualifier, basis, original)
    if "حسب" in text and not re.search(r"\d", text):
        return SpendInfo("variable", raw=original)
    return SpendInfo("unparsed", raw=original)
