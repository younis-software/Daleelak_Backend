import csv
import time

from chat_test_v2 import compute_prf, print_summary
from chatbot import ask_chatbot
from test_bank_v4 import TEST_BANK_V4


def run_tests():
    results = []
    print("=" * 70)
    print(f"v4: {len(TEST_BANK_V4)} سؤال جديد")
    print("=" * 70)
    total_start = time.time()
    for i, case in enumerate(TEST_BANK_V4, start=1):
        start = time.time()
        try:
            reply, debug = ask_chatbot(case["question"], session_id=f"test-v4-{i}")
            actual, error = debug.get("tool_used"), ""
        except Exception as e:
            reply, actual, error = "", "ERROR", f"{type(e).__name__}: {e}"
        elapsed = round(time.time() - start, 3)
        ok = actual == case["intent"]
        print(f"[{i:3d}/{len(TEST_BANK_V4)}] {'نجاح' if ok else 'فشل'} متوقع={str(case['intent']):20s} "
              f"فعلي={str(actual):20s} ({elapsed}s)")
        results.append({"رقم": i, "السؤال": case["question"], "متوقع": case["intent"], "فعلي": actual,
                        "صحيح": ok, "الوقت": elapsed, "الرد": reply or "", "خطأ": error})
        time.sleep(0.3)
    print_summary(results, round(time.time() - total_start, 2))
    with open("test_results_v4.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)
    prf = compute_prf(results)
    with open("prf_metrics_v4.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(prf[0].keys()))
        writer.writeheader()
        writer.writerows(prf)
    print("\nتم حفظ: test_results_v4.csv و prf_metrics_v4.csv")
    return results


if __name__ == "__main__":
    run_tests()
