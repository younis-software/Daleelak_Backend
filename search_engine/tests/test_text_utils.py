import os
import pytest

from search_engine import text_utils as T
from .legacy_harness import LegacyModules, legacy_dir


def test_normalize_ar_basics():
    assert T.normalize_ar("أحمد") == "احمد"
    assert T.normalize_ar("مدرسة") == "مدرسه"
    assert T.normalize_ar("١٢٣") == "123"
    assert T.normalize_ar("هاااادي") == "هادي"
    assert T.normalize_ar("Café") == "café"


def test_strip_prefixes_and_core():
    assert T.strip_prefixes("المتحف") == "متحف"
    assert T.strip_prefixes("بالمطعم") == "مطعم"
    assert T.strip_prefixes("وال") == "وال"
    assert T.core_text("المطاعم الاردنيه") == "مطاعم اردنيه"


def test_contains_phrase_is_whole_word():
    assert T.contains_phrase(T.core_text("متحف الاردن"), "اردن")
    assert not T.contains_phrase("بلديه عمان", "بلد")


def test_language_detection():
    assert T.detect_lang("بدي مطعم") == "ar"
    assert T.detect_lang("good restaurants") == "en"
    assert T.detect_lang("مطاعم cafe") == "ar"


def test_english_light_stemming():
    assert T.index_terms("cafes parks museums") == ["cafe", "park", "museum"]
    assert T.index_terms("glass") == ["glass"]


def test_term_in_whole_word_for_english():
    assert T.term_in(T.normalize_ar("my network"), "work") is False
    assert T.term_in(T.normalize_ar("i work late"), "work") is True
    assert T.term_in(T.normalize_ar("كتابه"), "كتاب") is True


@pytest.mark.skipif(legacy_dir() is None, reason="legacy project files not available")
def test_parity_with_smart_features():
    L = LegacyModules(legacy_dir())
    try:
        samples = ["أحمد", "مدرسة", "المطاعم الأردنية", "هاااادي", "بالمتحف", "كورة", "١٢٣", "Abdoun", "  وسط البلد ",
                   "گاليري", "الجامعة الاردنية", "شارع الرينبو", "ئؤى"]
        for s in samples:
            assert T.normalize_ar(s) == L.smart_features.normalize_ar(s), s
            assert T.core_text(T.normalize_ar(s)) == L.smart_features.core_text(L.smart_features.normalize_ar(s)), s
        for w in ["المتحف", "بالمطعم", "وال", "للمدرسة", "كافيه"]:
            assert T.strip_prefixes(w) == L.smart_features.strip_prefixes(w)
        assert T.contains_phrase("متحف الاردن", "اردن") == L.smart_features.contains_phrase("متحف الاردن", "اردن")
    finally:
        L.close()
