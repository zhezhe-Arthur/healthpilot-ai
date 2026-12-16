"""使用真实路由、会话锁、响应适配器。替身只隔离安全模型及 Java 网络。"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from threading import Barrier, Event
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app import runtime as rt
from app.api.chat import to_chat_response
from app.guardrails.llm_guard import GuardResult
from app.infrastructure import java_business_client as java
from app.middleware import safety_middleware as safety
from app.runtime_context import BusinessRequestContext
from app.schemas.intent import IntentResult, IntentSource, IntentType
from app.schemas.health_profile import HealthProfileResponse
from tests.shared.profile_fixtures import profile_data

QUERY = "查看我的健康画像"
PASS = GuardResult(decision="PASS", safety="Safe", categories=[])
REJECT = GuardResult(decision="REJECT", safety="Unsafe", categories=[])


def context(user=1, client=None):
    auth = java.AuthenticatedContext("java", user, str(uuid4()), 0, 30, f"{user}.test.only")
    if client is None:
        client = Mock(spec=java.JavaBusinessClient)
        client.get_health_profile.return_value = HealthProfileResponse.model_validate(profile_data())
    return BusinessRequestContext(auth, client)


@pytest.fixture
def guard(monkeypatch):
    stub = Mock(return_value=PASS)
    monkeypatch.setattr(safety, "guarded_call", stub)
    return stub


def test_query_only_uses_verified_context_no_state_or_model(guard, monkeypatch):
    ctx = context()
    assert ctx.user_id == 1
    assert ctx.auth_context.delegation_token not in repr(ctx) + repr(ctx.auth_context)
    with pytest.raises(FrozenInstanceError):
        ctx.auth_context = None
    registry = rt.SafeCheckpointRegistry()
    thread = str(uuid4())
    before = registry.commit(thread, "approved")
    for name in ("run_health_chat", "invoke_checkpointed_agent", "commit_agent_checkpoint",
                 "extract_memory_candidates", "prepare_safe_execution"):
        monkeypatch.setattr(rt, name, Mock(side_effect=lambda *a, **kw: pytest.fail("unexpected Agent call")))
    result = rt.run_request(QUERY, thread_id=thread, registry=registry, business_context=ctx)
    assert result.status == "READY" and isinstance(result.data, str)
    assert result.route.target == rt.RouteTarget.QUERY_PROFILE
    assert "中度活动" in result.data and "未填写" in result.data and "虚构备注" in result.data
    assert result.thread_id == thread and result.memory_candidates == []
    assert registry.get(thread) == before
    ctx.java_client.get_health_profile.assert_called_once_with(ctx.auth_context)
    assert guard.call_count == 2
    assert guard.call_args_list[0].args[1:] == (QUERY,)
    assert guard.call_args_list[1].args[1:] == (QUERY, result.data)
    assert ctx.auth_context.delegation_token not in repr(guard.call_args_list) + repr(result)


def test_no_context_or_no_delegation(guard):
    assert rt.run_request(QUERY).status == "REVIEW"
    client = java.JavaBusinessClient()
    try:
        ctx = BusinessRequestContext(java.AuthenticatedContext("java", 1, "test", 0, 30), client)
        result = rt.run_request(QUERY, business_context=ctx)
        assert result.status == "REVIEW" and "授权" in result.messages[0]
    finally:
        client.close()


@pytest.mark.parametrize("exc,hint", [
    (java.JavaBusinessNotFoundError, "还没有建立"),
    (java.JavaBusinessAuthenticationError, "授权"),
    (java.JavaBusinessAccessDeniedError, "授权"),
    (java.JavaBusinessUnavailableError, "暂时不可用"),
    (java.JavaBusinessResponseError, "有效"),
])
def test_unavailable_is_not_business_data(guard, exc, hint, caplog):
    ctx = context()
    ctx.java_client.get_health_profile.side_effect = exc("private-upstream")
    result = rt.run_request(QUERY, business_context=ctx)
    assert result.status == "REVIEW" and hint in result.messages[0]
    assert result.data is None and result.memory_candidates == []
    assert "private-upstream" not in repr(result) + caplog.text
    assert guard.call_count == 1


@pytest.mark.parametrize("sequence,status,calls", [
    ([REJECT], "REJECT", 0), ([None], "REVIEW", 0),
    ([PASS, REJECT], "REJECT", 1), ([PASS, None], "REVIEW", 1),
])
def test_guard_precedes_query_and_release(guard, sequence, status, calls):
    guard.side_effect = sequence
    ctx = context()
    result = rt.run_request(QUERY, business_context=ctx)
    assert result.status == status
    assert ctx.java_client.get_health_profile.call_count == calls
    assert result.data is None and "虚构备注" not in to_chat_response(result).model_dump_json()


@pytest.mark.parametrize("intent,target", [
    ("HEALTH_CHAT", "run_health_chat"), ("OUT_OF_SCOPE", "run_out_of_scope"),
])
def test_unrelated_route_has_no_profile_access(monkeypatch, guard, intent, target):
    ctx = context()
    monkeypatch.setattr(rt, "resolve_intent", lambda *a, **kw: IntentResult(
        intent=IntentType(intent), source=IntentSource.SMALL_LLM))
    other = Mock(return_value=rt.RuntimeResult(status="READY", data="test"))
    monkeypatch.setattr(rt, target, other)
    assert rt.run_request("普通咨询", business_context=ctx).status == "READY"
    other.assert_called_once()
    assert "business_context" not in other.call_args.kwargs
    ctx.java_client.get_health_profile.assert_not_called()


@pytest.mark.parametrize("text", ["你好", "不用修改计划"])
def test_greeting_cancel_do_not_query(guard, text):
    ctx = context()
    assert rt.run_request(text, business_context=ctx).status == "READY"
    ctx.java_client.get_health_profile.assert_not_called()


def test_escape_multiline_and_remote_images(guard):
    ctx = context()
    ctx.java_client.get_health_profile.return_value = HealthProfileResponse.model_validate(
        profile_data(healthNotes="说明\n![alt](https://example.invalid/img)\n<img src='xx'>",
                     sleepSchedule=" \n# 标题"))
    result = rt.run_request(QUERY, business_context=ctx)
    assert result.status == "READY"
    assert "![alt]" not in result.data and "<img" not in result.data
    assert "\n# 标题" not in result.data and r"\!\[alt\]" in result.data


def test_shared_client_parallel_users(guard):
    gate = Barrier(2)
    client = Mock(spec=java.JavaBusinessClient)

    def query(auth):
        gate.wait(5)
        assert auth.delegation_token == f"{auth.user_id}.test.only"
        return HealthProfileResponse.model_validate(profile_data(healthNotes=f"虚构{auth.user_id}"))

    client.get_health_profile.side_effect = query
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda i: rt.run_request(QUERY, business_context=context(i, client)), (1, 2)))
    for i, result in enumerate(results, 1):
        assert result.status == "READY" and f"虚构{i}" in result.data
        assert f"虚构{3-i}" not in result.data


def test_shared_thread_stays_serialized(guard):
    ctx = context()
    thread = str(uuid4())
    first, release, started, second = (Event() for _ in range(4))

    def query(auth):
        if not first.is_set():
            first.set()
            assert release.wait(5)
        else:
            second.set()
        return HealthProfileResponse.model_validate(profile_data())

    def execute():
        started.set()
        return rt.run_request(QUERY, thread_id=thread, business_context=ctx)

    ctx.java_client.get_health_profile.side_effect = query
    with ThreadPoolExecutor(2) as pool:
        one = pool.submit(execute)
        assert first.wait(5)
        started.clear()
        two = pool.submit(execute)
        try:
            assert started.wait(5) and not second.wait(.15)
        finally:
            release.set()
        assert one.result().status == two.result().status == "READY"
        assert second.is_set()
