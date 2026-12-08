"""Reserve a compartment for one immutable count and exact bag tags."""
from core.errors import DomainError
from domain.coach_book import bay, stop, trip
from domain.contracts import StopRole


def register(conn, item, actor):
    trip(conn, item.trip)
    middle, terminal = (stop(conn, item.trip, point) for point in (item.middle_stop, item.terminal_stop))
    if (middle["stop_role"] != StopRole.MIDDLE or terminal["stop_role"] != StopRole.TERMINAL
            or middle["sequence"] >= terminal["sequence"]):
        raise DomainError(409, "Use the coach's later terminal and its own intermediate checkpoint")
    slot = bay(conn, item.trip, item.bay)
    if len(item.bag_tags) != item.declared_bags or len(set(item.bag_tags)) != item.declared_bags:
        raise DomainError(409, "Declared baggage count must match distinct serial tags")
    occupied = conn.execute(
        "SELECT COALESCE(SUM(declared_bags),0) AS n FROM stored_bag_groups WHERE trip=%s AND bay=%s",
        (item.trip, item.bay),
    ).fetchone()["n"]
    if occupied + item.declared_bags > slot["tag_capacity"]:
        raise DomainError(409, "This coach compartment does not have space for the entire group")
    record = conn.execute(
        """
        INSERT INTO stored_bag_groups(code,trip,bay,middle_stop,terminal_stop,declared_bags,folio_ref,placed_by)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """, (item.code,item.trip,item.bay,item.middle_stop,item.terminal_stop,item.declared_bags,item.folio_ref,actor),
    ).fetchone()
    with conn.cursor() as cursor:
        cursor.executemany("INSERT INTO stored_bag_tags(group_code,bag_tag) VALUES(%s,%s)",
                           [(item.code, tag) for tag in item.bag_tags])
    return record


def find(conn, code, lock=False):
    query = "SELECT g.*,t.plate FROM stored_bag_groups g JOIN coach_trips t ON t.code=g.trip WHERE g.code=%s"
    if lock:
        query += " FOR UPDATE OF g"
    row = conn.execute(query, (code,)).fetchone()
    if not row:
        raise DomainError(404, "Baggage group not found")
    return row


def tags(conn, code):
    return [row["bag_tag"] for row in conn.execute(
        "SELECT bag_tag FROM stored_bag_tags WHERE group_code=%s ORDER BY bag_tag", (code,),
    ).fetchall()]


def exact(conn, record, observed):
    if len(observed) != record["declared_bags"] or set(observed) != set(tags(conn, record["code"])):
        raise DomainError(409, "All exact declared bag tags must be physically accounted for")


def identity(record, form, route_stop):
    if (record["plate"], record["bay"], record[route_stop]) != (form.plate, form.bay, form.stop):
        raise DomainError(409, "Coach plate, compartment and booked stop must match this bag group")
