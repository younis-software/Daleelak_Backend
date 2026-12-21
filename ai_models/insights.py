import csv
import math
import re
from collections import Counter, defaultdict

_AR_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ـ": ""})
_STOP = set("في من على عن الى إلى الي و او أو بدي ابي اريد اعطيني هات بعمان عمان اماكن مكان شو ايش وين هل في؟ مع لل ال the a an in of to for is are i me my what where".split())


def _norm(text):
    text = re.sub(r"[ً-ْ]", "", str(text or "")).translate(_AR_MAP).lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _read(path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))
    except (OSError, UnicodeDecodeError, csv.Error):
        return []


def _p95(values):
    if not values:
        return None
    values = sorted(values)
    return round(values[min(len(values) - 1, math.ceil(0.95 * len(values)) - 1)], 3)


def build_insights(analytics_path, unanswered_path, include_tests=False, top_k=10):
    rows = _read(analytics_path)
    if not include_tests:
        rows = [r for r in rows if not (r.get("session_id") or "").startswith("test")]
    by_tool = defaultdict(list)
    errors = 0
    per_day = Counter()
    words = Counter()
    for r in rows:
        tool = r.get("tool_used") or "llm_or_fixed_reply"
        try:
            by_tool[tool].append(float(r.get("response_time_s") or 0))
        except ValueError:
            by_tool[tool].append(0.0)
        errors += (r.get("had_error") or "").strip().lower() == "true"
        per_day[(r.get("timestamp") or "")[:10]] += 1
        words.update(w for w in _norm(r.get("user_message")).split() if len(w) > 2 and w not in _STOP)
    total = len(rows)
    all_times = [t for ts in by_tool.values() for t in ts]
    tools = [
        {"tool": t, "count": len(ts), "share": round(len(ts) / total, 3) if total else 0,
         "avg_seconds": round(sum(ts) / len(ts), 3), "p95_seconds": _p95(ts)}
        for t, ts in sorted(by_tool.items(), key=lambda x: -len(x[1]))
    ]
    unanswered_rows = _read(unanswered_path)
    groups = defaultdict(list)
    for r in unanswered_rows:
        q = (r.get("question") or "").strip()
        if q:
            groups[_norm(q)].append(q)
    unanswered = sorted(({"question": qs[0], "count": len(qs)} for qs in groups.values()),
                        key=lambda x: (-x["count"], x["question"]))
    return {
        "messages": total,
        "sessions": len({r.get("session_id") for r in rows}),
        "error_rate": round(errors / total, 4) if total else 0,
        "avg_response_seconds": round(sum(all_times) / len(all_times), 3) if all_times else None,
        "p95_response_seconds": _p95(all_times),
        "tools": tools,
        "messages_per_day": dict(sorted(per_day.items())[-30:]),
        "top_terms": [{"term": w, "count": c} for w, c in words.most_common(top_k)],
        "unanswered_total": len(unanswered_rows),
        "top_unanswered": unanswered[:top_k],
        "includes_test_sessions": include_tests,
    }
