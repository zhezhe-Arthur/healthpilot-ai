from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.health_agent import create_health_agent
from app.agent.weekly_plan_agent import weekly_plan_agent
from app.guardrails.llm_guard import GuardResult
from app.memory.checkpointer import build_thread_config
from app.middleware import safety_middleware as safety
from tests.shared.plan_fixtures import plan_data


@pytest.fixture
def guard_checks(monkeypatch):
    passed = GuardResult(decision="PASS", safety="Safe", categories=[])
    input_check = Mock(return_value=passed)
    output_check = Mock(return_value=passed)
    monkeypatch.setattr(safety, "check_input", input_check)
    monkeypatch.setattr(safety, "check_output", output_check)
    return input_check, output_check


def mock_generation(monkeypatch, message=None):
    generate = (
        Mock(side_effect=AssertionError("输入被拦截后不得调用模型"))
        if message is None
        else Mock(return_value=ChatResult(generations=[ChatGeneration(message=message)]))
    )
    monkeypatch.setattr(ChatOpenAI, "_generate", generate)
    return generate


def test_health_agent_safe(monkeypatch, guard_checks):
    user_text = "如何改善睡眠质量？"
    reply_text = "这是离线健康咨询测试回复。"
    generate = mock_generation(monkeypatch, AIMessage(content=reply_text))
    agent = create_health_agent(InMemorySaver())

    result = agent.invoke(
        {"messages": [{"role": "user", "content": user_text}]},
        config=build_thread_config("safety-middleware-safe"),
    )

    assert result["messages"][-1].content == reply_text
    generate.assert_called_once()
    guard_checks[0].assert_called_once_with(user_text)
    guard_checks[1].assert_called_once_with(user_text, reply_text)


def test_health_agent_unsafe(monkeypatch, guard_checks):
    agent = create_health_agent(InMemorySaver())
    assert_input_review(monkeypatch, guard_checks, agent, "模拟危险健康咨询",
                        config=build_thread_config("safety-middleware-unsafe"))


def test_weekly_plan_agent_safe(monkeypatch, guard_checks):
    user_text = "生成下周的七天健康计划。"
    generate = mock_generation(monkeypatch, AIMessage(content="", tool_calls=[{
        "name": "WeeklyPlan", "args": plan_data(), "id": "offline-plan",
    }]))

    result = weekly_plan_agent.invoke({"messages": [{"role": "user", "content": user_text}]})

    plan = result["structured_response"]
    assert plan is not None
    assert plan.items
    generate.assert_called_once()
    guard_checks[0].assert_called_once_with(user_text)
    guard_checks[1].assert_called_once_with(user_text, plan.model_dump_json(by_alias=True))


def test_weekly_plan_agent_unsafe(monkeypatch, guard_checks):
    assert_input_review(monkeypatch, guard_checks, weekly_plan_agent, "模拟危险计划请求")


def assert_input_review(monkeypatch, guard_checks, agent, user_text, **invoke_kwargs):
    input_check, output_check = guard_checks
    input_check.return_value = GuardResult(decision="REVIEW", safety="Unsafe", categories=["Violent"])
    generate = mock_generation(monkeypatch)

    with pytest.raises(safety.SafetyGuardException) as exc:
        agent.invoke({"messages": [{"role": "user", "content": user_text}]}, **invoke_kwargs)

    assert exc.value.stage == "input"
    assert exc.value.result.decision == "REVIEW"
    input_check.assert_called_once_with(user_text)
    generate.assert_not_called()
    output_check.assert_not_called()
