import argparse
import json
import sys
import urllib.error
import urllib.request
import uuid


def send(url, message, session_id, location=None):
    body = {"message": message, "session_id": session_id}
    if location:
        body["location"] = {"lat": location[0], "lng": location[1]}
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description="Chat with the Daleelak chatbot from the terminal")
    parser.add_argument("--url", default="http://127.0.0.1:5001/chat")
    parser.add_argument("--lat", type=float)
    parser.add_argument("--lon", type=float)
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stdin):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    location = (args.lat, args.lon) if args.lat is not None and args.lon is not None else None
    session_id = "cli-" + uuid.uuid4().hex[:8]
    print("دليلك — اكتب رسالتك (اكتب رقم الزر لتختاره، أو exit للخروج)")
    print("جرّب: خططلي رحلة")
    quick = []
    while True:
        try:
            text = input("\nأنت: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not text:
            continue
        if text.lower() in ("exit", "quit", "خروج"):
            break
        if text.isdigit() and quick and 1 <= int(text) <= len(quick):
            text = quick[int(text) - 1]
            print(f"   ← {text}")
        try:
            data = send(args.url, text, session_id, location)
        except urllib.error.URLError as e:
            print(f"ما قدرت أوصل للشات بوت على {args.url} ({e}). تأكد إنه python chatbot.py شغّال بنافذة ثانية.")
            continue
        print("\nدليلك:", data.get("reply") or data.get("error"))
        quick = data.get("quick_replies") or []
        for i, q in enumerate(quick, 1):
            print(f"   [{i}] {q}")


if __name__ == "__main__":
    main()
