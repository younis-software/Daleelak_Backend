import os
import sys
import threading

from flask import Blueprint, jsonify, request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PLACES_CSV = os.environ.get("DALEELAK_PLACES_CSV") or next(
    (os.path.join(BASE_DIR, n) for n in ("amman_places_final_v4.csv", "amman_places_final_v3.csv")
     if os.path.exists(os.path.join(BASE_DIR, n))), os.path.join(BASE_DIR, "amman_places_final_v3.csv"))
ROAD_CACHE = os.environ.get("TRIP_PLANNER_ROAD_CACHE") or os.path.join(BASE_DIR, "road_distance_cache.json")

_REC_ROOT = os.path.join(BASE_DIR, "recommendation_engine")
if _REC_ROOT not in sys.path:
    sys.path.insert(0, _REC_ROOT)

blueprint = Blueprint("ai_v2", __name__)
_LOCK = threading.RLock()
_STATE = {}


def _load(name, factory):
    if name not in _STATE:
        with _LOCK:
            if name not in _STATE:
                try:
                    _STATE[name] = ("ok", factory())
                except Exception as exc:
                    _STATE[name] = ("error", f"{type(exc).__name__}: {exc}")
    return _STATE[name]


def _recommendation_engine():
    from recommendation_engine import RecommendationEngine
    return RecommendationEngine(dataset_path=PLACES_CSV)


def _trip_planner():
    from trip_planner import TripPlanner
    cache = ROAD_CACHE if os.path.exists(ROAD_CACHE) else None
    return TripPlanner({"csv_path": PLACES_CSV, "road_cache_path": cache})


def _search_service():
    os.environ.setdefault("DALEELAK_PLACES_CSV", PLACES_CSV)
    from search_engine import service
    service.get_engine()
    return service


def _places():
    from ai_models import load_places
    return load_places(PLACES_CSV)


def _classifier():
    from ai_models import PlaceCategoryClassifier
    return PlaceCategoryClassifier(_places())


def _quality():
    from ai_models import QualityScorer
    return QualityScorer(_places())


def _zones():
    from ai_models import ZoneModel
    q = _load("quality", _quality)
    return ZoneModel(_places(), quality=q[1] if q[0] == "ok" else None)


def _visit_advisor():
    from ai_models import VisitAdvisor
    return VisitAdvisor(_places())


def ensure_start_legs(planner, start):
    if not isinstance(start, dict) or start.get("place_id"):
        return 0
    try:
        lat, lon = float(start["latitude"]), float(start["longitude"])
    except (KeyError, TypeError, ValueError):
        return 0
    try:
        from road_distance import road_distances
        places = list(planner.dataset)
        dests = [p.coords for p in places]
        routes = road_distances((lat, lon), dests, max_per_request=len(dests) or 1)
    except Exception:
        return 0
    mapping = {f"{lat:.5f},{lon:.5f}>{d[0]:.5f},{d[1]:.5f}": r for d, r in zip(dests, routes) if r}
    return planner.add_road_legs(mapping) if mapping else 0


def _unavailable(detail):
    return jsonify({"error": "الخدمة غير متاحة حالياً", "error_en": "Service unavailable", "detail": detail}), 503


def _bad_request(message):
    return jsonify({"error": message}), 400


def _json_body():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else None


@blueprint.route("/v2/search", methods=["POST"])
def v2_search():
    status, service = _load("search", _search_service)
    if status != "ok":
        return _unavailable(service)
    body = _json_body()
    if body is None:
        return _bad_request("JSON body required")
    from search_engine.contracts import SearchRequestError
    try:
        return jsonify(service.search(body))
    except SearchRequestError as exc:
        return _bad_request(str(exc))


@blueprint.route("/v2/search/health", methods=["GET"])
def v2_search_health():
    status, service = _load("search", _search_service)
    if status != "ok":
        return _unavailable(service)
    eng = service.get_engine()
    return jsonify({"status": "ok", "places": len(eng.df), "version": eng.built_version,
                    "semantic_backends": eng.semantic_backends})


def _language(body=None):
    lang = (body or {}).get("language") or request.args.get("lang") or "ar"
    return lang if lang in ("ar", "en") else "ar"


@blueprint.route("/v2/recommendations/interests", methods=["GET"])
def v2_interests():
    status, engine = _load("recommendations", _recommendation_engine)
    if status != "ok":
        return _unavailable(engine)
    return jsonify({"interests": engine.list_interests(language=_language())})


_RECOMMEND_ARGS = ("top_k", "location", "radius_km", "open_at", "include_liked", "diversity")
_PROFILE_ARGS = ("interests", "avoid_interests", "avoid_categories", "constraints", "text")


@blueprint.route("/v2/recommendations", methods=["POST"])
def v2_recommendations():
    status, engine = _load("recommendations", _recommendation_engine)
    if status != "ok":
        return _unavailable(engine)
    body = _json_body()
    if body is None:
        return _bad_request("JSON body required")
    from recommendation_engine.errors import ValidationError
    try:
        profile = body.get("profile")
        if profile is None:
            profile = engine.create_profile(**{k: body[k] for k in _PROFILE_ARGS if k in body})
        kwargs = {k: body[k] for k in _RECOMMEND_ARGS if k in body}
        result = engine.recommend(profile, language=_language(body), **kwargs)
    except (ValidationError, TypeError, ValueError) as exc:
        return _bad_request(str(exc))
    result["profile"] = profile
    return jsonify(result)


@blueprint.route("/v2/recommendations/feedback", methods=["POST"])
def v2_feedback():
    status, engine = _load("recommendations", _recommendation_engine)
    if status != "ok":
        return _unavailable(engine)
    body = _json_body()
    if body is None or not body.get("place_id") or not body.get("action"):
        return _bad_request("JSON body with place_id and action is required")
    from recommendation_engine.errors import ValidationError
    try:
        profile = engine.apply_feedback(body.get("profile"), body["place_id"], body["action"])
    except (ValidationError, TypeError, ValueError) as exc:
        return _bad_request(str(exc))
    return jsonify({"profile": profile})


@blueprint.route("/v2/trip-plan", methods=["POST"])
def v2_trip_plan():
    status, planner = _load("trip_planner", _trip_planner)
    if status != "ok":
        return _unavailable(planner)
    body = _json_body()
    if body is None:
        return _bad_request("JSON body required")
    ensure_start_legs(planner, body.get("start"))
    result = planner.plan(body)
    return jsonify(result), (200 if result.get("status") == "ok" else 400)


def _int_arg(name, default, low, high):
    raw = request.args.get(name)
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(f"{name} must be an integer")
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


@blueprint.route("/v2/models", methods=["GET"])
def v2_models():
    out = []
    status, clf = _load("classifier", _classifier)
    out.append({"id": "place_classifier", "type": "supervised ML (TF-IDF char n-grams + logistic regression)",
                "purpose_ar": "يقترح تصنيف ووسوم أي مكان جديد من اسمه فقط",
                "status": status, "metrics": clf.evaluate() if status == "ok" else None})
    status, q = _load("quality", _quality)
    out.append({"id": "quality_scorer", "type": "empirical-Bayes rating model",
                "purpose_ar": "تقييم عادل يراعي عدد المقيّمين + اكتشاف الجواهر المخفية والأماكن الأكثر شعبية",
                "status": status, "categories": q.categories if status == "ok" else None})
    status, z = _load("zones", _zones)
    out.append({"id": "zone_model", "type": "unsupervised geo clustering",
                "purpose_ar": "يكتشف المناطق السياحية في عمّان ويصف كل منطقة",
                "status": status, "summary": z.summary() if status == "ok" else None})
    status, _ = _load("visit_advisor", _visit_advisor)
    out.append({"id": "visit_advisor", "type": "rule-based estimator",
                "purpose_ar": "أفضل يوم ووقت للزيارة حسب ساعات الدوام ونمط الازدحام المتوقع",
                "status": status})
    return jsonify({"models": out})


@blueprint.route("/v2/models/classify-place", methods=["POST"])
def v2_classify_place():
    status, clf = _load("classifier", _classifier)
    if status != "ok":
        return _unavailable(clf)
    body = _json_body() or {}
    try:
        return jsonify(clf.predict(body.get("name_ar"), body.get("name_en"), body.get("top_k", 3)))
    except (ValueError, TypeError) as exc:
        return _bad_request(str(exc))


@blueprint.route("/v2/models/quality/<place_id>", methods=["GET"])
def v2_quality(place_id):
    status, q = _load("quality", _quality)
    if status != "ok":
        return _unavailable(q)
    entry = q.score(place_id)
    if entry is None:
        return jsonify({"error": "المكان غير موجود أو بدون تقييم", "place_id": place_id}), 404
    return jsonify(entry)


def _quality_list(kind):
    status, q = _load("quality", _quality)
    if status != "ok":
        return _unavailable(q)
    try:
        top_k = _int_arg("top_k", 10, 1, 100)
    except ValueError as exc:
        return _bad_request(str(exc))
    category = request.args.get("category") or None
    every_category = request.args.get("all", "0").lower() in ("1", "true", "yes")
    items = q.hidden_gems(category, top_k, tourist_only=not every_category) if kind == "gems" else q.ranking(category, top_k)
    return jsonify({"category": category, "count": len(items), "places": items})


@blueprint.route("/v2/models/hidden-gems", methods=["GET"])
def v2_hidden_gems():
    return _quality_list("gems")


@blueprint.route("/v2/models/top-rated", methods=["GET"])
def v2_top_rated():
    return _quality_list("top")


@blueprint.route("/v2/models/zones", methods=["GET"])
def v2_zones():
    status, z = _load("zones", _zones)
    if status != "ok":
        return _unavailable(z)
    return jsonify({**z.summary(), "zones": z.zones,
                    "standalone_place_ids": [p.place_id for p in z.standalone]})


@blueprint.route("/v2/models/zones/locate", methods=["GET"])
def v2_zone_locate():
    status, z = _load("zones", _zones)
    if status != "ok":
        return _unavailable(z)
    try:
        lat, lon = float(request.args["lat"]), float(request.args["lon"])
    except (KeyError, ValueError):
        return _bad_request("lat and lon query parameters are required numbers")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return _bad_request("lat/lon out of range")
    return jsonify(z.locate(lat, lon))


@blueprint.route("/v2/models/best-time/<place_id>", methods=["GET"])
def v2_best_time(place_id):
    status, v = _load("visit_advisor", _visit_advisor)
    if status != "ok":
        return _unavailable(v)
    from trip_planner.hours import normalize_weekday
    weekday = request.args.get("weekday")
    if weekday:
        weekday = normalize_weekday(weekday)
        if weekday is None:
            return _bad_request("weekday is not recognised")
    try:
        minutes = _int_arg("visit_minutes", None, 15, 600)
        month = _int_arg("month", None, 1, 12)
    except ValueError as exc:
        return _bad_request(str(exc))
    result = v.advise(place_id, weekday=weekday, visit_minutes=minutes, month=month)
    if result is None:
        return jsonify({"error": "المكان غير موجود", "place_id": place_id}), 404
    return jsonify(result)


@blueprint.route("/v2/insights", methods=["GET"])
def v2_insights():
    from ai_models.insights import build_insights
    log_dir = os.environ.get("DALEELAK_LOG_DIR") or BASE_DIR
    try:
        top_k = _int_arg("top_k", 10, 1, 100)
    except ValueError as exc:
        return _bad_request(str(exc))
    include_tests = request.args.get("include_tests", "0").lower() in ("1", "true", "yes")
    return jsonify(build_insights(os.path.join(log_dir, "chatbot_analytics.csv"),
                                  os.path.join(log_dir, "unanswered_questions.csv"),
                                  include_tests=include_tests, top_k=top_k))


@blueprint.route("/v2/health", methods=["GET"])
def v2_health():
    factories = {"search": _search_service, "recommendations": _recommendation_engine,
                 "trip_planner": _trip_planner, "classifier": _classifier, "quality": _quality,
                 "zones": _zones, "visit_advisor": _visit_advisor}
    components = {}
    for name, factory in factories.items():
        status, value = _load(name, factory)
        components[name] = {"status": status} if status == "ok" else {"status": status, "detail": value}
    components["llm"] = {"status": "configured" if os.environ.get("GROQ_API_KEY") else "missing_key"}
    overall = "ok" if all(c["status"] in ("ok", "configured") for c in components.values()) else "degraded"
    return jsonify({"status": overall, "components": components})


def reset_for_tests():
    with _LOCK:
        _STATE.clear()
