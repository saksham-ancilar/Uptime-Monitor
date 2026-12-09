import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import slack

STARTED = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
ENDED = STARTED + timedelta(seconds=192)


def _text(payload):
    return "\n".join(block["text"]["text"] for block in payload["blocks"])


def test_down_message_names_the_site_the_reason_and_the_start_time():
    payload = slack.build_message(
        "down",
        name="My shop",
        url="https://shop.example/",
        started_at=STARTED,
        cause="Timed out after 10s",
    )

    assert payload["text"] == "My shop is DOWN (https://shop.example/)"
    text = _text(payload)
    assert ":red_circle: *My shop* is *DOWN*" in text
    assert "*Reason:* Timed out after 10s" in text
    assert f"<!date^{int(STARTED.timestamp())}^" in text
    assert "2026-01-01 12:00:00 UTC" in text


def test_recovered_message_gives_the_downtime_and_both_times():
    payload = slack.build_message(
        "recovered",
        name="My shop",
        url="https://shop.example/",
        started_at=STARTED,
        ended_at=ENDED,
        duration_seconds=192,
    )

    assert payload["text"] == "My shop has RECOVERED after 3m 12s (https://shop.example/)"
    text = _text(payload)
    assert ":large_green_circle: *My shop* has *RECOVERED*" in text
    assert "*Downtime:* 3m 12s" in text
    assert f"<!date^{int(STARTED.timestamp())}^" in text
    assert f"<!date^{int(ENDED.timestamp())}^" in text


def test_markup_characters_in_names_and_causes_are_escaped():
    payload = slack.build_message(
        "down", name="<!channel> & co", url="https://a.example/", started_at=STARTED, cause="<b>bad</b>"
    )

    text = _text(payload)
    assert "&lt;!channel&gt; &amp; co" in text
    assert "<!channel>" not in text
    assert "&lt;b&gt;bad&lt;/b&gt;" in text


def test_unknown_alert_kind_is_rejected():
    with pytest.raises(ValueError):
        slack.build_message("exploded", name="x", url="https://a.example/", started_at=STARTED)


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(0, "0s"), (45, "45s"), (192, "3m 12s"), (7500, "2h 5m"), (100800, "1d 4h")],
)
def test_format_duration(seconds, expected):
    assert slack.format_duration(seconds) == expected


def test_post_message_sends_the_payload_as_json():
    received = []

    def handler(request):
        received.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, text="ok")

    slack.post_message("https://hooks.slack.test/T/B/x", {"text": "hi"}, httpx.MockTransport(handler))

    assert received == [("https://hooks.slack.test/T/B/x", {"text": "hi"})]


def test_post_message_raises_when_slack_rejects_the_request():
    transport = httpx.MockTransport(lambda request: httpx.Response(404, text="no_service"))

    with pytest.raises(httpx.HTTPStatusError):
        slack.post_message("https://hooks.slack.test/T/B/x", {"text": "hi"}, transport)
