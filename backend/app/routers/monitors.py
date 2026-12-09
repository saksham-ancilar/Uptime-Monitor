import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, literal_column, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Check, Monitor, Outage
from app.schemas import (
    CheckOut,
    MonitorCreate,
    MonitorOut,
    MonitorUpdate,
    OutageOut,
    ResponseTimePoint,
)
from app.stats import build_monitor_views, build_outage_view, response_time_series
from app.tasks import check_monitor

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/monitors", tags=["monitors"])

MAX_CHECKS_RETURNED = 500
MAX_OUTAGES_RETURNED = 500
# A directly queued check that no worker picked up within this many seconds
# is dropped; the scheduler will have queued a newer one by then.
IMMEDIATE_CHECK_EXPIRES = 60


def _get_monitor(monitor_id: int, db: Session) -> Monitor:
    monitor = db.get(Monitor, monitor_id)
    if monitor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Monitor not found")
    return monitor


def _view(db: Session, monitor: Monitor) -> MonitorOut:
    return build_monitor_views(db, [monitor])[0]


def _enqueue_check(monitor_id: int) -> bool:
    """Queue a check to run right now. False if the broker is unreachable."""
    try:
        check_monitor.apply_async(args=[monitor_id], expires=IMMEDIATE_CHECK_EXPIRES, retry=False)
        return True
    except Exception:
        logger.warning("Could not queue a check for monitor %s", monitor_id, exc_info=True)
        return False


def _check_immediately(db: Session, monitor: Monitor) -> None:
    """Check the monitor now, without also letting the scheduler pick it up.

    The direct enqueue gives the user a result within a second or two. If
    the broker cannot be reached, the monitor is marked due instead and the
    scheduler runs the check on its next tick.
    """
    if not _enqueue_check(monitor.id):
        monitor.next_check_at = func.now()
        db.commit()


@router.post("", response_model=MonitorOut, status_code=status.HTTP_201_CREATED)
def create_monitor(payload: MonitorCreate, db: Session = Depends(get_db)) -> MonitorOut:
    """Start monitoring a URL. Its first check runs immediately."""
    monitor = Monitor(
        name=payload.display_name(),
        url=payload.url,
        interval_seconds=payload.interval_seconds,
        # The first check is queued directly below; the scheduler takes over
        # one interval from now.
        next_check_at=func.now() + payload.interval_seconds * literal_column("interval '1 second'"),
    )
    db.add(monitor)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This URL is already being monitored")
    _check_immediately(db, monitor)
    db.refresh(monitor)
    return _view(db, monitor)


@router.get("", response_model=list[MonitorOut])
def list_monitors(db: Session = Depends(get_db)) -> list[MonitorOut]:
    monitors = list(db.scalars(select(Monitor).order_by(Monitor.created_at, Monitor.id)))
    return build_monitor_views(db, monitors)


@router.get("/{monitor_id}", response_model=MonitorOut)
def get_monitor(monitor_id: int, db: Session = Depends(get_db)) -> MonitorOut:
    return _view(db, _get_monitor(monitor_id, db))


@router.patch("/{monitor_id}", response_model=MonitorOut)
def update_monitor(
    monitor_id: int, payload: MonitorUpdate, db: Session = Depends(get_db)
) -> MonitorOut:
    """Rename a monitor, change its interval, or pause / resume it."""
    monitor = _get_monitor(monitor_id, db)
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)

    if "name" in changes:
        monitor.name = changes["name"].strip() or monitor.name
    if "interval_seconds" in changes:
        monitor.interval_seconds = changes["interval_seconds"]
    if "paused" in changes:
        resuming = monitor.paused and not changes["paused"]
        monitor.paused = changes["paused"]
        if resuming:
            # Check straight away instead of waiting out the old schedule.
            monitor.next_check_at = func.now()

    db.commit()
    db.refresh(monitor)
    return _view(db, monitor)


@router.delete("/{monitor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_monitor(monitor_id: int, db: Session = Depends(get_db)) -> Response:
    """Stop monitoring a URL and delete its history."""
    db.delete(_get_monitor(monitor_id, db))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{monitor_id}/check-now", response_model=MonitorOut, status_code=status.HTTP_202_ACCEPTED)
def check_now(monitor_id: int, db: Session = Depends(get_db)) -> MonitorOut:
    """Run a check right now, outside the monitor's normal schedule."""
    monitor = _get_monitor(monitor_id, db)
    if monitor.paused:
        raise HTTPException(status.HTTP_409_CONFLICT, "Monitor is paused; resume it first")
    _check_immediately(db, monitor)
    db.refresh(monitor)
    return _view(db, monitor)


@router.get("/{monitor_id}/checks", response_model=list[CheckOut])
def list_checks(
    monitor_id: int,
    limit: int = Query(default=50, ge=1, le=MAX_CHECKS_RETURNED),
    db: Session = Depends(get_db),
) -> list[Check]:
    """The most recent individual checks, newest first."""
    _get_monitor(monitor_id, db)
    return list(
        db.scalars(
            select(Check)
            .where(Check.monitor_id == monitor_id)
            .order_by(Check.checked_at.desc())
            .limit(limit)
        )
    )


@router.get("/{monitor_id}/response-times", response_model=list[ResponseTimePoint])
def list_response_times(
    monitor_id: int,
    hours: int = Query(default=24, ge=1, le=24 * 30, description="How far back to look"),
    db: Session = Depends(get_db),
) -> list[ResponseTimePoint]:
    """Response-time history for the chart, oldest first.

    Checks are averaged into equal time buckets so the response stays small
    whatever the range: a month of history is ~240 points, not 80,000 rows.
    """
    monitor = _get_monitor(monitor_id, db)
    return response_time_series(
        db,
        monitor_id,
        since=datetime.now(timezone.utc) - timedelta(hours=hours),
        min_bucket_seconds=monitor.interval_seconds,
    )


@router.get("/{monitor_id}/outages", response_model=list[OutageOut])
def list_outages(monitor_id: int, db: Session = Depends(get_db)) -> list[OutageOut]:
    """Every outage of the monitor, newest first. Ongoing ones have no end time."""
    _get_monitor(monitor_id, db)
    outages = db.scalars(
        select(Outage)
        .where(Outage.monitor_id == monitor_id)
        .order_by(Outage.started_at.desc())
        .limit(MAX_OUTAGES_RETURNED)
    ).all()
    now = datetime.now(timezone.utc)
    return [build_outage_view(outage, now) for outage in outages]
