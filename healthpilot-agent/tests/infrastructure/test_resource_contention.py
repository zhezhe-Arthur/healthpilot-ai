"""真实限制器与业务调用链的资源竞争、重试和 Fail-Closed 验收。"""
import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Event
from unittest.mock import Mock

import pytest
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver

from app import runtime
from app.agent import health_agent, weekly_plan_agent
from app.guardrails import llm_guard
from app.infrastructure import chat_model
from app.infrastructure.concurrency import ModelConcurrencyError, ModelConcurrencyLimiter
from app.intent import classifier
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
    monkeypatch.setattr(health_agent.health_agent, "checkpointer", InMemorySaver())
    generate = Mock(side_effect=AssertionError("已满时不得访问模型"))
    monkeypatch.setattr(ChatOpenAI, "_generate", generate)
    registry = SafeCheckpointRegistry()
    assert isinstance(health_agent.model, chat_model.LimitedChatOpenAI)
    assert isinstance(weekly_plan_agent.weekly_plan_model, chat_model.LimitedChatOpenAI)
    assert runtime.general_model.bound is health_agent.model
    with limiter.slot():
        if path == "health":
            result = runtime.run_health_chat("虚构睡眠咨询", thread_id="busy", registry=registry)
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
    generate.assert_not_called()
