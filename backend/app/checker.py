"""Perform one HTTP check of a website."""

import time
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

USER_AGENT = "UptimeMonitor/1.0 (+self-hosted uptime check)"
MAX_REDIRECTS = 5
MAX_ERROR_LENGTH = 500


@dataclass(frozen=True)
class CheckResult:
    checked_at: datetime
    is_up: bool
    status_code: int | None
    # Time until the response headers arrived. Null when no response came.
    response_time_ms: int | None
    error: str | None


def _describe(exc: Exception, timeout_seconds: float) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return f"Timed out after {timeout_seconds:g}s"
    if isinstance(exc, httpx.TooManyRedirects):
        return f"Too many redirects (more than {MAX_REDIRECTS})"
    if isinstance(exc, httpx.ConnectError):
        return f"Connection failed: {exc}"
    return f"{type(exc).__name__}: {exc}"


def check_url(
    url: str, timeout_seconds: float, transport: httpx.BaseTransport | None = None
) -> CheckResult:
    """GET ``url`` and report whether the site is up.

    Up means a response with a status below 400 arrived in time. A timeout,
    a DNS / connection / TLS error, or a 4xx / 5xx status means down.
    This function never raises: every failure becomes a down result.
    """
    checked_at = datetime.now(timezone.utc)
    started = time.perf_counter()
    try:
        with httpx.Client(
            follow_redirects=True,
            max_redirects=MAX_REDIRECTS,
            timeout=timeout_seconds,
            headers={"User-Agent": USER_AGENT},
            transport=transport,
        ) as client:
            # Streaming means only the headers are read; the body of a large
            # page is never downloaded.
            with client.stream("GET", url) as response:
                elapsed_ms = round((time.perf_counter() - started) * 1000)
                status_code = response.status_code
                reason = response.reason_phrase
    except Exception as exc:  # noqa: BLE001 - any failure is a "down" result
        return CheckResult(
            checked_at=checked_at,
            is_up=False,
            status_code=None,
            response_time_ms=None,
            error=_describe(exc, timeout_seconds)[:MAX_ERROR_LENGTH],
        )

    is_up = status_code < 400
    return CheckResult(
        checked_at=checked_at,
        is_up=is_up,
        status_code=status_code,
        response_time_ms=elapsed_ms,
        error=None if is_up else f"HTTP {status_code} {reason}".strip(),
    )
