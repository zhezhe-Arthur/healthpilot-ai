"""完整多轮编排：真实执行图/内存状态，仅替换模型和安全服务传输。"""
import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier, Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langgraph.checkpoint.memory import InMemorySaver

from app import runtime
from app.guardrails.llm_guard import GuardResult
from app.intent import classifier
from app.memory.checkpointer import build_thread_config
from app.memory.context_loader import ConversationContext, load_safe_conversation_context
from app.memory.safe_checkpoint import SafeCheckpointRegistry, get_session_lock
from app.middleware import safety_middleware as safety
from app.schemas.route import RouteTarget


class RecordingModel(FakeListChatModel):
    seen: list = []

    def _call(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        return super()._call(messages, stop=stop, run_manager=run_manager, **kwargs)


def passed():
    return GuardResult(decision="PASS", safety="Safe", categories=[])


@pytest.fixture
def env(monkeypatch):
    guard = Mock(return_value=passed())
    monkeypatch.setattr(safety, "guarded_call", guard)
    memory = Mock(return_value=([], []))
    monkeypatch.setattr(runtime, "extract_memory_candidates", memory)
    model = RecordingModel(responses=["虚构测试回复"])
    agent = create_agent(
        model, tools=[], middleware=[safety.SafetyMiddleware()],
        checkpointer=InMemorySaver(),
    )
    output = {"intent": "HEALTH_CHAT", "domains": [], "requires_clarification": False}

    def respond(request, *, timeout):
        return BytesIO(json.dumps({
            "done": True, "done_reason": "stop",
            "message": {"content": json.dumps(output)},
        }).encode())

    opener = Mock()
    opener.open.side_effect = respond
    monkeypatch.setattr(classifier, "build_opener", Mock(return_value=opener))
    monkeypatch.setattr(classifier, "INTENT_BASE_URL", "http://127.0.0.1:11434")
    monkeypatch.setattr(classifier, "INTENT_API_KEY", "")
    monkeypatch.setattr(classifier, "INTENT_MAX_ATTEMPTS", 2)
    monkeypatch.setattr(classifier, "INTENT_RETRY_DELAY", 0)
    return SimpleNamespace(
        agent=agent, model=model, registry=SafeCheckpointRegistry(),
        guard=guard, memory=memory, send=opener.open, output=output,
    )


def request(env, text, thread_id="context-main", **kwargs):
    return runtime.run_request(
        text, thread_id=thread_id, health_agent=env.agent,
        registry=env.registry, **kwargs,
    )


def payload(call):
    return json.loads(json.loads(call.args[0].data)["messages"][1]["content"])


def contents(messages):
    return [message.content for message in messages]


def safe_history(env, thread_id="context-main"):
    context = load_safe_conversation_context(thread_id, agent=env.agent, registry=env.registry)
    assert context.loaded
    return context.messages


@pytest.mark.parametrize("count", [10, 40, 100])
@pytest.mark.parametrize("same_session", [True, False])
def test_concurrent_safe_checkpoint_sessions_at_acceptance_load(env, count, same_session):
    barrier = Barrier(count)
    def call(index):
        thread = "load-shared" if same_session else f"load-user-{index}"
        barrier.wait(timeout=10)
        return request(env, f"请解释虚构的睡眠建议编号{index}", thread_id=thread)
    with ThreadPoolExecutor(max_workers=count) as pool:
        results = list(pool.map(call, range(count)))
    assert all(result.status == "READY" for result in results)
    if same_session:
        # 最终物理状态必须覆盖每次成功执行；分类窗口仍只读最近六条。
        pointer = env.registry.get("load-shared")
        state = env.agent.get_state({"configurable": {
            "thread_id": pointer.thread_id, "checkpoint_id": pointer.checkpoint_id,
            "checkpoint_ns": pointer.checkpoint_ns,
        }}).values
        human = [m.content for m in state["messages"] if m.type == "human"]
        assert len(human) == len(set(human)) == count
        assert len(safe_history(env, "load-shared")) == 6
    else:
        for index in range(count):
            history = safe_history(env, f"load-user-{index}")
            assert len(history) == 2
            assert history[0].content == f"请解释虚构的睡眠建议编号{index}"


def test_new_session_never_reads_classification_history(env, monkeypatch):
    loader = Mock(side_effect=AssertionError("新会话不读取历史"))
    monkeypatch.setattr(runtime, "load_safe_conversation_context", loader)
    result = request(env, "如何改善睡眠？", thread_id=None)
    assert result.status == "READY"
    assert result.thread_id
    assert env.registry.exists(result.thread_id)
    loader.assert_not_called()
    assert payload(env.send.call_args)["history"] == []


@pytest.mark.parametrize("text,target", [
    ("你好", RouteTarget.GREETING),
    ("帮我制定健康计划", RouteTarget.GENERATE_PLAN),
    ("查看本周健康计划", RouteTarget.QUERY_PLAN),
])
def test_l1_short_circuits_history_even_with_existing_session(env, monkeypatch, text, target):
    assert request(env, "如何改善睡眠？").status == "READY"
    pointer = env.registry.get("context-main")
    env.send.reset_mock()
    loader = Mock(side_effect=AssertionError("L1 不加载分类历史"))
    monkeypatch.setattr(runtime, "load_safe_conversation_context", loader)
    result = request(env, text)
    assert result.route.target == target
    loader.assert_not_called()
    env.send.assert_not_called()
    assert len(env.model.seen) == 1
    assert env.registry.get("context-main") == pointer


def test_three_turns_share_complete_safe_window_through_real_pipeline(env):
    texts = ["如何改善睡眠？", "请解释一下这个建议", "还有什么注意事项？"]
    expected_history = []
    for text in texts:
        before = len(env.guard.call_args_list)
        result = request(env, text)
        assert result.status == "READY"
        assert result.route.target == RouteTarget.HEALTH_AGENT
        assert payload(env.send.call_args) == {"history": expected_history, "current_input": text}
        assert contents(env.model.seen[-1]) == [m["content"] for m in expected_history] + [text]
        calls = env.guard.call_args_list[before:]
        assert calls[0].args == (safety.check_input, text)
        if expected_history:
            assert json.loads(calls[1].args[1]) == {
                "history": expected_history, "current_input": text,
            }
        assert calls[-1].args == (safety.check_output, text, result.data)
        assert len(calls) == (3 if expected_history else 2)
        expected_history.extend([
            {"role": "user", "content": text}, {"role": "assistant", "content": result.data},
        ])
    assert [m.model_dump() for m in safe_history(env)] == expected_history
    assert env.memory.call_count == 3


@pytest.mark.parametrize("failure", ["loaded_false", "exception", "missing_checkpoint"])
def test_history_failure_blocks_model_and_both_agents(env, monkeypatch, failure):
    assert request(env, "如何改善睡眠？").status == "READY"
    if failure == "missing_checkpoint":
        env.registry.commit("context-main", "nonexistent-checkpoint")
    else:
        loader = Mock(return_value=ConversationContext(loaded=False, error="读取失败"))
        if failure == "exception":
            loader.side_effect = RuntimeError("读取失败")
        monkeypatch.setattr(runtime, "load_safe_conversation_context", loader)
    env.send.reset_mock()
    chat, plan = Mock(), Mock()
    monkeypatch.setattr(runtime, "run_health_chat", chat)
    monkeypatch.setattr(runtime, "run_weekly_plan", plan)
    result = request(env, "请解释一下这个建议")
    assert result.status == "REVIEW" and result.data is None
    env.send.assert_not_called()
    chat.assert_not_called()
    plan.assert_not_called()


@pytest.mark.parametrize("failure", ["REJECT", "REVIEW", "unavailable", "exception"])
def test_combined_context_safety_stops_pipeline_without_losing_exception_type(env, monkeypatch, failure):
    assert request(env, "如何改善睡眠？").status == "READY"
    pointer = env.registry.get("context-main")

    def guard(function, *args):
        if function is safety.check_input and args[0].startswith("{"):
            if failure == "unavailable":
                return None
            if failure == "exception":
                raise safety.SafetyServiceException(stage="input")
            return GuardResult(decision=failure, safety="Unsafe", categories=["Violent"])
        return passed()

    env.guard.side_effect = guard
    env.send.reset_mock()
    chat, plan = Mock(), Mock()
    monkeypatch.setattr(runtime, "run_health_chat", chat)
    monkeypatch.setattr(runtime, "run_weekly_plan", plan)
    result = request(env, "请解释一下这个建议")
    assert result.status == ("REJECT" if failure == "REJECT" else "REVIEW")
    expected = (
        runtime.handle_safety_service_exception(safety.SafetyServiceException(stage="input"))
        if failure in {"unavailable", "exception"}
        else runtime.handle_safety_exception(safety.SafetyGuardException(
            stage="input", result=GuardResult(decision=failure, safety="Unsafe", categories=["Violent"]),
        ))
    )
    assert result.messages == expected.messages
    assert result.data is None
    env.send.assert_not_called()
    chat.assert_not_called()
    plan.assert_not_called()
    assert env.registry.get("context-main") == pointer


@pytest.mark.parametrize("has_safe_history", [False, True])
def test_rejected_output_restores_only_safe_history_or_clean_state(env, has_safe_history):
    if has_safe_history:
        assert request(env, "如何改善睡眠？").status == "READY"
    pointer = env.registry.get("context-main")
    before_history = [m.model_dump() for m in safe_history(env)]

    def guard(function, *args):
        if function is safety.check_output and args[0] == "这条回复需要拒绝":
            return GuardResult(decision="REJECT", safety="Unsafe", categories=["Violent"])
        return passed()

    env.guard.side_effect = guard
    rejected = request(env, "这条回复需要拒绝")
    assert rejected.status == "REJECT" and rejected.data is None
    assert env.registry.get("context-main") == pointer
    physical = env.agent.get_state(build_thread_config("context-main"))
    assert "这条回复需要拒绝" in contents(physical.values["messages"])
    if pointer:
        assert physical.config["configurable"]["checkpoint_id"] != pointer.checkpoint_id
    resumed = request(env, "继续解释作息建议")
    assert resumed.status == "READY"
    assert payload(env.send.call_args)["history"] == before_history
    assert contents(env.model.seen[-1]) == [m["content"] for m in before_history] + ["继续解释作息建议"]
    assert "这条回复需要拒绝" not in contents(safe_history(env))


def test_different_thread_ids_keep_history_isolated(env):
    assert request(env, "甲的虚构睡眠咨询", "thread-A").status == "READY"
    assert request(env, "乙的虚构睡眠咨询", "thread-B").status == "READY"
    assert payload(env.send.call_args)["history"] == []
    assert request(env, "请继续解释", "thread-A").status == "READY"
    assert contents(env.model.seen[-1]) == ["甲的虚构睡眠咨询", "虚构测试回复", "请继续解释"]
    assert contents(safe_history(env, "thread-B")) == ["乙的虚构睡眠咨询", "虚构测试回复"]


def test_same_session_locks_history_classification_execution_and_commit(env, monkeypatch):
    assert request(env, "如何改善睡眠？").status == "READY"
    original_loader = runtime.load_safe_conversation_context
    loader = Mock(wraps=original_loader)
    monkeypatch.setattr(runtime, "load_safe_conversation_context", loader)
    entered, release, second_started = Event(), Event(), Event()
    respond = env.send.side_effect

    def blocked(request, *, timeout):
        if json.loads(json.loads(request.data)["messages"][1]["content"])["current_input"] == "第一个后续咨询":
            entered.set()
            assert release.wait(5)
        return respond(request, timeout=timeout)

    def second_request():
        second_started.set()
        return request(env, "第二个后续咨询")

    env.send.side_effect = blocked
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(request, env, "第一个后续咨询")
        try:
            assert entered.wait(5)
            second = pool.submit(second_request)
            assert second_started.wait(5)
            # 用跨线程的锁获取确认完整临界区，而非依赖执行速度。
            lock = get_session_lock("context-main")
            assert not lock.acquire(timeout=0.05)
            assert loader.call_count == 1
        finally:
            release.set()
        assert first.result(5).status == "READY"
        assert second.result(5).status == "READY"
    assert loader.call_count == 2
    assert contents(env.model.seen[-1]) == [
        "如何改善睡眠？", "虚构测试回复", "第一个后续咨询", "虚构测试回复", "第二个后续咨询",
    ]
    assert payload(env.send.call_args)["history"][-2:] == [
        {"role": "user", "content": "第一个后续咨询"},
        {"role": "assistant", "content": "虚构测试回复"},
    ]
    assert len(safe_history(env)) == 6


def test_different_sessions_can_classify_concurrently(env, monkeypatch):
    from app.infrastructure.concurrency import ModelConcurrencyLimiter

    # 此用例验证会话锁隔离；模型容量为 1 时应排队，另有资源竞争测试。
    monkeypatch.setattr(classifier, "local_model_limiter", ModelConcurrencyLimiter("test", 2, 1))
    barrier = Barrier(2)
    respond = env.send.side_effect

    def simultaneous(request, *, timeout):
        barrier.wait(timeout=5)
        return respond(request, timeout=timeout)

    env.send.side_effect = simultaneous
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(request, env, text, tid) for text, tid in [
            ("甲的虚构睡眠咨询", "thread-A"), ("乙的虚构睡眠咨询", "thread-B"),
        ]]
        assert all(future.result(8).status == "READY" for future in futures)
    assert contents(safe_history(env, "thread-A")) == ["甲的虚构睡眠咨询", "虚构测试回复"]
    assert contents(safe_history(env, "thread-B")) == ["乙的虚构睡眠咨询", "虚构测试回复"]


@pytest.mark.parametrize("boundary", ["history", "classifier", "agent", "commit"])
def test_exception_releases_session_lock_for_next_thread(env, monkeypatch, boundary):
    target = {
        "history": "_load_intent_history", "classifier": "resolve_intent",
        "agent": "invoke_checkpointed_agent", "commit": "commit_agent_checkpoint",
    }[boundary]
    with monkeypatch.context() as changes:
        changes.setattr(runtime, target, Mock(side_effect=RuntimeError("模拟失败")))
        failed = request(env, "如何改善睡眠？")
    assert failed.status == "REVIEW" and failed.data is None

    def retry_from_another_thread():
        lock = get_session_lock("context-main")
        assert lock.acquire(timeout=2), "异常后未释放会话锁"
        try:
            return request(env, "重新咨询睡眠")
        finally:
            lock.release()

    with ThreadPoolExecutor(max_workers=1) as pool:
        assert pool.submit(retry_from_another_thread).result(5).status == "READY"


def test_current_negation_cannot_be_overridden_by_plan_history(env):
    assert request(env, "我想了解运动计划的安排原因").status == "READY"
    pointer = env.registry.get("context-main")
    env.send.reset_mock()
    env.output["intent"] = "ADJUST_PLAN"
    result = request(env, "不用修改计划")
    assert result.status == "READY"
    assert result.route.target == RouteTarget.NO_ACTION
    env.send.assert_not_called()
    assert len(env.model.seen) == 1
    assert env.registry.get("context-main") == pointer


def test_classifier_retry_keeps_same_safe_history_without_reloading(env, monkeypatch):
    assert request(env, "如何改善睡眠？").status == "READY"
    respond = env.send.side_effect
    env.send.reset_mock()
    loader = Mock(wraps=runtime.load_safe_conversation_context)
    monkeypatch.setattr(runtime, "load_safe_conversation_context", loader)

    def fail_once(request, *, timeout):
        if env.send.call_count == 1:
            raise TimeoutError("模拟分类服务超时")
        return respond(request, timeout=timeout)

    env.send.side_effect = fail_once
    assert request(env, "请继续解释").status == "READY"
    assert env.send.call_count == 2
    assert payload(env.send.call_args_list[0]) == payload(env.send.call_args_list[1])
    assert len(payload(env.send.call_args)["history"]) == 2
    loader.assert_called_once()


def test_commit_failure_discards_business_result_and_preserves_old_pointer(env, monkeypatch):
    assert request(env, "如何改善睡眠？").status == "READY"
    pointer = env.registry.get("context-main")
    env.memory.reset_mock()
    with monkeypatch.context() as changes:
        changes.setattr(env.registry, "commit", Mock(side_effect=RuntimeError("提交失败")))
        failed = request(env, "这轮提交会失败")
    assert failed.status == "REVIEW" and failed.data is None
    assert failed.memory_candidates == []
    env.memory.assert_not_called()
    assert env.registry.get("context-main") == pointer
    assert request(env, "重新咨询睡眠").status == "READY"
    assert "这轮提交会失败" not in contents(env.model.seen[-1])


def test_commit_uses_this_execution_checkpoint_even_if_another_branch_is_newer(env):
    assert request(env, "如何改善睡眠？").status == "READY"
    original_agent = env.agent
    branch_start = env.registry.build_safe_config("context-main")
    competing = []

    def invoke_with_competing_branch(state, *, config, **kwargs):
        events = original_agent.invoke(state, config=config, **kwargs)
        # 模拟低层另一个分支在本次执行结束后写入，不能把该最新物理状态提交。
        competing.append(original_agent.update_state(branch_start, {"messages": [
            {"role": "user", "content": "另一分支未审查的输入"},
            {"role": "assistant", "content": "另一分支未审查的输出"},
        ]}))
        return events

    env.agent = SimpleNamespace(
        checkpointer=original_agent.checkpointer, get_state=original_agent.get_state,
        invoke=invoke_with_competing_branch,
    )
    result = request(env, "请继续解释")
    assert result.status == "READY"
    pointer = env.registry.get("context-main")
    latest = original_agent.get_state(build_thread_config("context-main"))
    assert latest.config["configurable"]["checkpoint_id"] == competing[0]["configurable"]["checkpoint_id"]
    assert pointer.checkpoint_id != latest.config["configurable"]["checkpoint_id"]
    assert contents(safe_history(env)) == ["如何改善睡眠？", "虚构测试回复", "请继续解释", "虚构测试回复"]
    env.agent = original_agent
    assert request(env, "还有什么注意事项？").status == "READY"
    assert "另一分支未审查的输入" not in contents(env.model.seen[-1])


@pytest.mark.parametrize("entrypoint", ["direct", "unified"])
@pytest.mark.parametrize("decision", ["REJECT", "REVIEW", "unavailable"])
def test_direct_chat_cannot_bypass_combined_history_review(env, entrypoint, decision):
    assert request(env, "如何改善睡眠？").status == "READY"
    pointer = env.registry.get("context-main")

    def reject_context(function, *args):
        if function is safety.check_input and args[0].startswith("{"):
            if decision == "unavailable":
                return None
            return GuardResult(decision=decision, safety="Unsafe", categories=["Violent"])
        return passed()

    env.guard.side_effect = reject_context
    env.send.reset_mock()
    result = (
        runtime.run_health_chat(
            "请继续解释", agent=env.agent, thread_id="context-main", registry=env.registry,
        ) if entrypoint == "direct" else request(env, "请继续解释")
    )
    assert result.status == ("REJECT" if decision == "REJECT" else "REVIEW")
    assert result.data is None
    env.send.assert_not_called()
    assert len(env.model.seen) == 1
    assert env.registry.get("context-main") == pointer


@pytest.mark.parametrize("answer", ["第一个", "是的"])
@pytest.mark.parametrize("has_previous_topic", [False, True])
def test_clarification_followup_reaches_classifier_and_agent(env, answer, has_previous_topic):
    if has_previous_topic:
        assert request(env, "解释一下作息习惯").status == "READY"
    before = [m.model_dump() for m in safe_history(env)]
    pointer = env.registry.get("context-main")
    env.output.update(intent="UNKNOWN", requires_clarification=True)
    first = request(env, "我想了解一下")
    assert first.route.target == RouteTarget.CLARIFICATION
    assert first.messages
    assert env.registry.get("context-main") == pointer
    if pointer is None:
        assert env.agent.checkpointer.get_tuple(build_thread_config("context-main")) is None
    env.output.update(intent="HEALTH_CHAT", requires_clarification=False)
    second = request(env, answer)
    assert second.status == "READY"
    assert payload(env.send.call_args)["history"] == before + [
        {"role": "user", "content": "我想了解一下"},
        {"role": "assistant", "content": first.messages[0]},
    ]
    assert contents(env.model.seen[-1]) == [m["content"] for m in before] + [
        "我想了解一下", first.messages[0], answer,
    ]
    assert env.registry.clarifications.get("context-main") is None


def test_direct_chat_history_load_failure_stops_before_agent(env):
    assert request(env, "如何改善睡眠？").status == "READY"
    pointer = env.registry.get("context-main")
    env.agent.checkpointer.delete_thread("context-main")
    result = runtime.run_health_chat(
        "请继续解释", agent=env.agent, thread_id="context-main", registry=env.registry,
    )
    assert result.status == "REVIEW" and result.data is None
    assert len(env.model.seen) == 1
    assert env.registry.get("context-main") == pointer


def test_direct_new_chat_checks_input_and_output_without_history(env, monkeypatch):
    loader = Mock(side_effect=AssertionError("新会话不能读历史"))
    monkeypatch.setattr(runtime, "load_safe_conversation_context", loader)
    result = runtime.run_health_chat("如何改善睡眠？", agent=env.agent, registry=env.registry)
    assert result.status == "READY"
    loader.assert_not_called()
    assert [c.args[0] for c in env.guard.call_args_list] == [safety.check_input, safety.check_output]
    assert safety._approved_input.get() is None


def test_context_approval_is_not_reused_after_request_finishes(env):
    assert request(env, "如何改善睡眠？").status == "READY"
    # 先让组合审查通过，但输出拒绝，安全快照不变。
    def reject_output(function, *args):
        if function is safety.check_output:
            return GuardResult(decision="REJECT", safety="Unsafe", categories=["Violent"])
        return passed()

    env.guard.side_effect = reject_output
    assert request(env, "请继续解释").status == "REJECT"
    env.guard.reset_mock()

    def reject_context(function, *args):
        if function is safety.check_input and args[0].startswith("{"):
            return GuardResult(decision="REJECT", safety="Unsafe", categories=["Violent"])
        return passed()

    env.guard.side_effect = reject_context
    assert request(env, "请继续解释").status == "REJECT"
    assert [c.args[0] for c in env.guard.call_args_list] == [safety.check_input, safety.check_input]
    assert len(env.model.seen) == 2
    assert runtime._request_history.get() is None


def test_repeated_clarification_keeps_question_chain_without_checkpoint(env):
    env.output.update(intent="UNKNOWN", requires_clarification=True)
    first = request(env, "我想了解一下")
    second = request(env, "还不太确定")
    assert first.route.target == second.route.target == RouteTarget.CLARIFICATION
    assert env.registry.get("context-main") is None
    assert env.agent.checkpointer.get_tuple(build_thread_config("context-main")) is None
    assert env.model.seen == []
    env.output.update(intent="HEALTH_CHAT", requires_clarification=False)
    assert request(env, "第一个").status == "READY"
    assert payload(env.send.call_args)["history"] == [
        {"role": "user", "content": "我想了解一下"},
        {"role": "assistant", "content": first.messages[0]},
        {"role": "user", "content": "还不太确定"},
        {"role": "assistant", "content": second.messages[0]},
    ]


@pytest.mark.parametrize("decision", ["REJECT", "REVIEW", "unavailable"])
def test_unapproved_clarification_is_neither_exposed_nor_saved(env, decision):
    env.output.update(intent="UNKNOWN", requires_clarification=True)
    first = request(env, "我想了解一下")
    original = env.registry.clarifications.get("context-main")

    def block_output(function, *args):
        if function is safety.check_output:
            return None if decision == "unavailable" else GuardResult(
                decision=decision, safety="Unsafe", categories=["Violent"],
            )
        return passed()

    env.guard.side_effect = block_output
    result = request(env, "还不太确定")
    assert result.status == ("REJECT" if decision == "REJECT" else "REVIEW")
    assert result.data is None and result.route is None
    assert first.messages[0] not in result.messages
    assert env.registry.clarifications.get("context-main") == original
    assert env.registry.get("context-main") is None
    assert env.agent.checkpointer.get_tuple(build_thread_config("context-main")) is None


def test_pending_clarification_is_in_next_combined_review(env):
    env.output.update(intent="UNKNOWN", requires_clarification=True)
    first = request(env, "我想了解一下")
    pending = env.registry.clarifications.get("context-main")
    env.send.reset_mock()

    def check_context(function, *args):
        if function is safety.check_input and args[0].startswith("{"):
            data = json.loads(args[0])
            assert data["history"] == [
                {"role": "user", "content": "我想了解一下"},
                {"role": "assistant", "content": first.messages[0]},
            ]
            assert data["current_input"] == "第一个"
            return GuardResult(decision="REJECT", safety="Unsafe", categories=["Violent"])
        return passed()

    env.guard.side_effect = check_context
    result = request(env, "第一个")
    assert result.status == "REJECT" and result.data is None
    env.send.assert_not_called()
    assert env.model.seen == []
    assert env.registry.clarifications.get("context-main") == pending


@pytest.mark.parametrize("failure", ["output", "commit"])
def test_failed_answer_preserves_clarification_and_retry_ignores_dirty_state(env, monkeypatch, failure):
    env.output.update(intent="UNKNOWN", requires_clarification=True)
    first = request(env, "我想了解一下")
    pending = env.registry.clarifications.get("context-main")
    env.output.update(intent="HEALTH_CHAT", requires_clarification=False)
    with monkeypatch.context() as changes:
        if failure == "commit":
            changes.setattr(env.registry, "commit", Mock(side_effect=RuntimeError("提交失败")))
        else:
            def reject_output(function, *args):
                return GuardResult(decision="REJECT", safety="Unsafe", categories=["Violent"]) if function is safety.check_output else passed()
            changes.setattr(env.guard, "side_effect", reject_output)
        failed = request(env, "第一个")
    assert failed.status in {"REJECT", "REVIEW"} and failed.data is None
    assert env.registry.get("context-main") is None
    assert env.registry.clarifications.get("context-main") == pending
    assert env.agent.checkpointer.get_tuple(build_thread_config("context-main")) is not None
    assert request(env, "是的").status == "READY"
    assert contents(env.model.seen[-1]) == ["我想了解一下", first.messages[0], "是的"]
    assert env.registry.clarifications.get("context-main") is None


def test_clarification_does_not_hide_missing_safe_checkpoint(env):
    assert request(env, "如何改善睡眠？").status == "READY"
    env.output.update(intent="UNKNOWN", requires_clarification=True)
    assert request(env, "我想了解一下").route.target == RouteTarget.CLARIFICATION
    env.agent.checkpointer.delete_thread("context-main")
    env.send.reset_mock()
    result = request(env, "第一个")
    assert result.status == "REVIEW" and result.data is None
    env.send.assert_not_called()
    assert len(env.model.seen) == 1


@pytest.mark.parametrize("text", ["不用修改计划", "你好", "帮我制定健康计划"])
def test_cancel_or_explicit_other_business_clears_pending_question(env, text):
    env.output.update(intent="UNKNOWN", requires_clarification=True)
    assert request(env, "我想了解一下").route.target == RouteTarget.CLARIFICATION
    request(env, text)
    assert env.registry.clarifications.get("context-main") is None
    env.output.update(intent="HEALTH_CHAT", requires_clarification=False)
    assert request(env, "另一项睡眠咨询").status == "READY"
    assert payload(env.send.call_args)["history"] == []


def test_clarification_context_is_isolated_between_sessions(env):
    env.output.update(intent="UNKNOWN", requires_clarification=True)
    first = request(env, "我想了解一下", "thread-A")
    env.output.update(intent="HEALTH_CHAT", requires_clarification=False)
    assert request(env, "第一个", "thread-B").status == "READY"
    assert payload(env.send.call_args)["history"] == []
    assert request(env, "第一个", "thread-A").status == "READY"
    assert contents(env.model.seen[-1]) == ["我想了解一下", first.messages[0], "第一个"]


def test_clarification_save_failure_does_not_return_untracked_question(env, monkeypatch):
    env.output.update(intent="UNKNOWN", requires_clarification=True)
    monkeypatch.setattr(env.registry.clarifications, "save", Mock(side_effect=RuntimeError("保存失败")))
    result = request(env, "我想了解一下")
    assert result.status == "REVIEW" and result.data is None and result.route is None
    assert env.registry.clarifications.get("context-main") is None
    assert env.registry.get("context-main") is None
    assert env.model.seen == []


def test_followup_waits_until_clarification_is_checked_and_saved(env):
    entered, release, second_started = Event(), Event(), Event()
    env.output.update(intent="UNKNOWN", requires_clarification=True)

    def review_question(function, *args):
        if function is safety.check_output and args[0].startswith("{"):
            entered.set()
            assert release.wait(5)
        return passed()

    def followup():
        second_started.set()
        return request(env, "第一个")

    env.guard.side_effect = review_question
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(request, env, "我想了解一下")
        try:
            assert entered.wait(5)
            env.output.update(intent="HEALTH_CHAT", requires_clarification=False)
            second = pool.submit(followup)
            assert second_started.wait(5)
            assert env.registry.clarifications.get("context-main") is None
            lock = get_session_lock("context-main")
            acquired = lock.acquire(timeout=0.05)
            if acquired:
                lock.release()
            assert not acquired
        finally:
            release.set()
        question = first.result(5)
        assert question.route.target == RouteTarget.CLARIFICATION
        assert second.result(5).status == "READY"
    assert contents(env.model.seen[-1]) == ["我想了解一下", question.messages[0], "第一个"]
