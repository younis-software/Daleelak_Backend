import json, os, sys, time, urllib.request, urllib.parse, urllib.error

OUT = os.path.dirname(os.path.abspath(__file__))
SERVERS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
LAT0, LAT1, LON0, LON1, N = 31.72, 32.18, 35.72, 36.10, 4
BODY = """(
 nwr["amenity"~"^(restaurant|cafe|fast_food|ice_cream|place_of_worship|cinema|theatre|arts_centre|library|marketplace|food_court|museum)$"]["name"]({bbox});
 nwr["tourism"~"^(hotel|guest_house|hostel|apartment|motel|museum|attraction|viewpoint|gallery|theme_park|zoo|aquarium|picnic_site)$"]["name"]({bbox});
 nwr["leisure"~"^(park|garden|water_park|swimming_pool|sports_centre|pitch|stadium|amusement_arcade|fitness_centre|bowling_alley|escape_game|miniature_golf|nature_reserve|ice_rink|horse_riding|trampoline_park)$"]["name"]({bbox});
 nwr["shop"~"^(mall|bakery|pastry|confectionery)$"]["name"]({bbox});
 nwr["historic"]["name"]({bbox});
 nwr["place"="square"]["name"]({bbox});
);
out center tags;"""
BOUNDARY = ('[out:json][timeout:300];rel["boundary"="administrative"]["name:en"~"Amman"]'
            '(31.5,35.6,32.4,36.4);out tags geom;')


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def fetch(q, path):
    if os.path.exists(path) and os.path.getsize(path) > 200:
        log("skip", os.path.basename(path)); return True
    for attempt in range(12):
        srv = SERVERS[attempt % len(SERVERS)]
        try:
            data = urllib.parse.urlencode({"data": q}).encode()
            req = urllib.request.Request(srv, data=data, headers={"User-Agent": "daleelak-dataset/1.0"})
            with urllib.request.urlopen(req, timeout=360) as r:
                raw = r.read()
            j = json.loads(raw.decode("utf-8"))
            if "elements" not in j:
                raise ValueError("no elements")
            if j.get("remark") and "runtime error" in j["remark"]:
                raise ValueError(j["remark"][:120])
            with open(path, "wb") as f:
                f.write(raw)
            log("ok", os.path.basename(path), len(j["elements"]), "elements from", srv.split("/")[2])
            return True
        except Exception as e:
            log("retry", os.path.basename(path), srv.split("/")[2], str(e)[:120])
            time.sleep(15 + 10 * (attempt % 4))
    log("FAILED", os.path.basename(path)); return False


def main():
    sys.stdout = open(os.path.join(OUT, "fetch_log.txt"), "a", encoding="utf-8", buffering=1)
    dlat, dlon = (LAT1 - LAT0) / N, (LON1 - LON0) / N
    ok = fetch(BOUNDARY, os.path.join(OUT, "boundary.json"))
    ok &= fetch("[out:json][timeout:300];rel(13376004);out geom;", os.path.join(OUT, "boundary_sub.json"))
    for i in range(N):
        for j in range(N):
            s, w = round(LAT0 + i * dlat, 5), round(LON0 + j * dlon, 5)
            bbox = f"{s},{w},{round(s + dlat, 5)},{round(w + dlon, 5)}"
            q = "[out:json][timeout:300];" + BODY.replace("{bbox}", bbox)
            ok &= fetch(q, os.path.join(OUT, f"g4_{i}_{j}.json"))
            time.sleep(3)
    log("DONE" if ok else "DONE WITH FAILURES")


if __name__ == "__main__":
    main()
