import uuid
from pathlib import Path

import pandas as pd
import pytest

import chatbot
from smart_features import find_neighborhood

CSV = Path(__file__).resolve().parents[1] / "amman_places_final_v4.csv"


def talk(sid, text):
    reply, debug = chatbot.ask_chatbot(text, sid)
    return reply, debug


@pytest.mark.parametrize("text, area", [
    ("مطاعم بوادي موسى", "وادي موسى"),
    ("مطاعم لوادي موسى", "وادي موسى"),
    ("مطاعم في وادي موسى", "وادي موسى"),
    ("فنادق بأم صيحون", "أم صيحون"),
    ("مطاعم بالبتراء", "البتراء"),
    ("كافيهات بعبدون", "عبدون"),
])
def test_area_with_attached_preposition(text, area):
    assert find_neighborhood(text)[0] == area


def test_explicit_maan_area_replaces_previous_amman_area(llm):
    sid = "links-" + uuid.uuid4().hex
    talk(sid, "بدي كافيه بعبدون")
    reply, debug = talk(sid, "مطاعم بوادي موسى")
    assert "وادي موسى" in reply
    assert debug["places"] and all(p["latitude"] < 31 for p in debug["places"])


def test_osm_rows_link_to_their_coordinates():
    df = pd.read_csv(CSV)
    osm = df[df["Place ID"].astype(str).str.startswith("osm_")]
    assert len(osm) > 1000
    for _, r in osm.iterrows():
        assert r["رابط خرائط جوجل"] == f"https://www.google.com/maps/search/?api=1&query={r['Latitude']:.6f},{r['Longitude']:.6f}"


def test_reported_maan_rows_removed():
    df = pd.read_csv(CSV)
    ids = set(df["Place ID"].astype(str))
    assert "osm_node_10059097300" not in ids
    assert "osm_node_1812226719" not in ids
    assert "osm_node_968928150" in ids
