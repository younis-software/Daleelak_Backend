import pytest

from search_engine.keyword_engine import KeywordEngine
from search_engine.text_utils import index_terms


@pytest.fixture(scope="module")
def kw(df):
    return KeywordEngine(df)


def top(kw, df, query, n=3):
    scores, _m, _inf = kw.score(index_terms(query))
    order = scores.argsort()[::-1][:n]
    return [df.at[i, "الاسم بالعربي"] for i in order if scores[i] > 0]


def test_arabic_place_name(kw, df):
    assert top(kw, df, "المدرج الروماني", 1) == ["المدرج الروماني"]


def test_english_place_name(kw, df):
    assert top(kw, df, "Roman Theater", 1) == ["المدرج الروماني"]


def test_arabic_prefix_variants_find_same_place(kw, df):
    assert top(kw, df, "بالمدرج الرومانيه", 1) == top(kw, df, "مدرج روماني", 1)


def test_english_typo_is_tolerated(kw, df):
    assert top(kw, df, "citadle", 1) == ["قلعة عمان"]


def test_unknown_words_score_zero(kw):
    scores, matched, informative = kw.score(index_terms("xqzv plmn"))
    assert scores.max() == 0 and not informative


def test_common_words_are_not_informative(kw):
    scores, matched, informative = kw.score(["عمان"])
    assert not informative


def test_exact_name_hits(kw, df):
    hits = kw.name_hits(index_terms("قلعة عمان"))
    assert [df.at[i, "الاسم بالعربي"] for i in hits] == ["قلعة عمان"]


def test_description_is_not_indexed(df):
    plain = KeywordEngine(df)
    assert "معلم" not in plain._postings and "مميز" not in plain._postings
