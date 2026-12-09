import httpx

from app.checker import check_url


def _transport(handler):
    return httpx.MockTransport(handler)


def test_a_200_response_is_up_with_a_response_time():
    result = check_url("https://example.com", 5, _transport(lambda request: httpx.Response(200)))

    assert result.is_up is True
    assert result.status_code == 200
    assert result.response_time_ms is not None and result.response_time_ms >= 0
    assert result.error is None


def test_a_redirect_is_followed_to_its_target():
    def handler(request):
        if request.url.path == "/old":
            return httpx.Response(301, headers={"Location": "https://example.com/new"})
        return httpx.Response(200)

    result = check_url("https://example.com/old", 5, _transport(handler))

    assert result.is_up is True
    assert result.status_code == 200


def test_a_server_error_is_down_and_names_the_status():
    result = check_url("https://example.com", 5, _transport(lambda request: httpx.Response(503)))

    assert result.is_up is False
    assert result.status_code == 503
    assert result.error == "HTTP 503 Service Unavailable"


def test_a_client_error_is_down():
    result = check_url("https://example.com", 5, _transport(lambda request: httpx.Response(404)))

    assert result.is_up is False
    assert result.error == "HTTP 404 Not Found"


def test_a_timeout_is_down_without_a_status_code():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    result = check_url("https://example.com", 5, _transport(handler))

    assert result.is_up is False
    assert result.status_code is None
    assert result.response_time_ms is None
    assert result.error == "Timed out after 5s"


def test_a_connection_failure_is_down():
    def handler(request):
        raise httpx.ConnectError("Name or service not known", request=request)

    result = check_url("https://nope.invalid", 5, _transport(handler))

    assert result.is_up is False
    assert result.error == "Connection failed: Name or service not known"


def test_a_redirect_loop_is_down():
    def handler(request):
        return httpx.Response(302, headers={"Location": "https://example.com/loop"})

    result = check_url("https://example.com/loop", 5, _transport(handler))

    assert result.is_up is False
    assert "Too many redirects" in result.error
