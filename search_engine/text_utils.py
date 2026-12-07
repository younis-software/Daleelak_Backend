import re

_CHAR_VARIANTS = str.maketrans({
    "گ": "ك", "ک": "ك", "ڤ": "ف", "پ": "ب", "چ": "ج", "ی": "ي", "ٱ": "ا",
    **{chr(0x0660 + i): str(i) for i in range(10)},
    **{chr(0x06F0 + i): str(i) for i in range(10)},
})


def normalize_ar(text):
    text = text.strip().lower().translate(_CHAR_VARIANTS)
    text = re.sub(r"([\u0621-\u064A])\1{2,}", r"\1", text)
    text = re.sub(r"[إأآا]", "ا", text)
    text = re.sub(r"ى", "ي", text)
    text = re.sub(r"ؤ", "و", text)
    text = re.sub(r"ئ", "ي", text)
    text = re.sub(r"ة", "ه", text)
    text = re.sub(r"[ًٌٍَُِّْـ]", "", text)
    return text


def strip_prefixes(word):
    for p in ("وبال", "وب", "بال", "كال", "فال", "وال", "لل", "ال", "و", "ف", "ب", "ك", "ل"):
        if word.startswith(p) and len(word) - len(p) >= 3:
            return word[len(p):]
    return word


def core_text(text):
    return " ".join(strip_prefixes(w) for w in text.split())


def contains_phrase(haystack, phrase):
    return bool(phrase) and re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", haystack) is not None


_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_LATIN_TERM_RE = re.compile(r"^[a-z][a-z ]*$")
_WORD_RE = re.compile(r"[\w']+")


def is_arabic(text):
    return len(_ARABIC_RE.findall(text or "")) >= len(_LATIN_RE.findall(text or "")) and bool(_ARABIC_RE.search(text or ""))


def detect_lang(text):
    return "ar" if is_arabic(text) else "en"


def tokens(text):
    return _WORD_RE.findall(normalize_ar(text or ""))


def light_stem_en(token):
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith("es") and token[-3] in "sxz":
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def index_terms(text):
    out = []
    for tok in tokens(text):
        if tok.isascii():
            out.append(light_stem_en(tok))
        else:
            out.append(strip_prefixes(tok))
    return out


def term_in(norm_text, term):
    nt = normalize_ar(term)
    if _LATIN_TERM_RE.match(nt):
        return re.search(r"\b" + re.escape(nt) + r"(?:s|es)?\b", norm_text) is not None
    return nt in norm_text
