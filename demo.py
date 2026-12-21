import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / "examples"


def load(name):
    with open(EXAMPLES / name, encoding="utf-8") as f:
        return json.load(f)


def title(text):
    print("\n" + "=" * 70 + f"\n{text}\n" + "=" * 70)


def main():
    parser = argparse.ArgumentParser(description="Daleelak AI demo")
    parser.add_argument("--offline", action="store_true", help="do not call Groq")
    args = parser.parse_args()

    os.environ.setdefault("DALEELAK_LOG_DIR", tempfile.mkdtemp(prefix="daleelak_demo_"))
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    if args.offline:
        import dotenv
        dotenv.load_dotenv = lambda *a, **k: False
        os.environ.pop("GROQ_API_KEY", None)

    import chatbot
    client = chatbot.app.test_client()

    title("0) حالة المكونات  GET /v2/health")
    print(json.dumps(client.get("/v2/health").get_json(), ensure_ascii=False, indent=2))

    title("1) الشات بوت  POST /chat")
    questions = load("chat_questions.json")
    for intent, items in questions.items():
        if intent.startswith("_"):
            continue
        session = f"demo-{intent}"
        for q in items[:2] if intent != "follow_up_same_session" else items:
            body = client.post("/chat", json={"message": q, "session_id": session}).get_json()
            reply = (body.get("reply") or body.get("error") or "").replace("\n", "\n      ")
            print(f"\n[{intent}] س: {q}\n   ج: {reply[:400]}")

    title("2) محرك البحث  POST /v2/search")
    req = load("search_request.json")
    body = client.post("/v2/search", json=req).get_json()
    print("الطلب:", json.dumps(req, ensure_ascii=False))
    print("confident:", body.get("confident"), "| note:", body.get("note"))
    names = {}
    eng = chatbot._hybrid_service().get_engine()
    for r in body.get("results", []):
        idx = eng.repo.index_of(r["place_id"])
        names[r["place_id"]] = eng.df.at[idx, "الاسم بالعربي"]
        print(f"  • {names[r['place_id']]}  ({r['score']:.2f})  — {'، '.join(r['reasons'][:2])}")

    title("3) محرك التوصيات  POST /v2/recommendations")
    for name in ("recommendations_request.json", "recommendations_text_request.json"):
        req = load(name)
        body = client.post("/v2/recommendations", json=req).get_json()
        print("\nالطلب:", json.dumps(req, ensure_ascii=False))
        for rec in body.get("recommendations", []):
            print(f"  {rec['rank']}. {rec['name']}  ({rec['score']:.2f})")
            print(f"     {rec['explanation']}")
        first = (body.get("recommendations") or [{}])[0].get("place_id")
    if first:
        fb = client.post("/v2/recommendations/feedback",
                         json={"profile": body["profile"], "place_id": first, "action": "dislike"}).get_json()
        again = client.post("/v2/recommendations", json={"profile": fb["profile"], "top_k": 3}).get_json()
        print("\nبعد «لم يعجبني» على أول نتيجة:", "، ".join(r["name"] for r in again["recommendations"]))

    title("4) مخطط الرحلات  POST /v2/trip-plan")
    req = load("trip_request.json")
    body = client.post("/v2/trip-plan", json=req).get_json()
    print("الطلب:", json.dumps(req, ensure_ascii=False))
    for day in body.get("days", []):
        print(f"\n  اليوم {day.get('day_index')} ({day.get('weekday_ar') or ''}):")
        for i, stop in enumerate(day.get("stops", []), 1):
            leg = stop.get("leg_from_previous") or {}
            sched = stop.get("schedule") or {}
            times = f"{sched.get('arrival')}–{sched.get('departure')}" if sched.get("arrival") else ""
            kind = "بالطريق" if leg.get("is_road_distance") else "خط مستقيم"
            print(f"    {i}. {stop['place'].get('name_ar') or stop['place'].get('name')}  — "
                  f"{leg.get('distance_km')} كم ({kind}) {times}")
    print("  ترتيب المحطات حسب:", body.get("summary", {}).get("ordering_metric"))
    for w in body.get("warnings", [])[:5]:
        print("  ⚠", w.get("message_ar") or w.get("text_ar") or w.get("code"))

    title("5) الموديلات الذكية  /v2/models")
    models = client.get("/v2/models").get_json()["models"]
    for m in models:
        print(f"  • {m['id']}: {m['purpose_ar']}  [{m['status']}]")
    metrics = models[0].get("metrics") or {}
    print(f"    دقة مصنّف الأماكن (cross-validation): {metrics.get('accuracy')}  | Macro-F1: {metrics.get('macro_f1')}"
          f"  | خط الأساس: {metrics.get('majority_baseline_accuracy')}")
    for name in ("مطعم بيت جدي", "كافيه الريحان", "متحف الطفل"):
        r = client.post("/v2/models/classify-place", json={"name_ar": name}).get_json()
        print(f"    «{name}» → {r['category']} ({r['confidence']:.0%})، وسوم مقترحة: {'، '.join(r['suggested_tags'][:3])}")
    print("\n  الجواهر المخفية:")
    for g in client.get("/v2/models/hidden-gems?top_k=5").get_json()["places"]:
        print(f"    - {g['name']} ({g['category']}) ⭐{g['rating']} من {g['rating_count']} تقييم")
    zones = client.get("/v2/models/zones").get_json()
    print(f"\n  المناطق السياحية المكتشفة: {len(zones['zones'])} منطقة ({zones['algorithm']})")
    for z in zones["zones"][:6]:
        print(f"    - {z['name']}: {z['places_count']} مكان، نصف قطر {z['radius_km']} كم، أبرزها {z['top_places'][0]['name']}")
    pid = chatbot.get_place_summary("قلعة عمان")["place_id"]
    best = client.get(f"/v2/models/best-time/{pid}").get_json()["best"]
    print(f"\n  أفضل وقت لزيارة قلعة عمان: {best['weekday_ar']} {best['start']}–{best['end']} ({best['crowd_level_ar']}، تقديري)")

    title("6) الشات مع الموديلات")
    for q in ("خططلي يوم بعمان بحب التاريخ والقهوة", "بدي أماكن حلوة مش معروفة", "امتى احسن وقت ازور قلعة عمان"):
        body = client.post("/chat", json={"message": q, "session_id": "demo-ai"}).get_json()
        print(f"\nس: {q}\nج: {body['reply']}")

    title("7) تحليلات الاستخدام  GET /v2/insights")
    ins = client.get("/v2/insights?top_k=5").get_json()
    print(f"  رسائل: {ins['messages']} | جلسات: {ins['sessions']} | متوسط زمن الرد: {ins['avg_response_seconds']} ث")
    for t in ins["tools"][:5]:
        print(f"    - {t['tool']}: {t['count']} ({t['share']:.0%})، p95 = {t['p95_seconds']} ث")
    print("\nانتهى العرض.")


if __name__ == "__main__":
    main()
