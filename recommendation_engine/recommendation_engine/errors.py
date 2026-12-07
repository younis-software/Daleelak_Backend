class RecommendationError(Exception):
    pass


class DatasetError(RecommendationError):
    pass


class ConfigError(RecommendationError):
    pass


class ValidationError(RecommendationError, ValueError):
    pass
