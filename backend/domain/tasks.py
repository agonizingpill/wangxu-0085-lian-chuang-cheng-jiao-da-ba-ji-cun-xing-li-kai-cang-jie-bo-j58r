"""Calculate the conditioned mid-route baggage hazard."""
from core.errors import DomainError
from domain.timing_jobs import calculate


def run(conn, kind, payload):
    if kind != "forecast_mid_hatch_check":
        raise DomainError(422, "Unknown coach timing job")
    return calculate(conn, payload["group"])
