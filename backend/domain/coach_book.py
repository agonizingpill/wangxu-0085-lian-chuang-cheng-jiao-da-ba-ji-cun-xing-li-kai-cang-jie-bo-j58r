"""Resolve actual coach and stop order from the published itinerary."""
from core.errors import DomainError


def trip(conn, code):
    result = conn.execute("SELECT * FROM coach_trips WHERE code=%s", (code,)).fetchone()
    if not result:
        raise DomainError(404, "Coach trip not found")
    return result


def stop(conn, trip_code, point):
    info = conn.execute(
        "SELECT * FROM coach_stops WHERE trip=%s AND stop_code=%s", (trip_code, point),
    ).fetchone()
    if not info:
        raise DomainError(409, "Stop is absent from this physical coach trip")
    return info


def bay(conn, trip_code, bay_code):
    info = conn.execute(
        "SELECT * FROM coach_bays WHERE trip=%s AND bay=%s FOR UPDATE", (trip_code, bay_code),
    ).fetchone()
    if not info:
        raise DomainError(409, "Luggage bay does not belong to this coach")
    return info


def itinerary(conn, code):
    return conn.execute("SELECT * FROM coach_stops WHERE trip=%s ORDER BY sequence", (code,)).fetchall()
