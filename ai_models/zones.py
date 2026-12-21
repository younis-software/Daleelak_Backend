import math
import re
from collections import Counter

from trip_planner.geo import haversine_km

from .data import place_label, primary_category

EARTH_KM = 6371.0088
_SKIP_PART = re.compile(r"(^\d|^ش\.|^ش |شارع|طريق|street|st\b|st\.|road|rd\b|عمّان|عمان|amman|jordan|الأردن|مبنى|بناية|\+|[A-Z0-9]{4}\+)", re.I)


def _area_name(addresses):
    parts = Counter()
    for addr in addresses:
        for part in re.split(r"[،,]", addr or ""):
            part = part.strip()
            if 2 < len(part) < 40 and not _SKIP_PART.search(part):
                parts[part] += 1
    return parts.most_common(1)[0][0] if parts else None


def load_neighbourhoods(path=None):
    import csv
    import os

    path = path or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "geographic_hierarchy.csv")
    out = []
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if row.get("المستوى") == "حي" and row.get("خط العرض") and row.get("خط الطول"):
                    out.append((row["الحي"], row.get("الاسم بالإنجليزي") or row["الحي"],
                                float(row["خط العرض"]), float(row["خط الطول"])))
    except (OSError, ValueError, KeyError):
        return []
    return out


class ZoneModel:
    def __init__(self, places, min_cluster_size=5, attach_km=1.5, quality=None, neighbourhoods=None):
        import warnings

        import numpy as np

        self.attach_km = attach_km
        self.neighbourhoods = load_neighbourhoods() if neighbourhoods is None else neighbourhoods
        self.places = [p for p in places]
        coords = np.radians([[p.latitude, p.longitude] for p in self.places])
        try:
            from sklearn.cluster import HDBSCAN
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", FutureWarning)
                labels = HDBSCAN(min_cluster_size=min_cluster_size, metric="haversine").fit(coords).labels_
            self.algorithm = f"HDBSCAN (haversine, min_cluster_size={min_cluster_size}) + attach within {attach_km} km"
        except ImportError:
            from sklearn.cluster import DBSCAN
            labels = DBSCAN(eps=0.6 / EARTH_KM, min_samples=3, metric="haversine",
                            algorithm="ball_tree").fit(coords).labels_
            self.algorithm = f"DBSCAN (haversine, eps=0.6 km) + attach within {attach_km} km"
        labels = [int(x) for x in labels]
        clustered = [i for i, lab in enumerate(labels) if lab >= 0]
        for i, lab in enumerate(labels):
            if lab < 0 and clustered:
                j = min(clustered, key=lambda k: haversine_km(self.places[i].coords, self.places[k].coords))
                if haversine_km(self.places[i].coords, self.places[j].coords) <= attach_km:
                    labels[i] = -2 - labels[j]
        labels = [(-2 - lab) if lab <= -2 else lab for lab in labels]
        groups = {}
        for p, lab in zip(self.places, labels):
            groups.setdefault(int(lab), []).append(p)
        clusters = sorted((g for lab, g in groups.items() if lab >= 0), key=lambda g: (-len(g), g[0].place_id))
        self.standalone = groups.get(-1, [])
        self.zones = [self._profile(i + 1, g, quality) for i, g in enumerate(clusters)]
        seen, used = Counter(z["name"] for z in self.zones), set()
        for z, g in zip(self.zones, clusters):
            if seen[z["name"]] > 1:
                if z["name"] not in used:
                    used.add(z["name"])
                    continue
                landmark = _area_name([p.address for p in g if z["name"] not in (p.address or "")])
                z["name"] = f"{z['name']} ({landmark})" if landmark and landmark != z["name"] else f"{z['name']} {z['zone_id']}"
        self._zone_of = {p.place_id: z["zone_id"] for z, g in zip(self.zones, clusters) for p in g}

    def _profile(self, zone_id, members, quality):
        lat = sum(p.latitude for p in members) / len(members)
        lon = sum(p.longitude for p in members) / len(members)
        radius = max(haversine_km((lat, lon), p.coords) for p in members)
        cats = Counter(primary_category(p) for p in members if primary_category(p))
        def rank_key(p):
            s = quality.score(p.place_id) if quality else None
            return (-(s["fair_score"] if s else (p.rating or 0)), p.place_id)
        top = sorted(members, key=rank_key)[:5]
        name_ar, name_en = self._name(members)
        return {
            "zone_id": zone_id,
            "name": name_ar or f"منطقة {zone_id}",
            "name_en": name_en,
            "center": {"latitude": round(lat, 6), "longitude": round(lon, 6)},
            "radius_km": round(radius, 2),
            "places_count": len(members),
            "walkable": radius <= 1.2,
            "categories": dict(cats.most_common()),
            "diversity": round(len(cats) / max(1, len(members)), 2),
            "top_places": [{"place_id": p.place_id, "name": place_label(p), "category": primary_category(p)} for p in top],
            "place_ids": [p.place_id for p in members],
        }

    def _name(self, members):
        if self.neighbourhoods:
            votes = Counter()
            for p in members:
                ar, en, lat, lon = min(self.neighbourhoods, key=lambda n: haversine_km(p.coords, (n[2], n[3])))
                if haversine_km(p.coords, (lat, lon)) <= 4.0:
                    votes[(ar, en)] += 1
            if votes:
                top = votes.most_common(2)
                if len(top) > 1 and top[1][1] >= 0.35 * len(members):
                    return f"{top[0][0][0]} / {top[1][0][0]}", f"{top[0][0][1]} / {top[1][0][1]}"
                return top[0][0]
        return _area_name([p.address for p in members]), None

    def zone_of(self, place_id):
        return self._zone_of.get(place_id)

    def locate(self, latitude, longitude):
        if not self.zones:
            return None
        best = min(self.zones, key=lambda z: haversine_km((latitude, longitude), (z["center"]["latitude"], z["center"]["longitude"])))
        d = haversine_km((latitude, longitude), (best["center"]["latitude"], best["center"]["longitude"]))
        return {"zone": best, "distance_to_center_km": round(d, 2), "inside": d <= best["radius_km"] + self.attach_km / 2}

    def summary(self):
        return {
            "algorithm": self.algorithm,
            "zones": len(self.zones),
            "places_in_zones": sum(z["places_count"] for z in self.zones),
            "standalone_places": len(self.standalone),
        }
