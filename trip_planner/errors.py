class TripPlannerError(Exception):
    code = "trip_planner_error"

    def __init__(self, message, details=None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ConfigError(TripPlannerError):
    code = "config_error"


class DatasetError(TripPlannerError):
    code = "dataset_error"


class RequestError(TripPlannerError):

    code = "invalid_request"

    def __init__(self, issues):
        self.issues = list(issues)
        super().__init__("; ".join(i["message"] for i in self.issues))
