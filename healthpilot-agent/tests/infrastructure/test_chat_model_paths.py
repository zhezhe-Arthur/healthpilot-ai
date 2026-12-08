"""使用真实 LangChain 模型封装与模拟 HTTP，覆盖公共调用入口。"""
import asyncio
import json
from contextlib import contextmanager

import httpx
import pytest
from langchain_core.callbacks import BaseCallbackHandler
from pydantic import BaseModel

from app.infrastructure import chat_model
from app.infrastructure.concurrency import ModelConcurrencyError, ModelConcurrencyLimiter


@contextmanager
def model_transport(handler, **kwargs):
    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client:
        async_client = httpx.AsyncClient(transport=transport)
        # MockTransport 没有连接池；异步用例自行关闭客户端。
        yield chat_model.LimitedChatOpenAI(
            model="offline-model", api_key="offline-key", base_url="https://offline.invalid/v1",
            http_client=client, http_async_client=async_client, max_retries=0, **kwargs,
        ), async_client


def completion(content="模拟回答"):
    return httpx.Response(200, json={
        "id": "offline", "object": "chat.completion", "created": 0, "model": "offline-model",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                     "finish_reason": "stop"}],
    })


def streamed():
    chunks = [
        {"id": "offline", "object": "chat.completion.chunk", "created": 0,
         "model": "offline-model", "choices": [{"index": 0, "delta": {"content": "模拟回答"},
                                                  "finish_reason": None}]},
        {"id": "offline", "object": "chat.completion.chunk", "created": 0,
         "model": "offline-model", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
    ]
    body = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks) + "data: [DONE]\n\n"
    return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})


@pytest.mark.parametrize("path", ["invoke", "stream", "ainvoke", "astream", "bind", "tools", "structured"])
def test_all_public_paths_obey_busy_limiter(monkeypatch, path):
    limiter = ModelConcurrencyLimiter("test", 1, 0.02)
    monkeypatch.setattr(chat_model, "deepseek_limiter", limiter)
    sent = []

    def handler(request):
        sent.append(request)
        return streamed() if json.loads(request.content).get("stream") else completion()

    class Answer(BaseModel):
        answer: str

    with model_transport(handler) as (model, async_client):
        async def run_async():
            try:
                with limiter.slot():
                    with pytest.raises(ModelConcurrencyError):
                        if path == "ainvoke":
                            await model.ainvoke("测试")
                        else:
                            _ = [chunk async for chunk in model.astream("测试")]
            finally:
                await async_client.aclose()

        if path.startswith("a"):
            asyncio.run(run_async())
        else:
            with limiter.slot(), pytest.raises(ModelConcurrencyError):
                if path == "stream":
                    list(model.stream("测试"))
                elif path == "bind":
                    model.bind(max_tokens=10).invoke("测试")
                elif path == "tools":
                    model.bind_tools([Answer]).invoke("测试")
                elif path == "structured":
                    model.with_structured_output(Answer, method="json_mode").invoke("测试")
                else:
                    model.invoke("测试")
    assert sent == []


def test_sync_stream_holds_slot_until_close(monkeypatch):
    limiter = ModelConcurrencyLimiter("test", 1, 0.02)
    monkeypatch.setattr(chat_model, "deepseek_limiter", limiter)
    with model_transport(lambda request: streamed()) as (model, _):
        stream = model.stream("测试")
        assert next(stream).content == "模拟回答"
        with pytest.raises(ModelConcurrencyError), limiter.slot():
            pass
        stream.close()
        stream.close()
        with limiter.slot():
            with pytest.raises(ModelConcurrencyError), limiter.slot():
                pass


def test_sdk_retry_keeps_slot_and_callback_manager(monkeypatch):
    limiter = ModelConcurrencyLimiter("test", 1, 0.02)
    monkeypatch.setattr(chat_model, "deepseek_limiter", limiter)
    requests = []

    def handler(request):
        with pytest.raises(ModelConcurrencyError), limiter.slot():
            pass
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"retry-after-ms": "1"}, json={"error": {"message": "busy"}})
        return completion()

    class Observer(BaseCallbackHandler):
        ended = 0

        def on_llm_end(self, response, **kwargs):
            self.ended += 1

    observer = Observer()
    with model_transport(handler) as (model, _):
        model.max_retries = 1
        # SDK 在模型构建时初始化，设置其重试次数以测试真实重试路径。
        model.root_client.max_retries = 1
        result = model.invoke("测试", config={"callbacks": [observer]})
    assert result.content == "模拟回答"
    assert len(requests) == 2
    assert observer.ended == 1
    with limiter.slot():
        pass


@pytest.mark.parametrize("path", ["stream", "ainvoke", "astream"])
def test_model_transport_exception_releases_slot(monkeypatch, path):
    limiter = ModelConcurrencyLimiter("test", 1, 0.02)
    monkeypatch.setattr(chat_model, "deepseek_limiter", limiter)

    def handler(request):
        raise httpx.ReadTimeout("模拟超时", request=request)

    with model_transport(handler) as (model, async_client):
        if path == "stream":
            with pytest.raises(Exception, match="timed out"):
                list(model.stream("测试"))
        else:
            async def run():
                try:
                    with pytest.raises(Exception, match="timed out"):
                        if path == "ainvoke":
                            await model.ainvoke("测试")
                        else:
                            _ = [chunk async for chunk in model.astream("测试")]
                finally:
                    await async_client.aclose()
            asyncio.run(run())
    with limiter.slot():
        pass


def test_async_stream_holds_slot_until_exhausted(monkeypatch):
    limiter = ModelConcurrencyLimiter("test", 1, 0.02)
    monkeypatch.setattr(chat_model, "deepseek_limiter", limiter)

    async def run():
        with model_transport(lambda request: streamed()) as (model, async_client):
            try:
                chunks = []
                async for chunk in model.astream("测试"):
                    chunks.append(chunk.content)
                    # 框架可能在 HTTP 流已结束后追加纯本地的 last chunk。
                    if chunk.chunk_position != "last":
                        with pytest.raises(ModelConcurrencyError), limiter.slot():
                            pass
                assert "模拟回答" in chunks
                async with limiter.async_slot():
                    pass
            finally:
                await async_client.aclose()

    asyncio.run(run())


def test_async_stream_close_releases_capacity(monkeypatch):
    limiter = ModelConcurrencyLimiter("test", 1, 0.1)
    monkeypatch.setattr(chat_model, "deepseek_limiter", limiter)

    async def run():
        with model_transport(lambda request: streamed()) as (model, async_client):
            try:
                stream = model.astream("测试")
                assert (await anext(stream)).content == "模拟回答"
                await stream.aclose()
                await stream.aclose()
                # LangChain 内层异步生成器由事件循环安排关闭。
                async with limiter.async_slot():
                    with pytest.raises(ModelConcurrencyError), limiter.slot():
                        pass
            finally:
                await async_client.aclose()

    asyncio.run(run())


def test_async_model_cancellation_releases_capacity(monkeypatch):
    limiter = ModelConcurrencyLimiter("test", 1, 0.02)
    monkeypatch.setattr(chat_model, "deepseek_limiter", limiter)

    async def run():
        entered = asyncio.Event()

        async def handler(request):
            entered.set()
            await asyncio.Event().wait()

        with model_transport(handler) as (model, async_client):
            try:
                task = asyncio.create_task(model.ainvoke("测试"))
                await asyncio.wait_for(entered.wait(), 2)
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
                async with limiter.async_slot():
                    pass
            finally:
                await async_client.aclose()

    asyncio.run(run())


def test_batch_uses_shared_capacity_across_instances(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Lock

    limiter = ModelConcurrencyLimiter("test", 2, 2)
    monkeypatch.setattr(chat_model, "deepseek_limiter", limiter)
    barrier = Barrier(2)
    lock = Lock()
    active = peak = 0

    def handler(request):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            barrier.wait(2)
            return completion()
        finally:
            with lock:
                active -= 1

    with model_transport(handler) as (first, _), model_transport(handler) as (second, _):
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(m.batch, ["测试"] * 4) for m in (first, second)]
            assert all(len(future.result(5)) == 4 for future in futures)
    assert peak == 2
    assert active == 0


@pytest.mark.parametrize("failure", ["model_timeout", "input_overload", "output_overload"])
def test_real_deepagent_failure_preserves_last_safe_checkpoint(monkeypatch, failure):
    from deepagents import create_deep_agent
    from langgraph.checkpoint.memory import InMemorySaver
    from app import runtime
    from app.guardrails import llm_guard
    from app.memory.context_loader import load_safe_conversation_context
    from app.memory.safe_checkpoint import SafeCheckpointRegistry
    from app.middleware import safety_middleware as safety

    limiter = ModelConcurrencyLimiter("test", 1, 0.02)
    monkeypatch.setattr(chat_model, "deepseek_limiter", limiter)
    registry = SafeCheckpointRegistry()
    failed = False
    calls = []

    def handler(request):
        calls.append(request)
        if failed and failure == "model_timeout":
            raise httpx.ReadTimeout("模拟执行超时", request=request)
        return completion()

    def input_guard(text):
        if failed and failure == "input_overload":
            raise ModelConcurrencyError("local")
        return llm_guard.GuardResult(decision="PASS", safety="Safe", categories=[])

    def output_guard(*args):
        if failed and failure == "output_overload":
            raise ModelConcurrencyError("local")
        return llm_guard.GuardResult(decision="PASS", safety="Safe", categories=[])

    monkeypatch.setattr(safety, "check_input", input_guard)
    monkeypatch.setattr(safety, "check_output", output_guard)
    monkeypatch.setattr(runtime, "extract_memory_candidates", lambda text: ([], []))
    with model_transport(handler, disable_streaming=True) as (model, _):
        agent = create_deep_agent(model=model, tools=[], subagents=[],
                                  checkpointer=InMemorySaver(), middleware=[safety.SafetyMiddleware()])
        # 未模拟准备、执行事件、提交和恢复。
        assert runtime.run_health_chat("初次咨询", agent, thread_id="acceptance", registry=registry).status == "READY"
        before = registry.get("acceptance")
        failed = True
        count = len(calls)
        result = runtime.run_health_chat("失败轮次", agent, thread_id="acceptance", registry=registry)
        assert result.status == "REVIEW"
        assert result.data is None and not result.memory_candidates
        assert registry.get("acceptance") == before
        assert len(calls) == count + (failure != "input_overload")
        failed = False
        assert runtime.run_health_chat("重试咨询", agent, thread_id="acceptance", registry=registry).status == "READY"
        context = load_safe_conversation_context("acceptance", agent=agent, registry=registry)
        assert "失败轮次" not in [m.content for m in context.messages]
        assert "重试咨询" in [m.content for m in context.messages]
    with limiter.slot():
        pass


def test_deepagent_toolstrategy_plan_preserves_limiter_and_java_contract(monkeypatch):
    from deepagents import create_deep_agent
    from langchain.agents.structured_output import ToolStrategy
    from app import runtime
    from app.guardrails.llm_guard import GuardResult
    from app.middleware import safety_middleware as safety
    from app.schemas.health_plan import WeeklyPlan
    from tests.shared.plan_fixtures import plan_data, plan_request

    limiter = ModelConcurrencyLimiter("test", 1, 0.02)
    monkeypatch.setattr(chat_model, "deepseek_limiter", limiter)
    monkeypatch.setattr(safety, "guarded_call", lambda *args: GuardResult(decision="PASS", safety="Safe", categories=[]))
    requests = []

    def handler(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert any(tool["function"]["name"] == "WeeklyPlan" for tool in payload["tools"])
        with pytest.raises(ModelConcurrencyError), limiter.slot():
            pass
        response = completion().json()
        response["choices"][0]["message"] = {
            "role": "assistant", "content": "", "tool_calls": [{
                "id": "plan-call", "type": "function",
                "function": {"name": "WeeklyPlan", "arguments": json.dumps(plan_data())},
            }],
        }
        response["choices"][0]["finish_reason"] = "tool_calls"
        return httpx.Response(200, json=response)

    with model_transport(handler, disable_streaming=True) as (model, _):
        agent = create_deep_agent(model=model, tools=[], subagents=[],
                                  response_format=ToolStrategy(WeeklyPlan),
                                  middleware=[safety.SafetyMiddleware(structured_output=True)])
        result = runtime.run_weekly_plan(plan_request(), agent=agent)
        assert result.status == "READY"
        assert result.data["items"][0]["category"] == "BODY"
        assert result.data["items"][0]["scheduledWeekdays"] == "1,2,3,4,5,6,7"
    assert len(requests) == 1
