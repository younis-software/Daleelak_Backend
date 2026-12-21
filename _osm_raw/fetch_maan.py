import os, sys, time
import fetch_osm as f

AREAS = {
    "maan_city": (30.12, 35.66, 30.26, 35.80, 2),
    "petra_wadimusa": (30.28, 35.40, 30.38, 35.52, 2),
}


def main():
    sys.stdout = open(os.path.join(f.OUT, "fetch_log_maan.txt"), "a", encoding="utf-8", buffering=1)
    ok = True
    for name, (s0, w0, s1, w1, n) in AREAS.items():
        dlat, dlon = (s1 - s0) / n, (w1 - w0) / n
        for i in range(n):
            for j in range(n):
                s, w = round(s0 + i * dlat, 5), round(w0 + j * dlon, 5)
                bbox = f"{s},{w},{round(s + dlat, 5)},{round(w + dlon, 5)}"
                q = "[out:json][timeout:300];" + f.BODY.replace("{bbox}", bbox)
                ok &= f.fetch(q, os.path.join(f.OUT, f"m_{name}_{i}_{j}.json"))
                time.sleep(3)
    f.log("DONE" if ok else "DONE WITH FAILURES")


if __name__ == "__main__":
    main()
