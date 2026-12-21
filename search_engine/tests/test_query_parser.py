import pytest


@pytest.fixture(scope="module")
def parse(engine):
    return engine.parser.parse


def test_arabic_category_and_negation(parse):
    p = parse("بدي اماكن اثرية بدون متاحف")
    assert p.explicit_categories == ["اماكن أثرية"]
    assert p.excluded_categories == ["متاحف"]


def test_english_category_price_and_area(parse):
    p = parse("cheap cafes near Abdoun")
    assert p.explicit_categories == ["كافيهات"]
    assert p.price_levels == [1]
    assert p.area["name"] == "عبدون" and p.nearby
    assert "abdoun" not in p.keyword_terms and "cafe" not in p.keyword_terms


def test_in_area_is_not_nearby(parse):
    p = parse("مطاعم في الشميساني")
    assert p.area["name"] == "الشميساني" and not p.nearby


def test_open_day_needs_open_word_or_yawm(parse):
    assert parse("حدائق مفتوحة يوم الجمعة").day == "الجمعة"
    assert parse("open on Friday").day == "الجمعة"
    assert parse("مطاعم الجمعة").day is None


def test_price_words(parse):
    assert parse("مطعم رخيص").price_levels == [1]
    assert parse("expensive restaurant").price_levels == [3]
    assert parse("مطاعم").price_levels is None


def test_concepts_arabic_dialect_and_english(parse):
    assert [c["id"] for c in parse("بدي مكان هادي للدراسة").concepts] == ["quiet", "study"]
    assert "kids" in [c["id"] for c in parse("something to do with kids").concepts]
    assert "swim" in [c["id"] for c in parse("بدي اسبح").concepts]


def test_concept_words_are_not_keyword_terms(parse):
    assert parse("بدي مكان هادي للدراسة").keyword_terms == []


def test_english_word_boundaries(parse):
    assert not parse("check my network").concepts
    assert [c["id"] for c in parse("I work late").concepts] == ["study"]


def test_cuisine_rules(parse):
    assert parse("Where can I get authentic Jordanian mansaf?").cuisine["fallback"] == ["مطاعم"]
    assert parse("بيتزا").cuisine["name_keywords"]


def test_stop_words_removed(parse):
    assert parse("وين في مكان حلو في عمان").keyword_terms == []


def test_language_override(parse):
    assert parse("مطاعم", lang="en").lang == "en"
