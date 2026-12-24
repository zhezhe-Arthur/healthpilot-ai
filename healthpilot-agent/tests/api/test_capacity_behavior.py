"""ASGI 层验证线程池、模型队列及客户端取消；不调用真实网络。"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from unittest.mock import Mock

import anyio
import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import chat
from app.config import settings
from app.infrastructure.concurrency import ModelConcurrencyError, ModelConcurrencyLimiter
from tests.shared.api_fixtures import authenticated_test_app as create_app, owned_thread_stub, lifespan_resources, public_key_lifecycle
from app.runtime import RuntimeResult


def test_saturated_chat_pool_queues_requests_but_health_remains_available(monkeypatch):
    monkeypatch.setattr(settings, "app_thread_pool_tokens", 1)
    entered, release = Event(), Event()
    calls = []
    model_limiter = ModelConcurrencyLimiter("test", 1, 0.02)

    def execute(message, **kwargs):
        calls.append(message)
        with model_limiter.slot():
            if message == "first":
                entered.set()
                assert release.wait(5)
        return RuntimeResult(thread_id=kwargs["thread_id"], status="READY", data=message)

    async def await_queued_request():
        limiter = anyio.to_thread.current_default_thread_limiter()
        with anyio.fail_after(2):
            while limiter.statistics().tasks_waiting < 1:
                await anyio.sleep(0.005)
        # 超过模型排队超时仍在等待工作线程：模型超时不覆盖入口队列。
        await anyio.sleep(0.04)
        return limiter.borrowed_tokens

    monkeypatch.setattr(chat, "run_request", execute)
    with TestClient(create_app()) as client, ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(client.post, "/api/v1/agent/chat", json={"message": "first"})
        second = None
        try:
            assert entered.wait(2)
            second = pool.submit(client.post, "/api/v1/agent/chat", json={"message": "second"})
            assert client.portal.call(await_queued_request) == 1
            assert calls == ["first"]
            assert not second.done()
            assert client.get("/health").json()["status"] == "ok"
        finally:
            release.set()
        assert first.result(3).json()["status"] == "READY"
        assert second.result(3).json()["data"] == "second"


def test_lifespan_restores_capacity_after_exception(monkeypatch):
    monkeypatch.setattr(settings, "app_thread_pool_tokens", 3)

    async def scenario():
        limiter = anyio.to_thread.current_default_thread_limiter()
        original = limiter.total_tokens
        app = create_app()
        with pytest.raises(RuntimeError):
            async with app.router.lifespan_context(app):
                assert limiter.total_tokens == 3
                raise RuntimeError("模拟应用异常退出")
        assert limiter.total_tokens == original

    asyncio.run(scenario())


def test_client_timeout_does_not_stop_running_thread_or_release_model_slot(monkeypatch):
    monkeypatch.setattr(settings, "app_thread_pool_tokens", 2)
    limiter = ModelConcurrencyLimiter("test", 1, 0.02)
    entered, release, finished = Event(), Event(), Event()
    lock = Lock()
    executions = []

    def execute(message, **kwargs):
        try:
            with limiter.slot():
                with lock:
                    executions.append(message)
                entered.set()
                assert release.wait(3)
                finished.set()
                return RuntimeResult(thread_id=kwargs["thread_id"], status="READY", data="完成")
        except ModelConcurrencyError:
            return RuntimeResult(thread_id=kwargs["thread_id"], status="REVIEW", messages=["服务繁忙"])

    monkeypatch.setattr(chat, "run_request", execute)

    async def scenario():
        app = create_app()
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as client:
                task = asyncio.create_task(client.post("/api/v1/agent/chat", json={"message": "first"}))
                try:
                    with anyio.fail_after(2):
                        while not entered.is_set():
                            await anyio.sleep(0.005)
                    with pytest.raises(asyncio.TimeoutError):
                        await asyncio.wait_for(task, 0.02)
                    assert not finished.is_set()
                    response = await client.post("/api/v1/agent/chat", json={"message": "second"})
                    assert response.json()["status"] == "REVIEW"
                    assert executions == ["first"]
                finally:
                    release.set()
                    with anyio.fail_after(2):
                        while not finished.is_set():
                            await anyio.sleep(0.005)
                    if not task.done():
                        await task

    asyncio.run(scenario())
    with limiter.slot():
        pass


@pytest.mark.parametrize("payload", [
    {"message": 7}, {"message": True}, {"message": ["text"]},
    {"message": "正常", "thread_id": 123}, {"message": "正常", "thread_id": "x" * 129},
    {"message": "正常", "plan_request": {}}, {"message": "正常", "history": []},
    {"message": "正常", "model": "arbitrary"},
    {"message": "正常", "environmentContext": {"status": "available"}},
    {"message": "正常", "environment_context": {"status": "available"}},
])
def test_chat_rejects_untrusted_contract_fields_before_runtime(monkeypatch, payload):
    execute = Mock()
    monkeypatch.setattr(chat, "run_request", execute)
    with TestClient(create_app()) as client:
        assert client.post("/api/v1/agent/chat", json=payload).status_code == 422
    execute.assert_not_called()


from tests.shared.redis_fixtures import redis_lifecycle, allow_global_limit
pytestmark = pytest.mark.usefixtures("redis_lifecycle", "allow_global_limit", "owned_thread_stub")
