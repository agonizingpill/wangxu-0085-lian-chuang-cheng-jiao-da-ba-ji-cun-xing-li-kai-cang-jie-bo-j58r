"""Split terminal custody receipts: receive present bags first, then merge later supplements.

A consignment may arrive in more than one physical vehicle on the same line.  Each receipt
records only the tags physically handed over in that batch; tags still on the way stay on the
original storage folio and are merged in when a later same-line coach reaches the terminal.
Retrying a receipt with the same terminal ref replays the stored result without double signing.
"""
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from core.errors import DomainError
from domain.bag_manifest import find, identity, tags
from domain.coach_book import stop
from domain.hatch_clearance import record


def _carrier_on_same_line(conn, consignment, carrier_plate):
    booked = conn.execute("SELECT line_name FROM coach_trips WHERE code=%s",
                          (consignment["trip"],)).fetchone()
    carrier = conn.execute("SELECT code,line_name FROM coach_trips WHERE plate=%s",
                           (carrier_plate,)).fetchone()
    if carrier is None:
        raise DomainError(409, "Carrier coach is not published on any trip")
    if carrier["line_name"] != booked["line_name"]:
        raise DomainError(409, "Supplement bags must arrive on a coach of the same line")
    return carrier


def _replay(delivery, conn, replayed=True):
    batch_tags = conn.execute(
        "SELECT bag_tag,carrier_plate FROM delivered_bag_tags WHERE delivery_id=%s ORDER BY bag_tag",
        (delivery["delivery_id"],),
    ).fetchall()
    consignment = conn.execute(
        "SELECT code,declared_bags,folio_ref FROM stored_bag_groups WHERE code=%s",
        (delivery["group_code"],),
    ).fetchone()
    body = _receipt_body(conn, delivery["group_code"], consignment, delivery, batch_tags)
    body["replayed"] = replayed
    return JSONResponse(status_code=200 if replayed else 201, content=jsonable_encoder(body))


def _receipt_body(conn, code, consignment, delivery, batch_tags):
    delivered_total = conn.execute(
        "SELECT COUNT(*) AS n FROM delivered_bag_tags WHERE group_code=%s", (code,),
    ).fetchone()["n"]
    outstanding = consignment["declared_bags"] - delivered_total
    return {
        "delivery_id": delivery["delivery_id"],
        "group_code": code,
        "folio_ref": consignment["folio_ref"],
        "terminal_ref": delivery["terminal_ref"],
        "accepted_at": delivery["accepted_at"],
        "accepted_by": delivery["accepted_by"],
        "carrier_plate": delivery["carrier_plate"],
        "batch_bag_count": delivery["bag_count"],
        "delivered_total": delivered_total,
        "declared_bags": consignment["declared_bags"],
        "outstanding_bags": outstanding,
        "complete": outstanding == 0,
        "batch_tags": [{"bag_tag": row["bag_tag"], "carrier_plate": row["carrier_plate"]}
                       for row in batch_tags],
    }


def accept(conn, code, form, actor):
    consignment = find(conn, code, lock=True)
    identity(consignment, form, "terminal_stop")
    _carrier_on_same_line(conn, consignment, form.carrier_plate)

    departed = record(conn, code)
    if not departed:
        raise DomainError(409, "Complete a witnessed bay opening before terminal transfer")
    if actor == departed["witnessed_by"]:
        raise DomainError(409, "Terminal receiver must be independent of the intermediate witness")

    if len(form.accepted_tags) != len(set(form.accepted_tags)):
        raise DomainError(409, "One receipt cannot list the same bag tag more than once")
    manifest = set(tags(conn, code))
    unknown = sorted(set(form.accepted_tags) - manifest)
    if unknown:
        raise DomainError(409, f"Tags are not part of this storage folio: {', '.join(unknown)}")

    # 同一回单编号重试：原样回放，不重复签收、不重复写标签。
    existing = conn.execute(
        "SELECT * FROM terminal_deliveries WHERE terminal_ref=%s", (form.terminal_ref,),
    ).fetchone()
    if existing is not None:
        if existing["group_code"] != code:
            raise DomainError(409, "Terminal receipt ref already belongs to another storage folio")
        stored_tags = {row["bag_tag"] for row in conn.execute(
            "SELECT bag_tag FROM delivered_bag_tags WHERE delivery_id=%s", (existing["delivery_id"],),
        ).fetchall()}
        if (stored_tags != set(form.accepted_tags) or existing["carrier_plate"] != form.carrier_plate
                or existing["accepted_at"] != form.accepted_at or existing["accepted_by"] != actor):
            raise DomainError(409, "Terminal receipt ref was already used with a different handover")
        return _replay(existing, conn)

    already = {row["bag_tag"] for row in conn.execute(
        "SELECT bag_tag FROM delivered_bag_tags WHERE group_code=%s", (code,),
    ).fetchall()}
    duplicated = sorted(already.intersection(form.accepted_tags))
    if duplicated:
        raise DomainError(409, f"These bags were already signed for on this folio: {', '.join(duplicated)}")

    destination = stop(conn, consignment["trip"], form.stop)
    if form.accepted_at < max(destination["arrival_at"], departed["sealed_at"]):
        raise DomainError(409, "Physical arrival at the declared terminal must precede acceptance")
    previous = conn.execute(
        "SELECT MAX(accepted_at) AS latest FROM terminal_deliveries WHERE group_code=%s", (code,),
    ).fetchone()["latest"]
    if previous is not None and form.accepted_at < previous:
        raise DomainError(409, "A supplement receipt cannot predate an earlier terminal receipt")

    delivery = conn.execute(
        """
        INSERT INTO terminal_deliveries(group_code,terminal_ref,accepted_at,bag_count,accepted_by,carrier_plate)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING *
        """, (code, form.terminal_ref, form.accepted_at, len(form.accepted_tags), actor,
              form.carrier_plate),
    ).fetchone()
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO delivered_bag_tags(group_code,bag_tag,delivery_id,carrier_plate) "
            "VALUES(%s,%s,%s,%s)",
            [(code, tag, delivery["delivery_id"], form.carrier_plate) for tag in form.accepted_tags],
        )
    batch_tags = conn.execute(
        "SELECT bag_tag,carrier_plate FROM delivered_bag_tags WHERE delivery_id=%s ORDER BY bag_tag",
        (delivery["delivery_id"],),
    ).fetchall()
    return _replay(delivery, conn, replayed=False)


def deliveries(conn, code):
    rows = conn.execute(
        """
        SELECT d.delivery_id,d.terminal_ref,d.accepted_at,d.accepted_by,d.carrier_plate,d.bag_count,
               json_agg(json_build_object('bag_tag',t.bag_tag,'carrier_plate',t.carrier_plate)
                        ORDER BY t.bag_tag) AS batch_tags
        FROM terminal_deliveries d
        JOIN delivered_bag_tags t ON t.delivery_id=d.delivery_id
        WHERE d.group_code=%s
        GROUP BY d.delivery_id
        ORDER BY d.accepted_at,d.delivery_id
        """, (code,),
    ).fetchall()
    return [
        {**row,
         "batch_tags": [{"bag_tag": item["bag_tag"], "carrier_plate": item["carrier_plate"]}
                        for item in row["batch_tags"]]}
        for row in rows
    ]


def bag_trace(conn, code):
    """Every manifest tag with its physical carrier and final handover outcome."""
    return conn.execute(
        """
        SELECT m.bag_tag,
               CASE WHEN t.bag_tag IS NULL THEN false ELSE true END AS delivered,
               t.carrier_plate,
               d.terminal_ref,
               d.accepted_at,
               d.accepted_by,
               d.delivery_id
        FROM stored_bag_tags m
        LEFT JOIN delivered_bag_tags t ON t.group_code=m.group_code AND t.bag_tag=m.bag_tag
        LEFT JOIN terminal_deliveries d ON d.delivery_id=t.delivery_id
        WHERE m.group_code=%s
        ORDER BY m.bag_tag
        """, (code,),
    ).fetchall()


def summary(conn, code):
    consignment = find(conn, code)
    delivered_total = conn.execute(
        "SELECT COUNT(*) AS n FROM delivered_bag_tags WHERE group_code=%s", (code,),
    ).fetchone()["n"]
    outstanding = consignment["declared_bags"] - delivered_total
    return {
        "declared_bags": consignment["declared_bags"],
        "delivered_total": delivered_total,
        "outstanding_bags": outstanding,
        "complete": outstanding == 0,
        "receipt_count": conn.execute(
            "SELECT COUNT(*) AS n FROM terminal_deliveries WHERE group_code=%s", (code,),
        ).fetchone()["n"],
    }
