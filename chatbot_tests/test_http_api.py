import pytest


def test_chat_ok(flask_client):
    r = flask_client.post("/chat", json={"message": "بدي قائمة بكل المتاحف", "session_id": "http"})
    assert r.status_code == 200
    body = r.get_json()
    assert set(body) >= {"reply", "places", "debug"}
    assert body["places"]


@pytest.mark.parametrize("payload", [{}, {"message": ""}, {"message": "   "}, {"message": 5}])
def test_chat_rejects_bad_message(flask_client, payload):
    assert flask_client.post("/chat", json=payload).status_code == 400


def test_health(flask_client):
    body = flask_client.get("/v2/health").get_json()
    for name in ("search", "recommendations", "trip_planner"):
        assert body["components"][name]["status"] == "ok", body
    assert body["components"]["llm"]["status"] == "missing_key"


def test_v2_search(flask_client):
    r = flask_client.post("/v2/search", json={"query": "حدائق", "top_n": 2})
    assert r.status_code == 200
    assert len(r.get_json()["results"]) == 2
    assert flask_client.post("/v2/search", json={"top_n": 2}).status_code == 400
    assert flask_client.get("/v2/search/health").status_code == 200


def test_v2_recommendations_by_interests(flask_client):
    r = flask_client.post("/v2/recommendations", json={"interests": {"history": 1.0}, "top_k": 3,
                                                       "language": "en"})
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok" and len(body["recommendations"]) == 3
    assert body["profile"]["interests"] == {"history": 1.0}


def test_v2_recommendations_from_text_and_feedback(flask_client):
    body = flask_client.post("/v2/recommendations", json={"text": "قهوة ومتاحف", "top_k": 2}).get_json()
    first = body["recommendations"][0]["place_id"]
    fb = flask_client.post("/v2/recommendations/feedback",
                           json={"profile": body["profile"], "place_id": first, "action": "dislike"})
    assert fb.status_code == 200
    again = flask_client.post("/v2/recommendations", json={"profile": fb.get_json()["profile"],
                                                           "top_k": 2}).get_json()
    assert first not in [x["place_id"] for x in again["recommendations"]]


def test_v2_recommendations_errors(flask_client):
    assert flask_client.post("/v2/recommendations", json={"interests": {"nope": 1}}).status_code == 400
    assert flask_client.post("/v2/recommendations/feedback", json={"action": "like"}).status_code == 400
    assert flask_client.get("/v2/recommendations/interests?lang=en").status_code == 200


def test_v2_trip_plan(flask_client):
    req = {"filters": {"categories": ["كافيهات"], "min_rating": 4.0}, "limit": 3, "days": 1,
           "schedule": {"start_weekday": "sunday"}}
    r = flask_client.post("/v2/trip-plan", json=req)
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["status"] == "ok"
    bad = flask_client.post("/v2/trip-plan", json={"unknown_key": 1})
    assert bad.status_code == 400 and bad.get_json()["status"] == "error"
