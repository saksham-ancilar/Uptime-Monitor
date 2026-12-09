"""Read-side queries behind the status page."""

import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Check, Monitor, Outage
from app.schemas import MonitorOut, OutageOut, RecentCheck, ResponseTimePoint, Uptime

RECENT_CHECKS_LIMIT = 30
MAX_CHART_POINTS = 240

_WINDOWS = {
    "last_24h": timedelta(hours=24),
    "last_7d": timedelta(days=7),
    "last_30d": timedelta(days=30),
}


def _percentage(up: int, total: int) -> float | None:
    return round(100 * up / total, 2) if total else None


def uptime_by_monitor(db: Session, monitor_ids: list[int]) -> dict[int, Uptime]:
    """Uptime percentages for many monitors in a single query."""
    now = datetime.now(timezone.utc)
    columns = []
    for label, window in _WINDOWS.items():
        in_window = Check.checked_at >= now - window
        columns.append(func.count().filter(in_window).label(f"{label}_total"))
        columns.append(func.count().filter(in_window, Check.is_up).label(f"{label}_up"))

    rows = db.execute(
        select(Check.monitor_id, *columns)
        .where(
            Check.monitor_id.in_(monitor_ids),
            Check.checked_at >= now - max(_WINDOWS.values()),
        )
        .group_by(Check.monitor_id)
    ).mappings()

    result = {
        row["monitor_id"]: Uptime(
            **{
                label: _percentage(row[f"{label}_up"], row[f"{label}_total"])
                for label in _WINDOWS
            }
        )
        for row in rows
    }
    empty = Uptime(last_24h=None, last_7d=None, last_30d=None)
    return {monitor_id: result.get(monitor_id, empty) for monitor_id in monitor_ids}


def recent_checks_by_monitor(db: Session, monitor_ids: list[int]) -> dict[int, list[RecentCheck]]:
    """The latest checks of each monitor, oldest first."""
    position = (
        func.row_number()
        .over(partition_by=Check.monitor_id, order_by=Check.checked_at.desc())
        .label("position")
    )
    ranked = (
        select(Check.monitor_id, Check.checked_at, Check.is_up, Check.response_time_ms, position)
        .where(Check.monitor_id.in_(monitor_ids))
        .subquery()
    )
    rows = db.execute(
        select(ranked)
        .where(ranked.c.position <= RECENT_CHECKS_LIMIT)
        .order_by(ranked.c.monitor_id, ranked.c.checked_at)
    )

    result: dict[int, list[RecentCheck]] = defaultdict(list)
    for row in rows:
        result[row.monitor_id].append(
            RecentCheck(
                checked_at=row.checked_at,
                is_up=row.is_up,
                response_time_ms=row.response_time_ms,
            )
        )
    return result


def open_outage_start_by_monitor(db: Session, monitor_ids: list[int]) -> dict[int, datetime]:
    rows = db.execute(
        select(Outage.monitor_id, Outage.started_at).where(
            Outage.monitor_id.in_(monitor_ids), Outage.ended_at.is_(None)
        )
    )
    return {row.monitor_id: row.started_at for row in rows}


def build_monitor_views(db: Session, monitors: list[Monitor]) -> list[MonitorOut]:
    """Combine monitors with their uptime, recent checks and open outage."""
    if not monitors:
        return []
    ids = [monitor.id for monitor in monitors]
    uptime = uptime_by_monitor(db, ids)
    recent = recent_checks_by_monitor(db, ids)
    down_since = open_outage_start_by_monitor(db, ids)

    return [
        MonitorOut(
            id=monitor.id,
            name=monitor.name,
            url=monitor.url,
            interval_seconds=monitor.interval_seconds,
            paused=monitor.paused,
            status=monitor.status,
            last_checked_at=monitor.last_checked_at,
            last_response_time_ms=monitor.last_response_time_ms,
            last_status_code=monitor.last_status_code,
            last_error=monitor.last_error,
            created_at=monitor.created_at,
            down_since=down_since.get(monitor.id),
            uptime=uptime[monitor.id],
            recent_checks=recent.get(monitor.id, []),
        )
        for monitor in monitors
    ]


def response_time_series(
    db: Session,
    monitor_id: int,
    *,
    since: datetime,
    min_bucket_seconds: int,
    max_points: int = MAX_CHART_POINTS,
) -> list[ResponseTimePoint]:
    """Checks since ``since``, aggregated into at most ``max_points`` buckets.

    Buckets are sized to the history that exists, not to the requested
    range: a site added ten minutes ago gets fine-grained points even when
    the last 30 days are asked for, instead of one coarse bucket.
    """
    first_check_at = db.scalar(
        select(func.min(Check.checked_at)).where(
            Check.monitor_id == monitor_id, Check.checked_at >= since
        )
    )
    if first_check_at is None:
        return []
    since = first_check_at
    now = datetime.now(timezone.utc)
    span_seconds = max(1, int((now - since).total_seconds()))
    bucket_seconds = max(min_bucket_seconds, math.ceil(span_seconds / max_points))

    bucketed = (
        select(
            func.date_bin(timedelta(seconds=bucket_seconds), Check.checked_at, since).label(
                "bucket_start"
            ),
            Check.is_up,
            Check.response_time_ms,
        )
        .where(Check.monitor_id == monitor_id, Check.checked_at >= since)
        .subquery()
    )
    rows = db.execute(
        select(
            bucketed.c.bucket_start,
            func.avg(bucketed.c.response_time_ms).filter(bucketed.c.is_up).label("avg_ms"),
            func.max(bucketed.c.response_time_ms).filter(bucketed.c.is_up).label("max_ms"),
            func.count().label("checks"),
            func.count().filter(bucketed.c.is_up.is_(False)).label("failed"),
        )
        .group_by(bucketed.c.bucket_start)
        .order_by(bucketed.c.bucket_start)
    )
    return [
        ResponseTimePoint(
            bucket_start=row.bucket_start,
            avg_response_time_ms=None if row.avg_ms is None else round(float(row.avg_ms), 1),
            max_response_time_ms=row.max_ms,
            checks=row.checks,
            failed=row.failed,
        )
        for row in rows
    ]


def build_outage_view(outage: Outage, now: datetime | None = None) -> OutageOut:
    now = now or datetime.now(timezone.utc)
    ongoing = outage.ended_at is None
    if ongoing:
        duration = max(0, int((now - outage.started_at).total_seconds()))
    else:
        duration = outage.duration_seconds or 0
    return OutageOut(
        id=outage.id,
        started_at=outage.started_at,
        ended_at=outage.ended_at,
        duration_seconds=duration,
        ongoing=ongoing,
        cause=outage.cause,
    )
