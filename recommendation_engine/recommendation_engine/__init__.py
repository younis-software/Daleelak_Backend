from .engine import RecommendationEngine
from .errors import ConfigError, DatasetError, RecommendationError, ValidationError
from .loader import ENV_DATASET_PATH, load_places
from .scoring import ScoringConfig
from .taxonomy import Taxonomy

__version__ = "1.0.0"

__all__ = [
    "RecommendationEngine",
    "ScoringConfig",
    "Taxonomy",
    "load_places",
    "ENV_DATASET_PATH",
    "RecommendationError",
    "DatasetError",
    "ConfigError",
    "ValidationError",
    "__version__",
]
