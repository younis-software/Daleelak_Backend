import pytest

from helpers import CENTER, standard_rows, write_csv
from recommendation_engine import RecommendationEngine


@pytest.fixture
def dataset_path(tmp_path):
    return str(write_csv(tmp_path / "places.csv", standard_rows()))


@pytest.fixture
def engine(dataset_path):
    return RecommendationEngine(dataset_path=dataset_path)


@pytest.fixture
def center():
    return {"lat": CENTER[0], "lon": CENTER[1]}

