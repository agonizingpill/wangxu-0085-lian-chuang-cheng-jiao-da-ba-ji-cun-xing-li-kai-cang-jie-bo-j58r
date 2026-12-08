"""Attach discrete completion estimates to one compartment and scheduled stop."""
from core.errors import DomainError
from core.jobs import enqueue
from domain.bag_manifest import find
from domain.coach_book import stop
from domain.handling_hazard import fit


def archive(conn, data):
    return conn.execute(
        """
        INSERT INTO archived_bag_checks(sample_ref,bay,bag_count,seconds_at_risk,completed)
        VALUES(%s,%s,%s,%s,%s) RETURNING *
        """, (data.sample_ref, data.bay, data.bag_count, data.seconds_at_risk, data.completed),
    ).fetchone()


def submit(conn, code):
    find(conn, code)
    return enqueue(conn, "forecast_mid_hatch_check", {"group": code})


def calculate(conn, code):
    consignment = find(conn, code)
    middle = stop(conn, consignment["trip"], consignment["middle_stop"])
    history = conn.execute(
        "SELECT * FROM archived_bag_checks ORDER BY sample_ref LIMIT 1500",
    ).fetchall()
    report = fit(history, consignment["bay"], consignment["declared_bags"])
    dwell = int((middle["departure_at"]-middle["arrival_at"]).total_seconds())
    reserve = report["reserve_seconds"]
    return {"group":code,"bay":consignment["bay"],"stop":middle["stop_code"],"available_seconds":dwell,
            "finding":"ready" if reserve is not None and reserve<=dwell else "hold",**report}


def require(conn, code, job_id):
    job = conn.execute("SELECT kind,status,result FROM jobs WHERE id=%s", (job_id,)).fetchone()
    if not job or job["kind"] != "forecast_mid_hatch_check" or job["status"] != "succeeded":
        raise DomainError(409, "A completed baggage handling estimate is required")
    result = job["result"]
    if result["group"] != code or result["finding"] != "ready":
        raise DomainError(409, "Scheduled stop is shorter than the required baggage check window")
    return result["reserve_seconds"]
