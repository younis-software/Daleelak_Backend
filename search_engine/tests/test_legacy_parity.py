import pytest

from search_engine.areas import AreaIndex
from .compare_queries import QUERIES
from .conftest import names_of
from .legacy_harness import LegacyModules, legacy_dir

pytestmark = pytest.mark.skipif(legacy_dir() is None, reason="legacy project files not available")


@pytest.fixture(scope="module")
def legacy():
    L = LegacyModules(legacy_dir())
    yield L
    L.close()


@pytest.fixture(scope="module")
def old(legacy):
    return {q: legacy.chatbot._smart_search(q, top_n=5) for q in QUERIES}


@pytest.fixture(autouse=True)
def _svc(engine):
    from search_engine import service
    service.set_engine(engine)
    yield
    service.set_engine(None)


def test_nothing_the_old_search_answered_becomes_unanswered(old):
    from search_engine import service
    regressions = [q for q in QUERIES if old[q]["confident"] and not service.smart_search(q)["confident"]]
    assert regressions == []


def test_only_known_extensions_change_confidence(old):
    from search_engine import service
    newly_confident = {q for q in QUERIES if not old[q]["confident"] and service.smart_search(q)["confident"]}
    assert newly_confident == {"مكان رومانسي", "بدي اسبح", "مكان للصلاة", "citadle"}


def test_category_queries_stay_inside_the_category(engine, legacy, old):
    from search_engine import service
    for q, cat in [("مطاعم", "مطاعم"), ("كافيهات", "كافيهات"), ("حدائق", "حدائق"), ("متاحف", "متاحف"),
                   ("مولات", "مولات"), ("مسابح", "مسابح"), ("restaurants", "مطاعم"), ("parks", "حدائق")]:
        allowed = set(legacy.recommendations.filter_by_category(cat))
        assert set(service.smart_search(q, 5)["names"]) <= allowed, q


def test_cuisine_notes_are_identical(old):
    from search_engine import service
    for q in ["مطعم مندي", "Where can I get authentic Jordanian mansaf?", "حلويات وكنافة"]:
        assert service.smart_search(q)["note"] == old[q]["note"], q
    assert service.smart_search("بيتزا")["names"] == old["بيتزا"]["names"]


def test_named_places_found_at_least_as_well_as_before(old):
    from search_engine import service
    for q, target in [("المدرج الروماني", "المدرج الروماني"), ("متحف الأردن", "متحف الأردن"), ("قلعة عمان", "قلعة عمان")]:
        assert service.smart_search(q)["names"][0] == target
    assert service.smart_search("Roman Theater")["names"][0] == "المدرج الروماني"
    assert service.smart_search("Amman Citadel")["names"][0] == "قلعة عمان"


def test_price_detection_matches(legacy):
    from search_engine.query_parser import find_price_levels
    for text in ["مطعم رخيص", "cheap cafe", "فخم", "moderate", "most expensive", "ارخص مسبح", "مش غالي", "مطاعم"]:
        assert find_price_levels(text) == legacy.smart_features.find_price_level(text), text


def test_area_detection_matches_smart_features(engine, legacy):
    ours = engine.areas
    texts = ["مطاعم في عبدون", "near Abdoun", "الدوار السابع", "downtown", "الجامعة الاردنية", "قرب جبل عمان",
             "شارع الرينبو", "حي دابوق", "Rainbow Street", "Sweifieh", "المقابلين", "random words", "في عمان"]
    texts += [n for n in engine.df["الاسم بالعربي"] if n.startswith(("شارع ", "حي "))][:10]
    for t in texts:
        a, b = ours.find_area(t), legacy.smart_features.find_area(t)
        assert (a is None) == (b is None), t
        if a:
            assert (a["name"], a["radius_km"], a["address_core"]) == (b["name"], b["radius_km"], b["address_core"]), t


def test_in_area_candidate_sets_match_combined_search(engine, legacy):
    for hood in ["عبدون", "الشميساني", "الدوار الاول", "جبل عمان", "وسط البلد", "دابوق"]:
        old_names = set(legacy.smart_features.combined_search(category="مطاعم", neighborhood=hood, strict_area=True, top_n=500)["names"])
        resp = engine.search({"query": "", "filters": {"categories": ["مطاعم"], "area": hood}, "top_n": 50})
        assert set(names_of(engine, resp)) == old_names, hood


def test_open_day_filter_matches_combined_search(engine, legacy):
    for day in ["الجمعة", "الثلاثاء", "الأحد"]:
        old_names = set(legacy.smart_features.combined_search(category="حدائق", day=day, top_n=500)["names"])
        resp = engine.search({"query": "", "filters": {"categories": ["حدائق"], "open_on": day}, "top_n": 50})
        assert set(names_of(engine, resp)) == old_names, day


def test_category_matching_matches_chatbot(legacy):
    from search_engine.query_parser import find_all_category_matches
    from search_engine.text_utils import normalize_ar
    for t in ["سوقه", "مطعمه", "مولهم", "متحفها", "حديقه", "كافيهاته", "سوق", "مزرعه", "اماكن مشهوره", "ملعب كوره",
              "cheap cafes", "swimming pool", "water park", "historical site", "بدي مطعم وكافيه"]:
        assert find_all_category_matches(normalize_ar(t)) == legacy.chatbot.find_all_category_matches(legacy.chatbot.normalize_ar(t)), t
