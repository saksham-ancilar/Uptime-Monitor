from datetime import datetime, timedelta, timezone

import pytest

from app.models import Check, Monitor, Outage


def _create(client, url="https://example.com", **extra):
    response = client.post("/api/monitors", json={"url": url, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def _now():
    return datetime.now(timezone.utc)


# --- health -----------------------------------------------------------------


def test_health_reports_database_and_redis(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "redis": "ok"}


# --- create -----------------------------------------------------------------


def test_create_monitor_uses_defaults(client):
    monitor = _create(client)

    assert monitor["url"] == "https://example.com/"
    assert monitor["name"] == "example.com"
    assert monitor["interval_seconds"] == 60
    assert monitor["status"] == "pending"
    assert monitor["paused"] is False
    assert monitor["down_since"] is None
    assert monitor["recent_checks"] == []
    assert monitor["uptime"] == {"last_24h": None, "last_7d": None, "last_30d": None}


def test_create_monitor_accepts_name_and_interval(client):
    monitor = _create(client, name="  My site  ", interval_seconds=300)

    assert monitor["name"] == "My site"
    assert monitor["interval_seconds"] == 300


def test_create_monitor_adds_https_to_a_bare_host(client):
    assert _create(client, url="example.org/status")["url"] == "https://example.org/status"


@pytest.mark.parametrize("url", ["", "   ", "ftp://example.com", "javascript:alert(1)", "http://"])
def test_create_monitor_rejects_invalid_urls(client, url):
    assert client.post("/api/monitors", json={"url": url}).status_code == 422


def test_create_monitor_rejects_unsupported_interval(client):
    response = client.post(
        "/api/monitors", json={"url": "https://example.com", "interval_seconds": 7}
    )
    assert response.status_code == 422


def test_create_monitor_rejects_duplicate_url(client):
    _create(client)

    response = client.post("/api/monitors", json={"url": "example.com"})

    assert response.status_code == 409
    assert "already" in response.json()["detail"]


# --- read -------------------------------------------------------------------


def test_list_monitors_returns_them_in_creation_order(client):
    _create(client, url="https://a.example")
    _create(client, url="https://b.example")

    names = [monitor["name"] for monitor in client.get("/api/monitors").json()]

    assert names == ["a.example", "b.example"]


def test_get_monitor_returns_404_for_unknown_id(client):
    assert client.get("/api/monitors/999").status_code == 404


def test_monitor_view_includes_uptime_and_recent_checks(client, db):
    monitor_id = _create(client)["id"]
    now = _now()
    # Three checks in the last day (two up), plus an older failure that only
    # counts towards the 7 and 30 day windows.
    db.add_all(
        [
            Check(monitor_id=monitor_id, checked_at=now - timedelta(days=3), is_up=False),
            Check(monitor_id=monitor_id, checked_at=now - timedelta(minutes=3), is_up=True, response_time_ms=120),
            Check(monitor_id=monitor_id, checked_at=now - timedelta(minutes=2), is_up=False, error="timeout"),
            Check(monitor_id=monitor_id, checked_at=now - timedelta(minutes=1), is_up=True, response_time_ms=95),
        ]
    )
    db.commit()

    monitor = client.get(f"/api/monitors/{monitor_id}").json()

    assert monitor["uptime"] == {"last_24h": 66.67, "last_7d": 50.0, "last_30d": 50.0}
    assert [check["is_up"] for check in monitor["recent_checks"]] == [False, True, False, True]
    assert monitor["recent_checks"][-1]["response_time_ms"] == 95


def test_recent_checks_are_capped_at_thirty_per_monitor(client, db):
    first = _create(client, url="https://a.example")["id"]
    second = _create(client, url="https://b.example")["id"]
    now = _now()
    for monitor_id in (first, second):
        db.add_all(
            Check(monitor_id=monitor_id, checked_at=now - timedelta(minutes=i), is_up=True)
            for i in range(40)
        )
    db.commit()

    monitors = client.get("/api/monitors").json()

    assert [len(monitor["recent_checks"]) for monitor in monitors] == [30, 30]
    times = [check["checked_at"] for check in monitors[0]["recent_checks"]]
    assert times == sorted(times)


def test_down_since_is_the_start_of_the_open_outage(client, db):
    monitor_id = _create(client)["id"]
    started = _now() - timedelta(minutes=10)
    db.add(Outage(monitor_id=monitor_id, started_at=started))
    db.commit()

    monitor = client.get(f"/api/monitors/{monitor_id}").json()

    assert datetime.fromisoformat(monitor["down_since"]) == started


# --- update / delete ----------------------------------------------------------


def test_update_monitor_changes_interval_and_name(client):
    monitor_id = _create(client)["id"]

    response = client.patch(
        f"/api/monitors/{monitor_id}", json={"interval_seconds": 30, "name": "Renamed"}
    )

    assert response.status_code == 200
    assert response.json()["interval_seconds"] == 30
    assert response.json()["name"] == "Renamed"


def test_resuming_a_paused_monitor_makes_it_due_immediately(client, db):
    monitor_id = _create(client)["id"]
    monitor = db.get(Monitor, monitor_id)
    monitor.next_check_at = _now() + timedelta(hours=1)
    db.commit()

    assert client.patch(f"/api/monitors/{monitor_id}", json={"paused": True}).json()["paused"] is True
    assert client.patch(f"/api/monitors/{monitor_id}", json={"paused": False}).json()["paused"] is False

    db.refresh(monitor)
    assert monitor.next_check_at <= _now()


def test_creating_a_monitor_queues_its_first_check(client, db, queued_checks):
    monitor_id = _create(client, interval_seconds=300)["id"]

    assert queued_checks == [monitor_id]
    # The scheduler must not also run it straight away.
    next_check_in = db.get(Monitor, monitor_id).next_check_at - _now()
    assert timedelta(seconds=290) < next_check_in <= timedelta(seconds=300)


def test_check_now_queues_a_check(client, queued_checks):
    monitor_id = _create(client)["id"]
    queued_checks.clear()

    assert client.post(f"/api/monitors/{monitor_id}/check-now").status_code == 202

    assert queued_checks == [monitor_id]


def test_check_falls_back_to_the_scheduler_when_the_broker_is_down(client, db, monkeypatch):
    from app.routers import monitors

    monkeypatch.setattr(monitors, "_enqueue_check", lambda monitor_id: False)

    monitor_id = _create(client, interval_seconds=300)["id"]

    assert db.get(Monitor, monitor_id).next_check_at <= _now()


def test_check_now_is_refused_while_paused(client, queued_checks):
    monitor_id = _create(client)["id"]
    client.patch(f"/api/monitors/{monitor_id}", json={"paused": True})
    queued_checks.clear()

    assert client.post(f"/api/monitors/{monitor_id}/check-now").status_code == 409
    assert queued_checks == []


def test_delete_monitor_removes_its_history(client, db):
    monitor_id = _create(client)["id"]
    db.add(Check(monitor_id=monitor_id, checked_at=_now(), is_up=True))
    db.add(Outage(monitor_id=monitor_id, started_at=_now()))
    db.commit()

    assert client.delete(f"/api/monitors/{monitor_id}").status_code == 204

    assert client.get(f"/api/monitors/{monitor_id}").status_code == 404
    assert db.query(Check).count() == 0
    assert db.query(Outage).count() == 0


# --- history ------------------------------------------------------------------


def test_list_checks_returns_the_latest_newest_first(client, db):
    monitor_id = _create(client)["id"]
    now = _now()
    db.add_all(
        [
            Check(monitor_id=monitor_id, checked_at=now - timedelta(hours=3), is_up=True, status_code=200),
            Check(monitor_id=monitor_id, checked_at=now - timedelta(hours=2), is_up=False, status_code=503, error="HTTP 503"),
            Check(monitor_id=monitor_id, checked_at=now - timedelta(hours=1), is_up=True, status_code=204, response_time_ms=80),
        ]
    )
    db.commit()

    everything = client.get(f"/api/monitors/{monitor_id}/checks").json()
    latest_two = client.get(f"/api/monitors/{monitor_id}/checks", params={"limit": 2}).json()

    assert [check["status_code"] for check in everything] == [204, 503, 200]
    assert [check["status_code"] for check in latest_two] == [204, 503]
    assert everything[1]["error"] == "HTTP 503"


def test_response_times_are_averaged_per_bucket_within_the_window(client, db):
    monitor_id = _create(client, interval_seconds=300)["id"]
    now = _now()
    # Two checks 20 seconds apart share a 5-minute bucket at any alignment
    # except across a boundary, so pin them to one bucket explicitly below.
    db.add_all(
        [
            Check(monitor_id=monitor_id, checked_at=now - timedelta(hours=30), is_up=True, response_time_ms=999),
            Check(monitor_id=monitor_id, checked_at=now - timedelta(minutes=50), is_up=False),
            Check(monitor_id=monitor_id, checked_at=now - timedelta(minutes=10), is_up=True, response_time_ms=100),
        ]
    )
    db.commit()

    points = client.get(f"/api/monitors/{monitor_id}/response-times", params={"hours": 1}).json()

    assert len(points) == 2
    failed, succeeded = points
    assert failed["avg_response_time_ms"] is None
    assert failed["checks"] == 1 and failed["failed"] == 1
    assert succeeded["avg_response_time_ms"] == 100.0
    assert succeeded["max_response_time_ms"] == 100
    assert succeeded["failed"] == 0
    assert failed["bucket_start"] < succeeded["bucket_start"]


def test_response_times_use_fine_buckets_for_a_short_history(client, db):
    monitor_id = _create(client, interval_seconds=30)["id"]
    now = _now()
    db.add_all(
        Check(monitor_id=monitor_id, checked_at=now - timedelta(seconds=30 * i + 5), is_up=True, response_time_ms=40)
        for i in range(10)
    )
    db.commit()

    # Five minutes of history, asked for over 30 days: still one point per check.
    points = client.get(f"/api/monitors/{monitor_id}/response-times", params={"hours": 720}).json()

    assert len(points) == 10
    assert all(point["checks"] == 1 for point in points)


def test_response_times_are_empty_without_checks(client):
    monitor_id = _create(client)["id"]

    assert client.get(f"/api/monitors/{monitor_id}/response-times").json() == []


def test_response_times_never_exceed_the_point_budget(client, db):
    monitor_id = _create(client, interval_seconds=30)["id"]
    now = _now()
    db.add_all(
        Check(monitor_id=monitor_id, checked_at=now - timedelta(minutes=i), is_up=True, response_time_ms=50 + i % 7)
        for i in range(1, 24 * 60)
    )
    db.commit()

    points = client.get(f"/api/monitors/{monitor_id}/response-times", params={"hours": 24}).json()

    assert 200 <= len(points) <= 241
    assert sum(point["checks"] for point in points) == 24 * 60 - 1


def test_list_outages_shows_duration_and_flags_ongoing_ones(client, db):
    monitor_id = _create(client)["id"]
    now = _now()
    db.add_all(
        [
            Outage(
                monitor_id=monitor_id,
                started_at=now - timedelta(hours=5),
                ended_at=now - timedelta(hours=4),
                duration_seconds=3600,
                cause="HTTP 503",
            ),
            Outage(monitor_id=monitor_id, started_at=now - timedelta(minutes=2), cause="timeout"),
        ]
    )
    db.commit()

    ongoing, finished = client.get(f"/api/monitors/{monitor_id}/outages").json()

    assert ongoing["ongoing"] is True
    assert ongoing["ended_at"] is None
    assert 120 <= ongoing["duration_seconds"] < 180
    assert finished["ongoing"] is False
    assert finished["duration_seconds"] == 3600
    assert finished["cause"] == "HTTP 503"


def test_history_endpoints_return_404_for_unknown_monitor(client):
    assert client.get("/api/monitors/999/checks").status_code == 404
    assert client.get("/api/monitors/999/response-times").status_code == 404
    assert client.get("/api/monitors/999/outages").status_code == 404
