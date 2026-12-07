import os

DEFAULT_CSV = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amman_places_final_v3.csv")


def default_csv_path():
    return os.environ.get("DALEELAK_PLACES_CSV") or DEFAULT_CSV


def load_places(csv_path=None):
    from trip_planner import PlannerConfig
    from trip_planner.dataset import load_dataset

    dataset = load_dataset(PlannerConfig(csv_path=csv_path or default_csv_path()))
    return list(dataset)


def primary_category(place):
    return place.categories[0] if place.categories else None


def place_label(place):
    return place.name_ar or place.name_en or place.place_id
