"""只读编排。模型仅接收计划需要的字段，不接收认证上下文和记录标识。"""
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.infrastructure.java_business_client import (
    JavaBusinessAccessDeniedError, JavaBusinessAuthenticationError, JavaBusinessClientError,
    JavaBusinessNotFoundError, JavaBusinessResponseError,
)
from app.runtime_context import BusinessRequestContext
from app.schemas.health_plan import PlanMode, PlanOperation, WeeklyPlanRequest


class PlanPreparationError(Exception):
    """可直接展示的固定提示，不拼接上游错误或用户资料。"""


_WEEK = re.compile(r"(下下|下个?|下一|这个?|本)(?:周|星期|礼拜)([一二三四五六日天末]?)")
_ISO = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")
_UNSUPPORTED = re.compile(
    r"(?:今|明|后|昨|前)天|[今明昨]日|[上下本这明今]个?[月年季]|上个?(?:周|星期|礼拜)"
    r"|[0-9一二三四五六七八九十两]+(?:年|月|日|号|个?星期后|周后|天后)"
    r"|\d{4}[./-]\d|\d[/-]\d|[两二三四五六七八九十2-9]个?(?:周|星期|礼拜)|(?:周|星期|礼拜)[一二三四五六日天末]"
    r"|(?:春节|元旦|国庆|假期|月底|月初|下旬|上旬|过几天|下下个|下个?月)"
)
_CONFIRM_WEEK = "请在生成请求中指定一个目标周，例如“制定本周健康计划”或“制定下周健康计划”，也可以写明周一日期（YYYY-MM-DD）。"


def _profile_zone(name: str) -> tzinfo:
    # Java ZoneId 也允许固定时差，如 +08:00、UTC+08:00。
    offset = re.fullmatch(r"(?:UTC|GMT|UT)?([+-])(\d{2}):(\d{2})", name)
    if offset:
        minutes = int(offset[2]) * 60 + int(offset[3])
        if int(offset[3]) < 60 and minutes <= 18 * 60:
            return timezone(timedelta(minutes=minutes if offset[1] == "+" else -minutes))
    if name == "Z":
        return timezone.utc
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise PlanPreparationError("无法识别健康画像中的时区，请在健康画像页面更新时区后重试。") from None


def resolve_week_start(user_text: str, zone: str, *, now: datetime | None = None) -> date:
    today = (now or datetime.now(timezone.utc)).astimezone(_profile_zone(zone)).date()
    monday = today - timedelta(days=today.weekday())
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", user_text))
    dates = _ISO.findall(text)
    remainder = _ISO.sub(" ", text)
    weeks = _WEEK.findall(remainder)
    if (len(dates) + len(weeks) > 1 or _UNSUPPORTED.search(_WEEK.sub(" ", remainder))
            or (weeks and weeks[0][1] not in ("", "一"))):
        raise PlanPreparationError(_CONFIRM_WEEK)
    if dates:
        try:
            target = date.fromisoformat(dates[0])
        except ValueError:
            raise PlanPreparationError(_CONFIRM_WEEK) from None
        if target.weekday() or target < monday or target > date.max - timedelta(days=6):
            raise PlanPreparationError(_CONFIRM_WEEK)
        return target
    offset = 1
    if weeks:
        period, _ = weeks[0]
        offset = 2 if period == "下下" else int(period.startswith("下"))
    return monday + timedelta(weeks=offset)


def build_plan_request(user_text: str, context: BusinessRequestContext) -> WeeklyPlanRequest:
    try:
        try:
            profile = context.get_health_profile()
        except JavaBusinessNotFoundError:
            raise PlanPreparationError("你还没有建立健康画像，请先前往健康画像页面填写并保存资料。") from None
        monday = resolve_week_start(user_text, profile.timezone)
        goals = context.get_health_goals()
    except (JavaBusinessAuthenticationError, JavaBusinessAccessDeniedError):
        raise PlanPreparationError("无法获得健康资料的访问授权，请确认登录状态后重试。") from None
    except JavaBusinessResponseError:
        raise PlanPreparationError("暂时无法读取有效的健康资料，请稍后重新生成计划。") from None
    except JavaBusinessClientError:
        raise PlanPreparationError("健康资料服务暂时不可用，请稍后重新生成计划。") from None

    if not goals:
        raise PlanPreparationError("你还没有进行中的健康目标，请先前往健康目标页面添加或恢复一个目标。")

    return WeeklyPlanRequest(
        operation=PlanOperation.GENERATE,
        mode=PlanMode.MANUAL,
        week_start_date=monday,
        user_text=user_text,
        confirmed_profile=profile.model_dump(
            mode="json", by_alias=True,
            include={"birth_year", "height_cm", "activity_level", "sleep_schedule", "health_notes", "timezone"},
        ),
        health_goals=[
            goal.model_dump(
                mode="json", by_alias=True,
                include={"category", "title", "description", "target_value", "target_unit", "target_date"},
            )
            for goal in goals
        ],
    )
