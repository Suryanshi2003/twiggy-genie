"""Order lifecycle rules: PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED."""

from datetime import datetime

from app.config import settings
from app.timeutil import as_utc, utcnow

STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
TERMINAL = {"DELIVERED", "CANCELLED"}
CANCELLABLE = {"PLACED", "ACCEPTED", "PREPARING"}

_status_to_idx = {s: i for i, s in enumerate(STAGES)}


def stage_seconds() -> float:
    return max(1.0, float(settings.simulator_stage_seconds))


def compute_status(placed_at: datetime, now: datetime | None = None) -> tuple[str, int, float | None]:
    """Deterministic status from elapsed time since placement.

    Returns (status, stage_index, seconds_until_next_change or None when final).
    """
    now = now or utcnow()
    placed = as_utc(placed_at)
    elapsed = max(0.0, (now - placed).total_seconds())
    step = stage_seconds()
    idx = min(len(STAGES) - 1, int(elapsed // step))
    next_change = None if idx == len(STAGES) - 1 else step * (idx + 1) - elapsed
    return STAGES[idx], idx, next_change


def expected_timeline(placed_at: datetime, status: str, *, now: datetime | None = None) -> list[dict]:
    """Transitions that must have happened by `now` for this order."""
    placed = as_utc(placed_at)
    now = now or utcnow()
    step = stage_seconds()
    if status == "CANCELLED":
        live, _, _ = compute_status(placed_at, now)
        upto = _status_to_idx.get(live, 0)
        return [{"status": s, "at": (placed + _seconds(i * step)).isoformat()} for i, s in enumerate(STAGES[: upto + 1])]
    live, idx, _ = compute_status(placed_at, now)
    return [{"status": s, "at": (placed + _seconds(i * step)).isoformat()} for i, s in enumerate(STAGES[: idx + 1])]


def _seconds(value: float):
    from datetime import timedelta

    return timedelta(seconds=value)


def sync_order_status(order, now: datetime | None = None) -> tuple[bool, str, str]:
    """Bring the stored status/timeline in line with the clock. No commit here.

    Returns (changed, old_status, new_status). Cancelled/delivered orders stay put.
    """
    if order.status in TERMINAL:
        return False, order.status, order.status
    now = now or utcnow()
    placed = as_utc(order.placed_at)
    live, idx, _ = compute_status(placed, now)
    old_status = order.status
    if live == old_status:
        return False, old_status, old_status

    timeline = list(order.timeline or [])
    seen = {t.get("status") for t in timeline if isinstance(t, dict)}
    step = stage_seconds()
    old_idx = _status_to_idx.get(old_status, 0)
    for i in range(old_idx + 1, idx + 1):
        status = STAGES[i]
        if status not in seen:
            at = placed + _seconds(i * step)
            timeline.append({"status": status, "at": at.isoformat()})
    order.status = live
    order.timeline = timeline
    order.updated_at = now
    return True, old_status, live


def timeline_with_missing(order, now: datetime | None = None) -> list[dict]:
    """Stored timeline, plus any stage transitions implied by the clock."""
    timeline = [dict(t) for t in (order.timeline or [])]
    seen = {t.get("status") for t in timeline}
    placed = as_utc(order.placed_at)
    step = stage_seconds()
    live, idx, _ = compute_status(placed, now)
    max_idx = idx if order.status != "CANCELLED" else max([_status_to_idx.get(s, 0) for s in seen] or [0])
    for i, status in enumerate(STAGES[: max_idx + 1]):
        if status not in seen:
            timeline.append({"status": status, "at": (placed + _seconds(i * step)).isoformat()})
    timeline.sort(key=lambda t: (_status_to_idx.get(t.get("status"), len(STAGES)), t.get("at") or ""))
    return timeline
