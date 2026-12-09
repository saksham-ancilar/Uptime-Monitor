from datetime import datetime, timedelta, timezone

from app.transitions import MonitorState, apply_check

T0 = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
T1 = T0 + timedelta(seconds=10)
T2 = T0 + timedelta(seconds=70)


def state(status="up", failures=0, first_failure_at=None):
    return MonitorState(status=status, consecutive_failures=failures, first_failure_at=first_failure_at)


def test_first_successful_check_marks_a_pending_site_up():
    result = apply_check(state("pending"), is_up=True, checked_at=T0, failure_threshold=2)

    assert result.status == "up"
    assert result.open_outage_at is None
    assert result.close_outage_at is None


def test_single_failure_does_not_mark_the_site_down():
    result = apply_check(state("up"), is_up=False, checked_at=T0, failure_threshold=2)

    assert result.status == "up"
    assert result.consecutive_failures == 1
    assert result.first_failure_at == T0
    assert result.open_outage_at is None
    assert result.recheck_soon is True


def test_site_goes_down_at_the_threshold_and_the_outage_starts_at_the_first_failure():
    result = apply_check(
        state("up", failures=1, first_failure_at=T0), is_up=False, checked_at=T1, failure_threshold=2
    )

    assert result.status == "down"
    assert result.consecutive_failures == 2
    assert result.open_outage_at == T0
    assert result.recheck_soon is False


def test_a_blip_that_recovers_before_the_threshold_opens_no_outage():
    result = apply_check(
        state("up", failures=1, first_failure_at=T0), is_up=True, checked_at=T1, failure_threshold=2
    )

    assert result.status == "up"
    assert result.consecutive_failures == 0
    assert result.first_failure_at is None
    assert result.open_outage_at is None
    assert result.close_outage_at is None


def test_further_failures_while_down_do_not_open_a_second_outage():
    result = apply_check(
        state("down", failures=2, first_failure_at=T0), is_up=False, checked_at=T2, failure_threshold=2
    )

    assert result.status == "down"
    assert result.consecutive_failures == 3
    assert result.first_failure_at == T0
    assert result.open_outage_at is None
    assert result.recheck_soon is False


def test_recovery_closes_the_outage_at_the_successful_check():
    result = apply_check(
        state("down", failures=5, first_failure_at=T0), is_up=True, checked_at=T2, failure_threshold=2
    )

    assert result.status == "up"
    assert result.consecutive_failures == 0
    assert result.first_failure_at is None
    assert result.close_outage_at == T2


def test_a_never_reachable_site_goes_from_pending_to_down():
    first = apply_check(state("pending"), is_up=False, checked_at=T0, failure_threshold=2)
    assert first.status == "pending"

    second = apply_check(
        state(first.status, first.consecutive_failures, first.first_failure_at),
        is_up=False,
        checked_at=T1,
        failure_threshold=2,
    )
    assert second.status == "down"
    assert second.open_outage_at == T0


def test_threshold_of_one_marks_down_on_the_first_failure():
    result = apply_check(state("up"), is_up=False, checked_at=T0, failure_threshold=1)

    assert result.status == "down"
    assert result.open_outage_at == T0
