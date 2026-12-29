import json
from unittest.mock import Mock

import pytest
from langchain_core.messages import HumanMessage

from app import runtime
from app.guardrails.llm_guard import GuardResult
from app.middleware import safety_middleware as safety
from app.schemas.health_plan import WeeklyPlanRequest
from app.schemas.route import RouteTarget
from tests.shared.plan_fixtures import adjustment_request, plan_data, plan_request


@pytest.fixture
def guard(monkeypatch):
    guard = Mock(return_value=GuardResult(decision="PASS", safety="Safe", categories=[]))
    monkeypatch.setattr(safety, "guarded_call", guard)
    return guard


def test_adjust_same_week_draft_preserves_context_and_revision(guard):
    request = adjustment_request(previousPlan=plan_data("2026-11-23"))
    agent = Mock()
    agent.invoke.return_value = {"structured_response": plan_data(quantity=10)}

    result = runtime.run_request("调整健康计划", plan_request=request, weekly_plan_agent=agent)

    assert result.status == "READY"
    assert result.route.target == RouteTarget.ADJUST_PLAN
    actual = json.loads(agent.invoke.call_args.args[0]["messages"][0]["content"])
    assert actual == {
        **WeeklyPlanRequest.model_validate(request).model_dump(by_alias=True, mode="json"),
        "environmentContext": {
            "status": "unavailable",
            "weekStartDate": "2026-11-30",
            "weekEndDate": "2026-12-06",
            "reason": "环境查询服务不可用",
        },
        "longTermMemoryContext": {
            "status": "unavailable",
            "reason": "长期记忆读取服务不可用",
            "memories": [],
        },
    }
    assert actual["targetPlan"]["plan"]["weekStartDate"] == actual["weekStartDate"]
    assert actual["previousPlan"]["weekStartDate"] == "2026-11-23"
    assert actual["targetPlan"]["plan"]["items"][0]["targetQuantity"] == "15"
    assert result.data["items"][0]["targetQuantity"] == 10
    assert result.data["items"][0]["category"] == "BODY"
    assert result.adjustment_target == {"planId": 42, "version": 0, "status": "DRAFT"}
    assert set(result.data) == {"weekStartDate", "items"}


@pytest.mark.parametrize("field,value", [
    ("planId", None), ("planId", 0), ("planId", True),
    ("version", None), ("version", -1), ("version", True), ("version", "0"),
    ("status", None), ("status", "CONFIRMED"), ("status", "UNKNOWN"),
    ("plan", None), ("plan", plan_data("2026-11-23")), ("plan", plan_data("2026-12-07")),
])
def test_invalid_target_never_reaches_agent(field, value, guard):
    request = adjustment_request()
    if value is None:
        del request["targetPlan"][field]
    else:
        request["targetPlan"][field] = value
    agent = Mock()
    result = runtime.run_request("调整健康计划", plan_request=request, weekly_plan_agent=agent)
    assert result.status == "REVIEW"
    assert result.data is None
    agent.invoke.assert_not_called()


@pytest.mark.parametrize("changes", [
    {"targetPlan": None},
    {"mode": "AUTO_NO_FEEDBACK", "previousPlan": plan_data("2026-11-23")},
    {"mode": "AUTO_WITH_FEEDBACK", "weeklyFeedback": {"experience": "较累"}},
    {"previousPlan": plan_data()},
    {"previousPlan": plan_data("2026-12-07")},
])
def test_direct_adjustment_entry_enforces_context(changes):
    agent = Mock()
    result = runtime.run_weekly_plan(adjustment_request(**changes), agent=agent)
    assert result.status == "REVIEW"
    assert result.data is None
    agent.invoke.assert_not_called()


@pytest.mark.parametrize("text,plan_context", [
    ("调整健康计划", plan_request(previous_plan=plan_data("2026-11-23"))),
    ("生成健康计划", adjustment_request()),
    ("生成健康计划", adjustment_request(operation="GENERATE")),
])
def test_route_and_operation_must_agree(text, plan_context, guard):
    agent = Mock()
    result = runtime.run_request(text, plan_request=plan_context, weekly_plan_agent=agent)
    assert result.status == "REVIEW"
    assert result.data is None
    agent.invoke.assert_not_called()


@pytest.mark.parametrize("week", ["2026-11-23", "2026-12-07"])
def test_adjustment_cannot_change_target_week(week):
    agent = Mock()
    agent.invoke.return_value = {"structured_response": plan_data(week)}
    result = runtime.run_weekly_plan(adjustment_request(), agent=agent)
    assert result.status == "REVIEW"
    assert result.data is None
    assert result.adjustment_target is None


def test_existing_auto_generation_keeps_previous_week_semantics(guard):
    agent = Mock()
    agent.invoke.return_value = {"structured_response": plan_data()}
    request = plan_request(mode="AUTO_NO_FEEDBACK", previous_plan=plan_data("2026-11-23"))
    result = runtime.run_request("生成健康计划", plan_request=request, weekly_plan_agent=agent)
    assert result.status == "READY"
    assert result.route.target == RouteTarget.GENERATE_PLAN
    assert result.adjustment_target is None


def test_adjustment_full_json_is_reviewed_after_user_text(guard):
    guard.side_effect = [
        GuardResult(decision="PASS", safety="Safe", categories=[]),
        GuardResult(decision="REVIEW", safety="Unsafe", categories=["Violent"]),
    ]
    middleware = safety.SafetyMiddleware(structured_output=True)

    def invoke(payload):
        assert safety._approved_input.get() is None
        middleware.before_agent({"messages": [HumanMessage(content=payload["messages"][0]["content"])]}, None)
        pytest.fail("完整计划未通过审查，不应继续生成")

    agent = Mock()
    agent.invoke.side_effect = invoke
    result = runtime.run_request("调整健康计划", plan_request=adjustment_request(), weekly_plan_agent=agent)
    assert result.status == "REVIEW"
    assert result.data is None
    assert guard.call_count == 2
    assert guard.call_args_list[0].args == (safety.check_input, "调整健康计划")
    reviewed_json = json.loads(guard.call_args_list[1].args[1])
    assert reviewed_json["operation"] == "ADJUST"
    assert reviewed_json["targetPlan"]["version"] == 0
    assert reviewed_json["targetPlan"]["plan"]["items"]
