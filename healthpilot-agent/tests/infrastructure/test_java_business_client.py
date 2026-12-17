from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest

from app.infrastructure import java_business_client as java
from app.infrastructure.service_auth import AuthenticatedContext
from tests.shared.profile_fixtures import goal_data, profile_data

PATH = "/internal/api/v1/health-profile"
GOALS = "/internal/api/v1/health-goals"


def auth(user=1, token="a.test.delegation"):
    return AuthenticatedContext("java", user, str(uuid4()), 0, 30, token)


@pytest.fixture
def http(monkeypatch):
    real_client = httpx.Client
    received = []
    options = {}
    sign = Mock(side_effect=lambda token: str(uuid4()))
    monkeypatch.setattr(java, "issue_service_jwt", sign)
    monkeypatch.setattr(java.settings, "java_server_url", "http://127.0.0.1:8080/")

    def create(handler):
        def send(request):
            received.append(request)
            return handler(request)

        def client(**kwargs):
            options.update(kwargs)
            return real_client(transport=httpx.MockTransport(send), **kwargs)

        monkeypatch.setattr(java.httpx, "Client", client)
        return java.JavaBusinessClient()

    yield create, received, options, sign


@pytest.mark.parametrize("url", [
    "", "ftp://localhost", "http://example.org", "https://user:pass@example.org",
    "https://example.org/foo", "https://example.org?key=value", "https://example.org#section",
    "http://127.0.0.1:65536", "http://localhost//", "http://localhost:0",
    "http://localhost?", "http://localhost#", "https://example.org\n",
])
def test_bad_base_url(monkeypatch, url):
    monkeypatch.setattr(java.settings, "java_server_url", url)
    with pytest.raises(ValueError):
        java.JavaBusinessClient()


def test_pool_validation(monkeypatch):
    monkeypatch.setattr(java.settings, "java_http_max_connections", 1)
    monkeypatch.setattr(java.settings, "java_http_max_keepalive_connections", 2)
    with pytest.raises(ValueError):
        java.JavaBusinessClient()


def test_planning_gets_fresh_service_tokens_and_preserves_delegation(http):
    create, requests, _, sign = http
    responses = iter([profile_data(), [goal_data()], []])
    client = create(lambda _: httpx.Response(200, json={"code": 0, "data": next(responses)}))
    try:
        ctx = auth()
        assert client.get_health_profile(ctx).height_cm == 175.5
        assert client.get_health_goals(ctx)[0].target_value == 8.25
        assert client.get_health_goals(ctx) == []
        assert [r.url.path for r in requests] == [PATH, GOALS, GOALS]
        assert len({r.headers["authorization"] for r in requests}) == sign.call_count == 3
        assert all(r.method == "GET" and not r.url.query and r.headers["x-user-delegation"]
                   == ctx.delegation_token for r in requests)
    finally:
        client.close()


@pytest.mark.parametrize("data", [
    None, {}, [None], [goal_data(), goal_data(id=3, status="PAUSED")],
    [goal_data(userId=1)], [goal_data(category="UNKNOWN")], [goal_data(version=True)],
    [goal_data(targetUnit=None)], [goal_data(targetValue=None)], [goal_data(targetValue="1")],
    [goal_data(targetValue=-1)], [goal_data(targetValue=1.234)], [goal_data(targetValue=100000000)],
    [goal_data(title="  ")], [goal_data(targetDate="2026-02-30")], [goal_data(targetDate=0)],
    [goal_data(createdAt=0)], [goal_data(updatedAt="2026-12-01T12:00:00Z")],
])
def test_bad_goal_list_is_rejected_in_full(http, data):
    client = http[0](lambda _: httpx.Response(200, json={"code": 0, "data": data}))
    try:
        with pytest.raises(java.JavaBusinessResponseError) as exc:
            client.get_health_goals(auth())
        assert "规律作息" not in str(exc.value)
    finally:
        client.close()


def test_goals_timeout_no_retry(http):
    def timeout(request):
        raise httpx.ReadTimeout("synthetic")

    client = http[0](timeout)
    try:
        with pytest.raises(java.JavaBusinessUnavailableError):
            client.get_health_goals(auth())
        assert len(http[1]) == 1
    finally:
        client.close()


def test_fixed_endpoint_per_call_auth_headers_no_cookie_or_retry(http):
    create, requests, options, sign = http
    c = create(lambda _: httpx.Response(200, headers={"Set-Cookie": "session=fake; Path=/"},
                                        json={"code": 0, "data": profile_data()}))
    try:
        for _ in range(2):
            assert c.get_health_profile(auth()).health_notes == "虚构备注"
        assert len(requests) == sign.call_count == 2
        for req in requests:
            assert req.method == "GET"
            assert str(req.url) == "http://127.0.0.1:8080" + PATH
            assert req.headers["authorization"].startswith("Bearer ")
            assert req.headers["x-user-delegation"] == "a.test.delegation"
            assert "cookie" not in req.headers
            assert req.extensions["timeout"] == {
                name: getattr(java.settings, f"java_http_{name}_timeout")
                for name in ("connect", "read", "write", "pool")
            }
        assert requests[0].headers["authorization"] != requests[1].headers["authorization"]
        assert not c._client.cookies
        assert not options["follow_redirects"] and not options["trust_env"]
        assert options["limits"].max_connections == java.settings.java_http_max_connections
        with pytest.raises(ValueError):
            c._get("/another", auth())
        with pytest.raises(TypeError):
            c.get_health_profile({})
        for token in (None, "one"):
            with pytest.raises(java.JavaBusinessAuthenticationError):
                c.get_health_profile(auth(token=token))
        assert len(requests) == 2
    finally:
        c.close()
    assert c._client.is_closed


@pytest.mark.parametrize("status,exc", [
    (401, java.JavaBusinessAuthenticationError), (403, java.JavaBusinessAccessDeniedError),
    (404, java.JavaBusinessNotFoundError),
    *((s, java.JavaBusinessUnavailableError) for s in (429, 500, 502, 503)),
    *((s, java.JavaBusinessResponseError) for s in (204, 302, 307, 400)),
])
def test_http_failure_is_sanitized_and_not_retried(http, status, exc):
    create, requests, _, _ = http
    c = create(lambda _: httpx.Response(status, text="synthetic-upstream",
                                        headers={"Location": "https://example.invalid"}))
    try:
        with pytest.raises(exc) as err:
            c.get_health_profile(auth())
        assert len(requests) == 1
        assert "synthetic-upstream" not in str(err.value)
        assert "a.test.delegation" not in str(err.value)
    finally:
        c.close()


@pytest.mark.parametrize("exc", [httpx.ConnectTimeout, httpx.ReadTimeout, httpx.PoolTimeout,
                                 httpx.WriteTimeout, httpx.ConnectError, httpx.RemoteProtocolError])
def test_network_failure_is_not_retried(http, exc):
    def fail(req):
        raise exc("synthetic-upstream", request=req)
    create, requests, _, sign = http
    c = create(fail)
    try:
        with pytest.raises(java.JavaBusinessUnavailableError, match="网络") as err:
            c.get_health_profile(auth())
        assert "synthetic-upstream" not in str(err.value)
        assert len(requests) == sign.call_count == 1
    finally:
        c.close()


@pytest.mark.parametrize("response", [
    dict(text="{}"), dict(content=b"not JSON", headers={"Content-Type": "application/json"}),
    dict(json=[]), dict(json={"code": 0}), dict(json={"code": 0, "data": []}),
    dict(json={"code": 0, "data": profile_data(id=-1)}),
    dict(json={"code": 0, "data": profile_data(healthNotes=" " * 70000)}),
    *(dict(json={"code": code, "data": profile_data()}) for code in (1, "0", False, 0.0, None)),
])
def test_bad_response_rejected(http, response):
    c = http[0](lambda _: httpx.Response(200, **response))
    try:
        with pytest.raises(java.JavaBusinessResponseError) as err:
            c.get_health_profile(auth())
        assert "虚构备注" not in str(err.value)
    finally:
        c.close()


def test_stream_bound_and_release(http):
    class Oversize(httpx.SyncByteStream):
        closed = False

        def __iter__(self):
            yield b" " * 65537
            pytest.fail("oversized stream should have been closed")

        def close(self):
            self.closed = True

    stream = Oversize()
    c = http[0](lambda _: httpx.Response(200, stream=stream, headers={"Content-Type": "application/json"}))
    try:
        with pytest.raises(java.JavaBusinessResponseError):
            c.get_health_profile(auth())
        assert stream.closed
    finally:
        c.close()


def test_concurrent_auth_never_shared(http):
    create, requests, _, sign = http
    sign.side_effect = lambda token: "signed-" + token
    gate = Barrier(2)

    def handler(req):
        gate.wait(timeout=5)
        token = req.headers["x-user-delegation"]
        assert req.headers["authorization"] == "Bearer signed-" + token
        return httpx.Response(200, json={"code": 0, "data": profile_data(id=int(token[0]))})

    c = create(handler)
    try:
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda i: c.get_health_profile(auth(i, f"{i}.test.token")).id, (1, 2)))
        assert results == [1, 2] and len(requests) == 2
    finally:
        c.close()
