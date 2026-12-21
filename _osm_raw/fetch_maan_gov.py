import os, sys, time
import fetch_osm as f

AREA = '[out:json][timeout:600];area["boundary"="administrative"]["admin_level"="4"]["name:en"~"Ma.?an"]->.g;'
BODY = f.BODY.replace("({bbox})", "(area.g)")
BOUND = '[out:json][timeout:300];rel["boundary"="administrative"]["admin_level"="4"]["name:en"~"Ma.?an"];out tags geom;'


def main():
    sys.stdout = open(os.path.join(f.OUT, "fetch_log_maan.txt"), "a", encoding="utf-8", buffering=1)
    ok = f.fetch(BOUND, os.path.join(f.OUT, "m_gov_boundary.json"))
    ok &= f.fetch(AREA + BODY, os.path.join(f.OUT, "m_gov_places.json"))
    f.log("GOV DONE" if ok else "GOV DONE WITH FAILURES")


if __name__ == "__main__":
    main()
