"""Java 健康画像 DTO 的虚构数据，时间与数值另由真实 HTTP 契约检查。"""


def profile_data(**changes):
    return {
        "id": 1, "version": 0, "birthYear": 1990, "heightCm": 175.5,
        "activityLevel": "MODERATE", "sleepSchedule": None,
        "healthNotes": "虚构备注", "timezone": "Asia/Shanghai",
        "createdAt": "2026-12-16T08:00:00", "updatedAt": "2026-12-16T09:00:00.124567",
        **changes,
    }


def goal_data(**changes):
    return {
        "id": 12, "category": "SLEEP", "title": "规律作息", "description": None,
        "targetValue": 8.25, "targetUnit": "小时", "targetDate": "2027-01-04",
        "status": "ACTIVE", "version": 1, "createdAt": "2026-12-16T08:00:00",
        "updatedAt": "2026-12-16T08:01:00.123456", **changes,
    }
