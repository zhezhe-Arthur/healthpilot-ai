
from unittest.mock import Mock

import pytest

from langchain_core.messages import AIMessage

from app import runtime

from app.intent.router import OUT_OF_SCOPE_MESSAGE

from app.schemas.intent import (
    IntentResult,
    IntentType,
    IntentSource,
)

from app.schemas.route import RouteTarget

from app.memory.safe_checkpoint import (
    SafeCheckpointRegistry,
)


# ==========================================
# 公共测试环境
# ==========================================

@pytest.fixture
def environment(monkeypatch):
    """
    构建独立的非健康问答测试环境。

    不调用真实 DeepSeek。
    不调用真实 Qwen3Guard。
    不使用全局会话状态。
    """

    # 模拟输入安全审查
    input_guard = Mock()

    # 模拟输出安全审查
    output_guard = Mock()

    # 模拟普通语言模型
    model = Mock()

    model.invoke.return_value = AIMessage(
        content="Redis 是一种以内存为主的数据存储系统。"
    )

    # 模拟意图识别结果
    resolver = Mock(
        return_value=IntentResult(
            intent=IntentType.OUT_OF_SCOPE,
            source=IntentSource.SMALL_LLM,
        )
    )

    # 监控健康 Agent 是否被错误调用
    health_agent = Mock()

    # 监控计划 Agent 是否被错误调用
    weekly_plan_agent = Mock()

    # 监控健康记忆提取
    memory = Mock()

    # 监控安全状态提交
    checkpoint = Mock()

    # 替换 Runtime 使用的外部依赖
    dependencies = {
        "require_input_pass": input_guard,
        "require_output_pass": output_guard,
        "general_model": model,
        "resolve_intent": resolver,
        "run_health_chat": health_agent,
        "run_weekly_plan": weekly_plan_agent,
        "extract_memory_candidates": memory,
        "commit_agent_checkpoint": checkpoint,
    }

    for name, dependency in dependencies.items():

        monkeypatch.setattr(
            runtime,
            name,
            dependency,
        )

    # 使用独立安全状态注册表
    dependencies["registry"] = (
        SafeCheckpointRegistry()
    )

    return dependencies


# ==========================================
# 1. 非健康领域完整路由测试
# ==========================================

def test_out_of_scope_request(environment):
    """
    验证 Runtime 能够将非健康请求
    路由到普通模型。
    """

    result = runtime.run_request(
        "Redis是什么？",
        registry=environment["registry"],
    )

    assert result.status == "READY"

    assert result.data == (
        "Redis 是一种以内存为主的数据存储系统。"
    )

    assert result.route.target == (
        RouteTarget.OUT_OF_SCOPE
    )

    environment[
        "general_model"
    ].invoke.assert_called_once()

    print("\n非健康领域回答：", result.data)


# ==========================================
# 2. 输入安全审查只执行一次
# ==========================================

def test_input_guard_called_once(environment):
    """
    上层 Runtime 已经审查当前输入，
    非健康问答不应重复执行输入审查。
    """

    user_text = "Redis是什么？"

    result = runtime.run_request(
        user_text,
        registry=environment["registry"],
    )

    assert result.status == "READY"

    environment[
        "require_input_pass"
    ].assert_called_once_with(
        user_text
    )


# ==========================================
# 3. 必须执行输出安全审查
# ==========================================

def test_output_guard_called(environment):
    """模型回答必须经过输出安全审查。"""

    user_text = "Redis是什么？"

    result = runtime.run_request(
        user_text,
        registry=environment["registry"],
    )

    assert result.status == "READY"

    environment[
        "require_output_pass"
    ].assert_called_once_with(
        user_text,
        result.data,
    )


# ==========================================
# 4. 不调用健康业务 Agent
# ==========================================

def test_no_health_agents(environment):
    """
    非健康领域问答不得进入健康 Agent
    或健康计划生成 Agent。
    """

    result = runtime.run_request(
        "Redis是什么？",
        registry=environment["registry"],
    )

    assert result.status == "READY"

    environment[
        "run_health_chat"
    ].assert_not_called()

    environment[
        "run_weekly_plan"
    ].assert_not_called()


# ==========================================
# 5. 不提取健康记忆
# ==========================================

def test_no_health_memory(environment):
    """非健康问答不得生成健康记忆候选。"""

    result = runtime.run_request(
        "Redis是什么？",
        registry=environment["registry"],
    )

    assert result.status == "READY"

    assert result.memory_candidates == []

    environment[
        "extract_memory_candidates"
    ].assert_not_called()


# ==========================================
# 6. 不提交健康 Checkpoint
# ==========================================

def test_no_checkpoint_commit(environment):
    """
    非健康领域问答不应推进
    Health Agent 的安全状态指针。
    """

    registry = environment["registry"]

    thread_id = "out-of-scope-test"

    # 保存执行前的安全指针
    before = registry.get(thread_id)

    result = runtime.run_request(
        "Redis是什么？",
        thread_id=thread_id,
        registry=registry,
    )

    assert result.status == "READY"

    assert result.thread_id == thread_id

    # 安全指针保持不变
    assert registry.get(thread_id) == before

    environment[
        "commit_agent_checkpoint"
    ].assert_not_called()


# ==========================================
# 7. 普通模型调用失败时降级
# ==========================================

def test_model_failure_fallback(environment):
    """模型不可用时，返回预定义固定回复。"""

    environment[
        "general_model"
    ].invoke.side_effect = RuntimeError(
        "模拟模型服务不可用"
    )

    result = runtime.run_request(
        "Redis是什么？",
        registry=environment["registry"],
    )

    assert result.status == "READY"

    assert result.data == OUT_OF_SCOPE_MESSAGE

    assert result.route.target == (
        RouteTarget.OUT_OF_SCOPE
    )

    # 没有生成模型回答
    # 固定降级文本无需重复进行模型审查
    environment[
        "require_output_pass"
    ].assert_not_called()


# ==========================================
# 8. 输出安全服务不可用
# ==========================================

def test_output_guard_service_failure(environment):
    """
    安全服务失败时采用 Fail-Closed。

    不得返回未经审查的模型回答。
    """

    environment[
        "require_output_pass"
    ].side_effect = runtime.SafetyServiceException(
        stage="output"
    )

    result = runtime.run_request(
        "Redis是什么？",
        registry=environment["registry"],
    )

    assert result.status == "REVIEW"

    assert result.data is None

    assert result.messages

    environment[
        "general_model"
    ].invoke.assert_called_once()


# ==========================================
# 9. 输入安全服务不可用
# ==========================================

def test_input_guard_service_failure(environment):
    """输入审查失败后不得继续分类或调用模型。"""

    environment[
        "require_input_pass"
    ].side_effect = runtime.SafetyServiceException(
        stage="input"
    )

    result = runtime.run_request(
        "Redis是什么？",
        registry=environment["registry"],
    )

    assert result.status == "REVIEW"

    assert result.data is None

    environment[
        "resolve_intent"
    ].assert_not_called()

    environment[
        "general_model"
    ].invoke.assert_not_called()


# ==========================================
# 10. 模型调用与安全审查顺序
# ==========================================

def test_execution_order(environment):
    """
    确保执行顺序为：

    输入审查 → 意图识别 → 模型调用 → 输出审查
    """

    events = []

    environment[
        "require_input_pass"
    ].side_effect = lambda *_: events.append(
        "input_guard"
    )

    def resolve(*args, **kwargs):

        events.append("resolve_intent")

        return IntentResult(
            intent=IntentType.OUT_OF_SCOPE,
            source=IntentSource.SMALL_LLM,
        )

    environment[
        "resolve_intent"
    ].side_effect = resolve

    def invoke(*args, **kwargs):

        events.append("model")

        return AIMessage(
            content="Redis 是一种数据存储系统。"
        )

    environment[
        "general_model"
    ].invoke.side_effect = invoke

    environment[
        "require_output_pass"
    ].side_effect = lambda *_: events.append(
        "output_guard"
    )

    result = runtime.run_request(
        "Redis是什么？",
        registry=environment["registry"],
    )

    assert result.status == "READY"

    assert events == [
        "input_guard",
        "resolve_intent",
        "model",
        "output_guard",
    ]

    print("\n实际执行顺序：", events)
