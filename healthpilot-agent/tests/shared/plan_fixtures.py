def plan_request(user_text="生成下一周计划", mode="MANUAL", previous_plan=None, **overrides):
    request = {
        "userText": user_text,
        "mode": mode,
        "weekStartDate": "2026-11-30",
        "confirmedProfile": {"activityLevel": "LOW", "restrictions": ["沿用已确认安排"]},
        "healthGoals": [{"description": "保持日常活动"}],
        "weeklyFeedback": None,
        "previousPlan": previous_plan,
    }
    request.update(overrides)
    return request


def plan_data(week="2026-11-30", category="exercise", quantity=15):
    return {
        "weekStartDate": week,
        "items": [{
            "category": category, "title": "轻松散步",
            "scheduledWeekdays": [1, 2, 3, 4, 5, 6, 7],
            "targetQuantity": quantity, "targetUnit": "分钟", "sortOrder": 0,
        }],
    }


def adjustment_request(**overrides):
    request = plan_request(
        "调整健康计划", operation="ADJUST",
        targetPlan={"planId": 42, "version": 0, "status": "DRAFT", "plan": plan_data()},
    )
    request.update(overrides)
    return request
