"""The up/down state machine, kept free of I/O so it is easy to test.

Rules:

* A failed check does not mark a site down by itself. The site goes down
  once ``failure_threshold`` checks in a row have failed, which keeps a
  single network blip from opening an outage.
* The outage starts at the first failed check of that streak, not at the
  check that confirmed it.
* The first successful check while down ends the outage.
"""

from dataclasses import dataclass
from datetime import datetime

from app.models import STATUS_DOWN, STATUS_UP


@dataclass(frozen=True)
class MonitorState:
    status: str
    consecutive_failures: int
    first_failure_at: datetime | None


@dataclass(frozen=True)
class Transition:
    """What a check result does to a monitor."""

    status: str
    consecutive_failures: int
    first_failure_at: datetime | None
    # Set when this check confirms the site is down: open an outage that
    # started at this time.
    open_outage_at: datetime | None = None
    # Set when this check shows a down site has recovered: close the open
    # outage at this time.
    close_outage_at: datetime | None = None
    # True when the check failed but the site is not yet confirmed down, so
    # it should be checked again shortly rather than after a full interval.
    recheck_soon: bool = False


def apply_check(
    state: MonitorState, *, is_up: bool, checked_at: datetime, failure_threshold: int
) -> Transition:
    if is_up:
        return Transition(
            status=STATUS_UP,
            consecutive_failures=0,
            first_failure_at=None,
            close_outage_at=checked_at if state.status == STATUS_DOWN else None,
        )

    failures = state.consecutive_failures + 1
    first_failure_at = state.first_failure_at or checked_at

    if state.status == STATUS_DOWN:
        # Already down: the outage is open, nothing new to report.
        return Transition(
            status=STATUS_DOWN,
            consecutive_failures=failures,
            first_failure_at=first_failure_at,
        )

    if failures >= max(1, failure_threshold):
        return Transition(
            status=STATUS_DOWN,
            consecutive_failures=failures,
            first_failure_at=first_failure_at,
            open_outage_at=first_failure_at,
        )

    return Transition(
        status=state.status,
        consecutive_failures=failures,
        first_failure_at=first_failure_at,
        recheck_soon=True,
    )
