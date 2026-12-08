"""Expose coach storage, timed intermediate checks, and terminal custody receipt."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import bag_manifest, coach_book, hatch_clearance, terminal_receipt, timing_jobs
from domain.contracts import Booking, HatchInput, HistoryInput, ReceiptInput

router = APIRouter(tags=["团体行李开仓接驳"])


@router.get("/coach-trips/{code}")
def itinerary(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return {"trip":coach_book.trip(conn,code),"stops":coach_book.itinerary(conn,code),
                "bays":conn.execute("SELECT * FROM coach_bays WHERE trip=%s ORDER BY bay",(code,)).fetchall()}


@router.post("/baggage-history", status_code=201)
def history(body: HistoryInput, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return timing_jobs.archive(conn,body)


@router.post("/bag-groups", status_code=201)
def book(body: Booking, actor=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return bag_manifest.register(conn,body,actor["username"])


@router.get("/bag-groups/{code}")
def dossier(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return {"group":bag_manifest.find(conn,code),"manifest_tags":bag_manifest.tags(conn,code),
                "mid_hatch":hatch_clearance.record(conn,code),
                "terminal_summary":terminal_receipt.summary(conn,code),
                "terminal_deliveries":terminal_receipt.deliveries(conn,code),
                "bag_trace":terminal_receipt.bag_trace(conn,code)}


@router.post("/bag-groups/{code}/timing", status_code=202)
def estimate(code: str, _actor=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return timing_jobs.submit(conn,code)


@router.post("/bag-groups/{code}/hatch", status_code=201)
def hatch(code: str,body: HatchInput,actor=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return hatch_clearance.open_and_reseal(conn,code,body,actor["username"])


@router.post("/bag-groups/{code}/terminal")
def terminal(code: str,body: ReceiptInput,actor=Depends(allow("admin","operator"))):
    with transaction() as conn:
        return terminal_receipt.accept(conn,code,body,actor["username"])
