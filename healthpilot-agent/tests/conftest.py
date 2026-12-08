"""离线用例只允许显式模拟的 HTTP 传输，防止漏 Mock 后访问真实模型。"""
import urllib.request

import httpx
import pytest


@pytest.fixture(autouse=True)
def offline_http_boundary(request, monkeypatch):
    if request.node.get_closest_marker("live"):
        yield
        return

    attempted = []

    def forbidden(*args, **kwargs):
        attempted.append(True)
        # pytest.fail 不会被业务的 except Exception 转成成功降级。
        pytest.fail("离线测试尝试真实 HTTP 调用，请显式模拟传输或标记 live")

    async def async_forbidden(*args, **kwargs):
        forbidden()

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", async_forbidden)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", forbidden)
    yield
    assert not attempted, "后台线程中发生了未隔离的真实 HTTP 调用"
