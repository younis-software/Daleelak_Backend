import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from search_engine.engine import HybridSearchEngine          # noqa: E402
from search_engine.repository import CsvPlacesRepository     # noqa: E402

CSV_NAME = "amman_places_final_v3.csv"


def find_csv():
    env = os.environ.get("DALEELAK_PLACES_CSV")
    cands = [Path(env)] if env else []
    cands += [ROOT / "data" / CSV_NAME, ROOT / CSV_NAME, Path("/mnt/user-data/uploads") / CSV_NAME]
    return next((c for c in cands if c.exists()), None)


@pytest.fixture(scope="session")
def csv_path():
    p = find_csv()
    if p is None:
        pytest.fail(f"{CSV_NAME} not found. Set DALEELAK_PLACES_CSV=<path to the real places file>.")
    return p


@pytest.fixture(scope="session")
def repo(csv_path):
    return CsvPlacesRepository(csv_path)


@pytest.fixture(scope="session")
def engine(repo):
    return HybridSearchEngine(repo, embeddings="off")


@pytest.fixture(scope="session")
def df(repo):
    return repo.as_dataframe()


def names_of(engine, resp):
    out = []
    for r in resp.results:
        out.append(engine.df.at[engine.repo.index_of(r.place_id), "الاسم بالعربي"])
    return out


def cats_of(engine, resp):
    return [set(engine.df.at[engine.repo.index_of(r.place_id), "categories"]) for r in resp.results]
