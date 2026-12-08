"""Record the actual opened and resealed interval for the assigned bay."""
from core.errors import DomainError
from domain.bag_manifest import exact, find, identity
from domain.coach_book import stop
from domain.timing_jobs import require


def open_and_reseal(conn, code, form, actor):
    consignment = find(conn, code, lock=True)
    identity(consignment, form, "middle_stop")
    exact(conn, consignment, form.checked_tags)
    window = stop(conn, consignment["trip"], form.stop)
    if form.opened_at < window["arrival_at"] or form.sealed_at > window["departure_at"]:
        raise DomainError(409, "Baggage hatch was opened outside the scheduled stop window")
    minimum = require(conn, code, form.job_id)
    if (form.sealed_at-form.opened_at).total_seconds() < minimum:
        raise DomainError(409, "Actual hatch check is shorter than the eligible modeled window")
    return conn.execute(
        """
        INSERT INTO hatch_openings(group_code,job_id,hatch_ref,opened_at,sealed_at,scanned_count,witnessed_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """, (code,form.job_id,form.hatch_ref,form.opened_at,form.sealed_at,len(form.checked_tags),actor),
    ).fetchone()


def record(conn, code):
    return conn.execute("SELECT * FROM hatch_openings WHERE group_code=%s", (code,)).fetchone()
