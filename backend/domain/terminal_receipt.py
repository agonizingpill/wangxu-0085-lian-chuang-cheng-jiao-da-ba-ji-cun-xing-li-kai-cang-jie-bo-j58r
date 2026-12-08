"""Watch all declared luggage reach its same vehicle's exact terminal only once."""
from core.errors import DomainError
from domain.bag_manifest import exact, find, identity
from domain.coach_book import stop
from domain.hatch_clearance import record


def accept(conn, code, form, actor):
    consignment = find(conn, code, lock=True)
    identity(consignment, form, "terminal_stop")
    departed = record(conn, code)
    if not departed:
        raise DomainError(409, "Complete a witnessed bay opening before terminal transfer")
    exact(conn, consignment, form.accepted_tags)
    destination = stop(conn, consignment["trip"], form.stop)
    if form.accepted_at < max(destination["arrival_at"], departed["sealed_at"]):
        raise DomainError(409, "Physical arrival at the declared terminal must precede acceptance")
    if actor == departed["witnessed_by"]:
        raise DomainError(409, "Terminal receiver must be independent of the intermediate witness")
    receipt = conn.execute(
        """
        INSERT INTO terminal_deliveries(group_code,terminal_ref,accepted_at,bag_count,accepted_by)
        VALUES (%s,%s,%s,%s,%s) RETURNING *
        """, (code,form.terminal_ref,form.accepted_at,len(form.accepted_tags),actor),
    ).fetchone()
    with conn.cursor() as cursor:
        cursor.executemany("INSERT INTO delivered_bag_tags(group_code,bag_tag) VALUES(%s,%s)",
                           [(code, tag) for tag in form.accepted_tags])
    return receipt


def delivery(conn, code):
    return conn.execute("SELECT * FROM terminal_deliveries WHERE group_code=%s", (code,)).fetchone()
