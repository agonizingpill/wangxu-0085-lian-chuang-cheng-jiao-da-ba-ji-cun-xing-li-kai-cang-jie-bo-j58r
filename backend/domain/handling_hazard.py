"""Estimate a discrete completion hazard from completed and right-censored audits."""
from hashlib import sha256
import json

from core.errors import DomainError


def band(bags):
    if bags <= 5:
        return "small"
    if bags <= 12:
        return "medium"
    return "large"


def fit(history, slot, bags):
    same_bay = [row for row in history if row["bay"] == slot]
    pool = [row for row in same_bay if band(row["bag_count"]) == band(bags)]
    scope = "bay_and_count_band"
    if len(pool) < 12:
        scope = "bay_fallback"
        pool = same_bay
    if len(pool) < 12 or sum(row["completed"] for row in pool) < 8:
        raise DomainError(409, "Baggage timing needs twelve eligible observations and eight completions")
    survivor, median_time, reserve = 1.0, None, None
    curve = []
    for seconds in range(30, 361, 30):
        at_risk = sum(row["seconds_at_risk"] >= seconds for row in pool)
        if not at_risk:
            break
        complete = sum(row["seconds_at_risk"] == seconds and row["completed"] for row in pool)
        hazard = (complete + .5) / (at_risk + 1)
        survivor *= 1 - hazard
        curve.append({"seconds": seconds, "at_risk": at_risk, "completed": complete,
                      "conditional_hazard": round(hazard, 6), "completion_cdf": round(1-survivor, 6)})
        if median_time is None and survivor <= .5:
            median_time = seconds
        if reserve is None and survivor <= .2:
            reserve = max(60, seconds)
    return {
        "method": "discrete_baggage_completion_hazard", "sample_scope": scope, "window_samples": len(pool),
        "history_sha256": sha256(json.dumps(pool, sort_keys=True).encode()).hexdigest(),
        "median_seconds": median_time, "reserve_seconds": reserve, "curve": curve,
    }
