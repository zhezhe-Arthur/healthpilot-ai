"""离线用例只允许显式模拟的 HTTP 传输，防止漏 Mock 后访问真实模型。"""
import urllib.request

import httpx
try:
    import httpx2
except ImportError:  # 兼容仍使用 httpx 的旧版模型 SDK
    httpx2 = None
import pytest
from redis import Redis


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
    if httpx2 is not None:
        monkeypatch.setattr(httpx2.HTTPTransport, "handle_request", forbidden)
        monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", async_forbidden)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", forbidden)
    yield
    assert not attempted, "后台线程中发生了未隔离的真实 HTTP 调用"


@pytest.fixture(autouse=True)
def redis_network_boundary(request, monkeypatch):
    """只有显式标记的 Redis 本地集成测试可以发送真实命令。"""
    if request.node.get_closest_marker("redis") or request.node.get_closest_marker("live"):
        return

    def forbidden(*args, **kwargs):
        pytest.fail("普通单元测试尝试真实 Redis 命令，请注入测试替身或使用 redis 标记")

    monkeypatch.setattr(Redis, "execute_command", forbidden)
