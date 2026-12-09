"""Slack notifications through an Incoming Webhook."""

from datetime import datetime

import httpx

ALERT_DOWN = "down"
ALERT_RECOVERED = "recovered"

SLACK_TIMEOUT_SECONDS = 10.0


def _escape(text: str) -> str:
    """Escape the three characters Slack treats as markup control."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _slack_time(moment: datetime) -> str:
    """A timestamp Slack renders in each reader's own timezone."""
    fallback = moment.strftime("%Y-%m-%d %H:%M:%S UTC")
    return f"<!date^{int(moment.timestamp())}^{{date_short_pretty}} at {{time_secs}}|{fallback}>"


def format_duration(total_seconds: int) -> str:
    """45s, 3m 12s, 2h 5m, 1d 4h."""
    seconds = max(0, int(total_seconds))
    if seconds < 60:
        return f"{seconds}s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {seconds}s"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h {minutes}m"
    days, hours = divmod(hours, 24)
    return f"{days}d {hours}h"


def build_message(
    kind: str,
    *,
    name: str,
    url: str,
    started_at: datetime,
    ended_at: datetime | None = None,
    duration_seconds: int | None = None,
    cause: str | None = None,
) -> dict:
    """The webhook payload for a down or recovered alert."""
    site = f"*{_escape(name)}*"
    link = f"<{url}|{_escape(url)}>"

    if kind == ALERT_DOWN:
        headline = f":red_circle: {site} is *DOWN*"
        summary = f"{name} is DOWN ({url})"
        details = [
            f"*URL:* {link}",
            f"*Reason:* {_escape(cause or 'No response')}",
            f"*Down since:* {_slack_time(started_at)}",
        ]
    elif kind == ALERT_RECOVERED:
        downtime = format_duration(duration_seconds or 0)
        headline = f":large_green_circle: {site} has *RECOVERED*"
        summary = f"{name} has RECOVERED after {downtime} ({url})"
        details = [
            f"*URL:* {link}",
            f"*Downtime:* {downtime}",
            f"*Went down:* {_slack_time(started_at)}",
            f"*Recovered:* {_slack_time(ended_at or started_at)}",
        ]
    else:
        raise ValueError(f"Unknown alert kind: {kind!r}")

    return {
        # Shown in notifications and by clients that do not render blocks.
        "text": summary,
        "blocks": [
            {"type": "section", "text": {"type": "mrkdwn", "text": headline}},
            {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(details)}},
        ],
    }


def post_message(
    webhook_url: str, payload: dict, transport: httpx.BaseTransport | None = None
) -> None:
    """Send the payload to Slack. Raises ``httpx.HTTPError`` if it is not accepted."""
    with httpx.Client(timeout=SLACK_TIMEOUT_SECONDS, transport=transport) as client:
        client.post(webhook_url, json=payload).raise_for_status()
