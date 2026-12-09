"""Background tasks: scheduling checks, running them, alerting and cleaning up."""

import logging
from datetime import timedelta

import httpx
from sqlalchemy import case, delete, func, literal_column, or_, select, update
from sqlalchemy.orm import Session

from app import slack
from app.celery_app import celery_app
from app.checker import CheckResult, check_url
from app.config import get_settings
from app.db import SessionLocal
from app.models import Check, Monitor, Outage
from app.slack import ALERT_DOWN, ALERT_RECOVERED
from app.transitions import MonitorState, apply_check

logger = logging.getLogger(__name__)

# Alerts still undelivered after this long are given up on.
ALERT_RETRY_WINDOW = timedelta(hours=24)

_ONE_SECOND = literal_column("interval '1 second'")


def claim_due_monitors(db: Session) -> list[tuple[int, int]]:
    """Atomically take every monitor whose check is due.

    The single UPDATE both selects the due monitors and moves their
    ``next_check_at`` one interval ahead, so no monitor can be claimed twice
    even if several dispatchers run at once. Returns (id, interval) pairs.

    The next check is scheduled from the previous due time, not from now, so
    the few seconds between dispatcher ticks do not accumulate into drift.
    A monitor that fell far behind (for example after downtime) restarts
    its schedule from now instead of firing a burst of catch-up checks.
    """
    interval = Monitor.interval_seconds * _ONE_SECOND
    on_schedule = Monitor.next_check_at + interval
    rows = db.execute(
        update(Monitor)
        .where(Monitor.next_check_at <= func.now(), Monitor.paused.is_(False))
        .values(
            next_check_at=case(
                (on_schedule > func.now(), on_schedule),
                else_=func.now() + interval,
            )
        )
        .returning(Monitor.id, Monitor.interval_seconds)
    ).all()
    db.commit()
    return [(row.id, row.interval_seconds) for row in rows]


def record_result(
    db: Session,
    monitor_id: int,
    result: CheckResult,
    *,
    failure_threshold: int,
    retry_interval_seconds: int,
) -> tuple[int, str] | None:
    """Store a check result and apply its effect on the monitor.

    The check row, the monitor update and any outage change are written in
    one transaction, with the monitor row locked so two results for the same
    site cannot interleave. Returns ``(outage_id, kind)`` when the status
    changed and an alert is owed, otherwise None.
    """
    monitor = db.execute(
        select(Monitor).where(Monitor.id == monitor_id).with_for_update()
    ).scalar_one_or_none()
    if monitor is None:
        # Deleted while the check was in flight.
        db.rollback()
        return None

    transition = apply_check(
        MonitorState(
            status=monitor.status,
            consecutive_failures=monitor.consecutive_failures,
            first_failure_at=monitor.first_failure_at,
        ),
        is_up=result.is_up,
        checked_at=result.checked_at,
        failure_threshold=failure_threshold,
    )

    db.add(
        Check(
            monitor_id=monitor.id,
            checked_at=result.checked_at,
            is_up=result.is_up,
            status_code=result.status_code,
            response_time_ms=result.response_time_ms,
            error=result.error,
        )
    )

    monitor.status = transition.status
    monitor.consecutive_failures = transition.consecutive_failures
    monitor.first_failure_at = transition.first_failure_at
    monitor.last_checked_at = result.checked_at
    monitor.last_response_time_ms = result.response_time_ms
    monitor.last_status_code = result.status_code
    monitor.last_error = result.error

    if transition.recheck_soon:
        soon = result.checked_at + timedelta(seconds=retry_interval_seconds)
        if monitor.next_check_at > soon:
            monitor.next_check_at = soon

    alert: tuple[int, str] | None = None

    if transition.open_outage_at is not None:
        outage = Outage(
            monitor_id=monitor.id,
            started_at=transition.open_outage_at,
            cause=result.error,
        )
        db.add(outage)
        db.flush()
        alert = (outage.id, ALERT_DOWN)

    if transition.close_outage_at is not None:
        outage = db.execute(
            select(Outage).where(Outage.monitor_id == monitor.id, Outage.ended_at.is_(None))
        ).scalar_one_or_none()
        if outage is not None:
            ended_at = max(transition.close_outage_at, outage.started_at)
            outage.ended_at = ended_at
            outage.duration_seconds = int((ended_at - outage.started_at).total_seconds())
            alert = (outage.id, ALERT_RECOVERED)

    db.commit()
    return alert


@celery_app.task(name="app.tasks.dispatch_due_checks")
def dispatch_due_checks() -> int:
    """Queue one check for every monitor that is due. Run by beat."""
    with SessionLocal() as db:
        due = claim_due_monitors(db)
    for monitor_id, interval_seconds in due:
        # A check that waited longer than its interval is stale: the next
        # dispatch already queued a fresh one.
        check_monitor.apply_async(args=[monitor_id], expires=interval_seconds)
    if due:
        logger.info("Dispatched %d check(s)", len(due))
    return len(due)


@celery_app.task(name="app.tasks.check_monitor")
def check_monitor(monitor_id: int) -> None:
    """Check one website and record the outcome."""
    settings = get_settings()

    with SessionLocal() as db:
        monitor = db.get(Monitor, monitor_id)
        if monitor is None or monitor.paused:
            return
        url = monitor.url

    # The HTTP request runs outside any transaction so a slow site never
    # holds a database connection or lock.
    result = check_url(url, settings.check_timeout_seconds)

    with SessionLocal() as db:
        alert = record_result(
            db,
            monitor_id,
            result,
            failure_threshold=settings.failure_threshold,
            retry_interval_seconds=settings.retry_interval_seconds,
        )

    logger.info(
        "Checked %s: %s (%s)",
        url,
        "up" if result.is_up else "FAILED",
        f"{result.response_time_ms} ms" if result.is_up else result.error,
    )
    if alert is not None:
        outage_id, kind = alert
        logger.warning("Monitor %s (%s) is now %s (outage %s)", monitor_id, url, kind, outage_id)
        send_slack_alert.delay(outage_id, kind)


def _deliver(db: Session, outage: Outage, kind: str, webhook_url: str) -> bool:
    """Send one alert for a locked outage row and record that it was sent.

    Without a webhook the alert is logged and counts as delivered, so adding
    a webhook later does not replay old alerts. Returns False if Slack did
    not accept the message.
    """
    monitor = outage.monitor
    payload = slack.build_message(
        kind,
        name=monitor.name,
        url=monitor.url,
        started_at=outage.started_at,
        ended_at=outage.ended_at,
        duration_seconds=outage.duration_seconds,
        cause=outage.cause,
    )

    if not webhook_url:
        logger.warning("SLACK_WEBHOOK_URL is not set; alert not sent: %s", payload["text"])
    else:
        try:
            slack.post_message(webhook_url, payload)
        except httpx.HTTPError as exc:
            # The exception text contains the webhook URL, which is a secret,
            # so only its type and status are logged.
            status = getattr(getattr(exc, "response", None), "status_code", None)
            logger.error(
                "Slack alert failed (%s%s), will retry: %s",
                type(exc).__name__,
                f", HTTP {status}" if status else "",
                payload["text"],
            )
            return False
        logger.info("Slack alert sent: %s", payload["text"])

    if kind == ALERT_DOWN:
        outage.down_alert_sent_at = func.now()
    else:
        outage.recovery_alert_sent_at = func.now()
    # Committed straight away: a message Slack has accepted must never be
    # sent again, whatever happens next.
    db.commit()
    return True


@celery_app.task(name="app.tasks.send_slack_alert")
def send_slack_alert(outage_id: int, kind: str) -> bool:
    """Tell Slack that a site went down or recovered.

    Delivery is recorded on the outage row, which makes this safe to call
    any number of times: an alert that was already delivered is skipped.
    Returns True once the alert is delivered, False while it is still owed
    (``retry_pending_alerts`` tries again every minute).

    A recovery alert first delivers the down alert if that is still owed,
    so Slack never shows "recovered" before "down" for the same outage.
    """
    if kind not in (ALERT_DOWN, ALERT_RECOVERED):
        raise ValueError(f"Unknown alert kind: {kind!r}")
    webhook_url = get_settings().slack_webhook_url

    with SessionLocal() as db:

        def locked_outage() -> Outage | None:
            # The row lock stops two workers from sending the same alert.
            return db.execute(
                select(Outage).where(Outage.id == outage_id).with_for_update()
            ).scalar_one_or_none()

        outage = locked_outage()
        if outage is None:
            return False

        if outage.down_alert_sent_at is None:
            if not _deliver(db, outage, ALERT_DOWN, webhook_url):
                db.rollback()
                return False
            # The commit released the lock; take it again before going on.
            outage = locked_outage()
            if outage is None:
                return False
        if kind == ALERT_DOWN:
            return True

        if outage.recovery_alert_sent_at is not None:
            return True
        if outage.ended_at is None:
            return False
        if not _deliver(db, outage, ALERT_RECOVERED, webhook_url):
            db.rollback()
            return False
        return True


@celery_app.task(name="app.tasks.retry_pending_alerts")
def retry_pending_alerts() -> int:
    """Queue again every recent alert that has not been delivered. Run by beat."""
    with SessionLocal() as db:
        rows = db.execute(
            select(Outage.id, Outage.ended_at, Outage.recovery_alert_sent_at)
            .where(
                Outage.started_at >= func.now() - ALERT_RETRY_WINDOW,
                or_(
                    Outage.down_alert_sent_at.is_(None),
                    Outage.ended_at.is_not(None) & Outage.recovery_alert_sent_at.is_(None),
                ),
            )
            .order_by(Outage.started_at)
        ).all()

    for row in rows:
        # A recovery alert also delivers a down alert that is still owed, so
        # one task per outage is enough and the two stay in order.
        recovered = row.ended_at is not None and row.recovery_alert_sent_at is None
        send_slack_alert.delay(row.id, ALERT_RECOVERED if recovered else ALERT_DOWN)
    if rows:
        logger.info("Re-queued undelivered alerts for %d outage(s)", len(rows))
    return len(rows)


@celery_app.task(name="app.tasks.prune_old_checks")
def prune_old_checks() -> int:
    """Delete check history older than the retention period. Run daily by beat."""
    retention_days = get_settings().check_retention_days
    with SessionLocal() as db:
        deleted = db.execute(
            delete(Check).where(
                Check.checked_at < func.now() - retention_days * literal_column("interval '1 day'")
            )
        ).rowcount
        db.commit()
    logger.info("Pruned %d check(s) older than %d days", deleted, retention_days)
    return deleted
