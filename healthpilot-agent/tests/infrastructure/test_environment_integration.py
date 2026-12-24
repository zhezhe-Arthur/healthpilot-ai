"""17.10 地理区域与环境感知（Python 侧）集中验收。

覆盖四个层次：
  1. Java 所在地响应解析与区域标识计算；
  2. 请求级所在地解析器的缓存、并发与降级；
  3. Health Agent 环境工具的所在地信任边界与预算；
  4. Weekly Plan Agent 环境感知的覆盖窗口、降级与日志。

所有用例均在离线边界内运行（tests/conftest.py 已封禁真实网络），
不调用 QWeather、Tavily 或真实大模型。
"""

import hashlib
import json
import logging
import time

from concurrent.futures import ThreadPoolExecutor
from datetime import (
    date,
    datetime,
    timedelta,
    timezone,
)
from unittest.mock import Mock
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest

from pydantic import ValidationError

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    ToolMessage,
)

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import (
    END,
    START,
    MessagesState,
    StateGraph,
)
from langgraph.prebuilt import ToolNode

from app.infrastructure import java_business_client as java

from app.infrastructure.service_auth import (
    AuthenticatedContext,
)

from app.memory.safe_checkpoint import (
    invoke_checkpointed_agent,
)

from app.runtime import (
    run_weekly_plan,
)

from app.runtime_context import (
    BusinessRequestContext,
    EnvironmentToolContext,
    RequestLocationResolver,
)

from app.schemas.environment import (
    AirQualityForecastInfo,
    AirQualityInfo,
    CurrentWeatherInfo,
    DailyAirQualityInfo,
    DailyWeatherInfo,
    EnvironmentContext,
    LocationInfo,
    SourceInfo,
    SunlightInfo,
    WeatherAlertsInfo,
    WeatherForecastInfo,
)

from app.schemas.user_location import (
    UserLocationData,
    UserLocationResponse,
)

from app.services.plan_environment import (
    build_plan_environment,
)

from app.tools.environment.agent_tools import (
    ENVIRONMENT_FIELDS,
    LOCATION_MESSAGES,
    get_environment,
    search_health_evidence,
)

from tests.shared.plan_fixtures import (
    adjustment_request,
    plan_data,
    plan_request,
)


# ==========================================
# 1. 公共测试数据
# ==========================================

SHANGHAI = ZoneInfo("Asia/Shanghai")

KIRITIMATI = ZoneInfo("Pacific/Kiritimati")


def java_location(**overrides) -> dict:
    """模拟 Java 内部所在地接口返回的区域字段。"""

    payload = {
        "regionKey": "test-geo-cn-gd-sz",
        "name": "深圳市",
        "country": "中国",
        "countryCode": "CN",
        "province": "广东省",
        "administrativeArea": None,
        "latitude": 22.5455,
        "longitude": 114.0545,
        "timezone": "Asia/Shanghai",
    }

    payload.update(overrides)

    return payload


def java_response(
        configured=True,
        available=True,
        location=None,
) -> dict:

    if available:

        return {
            "configured": True,
            "available": True,
            "location": java_location() if location is None else location,
        }

    return {
        "configured": configured,
        "available": False,
        "location": None,
    }


def location_info(timezone_name: str = "Asia/Shanghai", region_key="test-geo-cn-gd-sz") -> LocationInfo:
    """通过正式转换路径构造可信所在地。"""

    return UserLocationData.model_validate(
        java_location(
            regionKey=region_key,
            timezone=timezone_name,
        )
    ).to_location_info()


def auth(user=1) -> AuthenticatedContext:

    return AuthenticatedContext("java", user, str(uuid4()), 0, 30, "a.test.delegation")


def source() -> SourceInfo:

    return SourceInfo(
        provider="qweather",
        fetched_at=datetime.now(timezone.utc),
    )


def daily_weather(day: date, zone: ZoneInfo) -> DailyWeatherInfo:

    start = datetime.combine(day, datetime.min.time(), tzinfo=zone)

    return DailyWeatherInfo(
        forecast_date=day,
        forecast_start_at=start,
        forecast_end_at=start + timedelta(days=1),
        temperature_max_c=26.0,
        temperature_min_c=18.0,
    )


def daily_air(day: date, zone: ZoneInfo) -> DailyAirQualityInfo:

    start = datetime.combine(day, datetime.min.time(), tzinfo=zone)

    return DailyAirQualityInfo(
        forecast_date=day,
        forecast_start_at=start,
        forecast_end_at=start + timedelta(days=1),
    )


def sunlight(day: date, location: LocationInfo) -> SunlightInfo:

    return SunlightInfo(
        location_id=location.location_id,
        source=source(),
        local_date=day,
        daylight_minutes=660,
    )


def environment_context(
        location: LocationInfo,
        days,
        air_days=None,
        sunlight_days=None,
) -> EnvironmentContext:
    """构造最小的合法环境上下文。"""

    zone = ZoneInfo(location.timezone)

    weather = WeatherForecastInfo(
        location_id=location.location_id,
        source=source(),
        daily=[daily_weather(day, zone) for day in days],
    )

    air = None

    if air_days:

        air = AirQualityForecastInfo(
            location_id=location.location_id,
            source=source(),
            daily=[daily_air(day, zone) for day in air_days],
        )

    return EnvironmentContext(
        location=location,
        weather_forecast=weather,
        air_quality_forecast=air,
        sunlight=(
            [sunlight(day, location) for day in sunlight_days]
            if sunlight_days
            else None
        ),
        assembled_at=datetime.now(timezone.utc),
    )


class FakeEnvironmentService:
    """记录调用参数的环境聚合服务替身。

    只返回调用方实际请求的字段，便于验证字段映射与缺失降级。
    """

    def __init__(
            self,
            days=None,
            air_days=None,
            sunlight_days=None,
            error=None,
            empty=False,
    ):

        self.calls = []

        self._days = days

        self._air_days = air_days

        self._sunlight_days = sunlight_days

        self._error = error

        self._empty = empty

    def collect(self, location, fields=None, forecast_days=7):

        requested = set(fields or ())

        self.calls.append(
            {
                "location": location,
                "fields": requested,
                "forecast_days": forecast_days,
            }
        )

        if self._error is not None:

            raise self._error

        data = {}

        if self._empty:

            # 上游全部失败，仅有缺失登记
            return EnvironmentContext(
                location=location,
                assembled_at=datetime.now(timezone.utc),
                unavailable={
                    name: "fetch_failed" for name in sorted(requested)
                },
            )

        if self._days and "weather_forecast" in requested:

            zone = ZoneInfo(location.timezone)

            data["weather_forecast"] = WeatherForecastInfo(
                location_id=location.location_id,
                source=source(),
                daily=[daily_weather(day, zone) for day in self._days],
            )

        if self._air_days and "air_quality_forecast" in requested:

            zone = ZoneInfo(location.timezone)

            data["air_quality_forecast"] = AirQualityForecastInfo(
                location_id=location.location_id,
                source=source(),
                daily=[daily_air(day, zone) for day in self._air_days],
            )

        if self._sunlight_days and "sunlight" in requested:

            data["sunlight"] = [
                sunlight(day, location) for day in self._sunlight_days
            ]

        if "current_weather" in requested:

            data["current_weather"] = CurrentWeatherInfo(
                location_id=location.location_id,
                source=source(),
                condition="晴",
                temperature_c=25.0,
            )

        if "air_quality" in requested:

            data["air_quality"] = AirQualityInfo(
                location_id=location.location_id,
                source=source(),
                indexes=[],
            )

        if "weather_alerts" in requested:

            data["weather_alerts"] = WeatherAlertsInfo(
                location_id=location.location_id,
                source=source(),
                alerts=[],
            )

        if not data:

            # 服务可用但所有请求字段均缺失（上游降级后的真实形态）
            return EnvironmentContext(
                location=location,
                assembled_at=datetime.now(timezone.utc),
                unavailable={
                    name: "fetch_failed" for name in sorted(requested)
                },
            )

        return EnvironmentContext(
            location=location,
            assembled_at=datetime.now(timezone.utc),
            **data,
        )

    def search_web(self, *args, **kwargs):

        raise AssertionError("环境测试不得调用互联网搜索")


def local_today(location: LocationInfo) -> date:

    return datetime.now(timezone.utc).astimezone(ZoneInfo(location.timezone)).date()


def loader_result(response: dict):

    return UserLocationResponse.model_validate(response)


# ==========================================
# 2. Java 所在地响应解析（4.1）
# ==========================================

def test_java_response_maps_to_location_info():

    response = loader_result(java_response())

    location = response.to_location_info()

    assert response.configured and response.available

    assert isinstance(location, LocationInfo)

    assert location.name == "深圳市"

    assert location.country == "中国"

    assert location.country_code == "CN"

    assert location.province == "广东省"

    assert location.administrative_area is None

    assert location.latitude == 22.5455

    assert location.longitude == 114.0545

    assert location.timezone == "Asia/Shanghai"


def test_stable_region_identifier_is_sha256_of_region_key():

    location = location_info()

    expected = hashlib.sha256(
        "geo:test-geo-cn-gd-sz".encode("utf-8")
    ).hexdigest()

    assert location.location_id == expected

    assert len(location.location_id) == 64

    # 同一区域多次解析结果稳定
    assert location_info().location_id == location.location_id

    # 不同区域标识不同
    assert (
        location_info(region_key="test-geo-cn-gd-gz").location_id
        != location.location_id
    )


@pytest.mark.parametrize("overrides", [
    {"latitude": 90.001},
    {"latitude": -90.001},
    {"longitude": 180.001},
    {"longitude": -180.001},
    {"timezone": "Mars/Olympus"},
    {"timezone": ""},
    {"countryCode": "cn"},
    {"countryCode": "CHN"},
    {"regionKey": ""},
    {"name": ""},
    {"country": ""},
    {"unknownField": "x"},
])
def test_invalid_java_location_is_rejected(overrides):

    with pytest.raises(ValidationError):

        UserLocationResponse.model_validate(
            java_response(location=java_location(**overrides))
        )


@pytest.mark.parametrize("payload", [
    {"configured": True, "available": True, "location": None},
    {"configured": False, "available": True, "location": java_location()},
    {"configured": False, "available": False, "location": java_location()},
    {"configured": True, "available": False, "location": java_location()},
    {"configured": True},
    {},
    [],
    "available",
])
def test_inconsistent_java_structure_is_rejected(payload):

    with pytest.raises(ValidationError):

        UserLocationResponse.model_validate(payload)


def test_unavailable_response_has_no_location():

    response = loader_result(java_response(configured=True, available=False))

    assert response.to_location_info() is None

    not_configured = loader_result(
        java_response(configured=False, available=False)
    )

    assert not_configured.to_location_info() is None


@pytest.fixture
def http(monkeypatch):
    """复用 Java 业务客户端的 MockTransport 模式。"""

    real_client = httpx.Client

    received = []

    monkeypatch.setattr(
        java,
        "issue_service_jwt",
        Mock(side_effect=lambda token: str(uuid4())),
    )

    monkeypatch.setattr(
        java.settings,
        "java_server_url",
        "http://127.0.0.1:8080/",
    )

    def create(handler):

        def send(request):

            received.append(request)

            return handler(request)

        def client(**kwargs):

            return real_client(
                transport=httpx.MockTransport(send),
                **kwargs,
            )

        monkeypatch.setattr(java.httpx, "Client", client)

        return java.JavaBusinessClient()

    return create, received


def test_client_parses_location_and_sends_delegation(http):

    create, requests = http

    client = create(
        lambda _: httpx.Response(200, json={"code": 0, "data": java_response()})
    )

    try:

        context = auth()

        response = client.get_user_location(context)

        assert response.available

        assert response.to_location_info().name == "深圳市"

        assert len(requests) == 1

        request = requests[0]

        assert request.method == "GET"

        assert str(request.url) == (
            "http://127.0.0.1:8080" + java.JavaBusinessClient.USER_LOCATION_PATH
        )

        assert request.headers["x-user-delegation"] == context.delegation_token

        assert request.headers["authorization"].startswith("Bearer ")

        assert "cookie" not in request.headers

    finally:

        client.close()


def test_client_rejects_malformed_location_payload(http):

    create, _ = http

    client = create(
        lambda _: httpx.Response(
            200,
            json={"code": 0, "data": {"configured": True, "available": True}},
        )
    )

    try:

        with pytest.raises(java.JavaBusinessResponseError) as error:

            client.get_user_location(auth())

        # 错误信息不包含原始响应内容
        assert "深圳市" not in str(error.value)

    finally:

        client.close()


def test_client_maps_http_failures_to_business_errors(http):

    create, _ = http

    cases = [
        (401, java.JavaBusinessAuthenticationError),
        (403, java.JavaBusinessAccessDeniedError),
        (503, java.JavaBusinessUnavailableError),
    ]

    for status, expected in cases:

        client = create(lambda _, s=status: httpx.Response(s))

        try:

            with pytest.raises(expected):

                client.get_user_location(auth())

        finally:

            client.close()


# ==========================================
# 3. 请求级所在地解析器（4.2）
# ==========================================

def test_resolver_is_lazy_until_first_use():

    loader = Mock(return_value=loader_result(java_response()))

    resolver = RequestLocationResolver(loader=loader)

    assert loader.call_count == 0

    resolved = resolver.resolve()

    assert resolved.status == "available"

    assert resolved.location == location_info()

    assert loader.call_count == 1


def test_resolver_queries_java_once_per_request():

    loader = Mock(return_value=loader_result(java_response()))

    resolver = RequestLocationResolver(loader=loader)

    results = [resolver.resolve() for _ in range(5)]

    assert loader.call_count == 1

    assert all(item is results[0] for item in results)


def test_resolver_concurrent_calls_share_single_query():

    calls = []

    def load():

        calls.append(1)

        # 放大首次查询的窗口，让并发线程必然重叠
        time.sleep(0.05)

        return loader_result(java_response())

    resolver = RequestLocationResolver(loader=load)

    with ThreadPoolExecutor(max_workers=8) as pool:

        results = list(pool.map(lambda _: resolver.resolve(), range(8)))

    assert len(calls) == 1

    assert {item.status for item in results} == {"available"}

    assert len({id(item) for item in results}) == 1


def test_resolvers_do_not_share_state_between_requests():

    first = RequestLocationResolver(
        loader=lambda: loader_result(java_response())
    )

    second = RequestLocationResolver(
        loader=lambda: loader_result(
            java_response(
                location=java_location(
                    regionKey="test-geo-jp-tokyo",
                    name="东京",
                    country="日本",
                    countryCode="JP",
                    province=None,
                    latitude=35.6895,
                    longitude=139.6917,
                    timezone="Asia/Tokyo",
                )
            )
        )
    )

    assert first.resolve().location.name == "深圳市"

    assert second.resolve().location.name == "东京"

    # 新请求能看到用户最新所在地
    updated = RequestLocationResolver(
        loader=lambda: loader_result(
            java_response(
                location=java_location(
                    regionKey="test-geo-cn-gd-gz",
                    name="广州市",
                )
            )
        )
    )

    assert updated.resolve().location.name == "广州市"


def test_resolver_degrades_when_java_fails(caplog):

    def failing():

        raise java.JavaBusinessUnavailableError("synthetic")

    resolver = RequestLocationResolver(loader=failing)

    with caplog.at_level(logging.WARNING, logger="app.runtime_context"):

        resolved = resolver.resolve()

    assert resolved.status == "location_unavailable"

    assert resolved.location is None

    assert "JavaBusinessUnavailableError" in caplog.text

    # 降级结果同样被缓存，不重复请求
    assert resolver.resolve().status == "location_unavailable"


@pytest.mark.parametrize("payload,status", [
    ({"configured": False, "available": False, "location": None}, "location_required"),
    ({"configured": True, "available": False, "location": None}, "location_invalid"),
])
def test_resolver_distinguishes_location_states(payload, status):

    resolver = RequestLocationResolver(
        loader=lambda: UserLocationResponse.model_validate(payload)
    )

    assert resolver.resolve().status == status

    assert resolver.resolve().location is None


def test_environment_context_requires_location_without_resolver():

    context = EnvironmentToolContext(service=FakeEnvironmentService())

    resolved = context.resolve_location()

    assert resolved.status == "location_required"

    assert resolved.location is None


def test_explicit_location_wins_over_resolver():

    loader = Mock(side_effect=AssertionError("不应查询 Java"))

    location = location_info()

    context = EnvironmentToolContext(
        service=FakeEnvironmentService(),
        location=location,
        location_resolver=RequestLocationResolver(loader=loader),
    )

    resolved = context.resolve_location()

    assert resolved.status == "available"

    assert resolved.location == location

    assert loader.call_count == 0


def test_business_context_builds_request_scoped_resolvers():

    service = FakeEnvironmentService()

    client = Mock()

    context = BusinessRequestContext(
        auth_context=auth(7),
        java_client=client,
        environment_service=service,
    )

    first = context.make_environment_context()

    second = context.make_environment_context()

    assert first.location_resolver is not None

    assert second.location_resolver is not None

    assert first.location_resolver is not second.location_resolver

    assert first.budget is not second.budget

    assert context.user_id == 7

    # 已经提供可信位置时不再创建查询器
    pinned = BusinessRequestContext(
        auth_context=auth(7),
        java_client=client,
        environment_service=service,
        location=location_info(),
    ).make_environment_context()

    assert pinned.location_resolver is None

    # 没有环境服务时也不需要查询所在地
    without_service = BusinessRequestContext(
        auth_context=auth(7),
        java_client=client,
    ).make_environment_context()

    assert without_service.location_resolver is None


# ==========================================
# 4. Health Agent 环境感知（4.3）
# ==========================================

def build_tool_graph():

    graph = StateGraph(
        MessagesState,
        context_schema=EnvironmentToolContext,
    )

    graph.add_node(
        "tools",
        ToolNode([get_environment, search_health_evidence]),
    )

    graph.add_edge(START, "tools")

    graph.add_edge("tools", END)

    return graph.compile(checkpointer=InMemorySaver())


def tool_input(name: str, args: dict, call_id: str) -> dict:

    return {
        "messages": [
            HumanMessage(content="环境感知测试"),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": name,
                        "args": args,
                        "id": call_id,
                        "type": "tool_call",
                    },
                ],
            ),
        ]
    }


def call_tool(context, scope="current", thread="environment-17-10"):

    agent = build_tool_graph()

    result, checkpoint = invoke_checkpointed_agent(
        agent,
        tool_input("get_environment", {"scope": scope}, f"call-{uuid4()}"),
        config={"configurable": {"thread_id": thread}},
        context=context,
    )

    message = result["messages"][-1]

    return agent, message, checkpoint


def payload_of(message) -> dict:

    assert isinstance(message, ToolMessage)

    return json.loads(message.content)


def test_environment_tool_schema_exposes_only_scope():

    schema = get_environment.tool_call_schema.model_json_schema()

    properties = schema["properties"]

    assert set(properties) == {"scope"}

    for forbidden in (
        "city",
        "location",
        "latitude",
        "longitude",
        "user_id",
        "userId",
        "region_key",
    ):

        assert forbidden not in properties


def test_environment_tool_uses_trusted_location():

    location = location_info()

    service = FakeEnvironmentService(
        days=[local_today(location)],
        air_days=[local_today(location)],
        sunlight_days=[local_today(location)],
    )

    context = EnvironmentToolContext(service=service, location=location)

    _, message, _ = call_tool(context)

    payload = payload_of(message)

    assert payload["status"] == "available"

    assert payload["locationBasis"] == "用户已确认的所在区域"

    assert len(service.calls) == 1

    assert service.calls[0]["location"] == location

    assert service.calls[0]["forecast_days"] == 7

    # 不向模型暴露所在区域业务标识
    assert location.location_id not in message.content

    assert "location_id" not in message.content

    assert "location" not in payload["data"]


@pytest.mark.parametrize("scope", [
    "current",
    "forecast",
    "air_quality",
    "sunlight",
    "alerts",
])
def test_environment_tool_maps_scope_to_fields(scope):

    location = location_info()

    service = FakeEnvironmentService(
        days=[local_today(location)],
        air_days=[local_today(location)],
        sunlight_days=[local_today(location)],
    )

    context = EnvironmentToolContext(service=service, location=location)

    _, message, _ = call_tool(context, scope=scope)

    assert service.calls[0]["fields"] == ENVIRONMENT_FIELDS[scope]

    assert payload_of(message)["status"] == "available"


def test_environment_tool_budget_is_limited():

    location = location_info()

    service = FakeEnvironmentService(
        days=[local_today(location)],
        air_days=[local_today(location)],
        sunlight_days=[local_today(location)],
    )

    # 同一请求复用同一上下文与预算
    context = EnvironmentToolContext(service=service, location=location)

    statuses = [
        payload_of(call_tool(context, thread=f"budget-{index}")[1])["status"]
        for index in range(4)
    ]

    assert statuses[:3] == ["available"] * 3

    assert statuses[3] == "limit_reached"

    assert len(service.calls) == 3


def test_environment_tool_without_location_skips_service():

    service = FakeEnvironmentService(days=[date(2026, 1, 1)])

    context = EnvironmentToolContext(
        service=service,
        location=None,
        location_resolver=RequestLocationResolver(
            loader=lambda: UserLocationResponse.model_validate(
                {"configured": False, "available": False, "location": None}
            )
        ),
    )

    _, message, _ = call_tool(context)

    payload = payload_of(message)

    assert payload["status"] == "location_required"

    assert payload["message"] == LOCATION_MESSAGES["location_required"]

    assert service.calls == []


def test_environment_tool_degrades_when_service_has_no_data():

    location = location_info()

    service = FakeEnvironmentService(empty=True)

    context = EnvironmentToolContext(service=service, location=location)

    _, message, _ = call_tool(context)

    payload = payload_of(message)

    assert payload["status"] == "unavailable"

    assert payload["data"]["unavailable"]

    assert "环境安全" in payload["notice"]


def test_environment_payload_has_no_credentials():

    location = location_info()

    service = FakeEnvironmentService(
        days=[local_today(location)],
        air_days=[local_today(location)],
        sunlight_days=[local_today(location)],
    )

    context = EnvironmentToolContext(service=service, location=location)

    _, message, _ = call_tool(context)

    content = message.content

    for forbidden in (
        "a.test.delegation",
        "Bearer",
        "x-user-delegation",
        location.location_id,
    ):

        assert forbidden not in content


def test_request_context_is_not_persisted_in_checkpoint():

    location = location_info()

    service = FakeEnvironmentService(
        days=[local_today(location)],
        air_days=[local_today(location)],
        sunlight_days=[local_today(location)],
    )

    resolver = RequestLocationResolver(
        loader=lambda: loader_result(java_response())
    )

    context = EnvironmentToolContext(
        service=service,
        location=None,
        location_resolver=resolver,
    )

    agent, message, checkpoint = call_tool(context)

    assert payload_of(message)["status"] == "available"

    assert resolver.resolve().status == "available"

    snapshot = agent.get_state(checkpoint["config"])

    for forbidden in ("service", "budget", "location", "location_resolver"):

        assert forbidden not in snapshot.values

    dumped = json.dumps(snapshot.values, default=str)

    assert "test-geo-cn-gd-sz" not in dumped

    assert "a.test.delegation" not in dumped


def test_environment_data_isolated_between_users():

    shenzhen = location_info()

    tokyo = location_info(region_key="test-geo-jp-tokyo", timezone_name="Asia/Tokyo")

    service_a = FakeEnvironmentService(
        days=[local_today(shenzhen)],
        air_days=[local_today(shenzhen)],
        sunlight_days=[local_today(shenzhen)],
    )

    service_b = FakeEnvironmentService(
        days=[local_today(tokyo)],
        air_days=[local_today(tokyo)],
        sunlight_days=[local_today(tokyo)],
    )

    call_tool(
        EnvironmentToolContext(service=service_a, location=shenzhen),
        thread="isolation-a",
    )

    call_tool(
        EnvironmentToolContext(service=service_b, location=tokyo),
        thread="isolation-b",
    )

    assert service_a.calls[0]["location"] == shenzhen

    assert service_b.calls[0]["location"] == tokyo

    assert service_a.calls[0]["location"] != service_b.calls[0]["location"]


# ==========================================
# 5. Weekly Plan Agent 环境感知（4.4）
# ==========================================

class FakePlanAgent:
    """捕获模型输入并返回固定结构化计划。"""

    def __init__(self, week_start: date):

        self.week_start = week_start

        self.payloads = []

    def invoke(self, state):

        self.payloads.append(
            json.loads(state["messages"][0]["content"])
        )

        return {
            "structured_response": plan_data(week=self.week_start.isoformat()),
        }


def plan_context(service, location=None, resolver=None):

    return EnvironmentToolContext(
        service=service,
        location=location,
        location_resolver=resolver,
    )


@pytest.mark.parametrize("mode", ["MANUAL", "AUTO_WITH_FEEDBACK", "AUTO_NO_FEEDBACK"])
def test_runtime_fetches_location_and_injects_environment_context(mode):

    location = location_info()

    today = local_today(location)

    service = FakeEnvironmentService(
        days=[today + timedelta(days=offset) for offset in range(7)],
        air_days=[today + timedelta(days=offset) for offset in range(7)],
        sunlight_days=[today + timedelta(days=offset) for offset in range(7)],
    )

    loader = Mock(return_value=loader_result(java_response()))

    week_start = today - timedelta(days=today.weekday())

    request = plan_request_for_environment(week_start, mode)

    agent = FakePlanAgent(week_start)

    result = run_weekly_plan(
        request,
        agent=agent,
        environment_context=plan_context(
            service,
            resolver=RequestLocationResolver(loader=loader),
        ),
    )

    assert result.status == "READY"

    # Runtime 自动获取所在地，且每次请求只查询一次
    assert loader.call_count == 1

    assert agent.payloads[0]["mode"] == mode
    environment = agent.payloads[0]["environmentContext"]

    assert environment["status"] == "available"

    assert environment["locationTimezone"] == "Asia/Shanghai"

    assert environment["weekStartDate"] == week_start.isoformat()

    assert "data" in environment

    # 不向模型暴露区域业务标识
    dumped = json.dumps(agent.payloads[0], ensure_ascii=False)

    assert "test-geo-cn-gd-sz" not in dumped

    assert location.location_id not in dumped


def plan_request_for_environment(week_start, mode):
    return plan_request(
        mode=mode,
        weekStartDate=week_start.isoformat(),
        previous_plan=(
            plan_data((week_start - timedelta(days=7)).isoformat())
            if mode != "MANUAL" else None
        ),
        weeklyFeedback={"experience": "较轻松"} if mode == "AUTO_WITH_FEEDBACK" else None,
    )


def test_coverage_status_complete_when_all_days_covered():

    location = location_info()

    today = local_today(location)

    days = [today + timedelta(days=offset) for offset in range(7)]

    service = FakeEnvironmentService(
        days=days,
        air_days=days,
        sunlight_days=days,
    )

    result = build_plan_environment(
        today,
        plan_context(service, location=location),
    )

    assert result["status"] == "available"

    assert result["coverageStatus"] == "complete"

    for name in ("weather_forecast", "air_quality_forecast", "sunlight"):

        assert result["coverage"][name]["missingDates"] == []

    assert len(service.calls) == 1

    assert service.calls[0]["fields"] == {
        "weather_forecast",
        "air_quality_forecast",
        "sunlight",
    }


def test_coverage_status_partial_without_fabricating_missing_days():

    location = location_info()

    today = local_today(location)

    weather_days = [today + timedelta(days=offset) for offset in range(7)]

    air_days = weather_days[:3]

    service = FakeEnvironmentService(
        days=weather_days,
        air_days=air_days,
        sunlight_days=weather_days,
    )

    result = build_plan_environment(
        today,
        plan_context(service, location=location),
    )

    assert result["status"] == "available"

    assert result["coverageStatus"] == "partial"

    air = result["coverage"]["air_quality_forecast"]

    assert air["coveredDates"] == [day.isoformat() for day in air_days]

    assert len(air["missingDates"]) == 4

    # 不足七天时不得补造数据
    assert len(result["data"]["air_quality_forecast"]["daily"]) == 3

    assert result["coverage"]["weather_forecast"]["missingDates"] == []


def test_partial_week_overlap_only_covers_usable_days():

    location = location_info()

    today = local_today(location)

    # 目标周从三天前开始，前三天已经过去
    week_start = today - timedelta(days=3)

    forecast_days = [today + timedelta(days=offset) for offset in range(7)]

    service = FakeEnvironmentService(
        days=forecast_days,
        air_days=forecast_days,
        sunlight_days=forecast_days,
    )

    result = build_plan_environment(
        week_start,
        plan_context(service, location=location),
    )

    assert result["usableWindow"] == {
        "startDate": today.isoformat(),
        "endDate": (week_start + timedelta(days=6)).isoformat(),
    }

    covered = result["coverage"]["weather_forecast"]["coveredDates"]

    assert today.isoformat() == covered[0]

    # 过去的日期被过滤，不计入已覆盖也不计入缺失
    for offset in range(3):

        past = (week_start + timedelta(days=offset)).isoformat()

        assert past not in covered

    for item in result["data"]["weather_forecast"]["daily"]:

        assert item["forecast_date"] >= today.isoformat()


def test_outside_forecast_window_does_not_call_environment_api():

    location = location_info()

    today = local_today(location)

    service = FakeEnvironmentService(
        days=[today + timedelta(days=offset) for offset in range(7)],
    )

    result = build_plan_environment(
        today + timedelta(days=30),
        plan_context(service, location=location),
    )

    assert result["status"] == "outside_forecast_window"

    assert service.calls == []


def test_missing_location_does_not_call_environment_api():

    service = FakeEnvironmentService(days=[date(2026, 1, 5)])

    result = build_plan_environment(
        date(2026, 1, 5),
        plan_context(
            service,
            resolver=RequestLocationResolver(
                loader=lambda: UserLocationResponse.model_validate(
                    {"configured": True, "available": False, "location": None}
                )
            ),
        ),
    )

    assert result["status"] == "location_invalid"

    assert result["reason"] == "用户所在区域数据无效"

    assert service.calls == []


def test_forecast_window_uses_location_timezone():

    location = location_info(timezone_name="Pacific/Kiritimati")

    today = local_today(location)

    service = FakeEnvironmentService(
        days=[today + timedelta(days=offset) for offset in range(7)],
        air_days=[today + timedelta(days=offset) for offset in range(7)],
        sunlight_days=[today + timedelta(days=offset) for offset in range(7)],
    )

    result = build_plan_environment(
        today,
        plan_context(service, location=location),
    )

    assert result["locationTimezone"] == "Pacific/Kiritimati"

    assert result["forecastWindow"]["startDate"] == today.isoformat()

    assert result["forecastWindow"]["endDate"] == (
        today + timedelta(days=6)
    ).isoformat()

    # 目标周跨越所在地当地日期后仍能正确取交集
    assert result["usableWindow"]["startDate"] == today.isoformat()


def test_invalid_location_timezone_is_reported():

    location = location_info()

    broken = location.model_copy(update={"timezone": "Mars/Olympus"})

    service = FakeEnvironmentService(days=[date(2026, 1, 5)])

    result = build_plan_environment(
        date(2026, 1, 5),
        plan_context(service, location=broken),
    )

    assert result["status"] == "location_invalid"

    assert service.calls == []


def test_plan_without_location_still_generates_plan():

    today = local_today(location_info())

    week_start = today - timedelta(days=today.weekday())

    service = FakeEnvironmentService()

    agent = FakePlanAgent(week_start)

    result = run_weekly_plan(
        plan_request(weekStartDate=week_start.isoformat()),
        agent=agent,
        environment_context=plan_context(
            service,
            resolver=RequestLocationResolver(
                loader=lambda: UserLocationResponse.model_validate(
                    {"configured": False, "available": False, "location": None}
                )
            ),
        ),
    )

    assert result.status == "READY"

    assert agent.payloads[0]["environmentContext"]["status"] == "location_required"

    assert service.calls == []


@pytest.mark.parametrize("mode", ["MANUAL", "AUTO_WITH_FEEDBACK", "AUTO_NO_FEEDBACK"])
def test_plan_survives_environment_service_failure(mode):

    location = location_info()

    today = local_today(location)

    week_start = today - timedelta(days=today.weekday())

    service = FakeEnvironmentService(error=RuntimeError("synthetic"))

    agent = FakePlanAgent(week_start)

    result = run_weekly_plan(
        plan_request_for_environment(week_start, mode),
        agent=agent,
        environment_context=plan_context(service, location=location),
    )

    assert result.status == "READY"

    assert agent.payloads[0]["mode"] == mode
    assert agent.payloads[0]["environmentContext"]["status"] == "unavailable"

    assert (
        agent.payloads[0]["environmentContext"]["reason"]
        == "计划环境数据暂时不可用"
    )


def test_plan_without_environment_service_still_works():

    today = local_today(location_info())

    week_start = today - timedelta(days=today.weekday())

    agent = FakePlanAgent(week_start)

    result = run_weekly_plan(
        plan_request(weekStartDate=week_start.isoformat()),
        agent=agent,
    )

    assert result.status == "READY"

    assert agent.payloads[0]["environmentContext"]["status"] == "unavailable"


def test_adjustment_flow_keeps_previous_behaviour():

    week = "2026-11-30"

    agent = FakePlanAgent(date.fromisoformat(week))

    result = run_weekly_plan(
        adjustment_request(),
        agent=agent,
        environment_context=plan_context(
            FakeEnvironmentService(days=[date(2026, 11, 30)]),
            location=location_info(),
        ),
    )

    assert result.status == "READY"

    payload = agent.payloads[0]

    assert payload["operation"] == "ADJUST"

    assert payload["targetPlan"]["planId"] == 42

    # 目标周超出预报范围时给出明确状态，不阻断草稿调整
    assert payload["environmentContext"]["status"] == "outside_forecast_window"


def test_plan_status_logging_hides_location_details(caplog):

    location = location_info()

    today = local_today(location)

    week_start = today - timedelta(days=today.weekday())

    service = FakeEnvironmentService(
        days=[today + timedelta(days=offset) for offset in range(7)],
        air_days=[today + timedelta(days=offset) for offset in range(7)],
        sunlight_days=[today + timedelta(days=offset) for offset in range(7)],
    )

    with caplog.at_level(logging.INFO, logger="app.runtime"):

        result = run_weekly_plan(
            plan_request(weekStartDate=week_start.isoformat()),
            agent=FakePlanAgent(week_start),
            environment_context=plan_context(service, location=location),
        )

    assert result.status == "READY"

    records = [
        record.getMessage()
        for record in caplog.records
        if "七天计划环境感知状态" in record.getMessage()
    ]

    assert records

    assert records[0].startswith("七天计划环境感知状态：available")

    assert "数据覆盖：" in records[0]

    for leaked in (
        "深圳市",
        "广东省",
        "test-geo-cn-gd-sz",
        "22.5455",
        "114.0545",
        "a.test.delegation",
    ):

        assert leaked not in caplog.text


def test_sunlight_and_air_quality_cover_dates_independently():

    location = location_info()

    today = local_today(location)

    forecast_days = [today + timedelta(days=offset) for offset in range(7)]

    # 日照数据存在但没有任何日期落在可用窗口内
    stale_sunlight = [today + timedelta(days=30), today + timedelta(days=31)]

    service = FakeEnvironmentService(
        days=forecast_days,
        air_days=forecast_days,
        sunlight_days=stale_sunlight,
    )

    result = build_plan_environment(
        today,
        plan_context(service, location=location),
    )

    assert result["coverageStatus"] == "partial"

    assert result["coverage"]["sunlight"]["coveredDates"] == []

    assert len(result["coverage"]["sunlight"]["missingDates"]) == 7

    assert result["coverage"]["air_quality_forecast"]["missingDates"] == []

    assert result["coverage"]["weather_forecast"]["missingDates"] == []

    assert result["data"]["unavailable"] == {
        "sunlight": "no_matching_sunlight_dates",
    }

    assert "sunlight" not in result["data"]
