
import threading

import pytest

from concurrent.futures import ThreadPoolExecutor

from app.infrastructure.concurrency import (
    ModelConcurrencyLimiter,
    ModelConcurrencyError,
)


# ==========================================
# 1. 正常获取执行名额
# ==========================================

def test_acquire_slot():

    limiter = ModelConcurrencyLimiter(
        name="test",
        max_concurrency=1,
        queue_timeout=0.1,
    )

    with limiter.slot():

        result = "执行成功"

    assert result == "执行成功"


# ==========================================
# 2. 执行完成后释放名额
# ==========================================

def test_release_slot():

    limiter = ModelConcurrencyLimiter(
        name="test",
        max_concurrency=1,
        queue_timeout=0.1,
    )

    # 连续执行5次
    for _ in range(5):

        with limiter.slot():

            pass


# ==========================================
# 3. 异常时仍然释放名额
# ==========================================

def test_release_after_exception():

    limiter = ModelConcurrencyLimiter(
        name="test",
        max_concurrency=1,
        queue_timeout=0.1,
    )

    with pytest.raises(RuntimeError):

        with limiter.slot():

            raise RuntimeError(
                "模拟模型执行异常"
            )

    # 上一次执行失败后，
    # 仍然可以再次获取执行名额
    with limiter.slot():

        assert True


# ==========================================
# 4. 排队超时
# ==========================================

def test_queue_timeout():

    limiter = ModelConcurrencyLimiter(
        name="test",
        max_concurrency=1,
        queue_timeout=0.05,
    )

    # 占用唯一的执行名额
    with limiter.slot():

        # 第二次获取必须超时
        with pytest.raises(
            ModelConcurrencyError
        ):

            with limiter.slot():

                pytest.fail(
                    "不应该获得执行名额"
                )


# ==========================================
# 5. 超时后容量不会被错误释放
# ==========================================

def test_timeout_does_not_release_slot():

    limiter = ModelConcurrencyLimiter(
        name="test",
        max_concurrency=1,
        queue_timeout=0.05,
    )

    with limiter.slot():

        # 连续两次获取都应该失败
        for _ in range(2):

            with pytest.raises(
                ModelConcurrencyError
            ):

                with limiter.slot():

                    pytest.fail(
                        "超时后不能错误释放名额"
                    )

    # 原有任务正常完成后，
    # 才允许再次获取执行名额
    with limiter.slot():

        assert True


# ==========================================
# 6. 验证真实多线程并发限制
# ==========================================

def test_max_concurrency():

    limiter = ModelConcurrencyLimiter(
        name="test",
        max_concurrency=3,
        queue_timeout=10,
    )

    active = 0
    peak = 0

    lock = threading.Lock()

    # 前三个任务同时进入，
    # 用 Barrier 确保达到并发上限
    barrier = threading.Barrier(
        3,
        timeout=5,
    )

    def worker(index):

        nonlocal active
        nonlocal peak

        with limiter.slot():

            with lock:

                active += 1
                peak = max(peak, active)

            try:

                if index < 3:

                    barrier.wait()

                return index

            finally:

                with lock:

                    active -= 1

    # 创建10个工作线程，
    # 但模型限制器只允许3个同时执行
    with ThreadPoolExecutor(
        max_workers=10
    ) as executor:

        futures = [
            executor.submit(worker, index)
            for index in range(10)
        ]

        results = [
            future.result(timeout=15)
            for future in futures
        ]

    assert len(results) == 10

    assert peak == 3

    assert active == 0

    print(f"\n模型实际最大并发：{peak}")


# ==========================================
# 7. 不同限制器互不影响
# ==========================================

def test_independent_limiters():

    local = ModelConcurrencyLimiter(
        name="local",
        max_concurrency=1,
        queue_timeout=0.1,
    )

    remote = ModelConcurrencyLimiter(
        name="remote",
        max_concurrency=1,
        queue_timeout=0.1,
    )

    # 即使本地模型正在执行，
    # 远程模型依然可以获取执行名额
    with local.slot():

        with remote.slot():

            assert True


# ==========================================
# 8. 非法并发容量（2条）
# ==========================================

@pytest.mark.parametrize(
    "capacity",
    [0, -1],
)
def test_invalid_capacity(capacity):

    with pytest.raises(ValueError):

        ModelConcurrencyLimiter(
            name="test",
            max_concurrency=capacity,
            queue_timeout=1,
        )


# ==========================================
# 9. 非法排队超时（2条）
# ==========================================

@pytest.mark.parametrize(
    "timeout",
    [0, -1],
)
def test_invalid_queue_timeout(timeout):

    with pytest.raises(ValueError):

        ModelConcurrencyLimiter(
            name="test",
            max_concurrency=1,
            queue_timeout=timeout,
        )


@pytest.mark.parametrize("capacity", [True, 1.5, float("nan"), "2"])
def test_capacity_must_be_an_integer(capacity):
    with pytest.raises(ValueError):
        ModelConcurrencyLimiter("test", capacity, 1)


@pytest.mark.parametrize("timeout", [True, float("nan"), float("inf"), "1"])
def test_timeout_must_be_finite(timeout):
    with pytest.raises(ValueError):
        ModelConcurrencyLimiter("test", 1, timeout)


def test_duplicate_context_exit_does_not_inflate_capacity():
    limiter = ModelConcurrencyLimiter("test", 1, 0.02)
    lease = limiter.slot()
    lease.__enter__()
    lease.__exit__(None, None, None)
    lease.__exit__(None, None, None)
    with limiter.slot(), pytest.raises(ModelConcurrencyError), limiter.slot():
        pass
    # 信号量本身也拒绝非持有方过量释放。
    with pytest.raises(ValueError):
        limiter._semaphore.release()


@pytest.mark.parametrize("when", ["queued", "executing"])
def test_async_cancellation_never_leaks_or_inflates_capacity(when):
    import asyncio

    limiter = ModelConcurrencyLimiter("test", 1, 0.02)

    async def scenario():
        started = asyncio.Event()

        async def worker():
            started.set()
            async with limiter.async_slot():
                await asyncio.Event().wait()

        lease = limiter.slot() if when == "queued" else None
        if lease:
            lease.__enter__()
        task = asyncio.create_task(worker())
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        if lease:
            with pytest.raises(ModelConcurrencyError):
                async with limiter.async_slot():
                    pytest.fail("取消排队不能释放其他任务持有的名额")
            lease.__exit__(None, None, None)
        async with limiter.async_slot():
            with pytest.raises(ModelConcurrencyError), limiter.slot():
                pass

    asyncio.run(scenario())


def test_sync_async_compete_for_one_capacity():
    import asyncio

    limiter = ModelConcurrencyLimiter("test", 1, 1)
    entered = threading.Event()
    release = threading.Event()

    def sync_worker():
        with limiter.slot():
            entered.set()
            assert release.wait(3)

    async def scenario():
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(sync_worker)
            assert entered.wait(2)
            acquired = False

            async def async_worker():
                nonlocal acquired
                async with limiter.async_slot():
                    acquired = True

            task = asyncio.create_task(async_worker())
            try:
                await asyncio.sleep(0.03)
                assert not acquired
            finally:
                release.set()
            await asyncio.wait_for(task, 2)
            future.result(2)
            assert acquired

    asyncio.run(scenario())


# 合并原模块：test_model_concurrency_integration.py

from unittest.mock import Mock, patch


from langchain_openai import ChatOpenAI
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
)
from langchain_core.outputs import (
    ChatGeneration,
    ChatResult,
)


from app.infrastructure import chat_model

from app.guardrails import llm_guard
from app.intent import classifier

from app.schemas.intent import (
    IntentType,
    IntentSource,
)


# ==========================================
# 公共测试限制器
# ==========================================

@pytest.fixture
def limiter():

    return ModelConcurrencyLimiter(
        name="test",
        max_concurrency=1,
        queue_timeout=0.05,
    )


# ==========================================
# 1. 安全模型过载时不发送 HTTP 请求
# ==========================================

def test_guard_overload(limiter, monkeypatch):

    monkeypatch.setattr(
        llm_guard,
        "local_model_limiter",
        limiter,
    )

    opener = Mock()

    monkeypatch.setattr(
        llm_guard,
        "build_opener",
        Mock(return_value=opener),
    )

    # 占用唯一的模型执行名额
    with limiter.slot():

        with pytest.raises(ModelConcurrencyError):

            llm_guard.check_input(
                "最近睡眠不好"
            )

    # 排队超时后不能发送网络请求
    opener.open.assert_not_called()


# ==========================================
# 2. 安全模型过载不重复重试
# ==========================================

def test_guard_overload_no_retry():

    guard = Mock(
        side_effect=ModelConcurrencyError(
            "模型繁忙"
        )
    )

    result = llm_guard.guarded_call(
        guard,
        "测试消息",
        max_attempts=3,
        retry_delay=0,
    )

    # 安全服务不可用
    assert result is None

    # 即使设置3次尝试，也不重复排队
    guard.assert_called_once()


# ==========================================
# 3. 意图模型过载时不发送 HTTP 请求
# ==========================================

def test_intent_overload(limiter, monkeypatch):

    monkeypatch.setattr(
        classifier,
        "local_model_limiter",
        limiter,
    )

    opener = Mock()

    monkeypatch.setattr(
        classifier,
        "build_opener",
        Mock(return_value=opener),
    )

    with limiter.slot():

        with pytest.raises(ModelConcurrencyError):

            classifier._call_intent_model(
                "Redis是什么？"
            )

    opener.open.assert_not_called()


# ==========================================
# 4. 意图模型过载不重复重试
# ==========================================

def test_intent_overload_no_retry(monkeypatch):

    mock_call = Mock(
        side_effect=ModelConcurrencyError(
            "模型繁忙"
        )
    )

    monkeypatch.setattr(
        classifier,
        "_call_intent_model",
        mock_call,
    )

    result = classifier.classify_with_small_llm(
        "Redis是什么？"
    )

    assert result.intent == IntentType.UNKNOWN

    assert result.source == IntentSource.UNKNOWN

    mock_call.assert_called_once()


# ==========================================
# 5. 两个本地模型共享同一个限制器
# ==========================================

def test_shared_local_limiter():

    assert (
        llm_guard.local_model_limiter
        is classifier.local_model_limiter
    )


# ==========================================
# 公共测试模型
# ==========================================

@pytest.fixture
def model():

    return chat_model.LimitedChatOpenAI(
        model="test-model",
        api_key="test-key",
        streaming=False,
        disable_streaming=True,
        max_retries=0,
    )


# ==========================================
# 6. DeepSeek 模型正常执行
# ==========================================

def test_deepseek_success(
    model,
    limiter,
    monkeypatch,
):

    monkeypatch.setattr(
        chat_model,
        "deepseek_limiter",
        limiter,
    )

    expected = ChatResult(
        generations=[
            ChatGeneration(
                message=AIMessage(
                    content="模拟模型回答"
                )
            )
        ]
    )

    # Mock 父类生成方法
    # 不发送真实 DeepSeek 请求
    with patch.object(
        ChatOpenAI,
        "_generate",
        return_value=expected,
    ) as generate:

        response = model.invoke([
            HumanMessage(content="测试消息")
        ])

        generate.assert_called_once()

    assert response.content == "模拟模型回答"


# ==========================================
# 7. DeepSeek 过载时不执行父类生成
# ==========================================

def test_deepseek_overload(
    model,
    limiter,
    monkeypatch,
):

    monkeypatch.setattr(
        chat_model,
        "deepseek_limiter",
        limiter,
    )

    with patch.object(
        ChatOpenAI,
        "_generate",
    ) as generate:

        # 模拟所有执行名额已经占用
        with limiter.slot():

            with pytest.raises(
                ModelConcurrencyError
            ):

                model.invoke([
                    HumanMessage(content="测试消息")
                ])

        generate.assert_not_called()


# ==========================================
# 8. DeepSeek 异常时释放执行名额
# ==========================================

def test_deepseek_release_after_error(
    model,
    limiter,
    monkeypatch,
):

    monkeypatch.setattr(
        chat_model,
        "deepseek_limiter",
        limiter,
    )

    with patch.object(
        ChatOpenAI,
        "_generate",
        side_effect=RuntimeError(
            "模拟模型调用失败"
        ),
    ):

        with pytest.raises(RuntimeError):

            model.invoke([
                HumanMessage(content="测试消息")
            ])

    # 模型失败后，仍然能够获取执行名额
    with limiter.slot():

        assert True


# ==========================================
# 9. bind() 后仍然保留并发保护
# ==========================================

def test_bound_model_keeps_limiter(
    model,
    limiter,
    monkeypatch,
):

    monkeypatch.setattr(
        chat_model,
        "deepseek_limiter",
        limiter,
    )

    # 模拟 Runtime 中的 general_model
    bound_model = model.bind(
        max_tokens=512
    )

    with patch.object(
        ChatOpenAI,
        "_generate",
    ) as generate:

        with limiter.slot():

            with pytest.raises(
                ModelConcurrencyError
            ):

                bound_model.invoke([
                    HumanMessage(
                        content="Redis是什么？"
                    )
                ])

        generate.assert_not_called()


# 合并原模块：test_concurrency_config.py
"""容量配置在启动时校验；测试只读取无密钥字段。"""
from pydantic import ValidationError

from app.config import Settings


@pytest.mark.parametrize("field,value", [
    ("local_model_max_concurrency", 0), ("local_model_max_concurrency", 101),
    ("local_model_max_concurrency", 1.5),
    ("deepseek_max_concurrency", 0), ("deepseek_max_concurrency", 501),
    ("deepseek_max_concurrency", 1.5),
    ("local_model_queue_timeout", 0), ("local_model_queue_timeout", 121),
    ("local_model_queue_timeout", float("nan")), ("local_model_queue_timeout", float("inf")),
    ("deepseek_queue_timeout", 0), ("deepseek_queue_timeout", 121),
    ("deepseek_queue_timeout", float("nan")), ("deepseek_queue_timeout", float("inf")),
])
def test_invalid_model_capacity_rejected(field, value):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{field: value})


def test_capacity_environment_names_and_units(monkeypatch):
    values = {
        "APP_THREAD_POOL_TOKENS": "3", "LOCAL_MODEL_MAX_CONCURRENCY": "2",
        "LOCAL_MODEL_QUEUE_TIMEOUT": "0.25", "DEEPSEEK_MAX_CONCURRENCY": "4",
        "DEEPSEEK_QUEUE_TIMEOUT": "0.5",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    config = Settings(_env_file=None)
    for key, value in values.items():
        assert getattr(config, key.lower()) == float(value)


# 合并原模块：test_chat_model_paths.py
"""使用真实 LangChain 模型封装与模拟 HTTP，覆盖公共调用入口。"""
import asyncio
import json
from contextlib import contextmanager

import httpx
from langchain_core.callbacks import BaseCallbackHandler
from pydantic import BaseModel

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


# 合并原模块：test_resource_contention.py
"""真实限制器与业务调用链的资源竞争、重试和 Fail-Closed 验收。"""
from io import BytesIO
from threading import Event
from unittest.mock import Mock

from langgraph.checkpoint.memory import InMemorySaver

from app import runtime
from app.agent import health_agent, weekly_plan_agent
from app.memory.safe_checkpoint import SafeCheckpointRegistry
from app.middleware import safety_middleware as safety
from tests.shared.plan_fixtures import plan_request


def passed():
    return llm_guard.GuardResult(decision="PASS", safety="Safe", categories=[])


def intent_response():
    return BytesIO(json.dumps({"done": True, "message": {"content": json.dumps({
        "intent": "HEALTH_CHAT", "domains": [], "requires_clarification": False,
    })}}).encode())


def test_qwen_execution_blocks_guard_and_fail_closes_runtime(monkeypatch):
    limiter = ModelConcurrencyLimiter("local", 1, 0.02)
    for module in (classifier, llm_guard):
        monkeypatch.setattr(module, "local_model_limiter", limiter)
    entered, release = Event(), Event()

    def classify(request, *, timeout):
        entered.set()
        assert release.wait(3)
        return intent_response()

    monkeypatch.setattr(classifier, "build_opener", lambda *args: Mock(open=classify))
    guard_http = Mock()
    monkeypatch.setattr(llm_guard, "build_opener", lambda *args: guard_http)
    resolve, agent = Mock(), Mock()
    monkeypatch.setattr(runtime, "resolve_intent", resolve)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(classifier._call_intent_model, "模拟咨询")
        try:
            assert entered.wait(2)
            result = runtime.run_request("如何改善睡眠？", health_agent=agent, registry=SafeCheckpointRegistry())
            assert result.status == "REVIEW" and result.data is None
            assert not result.memory_candidates
            resolve.assert_not_called()
            agent.invoke.assert_not_called()
            guard_http.open.assert_not_called()
        finally:
            release.set()
        assert future.result(2).intent.value == "HEALTH_CHAT"


@pytest.mark.parametrize("module", [llm_guard, classifier])
def test_http_failure_releases_capacity_before_retry(monkeypatch, module):
    limiter = ModelConcurrencyLimiter("local", 1, 0.02)
    monkeypatch.setattr(module, "local_model_limiter", limiter)
    calls = []
    delays = []

    def send(request, *, timeout):
        calls.append(timeout)
        with pytest.raises(ModelConcurrencyError), limiter.slot():
            pass
        if len(calls) == 1:
            raise TimeoutError("模拟 HTTP 超时")
        if module is classifier:
            return intent_response()
        return BytesIO(json.dumps({"message": {"content": "Safety: Safe\nCategories: None"}}).encode())

    def retry_wait(delay):
        delays.append(delay)
        with limiter.slot():
            pass

    monkeypatch.setattr(module, "build_opener", lambda *args: Mock(open=send))
    monkeypatch.setattr(module.time, "sleep", retry_wait)
    if module is classifier:
        monkeypatch.setattr(classifier, "INTENT_MAX_ATTEMPTS", 2)
        result = classifier.classify_with_small_llm("如何改善睡眠？")
        assert result.intent.value == "HEALTH_CHAT"
        assert calls == [classifier.INTENT_TIMEOUT] * 2
    else:
        result = llm_guard.guarded_call(llm_guard.check_input, "虚构输入", max_attempts=2)
        assert result.decision == "PASS"
        assert calls == [llm_guard.GUARD_TIMEOUT] * 2
    assert len(delays) == 1


@pytest.mark.parametrize("path", ["health", "weekly", "memory", "out_of_scope"])
def test_all_production_deepseek_consumers_share_capacity(monkeypatch, path):
    limiter = ModelConcurrencyLimiter("deepseek", 1, 0.02)
    monkeypatch.setattr(chat_model, "deepseek_limiter", limiter)
    monkeypatch.setattr(safety, "guarded_call", lambda *args: passed())
    slot = Mock(wraps=limiter.slot)
    monkeypatch.setattr(limiter, "slot", slot)
    generate = Mock(side_effect=AssertionError("已满时不得访问模型"))
    monkeypatch.setattr(ChatOpenAI, "_generate", generate)
    registry = SafeCheckpointRegistry()
    assert isinstance(health_agent.model, chat_model.LimitedChatOpenAI)
    assert isinstance(weekly_plan_agent.weekly_plan_model, chat_model.LimitedChatOpenAI)
    assert runtime.general_model.bound is health_agent.model
    with limiter.slot():
        if path == "health":
            agent = health_agent.create_health_agent(InMemorySaver())
            result = runtime.run_health_chat("虚构睡眠咨询", agent=agent, thread_id="busy", registry=registry)
            assert result.status == "REVIEW" and result.data is None
            assert not registry.exists("busy")
        elif path == "weekly":
            result = runtime.run_weekly_plan(plan_request())
            assert result.status == "REVIEW" and result.data is None
        elif path == "memory":
            with pytest.raises(ModelConcurrencyError):
                health_agent.extract_health_memory("我每天步行")
        else:
            result = runtime.run_out_of_scope("虚构问题", model=runtime.general_model)
            assert result.status == "READY"
            assert result.data == "我是专注于健康管理的AI助手，暂时无法回答这个问题。"
    assert slot.call_count == 2  # 测试占用一次，被测调用实际争用一次。
    generate.assert_not_called()
