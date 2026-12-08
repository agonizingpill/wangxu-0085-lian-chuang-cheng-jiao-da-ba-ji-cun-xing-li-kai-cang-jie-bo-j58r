"""End-to-end rules for split terminal receipts and same-line outstanding-bag supplements."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from core import queue_worker
from main import app

TZ = timezone(timedelta(hours=8))


PASSWORDS = {
    "admin": "admin-wangxu-demo",
    "operator": "operator-wangxu-demo",
    "viewer": "viewer-wangxu-demo",
}


@pytest.fixture
def client():
    with TestClient(app) as live:
        yield live


@pytest.fixture
def tokens(client):
    out = {}
    for username, password in PASSWORDS.items():
        resp = client.post("/auth/login", json={"username": username, "password": password})
        assert resp.status_code == 200, resp.text
        out[username] = resp.json()["access_token"]
    return out


def auth(tokens, *roles):
    return {"Authorization": f"Bearer {tokens[roles[0]]}"}


def drain_jobs():
    for _ in range(10):
        if not queue_worker.perform_one():
            break


def book_group(client, tokens, code, tags, folio):
    resp = client.post(
        "/bag-groups",
        headers=auth(tokens, "operator"),
        json={
            "code": code,
            "trip": "BLUE-L18",
            "bay": "BAY-L",
            "middle_stop": "BEND-MID",
            "terminal_stop": "LAKE-END",
            "declared_bags": len(tags),
            "folio_ref": folio,
            "bag_tags": tags,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def open_hatch(client, tokens, code, tags, witness="operator"):
    job = client.post(f"/bag-groups/{code}/timing", headers=auth(tokens, "operator"))
    assert job.status_code == 202, job.text
    drain_jobs()
    job_id = job.json()["id"]
    detail = client.get(f"/jobs/{job_id}", headers=auth(tokens, "viewer")).json()
    assert detail["status"] == "succeeded", detail
    assert detail["result"]["finding"] == "ready", detail
    reserve = detail["result"]["reserve_seconds"]
    opened = datetime(2026, 11, 30, 10, 6, 0, tzinfo=TZ)
    resp = client.post(
        f"/bag-groups/{code}/hatch",
        headers=auth(tokens, witness),
        json={
            "job_id": job_id,
            "plate": "COACH-48",
            "bay": "BAY-L",
            "stop": "BEND-MID",
            "opened_at": opened.isoformat(),
            "sealed_at": (opened + timedelta(seconds=reserve + 30)).isoformat(),
            "hatch_ref": f"HATCH-{code}",
            "checked_tags": tags,
        },
    )
    assert resp.status_code == 201, resp.text


def sign(client, tokens, code, payload, actor="admin"):
    return client.post(f"/bag-groups/{code}/terminal", headers=auth(tokens, actor), json=payload)


def receipt_payload(tags, ref, carrier="COACH-48", at="2026-11-30T10:58:00+08:00"):
    return {
        "plate": "COACH-48",
        "bay": "BAY-L",
        "stop": "LAKE-END",
        "accepted_at": at,
        "terminal_ref": ref,
        "carrier_plate": carrier,
        "accepted_tags": tags,
    }


def test_partial_then_supplement_completes_the_folio(client, tokens):
    tags = [f"BAG-SPLIT-{i}" for i in range(4)]
    book_group(client, tokens, "GRP-SPLIT", tags, "FOLIO-SPLIT")
    open_hatch(client, tokens, "GRP-SPLIT", tags)

    # 1) 四件只到三件：按实收标签先签，未到件仍挂原单。
    first = sign(client, tokens, "GRP-SPLIT",
                 receipt_payload(tags[:3], "RCP-SPLIT-1"))
    assert first.status_code == 201, first.text
    body = first.json()
    assert body["batch_bag_count"] == 3
    assert body["delivered_total"] == 3
    assert body["outstanding_bags"] == 1
    assert body["complete"] is False
    assert body["replayed"] is False
    assert {t["bag_tag"] for t in body["batch_tags"]} == set(tags[:3])
    assert all(t["carrier_plate"] == "COACH-48" for t in body["batch_tags"])

    # 2) 重试同一张回单：不重复签，原样回放。
    retry = sign(client, tokens, "GRP-SPLIT",
                 receipt_payload(tags[:3], "RCP-SPLIT-1"))
    assert retry.status_code == 200, retry.text
    replay = retry.json()
    assert replay["replayed"] is True
    assert replay["delivery_id"] == body["delivery_id"]
    assert replay["batch_bag_count"] == 3

    dossier = client.get("/bag-groups/GRP-SPLIT", headers=auth(tokens, "viewer")).json()
    assert dossier["terminal_summary"] == {
        "declared_bags": 4, "delivered_total": 3, "outstanding_bags": 1,
        "complete": False, "receipt_count": 1,
    }

    # 3) 已签标签不能在新回单里重复签收。
    duplicate = sign(client, tokens, "GRP-SPLIT",
                     receipt_payload(tags[:2], "RCP-SPLIT-X"))
    assert duplicate.status_code == 409
    assert "already signed" in duplicate.json()["detail"]

    # 4) 同一张回单编号但内容变了：拒绝，防止覆盖原回单。
    tampered = sign(client, tokens, "GRP-SPLIT",
                    receipt_payload(tags[:1], "RCP-SPLIT-1"))
    assert tampered.status_code == 409
    assert "already used" in tampered.json()["detail"]

    # 5) 不同线车不得承运补件。
    wrong_line = sign(client, tokens, "GRP-SPLIT",
                      receipt_payload([tags[3]], "RCP-SPLIT-2", carrier="COACH-49",
                                      at="2026-11-30T12:30:00+08:00"))
    assert wrong_line.status_code == 409
    assert "same line" in wrong_line.json()["detail"]

    # 6) 欠件随同线下一班车（COACH-50，晚 90 分钟）补到，并回原单。
    second = sign(client, tokens, "GRP-SPLIT",
                  receipt_payload([tags[3]], "RCP-SPLIT-2", carrier="COACH-50",
                                  at="2026-11-30T12:30:00+08:00"))
    assert second.status_code == 201, second.text
    merged = second.json()
    assert merged["batch_bag_count"] == 1
    assert merged["carrier_plate"] == "COACH-50"
    assert merged["delivered_total"] == 4
    assert merged["outstanding_bags"] == 0
    assert merged["complete"] is True

    # 7) 案卷可逐件查到实际承运车号与最终签收结果。
    dossier = client.get("/bag-groups/GRP-SPLIT", headers=auth(tokens, "viewer")).json()
    trace = {row["bag_tag"]: row for row in dossier["bag_trace"]}
    assert all(row["delivered"] for row in trace.values())
    assert {trace[t]["carrier_plate"] for t in tags[:3]} == {"COACH-48"}
    assert trace[tags[3]]["carrier_plate"] == "COACH-50"
    assert trace[tags[3]]["terminal_ref"] == "RCP-SPLIT-2"
    assert trace[tags[0]]["terminal_ref"] == "RCP-SPLIT-1"
    assert dossier["terminal_summary"]["receipt_count"] == 2
    refs = [d["terminal_ref"] for d in dossier["terminal_deliveries"]]
    assert refs == ["RCP-SPLIT-1", "RCP-SPLIT-2"]

    # 8) 全量完成后再签任何标签都被拒绝。
    again = sign(client, tokens, "GRP-SPLIT",
                 receipt_payload([tags[0]], "RCP-SPLIT-3", carrier="COACH-50",
                                 at="2026-11-30T12:35:00+08:00"))
    assert again.status_code == 409
    assert "already signed" in again.json()["detail"]


def test_receiver_must_differ_from_mid_hatch_witness(client, tokens):
    tags = [f"BAG-WIT-{i}" for i in range(2)]
    book_group(client, tokens, "GRP-WIT", tags, "FOLIO-WIT")
    # 中途见证人是 admin。
    open_hatch(client, tokens, "GRP-WIT", tags, witness="admin")
    blocked = sign(client, tokens, "GRP-WIT",
                   receipt_payload(tags, "RCP-WIT-1"), actor="admin")
    assert blocked.status_code == 409
    assert "independent" in blocked.json()["detail"]
    # 换一个与见证人不同的终点站员即可签收。
    ok = sign(client, tokens, "GRP-WIT",
              receipt_payload(tags, "RCP-WIT-1"), actor="operator")
    assert ok.status_code == 201, ok.text
    assert ok.json()["complete"] is True


def test_unknown_tag_and_terminal_chronology_are_rejected(client, tokens):
    tags = [f"BAG-CHK-{i}" for i in range(2)]
    book_group(client, tokens, "GRP-CHK", tags, "FOLIO-CHK")
    open_hatch(client, tokens, "GRP-CHK", tags)

    unknown = sign(client, tokens, "GRP-CHK",
                   receipt_payload(tags + ["BAG-NOPE"], "RCP-CHK-1"))
    assert unknown.status_code == 409
    assert "not part of this storage folio" in unknown.json()["detail"]

    early = sign(client, tokens, "GRP-CHK",
                 receipt_payload(tags, "RCP-CHK-2", at="2026-11-30T10:50:00+08:00"))
    assert early.status_code == 409
    assert "arrival" in early.json()["detail"]


def test_supplement_cannot_predate_earlier_receipt(client, tokens):
    tags = [f"BAG-TIME-{i}" for i in range(3)]
    book_group(client, tokens, "GRP-TIME", tags, "FOLIO-TIME")
    open_hatch(client, tokens, "GRP-TIME", tags)
    first = sign(client, tokens, "GRP-TIME",
                 receipt_payload(tags[:2], "RCP-TIME-1", at="2026-11-30T11:00:00+08:00"))
    assert first.status_code == 201
    backdated = sign(
        client, tokens, "GRP-TIME",
        receipt_payload([tags[2]], "RCP-TIME-2", at="2026-11-30T10:59:00+08:00"),
    )
    assert backdated.status_code == 409
    assert "predate" in backdated.json()["detail"]


def test_full_single_receipt_still_supported(client, tokens):
    tags = [f"BAG-FULL-{i}" for i in range(4)]
    book_group(client, tokens, "GRP-FULL", tags, "FOLIO-FULL")
    open_hatch(client, tokens, "GRP-FULL", tags)
    ok = sign(client, tokens, "GRP-FULL", receipt_payload(tags, "RCP-FULL-1"))
    assert ok.status_code == 201, ok.text
    body = ok.json()
    assert body["batch_bag_count"] == 4
    assert body["outstanding_bags"] == 0
    assert body["complete"] is True


def test_viewer_cannot_sign_and_duplicate_tags_rejected(client, tokens):
    tags = [f"BAG-AUTH-{i}" for i in range(2)]
    book_group(client, tokens, "GRP-AUTH", tags, "FOLIO-AUTH")
    open_hatch(client, tokens, "GRP-AUTH", tags)
    forbidden = client.post(
        "/bag-groups/GRP-AUTH/terminal",
        headers=auth(tokens, "viewer"),
        json=receipt_payload(tags, "RCP-AUTH-1"),
    )
    assert forbidden.status_code == 403

    duplicated = sign(
        client, tokens, "GRP-AUTH",
        receipt_payload([tags[0], tags[0]], "RCP-AUTH-2"),
    )
    assert duplicated.status_code == 409
    assert "more than once" in duplicated.json()["detail"]
