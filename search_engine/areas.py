import math
import re

from . import resources as R
from .repository import COL_ADDRESS, COL_NAME_AR, COL_NAME_EN
from .text_utils import contains_phrase, core_text, normalize_ar

_STREET_PREFIX_RE = re.compile(r"^\s*(?:ش\.|ش\s|شارع\s|street\s|st\.\s)", re.I)
_LANDMARK_PREFIXES = ("شارع ", "حي ")


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _address_phrases(address):
    out = []
    if not isinstance(address, str):
        return out
    for seg in re.split(r"[،,]", address):
        seg = re.sub(r"\d+", " ", seg).strip() + " "
        if not re.search(r"[ء-ي]", seg):
            continue
        is_street = bool(_STREET_PREFIX_RE.match(seg))
        name = _STREET_PREFIX_RE.sub("", seg).strip()
        core = core_text(normalize_ar(name))
        if len(core.replace(" ", "")) >= 3:
            out.append((core, is_street, name))
    return out


_PREFIX_BEFORE_WAW_RE = re.compile(r"(?<!\S)[بلو](?=[وا]\S)")


class AreaIndex:
    def __init__(self, df, extra_stop_words=()):
        self.df = df
        self._neigh = {core_text(normalize_ar(k)): (k, v) for k, v in R.NEIGHBORHOODS.items()}
        self.stop = {core_text(normalize_ar(w)) for w in R.AREA_STOP_WORDS}
        self.stop.update(core_text(normalize_ar(w)) for w in extra_stop_words)
        self.row_cores = {}
        self.address_areas = {}
        self.landmarks = {}
        for idx, row in df.iterrows():
            cores = set()
            for core, is_street, name in _address_phrases(row.get(COL_ADDRESS)):
                cores.add(core)
                e = self.address_areas.setdefault(core, {"name": name, "is_street": is_street})
                e["is_street"] = e["is_street"] and is_street
            osm = row.get("المنطقة (OSM)")
            if isinstance(osm, str) and osm != "غير معروف":
                for core, _s, name in _address_phrases(osm):
                    cores.add(core)
                    self.address_areas.setdefault(core, {"name": name, "is_street": False})
            self.row_cores[idx] = cores
            pname = row.get(COL_NAME_AR)
            if isinstance(pname, str) and pname.startswith(_LANDMARK_PREFIXES):
                c = self._coords(row)
                lcore = core_text(normalize_ar(pname.split(" ", 1)[1]))
                if c and len(lcore) >= 3:
                    self.landmarks[lcore] = {"name": pname, "coords": c}
                    en = row.get(COL_NAME_EN)
                    if isinstance(en, str) and en.strip():
                        en_core = re.sub(r"\s+(?:street|district|st\.?)$", "", en.strip().lower())
                        if len(en_core) >= 4 and en_core != en.strip().lower():
                            self.landmarks[en_core] = {"name": pname, "coords": c}

    @staticmethod
    def _coords(row):
        lat, lon = row.get("lat"), row.get("lon")
        if lat is None or lon is None or (isinstance(lat, float) and math.isnan(lat)) or (isinstance(lon, float) and math.isnan(lon)):
            return None
        return float(lat), float(lon)

    def find_neighborhood(self, text):
        norm = core_text(normalize_ar(text))
        texts = [norm]
        unglued = core_text(_PREFIX_BEFORE_WAW_RE.sub("", normalize_ar(text)))
        if unglued != norm:
            texts.append(unglued)
        for norm_name, (official, coords) in self._neigh.items():
            if any(contains_phrase(t, norm_name) for t in texts):
                return official, coords
        for alias, official in R.NEIGHBORHOOD_ALIASES_AR.items():
            if any(contains_phrase(t, core_text(normalize_ar(alias))) for t in texts):
                return official, R.NEIGHBORHOODS[official]
        lower = text.lower()
        for alias, official in R.NEIGHBORHOOD_ALIASES_EN.items():
            if contains_phrase(lower, alias):
                return official, R.NEIGHBORHOODS[official]
        return None, None

    def _centroid(self, core):
        pts = []
        for i, cores in self.row_cores.items():
            if any(contains_phrase(x, core) for x in cores):
                c = self._coords(self.df.loc[i])
                if c:
                    pts.append(c)
        if not pts:
            return None
        return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)

    def find_area(self, text):
        if not text:
            return None
        official, coords = self.find_neighborhood(text)
        if official:
            core = core_text(normalize_ar(official))
            return {"name": official, "coords": coords, "radius_km": R.NEIGHBORHOOD_RADIUS_KM,
                    "address_core": core, "place_name": None, "match": core}
        norm = core_text(normalize_ar(text))
        best = None
        for core, lm in self.landmarks.items():
            if core not in self.stop and contains_phrase(norm, core):
                if best is None or len(core) > len(best["match"]):
                    best = {"name": lm["name"], "coords": lm["coords"], "radius_km": R.LANDMARK_RADIUS_KM,
                            "address_core": core, "place_name": lm["name"], "match": core}
        if best:
            return best
        for core, info in self.address_areas.items():
            if core in self.stop:
                continue
            if info["is_street"]:
                hit = next((p for p in ("شارع " + core, "ش " + core) if contains_phrase(norm, p)), None)
            else:
                hit = core if len(core.replace(" ", "")) >= 5 and contains_phrase(norm, core) else None
            if hit and (best is None or len(hit) > len(best["match"])):
                best = {"name": ("شارع " + info["name"]) if info["is_street"] else info["name"],
                        "coords": self._centroid(core), "radius_km": None,
                        "address_core": core, "place_name": None, "match": hit}
        return best

    def row_in_area(self, idx, area, dist):
        row = self.df.loc[idx]
        if area.get("place_name") and row[COL_NAME_AR] == area["place_name"]:
            return False
        if any(contains_phrase(c, area["address_core"]) for c in self.row_cores.get(idx, ())):
            return True
        if isinstance(row[COL_NAME_AR], str) and contains_phrase(core_text(normalize_ar(row[COL_NAME_AR])), area["address_core"]):
            return True
        radius = area.get("radius_km")
        return bool(radius) and dist is not None and dist <= radius
