from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, field_validator

# Check intervals offered in the UI, in seconds.
IntervalSeconds = Literal[30, 60, 300]

_http_url = TypeAdapter(HttpUrl)


def normalise_url(value: str) -> str:
    """Validate a URL typed by a user and return its canonical form.

    A bare host such as ``example.com`` is treated as ``https://example.com``.
    Only http and https are accepted.
    """
    value = value.strip()
    if not value:
        raise ValueError("URL must not be empty")
    if "://" not in value:
        value = f"https://{value}"
    url = str(_http_url.validate_python(value))
    if len(url) > 2048:
        raise ValueError("URL is too long (maximum 2048 characters)")
    return url


class MonitorCreate(BaseModel):
    url: str
    name: str | None = Field(default=None, max_length=200)
    interval_seconds: IntervalSeconds = 60

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        return normalise_url(value)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        value = (value or "").strip()
        return value or None

    def display_name(self) -> str:
        """The given name, or the site's host when none was given."""
        return self.name or urlsplit(self.url).netloc


class MonitorUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    interval_seconds: IntervalSeconds | None = None
    paused: bool | None = None


class CheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    checked_at: datetime
    is_up: bool
    status_code: int | None
    response_time_ms: int | None
    error: str | None


class ResponseTimePoint(BaseModel):
    """Checks of one time bucket, aggregated for the response-time chart."""

    bucket_start: datetime
    # Null when every check in the bucket failed.
    avg_response_time_ms: float | None
    max_response_time_ms: int | None
    checks: int
    failed: int


class RecentCheck(BaseModel):
    """Compact check used for the strip of recent results on a site card."""

    checked_at: datetime
    is_up: bool
    response_time_ms: int | None


class OutageOut(BaseModel):
    id: int
    started_at: datetime
    # Null while the outage is still going on.
    ended_at: datetime | None
    # Final duration once ended; time elapsed so far while ongoing.
    duration_seconds: int
    ongoing: bool
    cause: str | None


class Uptime(BaseModel):
    """Percentage of successful checks per window. Null when no checks exist."""

    last_24h: float | None
    last_7d: float | None
    last_30d: float | None


class MonitorOut(BaseModel):
    id: int
    name: str
    url: str
    interval_seconds: int
    paused: bool
    status: Literal["pending", "up", "down"]
    last_checked_at: datetime | None
    last_response_time_ms: int | None
    last_status_code: int | None
    last_error: str | None
    created_at: datetime
    # Start of the outage in progress, when the site is down.
    down_since: datetime | None
    uptime: Uptime
    # Oldest first, at most 30.
    recent_checks: list[RecentCheck]
