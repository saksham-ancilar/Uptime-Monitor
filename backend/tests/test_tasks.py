from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app import tasks
from app.checker import CheckResult
from app.models import Check, Monitor, Outage


def _now():
    return datetime.now(timezone.utc)


def _monitor(db, url="https://example.com/", **fields):
    monitor = Monitor(name="example", url=url, **fields)
    db.add(monitor)
    db.commit()
    db.refresh(monitor)
    return monitor


def _result(is_up, at=None, error=None):
    return CheckResult(
        checked_at=at or _now(),
        is_up=is_up,
        status_code=200 if is_up else None,
        response_time_ms=42 if is_up else None,
        error=None if is_up else (error or "Timed out after 10s"),
    )


def _record(db, monitor, result):
    alert = tasks.record_result(
        db, monitor.id, result, failure_threshold=2, retry_interval_seconds=10
    )
    db.refresh(monitor)
    return alert


# --- claim_due_monitors -------------------------------------------------------


def test_claim_takes_due_monitors_and_schedules_their_next_check(db):
    due = _monitor(db, interval_seconds=30, next_check_at=_now() - timedelta(seconds=1))
    _monitor(db, url="https://later.example/", next_check_at=_now() + timedelta(minutes=5))

    claimed = tasks.claim_due_monitors(db)

    assert claimed == [(due.id, 30)]
    db.refresh(due)
    assert timedelta(seconds=25) < due.next_check_at - _now() <= timedelta(seconds=30)


def test_claim_schedules_from_the_due_time_so_the_interval_does_not_drift(db):
    due_at = _now() - timedelta(seconds=4)
    monitor = _monitor(db, interval_seconds=30, next_check_at=due_at)

    tasks.claim_due_monitors(db)

    db.refresh(monitor)
    assert monitor.next_check_at == due_at + timedelta(seconds=30)


def test_claim_restarts_the_schedule_of_a_monitor_that_fell_far_behind(db):
    monitor = _monitor(db, interval_seconds=30, next_check_at=_now() - timedelta(hours=1))

    tasks.claim_due_monitors(db)

    db.refresh(monitor)
    assert timedelta(seconds=25) < monitor.next_check_at - _now() <= timedelta(seconds=30)
    assert tasks.claim_due_monitors(db) == []


def test_claim_does_not_return_the_same_monitor_twice(db):
    _monitor(db, next_check_at=_now() - timedelta(seconds=1))

    assert len(tasks.claim_due_monitors(db)) == 1
    assert tasks.claim_due_monitors(db) == []


def test_claim_skips_paused_monitors(db):
    _monitor(db, paused=True, next_check_at=_now() - timedelta(seconds=1))

    assert tasks.claim_due_monitors(db) == []


# --- record_result ------------------------------------------------------------


def test_successful_check_marks_the_monitor_up_and_stores_the_check(db):
    monitor = _monitor(db)

    alert = _record(db, monitor, _result(True))

    assert alert is None
    assert monitor.status == "up"
    assert monitor.last_response_time_ms == 42
    assert monitor.last_status_code == 200
    assert monitor.last_error is None
    check = db.scalars(select(Check)).one()
    assert check.is_up is True and check.response_time_ms == 42


def test_first_failure_keeps_the_monitor_up_and_brings_the_next_check_forward(db):
    monitor = _monitor(db, status="up", next_check_at=_now() + timedelta(minutes=5))
    failed_at = _now()

    alert = _record(db, monitor, _result(False, at=failed_at))

    assert alert is None
    assert monitor.status == "up"
    assert monitor.consecutive_failures == 1
    assert monitor.next_check_at == failed_at + timedelta(seconds=10)
    assert db.scalars(select(Outage)).all() == []


def test_second_failure_opens_an_outage_starting_at_the_first_failure(db):
    monitor = _monitor(db, status="up")
    first_failure = _now() - timedelta(seconds=10)
    _record(db, monitor, _result(False, at=first_failure))

    alert = _record(db, monitor, _result(False, error="HTTP 503 Service Unavailable"))

    outage = db.scalars(select(Outage)).one()
    assert alert == (outage.id, "down")
    assert monitor.status == "down"
    assert outage.started_at == first_failure
    assert outage.ended_at is None
    assert outage.cause == "HTTP 503 Service Unavailable"


def test_failures_while_down_keep_a_single_open_outage(db):
    monitor = _monitor(db, status="up")
    for _ in range(4):
        _record(db, monitor, _result(False))

    assert len(db.scalars(select(Outage)).all()) == 1
    assert monitor.consecutive_failures == 4


def test_recovery_closes_the_outage_with_its_duration(db):
    monitor = _monitor(db, status="up")
    started = _now() - timedelta(minutes=5)
    _record(db, monitor, _result(False, at=started))
    _record(db, monitor, _result(False, at=started + timedelta(seconds=10)))
    recovered = started + timedelta(seconds=185)

    alert = _record(db, monitor, _result(True, at=recovered))

    outage = db.scalars(select(Outage)).one()
    assert alert == (outage.id, "recovered")
    assert monitor.status == "up"
    assert monitor.consecutive_failures == 0
    assert monitor.first_failure_at is None
    assert outage.ended_at == recovered
    assert outage.duration_seconds == 185


def test_a_second_outage_can_open_after_the_first_has_closed(db):
    monitor = _monitor(db, status="up")
    for is_up in (False, False, True, False, False):
        _record(db, monitor, _result(is_up))

    outages = db.scalars(select(Outage).order_by(Outage.id)).all()
    assert len(outages) == 2
    assert outages[0].ended_at is not None
    assert outages[1].ended_at is None


def test_result_for_a_deleted_monitor_is_ignored(db):
    assert tasks.record_result(
        db, 999, _result(True), failure_threshold=2, retry_interval_seconds=10
    ) is None
    assert db.scalars(select(Check)).all() == []


# --- check_monitor / prune ----------------------------------------------------


def test_check_monitor_task_checks_the_url_and_records_the_result(db, monkeypatch):
    monitor = _monitor(db)
    seen = []

    def fake_check(url, timeout_seconds):
        seen.append(url)
        return _result(True)

    monkeypatch.setattr(tasks, "check_url", fake_check)

    tasks.check_monitor(monitor.id)

    db.refresh(monitor)
    assert seen == ["https://example.com/"]
    assert monitor.status == "up"


def test_check_monitor_task_skips_paused_monitors(db, monkeypatch):
    monitor = _monitor(db, paused=True)
    monkeypatch.setattr(tasks, "check_url", lambda *args: (_ for _ in ()).throw(AssertionError))

    tasks.check_monitor(monitor.id)

    assert db.scalars(select(Check)).all() == []


def test_prune_deletes_only_checks_older_than_the_retention_period(db):
    monitor = _monitor(db)
    db.add_all(
        [
            Check(monitor_id=monitor.id, checked_at=_now() - timedelta(days=31), is_up=True),
            Check(monitor_id=monitor.id, checked_at=_now() - timedelta(days=29), is_up=True),
        ]
    )
    db.commit()

    assert tasks.prune_old_checks() == 1
    assert len(db.scalars(select(Check)).all()) == 1


# --- Slack alerts ---------------------------------------------------------------


class _Settings:
    def __init__(self, webhook_url):
        self.slack_webhook_url = webhook_url


@pytest.fixture
def slack_outbox(monkeypatch):
    """Capture Slack messages instead of sending them; webhook configured."""
    sent = []
    monkeypatch.setattr(tasks, "get_settings", lambda: _Settings("https://hooks.slack.test/secret"))
    monkeypatch.setattr(tasks.slack, "post_message", lambda url, payload: sent.append(payload["text"]))
    return sent


def _outage(db, monitor, *, ended=False, **fields):
    started = _now() - timedelta(minutes=5)
    outage = Outage(
        monitor_id=monitor.id,
        started_at=started,
        ended_at=started + timedelta(seconds=90) if ended else None,
        duration_seconds=90 if ended else None,
        cause="Timed out after 10s",
        **fields,
    )
    db.add(outage)
    db.commit()
    db.refresh(outage)
    return outage


def test_going_down_queues_a_down_alert(db, monkeypatch):
    monitor = _monitor(db, status="up", consecutive_failures=1, first_failure_at=_now())
    queued = []
    monkeypatch.setattr(tasks, "check_url", lambda url, timeout: _result(False))
    monkeypatch.setattr(tasks.send_slack_alert, "delay", lambda *args: queued.append(args))

    tasks.check_monitor(monitor.id)

    outage = db.scalars(select(Outage)).one()
    assert queued == [(outage.id, "down")]


def test_down_alert_is_sent_once_and_recorded(db, slack_outbox):
    outage = _outage(db, _monitor(db))

    assert tasks.send_slack_alert(outage.id, "down") is True
    assert tasks.send_slack_alert(outage.id, "down") is True

    db.refresh(outage)
    assert slack_outbox == ["example is DOWN (https://example.com/)"]
    assert outage.down_alert_sent_at is not None
    assert outage.recovery_alert_sent_at is None


def test_recovery_alert_reports_the_downtime(db, slack_outbox):
    outage = _outage(db, _monitor(db), ended=True, down_alert_sent_at=_now())

    assert tasks.send_slack_alert(outage.id, "recovered") is True

    db.refresh(outage)
    assert slack_outbox == ["example has RECOVERED after 1m 30s (https://example.com/)"]
    assert outage.recovery_alert_sent_at is not None


def test_recovery_alert_is_not_sent_while_the_outage_is_open(db, slack_outbox):
    outage = _outage(db, _monitor(db), down_alert_sent_at=_now())

    assert tasks.send_slack_alert(outage.id, "recovered") is False
    assert slack_outbox == []


def test_failed_delivery_leaves_the_alert_owed_and_hides_the_webhook(db, monkeypatch, caplog):
    outage = _outage(db, _monitor(db))
    monkeypatch.setattr(tasks, "get_settings", lambda: _Settings("https://hooks.slack.test/secret"))

    def fail(url, payload):
        raise httpx.ConnectError(f"cannot connect to {url}")

    monkeypatch.setattr(tasks.slack, "post_message", fail)

    assert tasks.send_slack_alert(outage.id, "down") is False

    db.refresh(outage)
    assert outage.down_alert_sent_at is None
    assert "secret" not in caplog.text


def test_without_a_webhook_the_alert_is_logged_and_marked_done(db, monkeypatch, caplog):
    outage = _outage(db, _monitor(db))
    monkeypatch.setattr(tasks, "get_settings", lambda: _Settings(""))
    monkeypatch.setattr(
        tasks.slack, "post_message", lambda *args: (_ for _ in ()).throw(AssertionError)
    )

    with caplog.at_level("WARNING"):
        assert tasks.send_slack_alert(outage.id, "down") is True

    db.refresh(outage)
    assert outage.down_alert_sent_at is not None
    assert "example is DOWN" in caplog.text


def test_alert_for_a_deleted_outage_is_dropped(db, slack_outbox):
    assert tasks.send_slack_alert(999, "down") is False
    assert slack_outbox == []


def test_recovery_alert_delivers_an_owed_down_alert_first(db, slack_outbox):
    outage = _outage(db, _monitor(db), ended=True)

    assert tasks.send_slack_alert(outage.id, "recovered") is True

    db.refresh(outage)
    assert slack_outbox == [
        "example is DOWN (https://example.com/)",
        "example has RECOVERED after 1m 30s (https://example.com/)",
    ]
    assert outage.down_alert_sent_at is not None
    assert outage.recovery_alert_sent_at is not None


def test_recovery_alert_waits_while_the_down_alert_cannot_be_delivered(db, monkeypatch):
    outage = _outage(db, _monitor(db), ended=True)
    attempts = []
    monkeypatch.setattr(tasks, "get_settings", lambda: _Settings("https://hooks.slack.test/secret"))

    def fail(url, payload):
        attempts.append(payload["text"])
        raise httpx.ConnectError("down")

    monkeypatch.setattr(tasks.slack, "post_message", fail)

    assert tasks.send_slack_alert(outage.id, "recovered") is False

    db.refresh(outage)
    assert attempts == ["example is DOWN (https://example.com/)"]
    assert outage.down_alert_sent_at is None
    assert outage.recovery_alert_sent_at is None


def test_unknown_alert_kind_is_rejected(db):
    with pytest.raises(ValueError):
        tasks.send_slack_alert(1, "exploded")


def test_retry_queues_one_task_per_outage_with_undelivered_alerts(db, monkeypatch):
    monitor = _monitor(db)
    delivered = _outage(db, monitor, ended=True, down_alert_sent_at=_now(), recovery_alert_sent_at=_now())
    recovery_owed = _outage(db, monitor, ended=True, down_alert_sent_at=_now())
    both_owed = _outage(db, monitor, ended=True)
    open_owed = _outage(db, _monitor(db, url="https://other.example/"))
    open_delivered = _outage(db, _monitor(db, url="https://third.example/"), down_alert_sent_at=_now())
    queued = []
    monkeypatch.setattr(tasks.send_slack_alert, "delay", lambda *args: queued.append(args))

    assert tasks.retry_pending_alerts() == 3

    assert sorted(queued) == sorted(
        [
            (recovery_owed.id, "recovered"),
            # Delivers the owed down alert first, then the recovery.
            (both_owed.id, "recovered"),
            (open_owed.id, "down"),
        ]
    )
    assert {delivered.id, open_delivered.id}.isdisjoint(outage_id for outage_id, _ in queued)


def test_retry_gives_up_on_alerts_older_than_a_day(db, monkeypatch):
    monitor = _monitor(db)
    db.add(Outage(monitor_id=monitor.id, started_at=_now() - timedelta(hours=25)))
    db.commit()
    queued = []
    monkeypatch.setattr(tasks.send_slack_alert, "delay", lambda *args: queued.append(args))

    assert tasks.retry_pending_alerts() == 0
    assert queued == []
