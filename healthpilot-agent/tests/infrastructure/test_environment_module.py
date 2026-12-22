import json
import os

from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
import jwt
import pytest

from pydantic import SecretStr

from redis.exceptions import RedisError

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    ToolMessage,
)

from langgraph.graph import (
    StateGraph,
    MessagesState,
    START,
    END,
)

from langgraph.prebuilt import ToolNode
from langgraph.checkpoint.memory import InMemorySaver

from app.config import settings

from app.infrastructure import cache

from app.infrastructure.qweather_auth import (
    QWeatherError,
)

from app.infrastructure.qweather_client import (
    QWeatherClient,
)

from app.infrastructure.tavily_client import (
    TavilyClient,
)

from app.services.environment_service import (
    EnvironmentService,
)

from app.services.plan_environment import (
    build_plan_environment,
)

from app.schemas.environment import (
    LocationInfo,
)

from app.runtime_context import (
    EnvironmentToolContext,
)

from app.tools.environment.agent_tools import (
    get_environment,
    search_health_evidence,
)

from app.tools.environment.sunlight import (
    SunlightTool,
)

from app.memory.safe_checkpoint import (
    invoke_checkpointed_agent,
)

from app.tools.environment.web_search import (
    WebSearchTool,
)


# ==========================================
# 1. 公共测试数据
# ==========================================

ZONE = ZoneInfo("Asia/Shanghai")

LIVE_ENABLED = (
    os.getenv("HP_ENV_LIVE") == "1"
)


def make_location() -> LocationInfo:

    # 公开城市坐标，仅用于测试
    return LocationInfo(
        location_id="101280601",
        name="深圳",
        country="中国",
        country_code="CN",
        province="广东省",
        administrative_area="深圳市",
        latitude=22.54,
        longitude=114.06,
        timezone="Asia/Shanghai",
    )


def metadata() -> dict:

    return {
        "tag": "test-tag",
        "attributions": [
            "https://developer.qweather.com/attribution.html"
        ],
    }


def measure(value, unit) -> dict:

    return {
        "value": value,
        "unit": unit,
    }


def today_start() -> datetime:

    return datetime.now(ZONE).replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )


# ==========================================
# 2. 模拟天气响应
# ==========================================

def current_weather_payload() -> dict:

    return {
        "metadata": metadata(),

        "validTime": datetime.now(
            ZONE
        ).isoformat(),

        "condition": {
            "text": "晴",
            "code": "100",
        },

        "temperature": measure(25, "°C"),
        "feelsLike": measure(27, "°C"),

        "humidity": 0.65,

        "wind": {
            "direction": {
                "compass": "ne",
                "degree": 45,
            },
            "speed": measure(3, "m/s"),
        },

        "precipitation": {
            "amount": measure(0, "mm"),
        },

        "pressure": measure(1010, "hPa"),

        "visibility": measure(10000, "m"),

        "cloudCover": 0.3,

        "uvIndex": 4,
    }


def weather_period(
    start: datetime,
    end: datetime,
) -> dict:

    return {
        "forecastStartTime": start.isoformat(),
        "forecastEndTime": end.isoformat(),

        "condition": {
            "text": "晴",
            "code": "100",
        },

        "humidity": 0.65,

        "temperatureMax": measure(28, "°C"),
        "temperatureMin": measure(20, "°C"),

        "wind": {
            "speed": measure(3, "m/s"),
        },

        "precipitation": {
            "amount": measure(0, "mm"),
            "probability": 0.1,
        },

        "cloudCover": 0.3,
    }


def forecast_payload() -> dict:

    days = []

    for offset in range(7):

        start = today_start() + timedelta(
            days=offset
        )

        end = start + timedelta(days=1)

        days.append({
            "forecastStartTime": start.isoformat(),
            "forecastEndTime": end.isoformat(),

            "temperatureMax": measure(28, "°C"),
            "temperatureMin": measure(20, "°C"),

            "uvIndexMax": 5,

            "astro": {
                "sunrise": (
                    start + timedelta(hours=7)
                ).isoformat(),

                "sunset": (
                    start + timedelta(hours=18)
                ).isoformat(),
            },

            "daytime": weather_period(
                start + timedelta(hours=7),
                start + timedelta(hours=19),
            ),

            "nighttime": weather_period(
                start + timedelta(hours=19),
                end + timedelta(hours=7),
            ),
        })

    return {
        "metadata": metadata(),
        "days": days,
    }


# ==========================================
# 3. 模拟空气质量响应
# ==========================================

def air_quality_payload() -> dict:

    return {
        "metadata": metadata(),

        "indexes": [
            {
                "code": "chn-mee",
                "name": "中国 AQI",
                "aqi": 45,
                "aqiDisplay": "45",
                "level": "1",
                "category": "优",

                "primaryPollutant": {
                    "code": "pm2p5",
                    "name": "PM2.5",
                },
            },
        ],

        "pollutants": [
            {
                "code": "pm2p5",
                "name": "PM2.5",

                "concentration": {
                    "value": 20,
                    "unit": "μg/m3",
                },
            },
        ],
    }


def air_forecast_payload() -> dict:

    days = []

    for offset in range(3):

        start = today_start() + timedelta(
            days=offset
        )

        current = air_quality_payload()

        days.append({
            "forecastStartTime": start.isoformat(),

            "forecastEndTime": (
                start + timedelta(days=1)
            ).isoformat(),

            "indexes": current["indexes"],
            "pollutants": current["pollutants"],
        })

    return {
        "metadata": metadata(),
        "days": days,
    }


# ==========================================
# 4. 模拟日照及气象预警
# ==========================================

def sunlight_payload() -> dict:

    start = today_start()

    return {
        "code": "200",

        "updateTime": datetime.now(
            ZONE
        ).isoformat(),

        "fxLink": "https://www.qweather.com",

        "sunrise": (
            start + timedelta(hours=7)
        ).isoformat(),

        "sunset": (
            start + timedelta(hours=18)
        ).isoformat(),

        "refer": {
            "sources": ["QWeather"],
            "license": [
                "QWeather Developers License"
            ],
        },
    }


def alert_payload(
    empty: bool = False,
) -> dict:
    if empty:
        return {
            "metadata": {
                "tag": "test-tag",
                "zeroResult": True,
            },
            "alerts": [],
        }

    meta = metadata()

    meta["zeroResult"] = empty

    if empty:

        return {
            "metadata": meta,
            "alerts": [],
        }

    now = datetime.now(ZONE)

    return {
        "metadata": meta,

        "alerts": [
            {
                "id": "test-alert-001",
                "headline": "模拟暴雨预警",
                "senderName": "测试气象台",

                "eventType": {
                    "name": "暴雨",
                    "code": "1003",
                },

                "messageType": {
                    "code": "alert",
                    "supersedes": [],
                },

                "severity": "moderate",
                "urgency": "expected",

                "color": {
                    "code": "yellow",
                },

                "issuedTime": now.isoformat(),
                "effectiveTime": now.isoformat(),
                "onsetTime": now.isoformat(),

                "expireTime": (
                    now + timedelta(hours=3)
                ).isoformat(),

                "description": "模拟测试预警",
                "instruction": "模拟防御指南",
            },
        ],
    }


# ==========================================
# 5. 模拟地理位置数据
# ==========================================

def location_payload() -> dict:

    return {
        "code": "200",

        "location": [
            {
                "id": "101280601",
                "name": "深圳",

                "lat": "22.54",
                "lon": "114.06",

                "adm1": "广东省",
                "adm2": "深圳市",

                "country": "中国",
                "countryCode": "CN",

                "tz": "Asia/Shanghai",

                "utcOffset": "+08:00",

                "isDst": "0",

                "type": "city",

                "rank": "10",

                "fxLink": "https://www.qweather.com",
            },
        ],

        "refer": {
            "sources": ["QWeather"],
            "license": [
                "QWeather Developers License"
            ],
        },
    }


# ==========================================
# 6. 模拟 Redis
# ==========================================

class FakeRedis:

    def __init__(self):

        self.data = {}

    def get(self, key):

        return self.data.get(key)

    def set(
        self,
        key,
        value,
        *,
        ex=None,
    ):

        assert ex is not None
        assert ex > 0

        self.data[key] = value

        return True

    def delete(self, key):

        return int(
            self.data.pop(key, None)
            is not None
        )


@pytest.fixture
def fake_redis(monkeypatch):

    client = FakeRedis()

    monkeypatch.setattr(
        cache,
        "get_redis_client",
        lambda: client,
    )

    return client


# ==========================================
# 7. 模拟 QWeather HTTP Server
# ==========================================

class FakeQWeather:

    def __init__(self, public_key):

        self.public_key = public_key

        self.calls = []

        self.fail_paths = set()

        self.empty_alerts = False

    def __call__(
        self,
        request: httpx.Request,
    ) -> httpx.Response:

        path = request.url.path

        self.calls.append(path)

        # 检查真实 Client 生成的 JWT
        authorization = request.headers.get(
            "Authorization",
            "",
        )

        assert authorization.startswith(
            "Bearer "
        )

        token = authorization.removeprefix(
            "Bearer "
        )

        header = jwt.get_unverified_header(
            token
        )

        assert header["alg"] == "EdDSA"

        assert header["kid"] == "TESTKEY001"

        claims = jwt.decode(
            token,
            self.public_key,
            algorithms=["EdDSA"],
            options={
                "verify_aud": False,
            },
        )

        assert claims["sub"] == "TESTPRJ001"

        assert claims["exp"] > claims["iat"]

        # 模拟服务异常
        if any(
            path.startswith(prefix)
            for prefix in self.fail_paths
        ):

            return httpx.Response(
                503,
                json={"error": "test unavailable"},
            )

        if path.startswith(
            "/geo/v2/city/lookup"
        ):

            payload = location_payload()

        elif path.startswith(
            "/weather/v1/current/"
        ):

            payload = current_weather_payload()

        elif path.startswith(
            "/weather/v1/daily/"
        ):

            payload = forecast_payload()

        elif path.startswith(
            "/airquality/v1/current/"
        ):

            payload = air_quality_payload()

        elif path.startswith(
            "/airquality/v1/daily/"
        ):

            payload = air_forecast_payload()

        elif path.startswith(
            "/weatheralert/v1/current/"
        ):

            payload = alert_payload(
                self.empty_alerts
            )

        elif path.startswith(
            "/v7/astronomy/sun"
        ):

            payload = sunlight_payload()

        else:

            raise AssertionError(
                f"未预期的测试路径：{path}"
            )

        return httpx.Response(
            200,
            json=payload,
        )


# ==========================================
# 8. 模拟 Tavily HTTP Server
# ==========================================

class FakeTavily:

    def __init__(self):

        self.calls = []

    def __call__(
        self,
        request: httpx.Request,
    ) -> httpx.Response:

        assert request.method == "POST"

        assert request.url.path == "/search"

        assert request.headers.get(
            "Authorization"
        ) == "Bearer tvly-test"

        payload = json.loads(
            request.content
        )

        self.calls.append(payload)

        assert "api_key" not in payload

        assert payload["search_depth"] == "basic"

        assert payload["include_answer"] is False

        assert payload["include_raw_content"] is False

        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "模拟官方健康资料",

                        "url": (
                            "https://www.cdc.gov/"
                            "test-health"
                        ),

                        "content": "公共健康研究摘要",

                        "score": 0.95,
                    },
                    {
                        "title": "模拟非可信来源",

                        "url": (
                            "https://cdc.gov.example.com/"
                            "fake"
                        ),

                        "content": "不应进入健康搜索结果",

                        "score": 0.8,
                    },
                ],
            },
        )


# ==========================================
# 9. 初始化测试资源
# ==========================================

@pytest.fixture
def environment(tmp_path, fake_redis):

    private_key = Ed25519PrivateKey.generate()

    key_path = tmp_path / "test-private.pem"

    key_path.write_bytes(
        private_key.private_bytes(
            encoding=serialization.Encoding.PEM,

            format=(
                serialization.PrivateFormat.PKCS8
            ),

            encryption_algorithm=(
                serialization.NoEncryption()
            ),
        )
    )

    config = settings.model_copy(
        update={
            "qweather_enabled": True,

            "qweather_api_host": (
                "test.re.qweatherapi.com"
            ),

            "qweather_developer_id": "TESTDEV001",
            "qweather_project_id": "TESTPRJ001",
            "qweather_credential_id": "TESTKEY001",

            "qweather_private_key_path": str(
                key_path
            ),

            "qweather_jwt_ttl": 300,

            "tavily_enabled": True,

            "tavily_api_key": SecretStr(
                "tvly-test"
            ),

            "tavily_max_results": 3,

            "environment_cache_enabled": True,
        }
    )

    weather_mock = FakeQWeather(
        private_key.public_key()
    )

    tavily_mock = FakeTavily()

    with ExitStack() as stack:

        weather_client = stack.enter_context(
            QWeatherClient(
                config=config,

                transport=httpx.MockTransport(
                    weather_mock
                ),
            )
        )

        tavily_client = stack.enter_context(
            TavilyClient(
                config=config,

                transport=httpx.MockTransport(
                    tavily_mock
                ),
            )
        )

        service = EnvironmentService(
            qweather_client=weather_client,

            tavily_client=tavily_client,

            config=config,
        )

        stack.callback(service.close)

        yield {
            "service": service,

            "weather_client": weather_client,

            "tavily_client": tavily_client,

            "weather_mock": weather_mock,

            "tavily_mock": tavily_mock,

            "location": make_location(),

            "redis": fake_redis,

            "config": config,
        }


# ==========================================
# 10. 地理位置查询
# ==========================================

def test_location_search(environment):

    result = environment["service"].search_location(
        "深圳",
        country_code="CN",
    )

    result_json = result.model_dump_json()

    assert "101280601" in result_json
    assert "Asia/Shanghai" in result_json

    # GeoAPI 结果不应该写入缓存
    assert environment["redis"].data == {}


# ==========================================
# 11. 完整环境聚合
# ==========================================

def test_collect_environment(environment):

    service = environment["service"]

    result = service.collect(
        environment["location"]
    )

    assert result.unavailable == {}

    current = result.current_weather

    assert current is not None

    assert current.temperature_c == 25

    assert current.humidity_percent == 65

    assert current.wind_speed_kmh == pytest.approx(
        10.8
    )

    assert current.visibility_km == pytest.approx(
        10
    )

    forecast = result.weather_forecast

    assert forecast is not None
    assert len(forecast.daily) == 7

    assert result.air_quality is not None

    assert result.air_quality.indexes[0].aqi == 45

    assert result.air_quality_forecast is not None

    assert len(
        result.air_quality_forecast.daily
    ) == 3

    assert result.sunlight is not None
    assert len(result.sunlight) == 7

    assert (
        result.sunlight[0].daylight_minutes
        == 660
    )

    # 理论白昼不等于实际日照
    assert (
        result.sunlight[0].sunshine_minutes
        is None
    )

    assert result.weather_alerts is not None

    assert len(
        result.weather_alerts.alerts
    ) == 1

    # 日照数据从天气预报复用
    assert not any(
        path.startswith("/v7/astronomy/sun")
        for path in environment[
            "weather_mock"
        ].calls
    )


# ==========================================
# 12. 独立日照查询
# ==========================================

def test_sunlight(environment):

    result = environment["service"].collect(
        environment["location"],

        fields={"sunlight"},
    )

    assert result.sunlight is not None
    assert len(result.sunlight) == 1

    assert (
        result.sunlight[0].daylight_minutes
        == 660
    )

    calls = environment["weather_mock"].calls

    assert "/v7/astronomy/sun" in calls

    assert len(calls) == 1


# ==========================================
# 13. 无预警不等于查询失败
# ==========================================

def test_empty_alerts(environment):

    environment["weather_mock"].empty_alerts = True

    result = environment["service"].collect(
        environment["location"],

        fields={"weather_alerts"},
    )

    assert result.weather_alerts is not None

    assert result.weather_alerts.alerts == []

    assert result.unavailable == {}


# ==========================================
# 14. Redis 缓存命中及强制刷新
# ==========================================

def test_cache_hit_and_refresh(environment):

    service = environment["service"]
    location = environment["location"]

    calls = environment["weather_mock"].calls

    first = service.collect(
        location,
        fields={"current_weather"},
    )

    assert len(calls) == 1

    second = service.collect(
        location,
        fields={"current_weather"},
    )

    # 第二次查询应该命中缓存
    assert len(calls) == 1

    assert (
        first.current_weather.source.fetched_at
        == second.current_weather.source.fetched_at
    )

    third = service.collect(
        location,

        fields={"current_weather"},

        refresh_dynamic=True,
    )

    # 强制刷新应该重新请求 API
    assert len(calls) == 2

    assert third.current_weather is not None


# ==========================================
# 15. 不同区域缓存隔离
# ==========================================

def test_location_cache_isolation(environment):

    service = environment["service"]

    first_location = environment["location"]

    second_location = first_location.model_copy(
        update={
            "location_id": "101010100",
            "name": "北京",
            "latitude": 39.92,
            "longitude": 116.41,
        }
    )

    first = service.collect(
        first_location,

        fields={"current_weather"},
    )

    second = service.collect(
        second_location,

        fields={"current_weather"},
    )

    assert len(
        environment["weather_mock"].calls
    ) == 2

    assert (
        first.current_weather.location_id
        == first_location.location_id
    )

    assert (
        second.current_weather.location_id
        == second_location.location_id
    )


# ==========================================
# 16. 缓存数据过期保护
# ==========================================

def test_stale_cache(environment):

    service = environment["service"]

    location = environment["location"]

    service.collect(
        location,

        fields={"current_weather"},
    )

    stored = environment["redis"].data

    assert len(stored) == 1

    key = next(iter(stored))

    raw = json.loads(stored[key])

    # 模拟 Redis 中保存了过期数据
    raw["data"]["source"]["fetched_at"] = (
        datetime.now(timezone.utc)
        - timedelta(days=1)
    ).isoformat()

    stored[key] = json.dumps(raw)

    result = service.collect(
        location,

        fields={"current_weather"},
    )

    assert result.current_weather is not None

    assert len(
        environment["weather_mock"].calls
    ) == 2

    age = (
        datetime.now(timezone.utc)
        - result.current_weather.source.fetched_at
    ).total_seconds()

    assert age < 300


# ==========================================
# 17. Redis 故障降级
# ==========================================

def test_redis_unavailable(
    environment,
    monkeypatch,
):

    def unavailable_redis():

        raise RedisError(
            "模拟 Redis 不可用"
        )

    monkeypatch.setattr(
        cache,

        "get_redis_client",

        unavailable_redis,
    )

    result = environment["service"].collect(
        environment["location"],

        fields={"current_weather"},
    )

    # Redis 故障不得影响真实数据源查询
    assert result.current_weather is not None

    assert result.unavailable == {}


# ==========================================
# 18. 第三方 API 局部失败
# ==========================================

def test_partial_api_failure(environment):

    environment["weather_mock"].fail_paths.add(
        "/airquality/v1/current/"
    )

    result = environment["service"].collect(

        environment["location"],

        fields={
            "current_weather",
            "air_quality",
        },
    )

    assert result.current_weather is not None

    assert result.air_quality is None

    assert "air_quality" in result.unavailable

    # 失败的空气质量不能被伪装成空数据
    assert len(environment["redis"].data) == 1


# ==========================================
# 19. Tavily 来源白名单
# ==========================================

def test_tavily_search(environment):

    service = environment["service"]

    result = service.search_web(
        "public sleep guidelines",

        authoritative_only=True,

        shared_search=True,
    )

    assert result.available

    # 非可信域名应被过滤
    assert len(result.data.results) == 1

    assert (
        result.data.results[0].url.host
        == "www.cdc.gov"
    )

    calls = environment["tavily_mock"].calls

    assert len(calls) == 1

    assert "cdc.gov" in calls[0]["include_domains"]

    # 相同公共搜索命中 Redis
    service.search_web(
        "public sleep guidelines",

        authoritative_only=True,

        shared_search=True,
    )

    assert len(calls) == 1


# ==========================================
# 20. 未授权共享的搜索不缓存
# ==========================================

def test_private_search_not_cached(environment):

    service = environment["service"]

    for _ in range(2):

        result = service.search_web(
            "public exercise guidelines",

            shared_search=False,
        )

        assert result.available

    assert len(
        environment["tavily_mock"].calls
    ) == 2

    assert environment["redis"].data == {}


# ==========================================
# 21. 健康计划环境数据注入
# ==========================================

def test_plan_environment(environment):

    context = EnvironmentToolContext(
        service=environment["service"],

        location=environment["location"],
    )

    monday = today_start().date()

    monday -= timedelta(
        days=monday.weekday()
    )

    result = build_plan_environment(
        monday,
        context,
    )

    assert result["status"] == "available"

    assert result["data"]

    end = monday + timedelta(days=6)

    for name in (
        "weather_forecast",
        "air_quality_forecast",
    ):

        forecast = result["data"].get(name)

        if forecast is None:
            continue

        for item in forecast["daily"]:

            assert (
                monday.isoformat()
                <= item["forecast_date"]
                <= end.isoformat()
            )


def test_plan_outside_forecast(environment):

    context = EnvironmentToolContext(
        service=environment["service"],

        location=environment["location"],
    )

    future_date = (
        today_start().date()
        + timedelta(days=30)
    )

    future_date -= timedelta(
        days=future_date.weekday()
    )

    result = build_plan_environment(
        future_date,
        context,
    )

    assert (
        result["status"]
        == "outside_forecast_window"
    )

    # 超出预测周期不得调用 API
    assert (
        environment["weather_mock"].calls
        == []
    )


# ==========================================
# 22. 创建 ToolRuntime 测试图
# ==========================================

def build_tool_graph():

    graph = StateGraph(
        MessagesState,

        context_schema=EnvironmentToolContext,
    )

    graph.add_node(
        "tools",

        ToolNode([
            get_environment,
            search_health_evidence,
        ]),
    )

    graph.add_edge(
        START,
        "tools",
    )

    graph.add_edge(
        "tools",
        END,
    )

    return graph.compile(
        checkpointer=InMemorySaver()
    )


def tool_input(
    name: str,
    args: dict,
    call_id: str,
) -> dict:

    return {
        "messages": [

            HumanMessage(
                content="环境感知测试"
            ),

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


# ==========================================
# 23. ToolRuntime 与 Checkpoint 兼容性
# ==========================================

def test_tool_runtime_checkpoint(environment):

    agent = build_tool_graph()

    context = EnvironmentToolContext(

        service=environment["service"],

        location=environment["location"],
    )

    config = {
        "configurable": {
            "thread_id": "environment-test-001",
        },
    }

    result, checkpoint = (
        invoke_checkpointed_agent(

            agent,

            tool_input(
                "get_environment",
                {"scope": "current"},
                "call-env-001",
            ),

            config=config,

            context=context,
        )
    )

    message = result["messages"][-1]

    assert isinstance(message, ToolMessage)

    payload = json.loads(message.content)

    assert payload["status"] == "available"

    assert "location_id" not in message.content

    assert checkpoint is not None

    snapshot = agent.get_state(
        checkpoint["config"]
    )

    # Runtime 资源不应该进入普通图状态
    assert "service" not in snapshot.values

    assert "budget" not in snapshot.values

    assert "location" not in snapshot.values

    # 使用本次 Checkpoint 继续执行
    second, second_checkpoint = (
        invoke_checkpointed_agent(

            agent,

            tool_input(
                "get_environment",
                {"scope": "sunlight"},
                "call-env-002",
            ),

            config=checkpoint["config"],

            context=EnvironmentToolContext(
                service=environment["service"],

                location=environment["location"],
            ),
        )
    )

    assert isinstance(
        second["messages"][-1],
        ToolMessage,
    )

    assert (
        second_checkpoint["config"]["configurable"][
            "checkpoint_id"
        ]
        != checkpoint["config"]["configurable"][
            "checkpoint_id"
        ]
    )


# ==========================================
# 24. 缺少用户所在区域
# ==========================================

def test_tool_without_location(environment):

    agent = build_tool_graph()

    context = EnvironmentToolContext(
        service=environment["service"],

        location=None,
    )

    result, _ = invoke_checkpointed_agent(

        agent,

        tool_input(
            "get_environment",
            {"scope": "current"},
            "call-no-location",
        ),

        config={
            "configurable": {
                "thread_id": "environment-test-002",
            }
        },

        context=context,
    )

    payload = json.loads(
        result["messages"][-1].content
    )

    assert payload["status"] == "location_required"

    # 不允许缺少位置时自行查询
    assert (
        environment["weather_mock"].calls
        == []
    )


# ==========================================
# 25. 公共搜索工具及调用预算
# ==========================================

def test_search_tool_budget(environment):

    agent = build_tool_graph()

    context = EnvironmentToolContext(

        service=environment["service"],

        location=environment["location"],
    )

    result, checkpoint = (
        invoke_checkpointed_agent(

            agent,

            tool_input(
                "search_health_evidence",
                {"topic": "sunlight_and_mood"},
                "call-search-001",
            ),

            config={
                "configurable": {
                    "thread_id": "environment-test-003",
                }
            },

            context=context,
        )
    )

    payload = json.loads(
        result["messages"][-1].content
    )

    assert payload["status"] == "available"

    assert len(
        environment["tavily_mock"].calls
    ) == 1

    second, _ = invoke_checkpointed_agent(

        agent,

        tool_input(
            "search_health_evidence",
            {"topic": "sleep"},
            "call-search-002",
        ),

        config=checkpoint["config"],

        context=context,
    )

    payload = json.loads(
        second["messages"][-1].content
    )

    assert payload["status"] == "limit_reached"

    # 必须阻止第二次外部搜索
    assert len(
        environment["tavily_mock"].calls
    ) == 1


# ==========================================
# 26. QWeather HTTP 错误处理
# ==========================================

def test_qweather_http_error(environment):

    environment["weather_mock"].fail_paths.add(
        "/weather/v1/current/"
    )

    with pytest.raises(QWeatherError):

        environment["weather_client"].get(
            "/weather/v1/current/22.54/114.06"
        )


# ==========================================
# 27. 可选真实 QWeather API 测试
# ==========================================

@pytest.mark.skipif(
    not LIVE_ENABLED,
    reason="未启用真实 API 测试",
)
@pytest.mark.live
def test_live_qweather():

    assert settings.qweather_enabled

    config = settings.model_copy(
        update={
            "environment_cache_enabled": False,
        }
    )

    with QWeatherClient(
        config=config
    ) as client:

        service = EnvironmentService(

            qweather_client=client,

            tavily_client=None,

            config=config,
        )

        try:

            location = make_location()

            # 真实地理位置查询
            search = service.search_location(
                "深圳",
                country_code="CN",
            )

            assert search is not None

            # 真实环境聚合
            result = service.collect(
                location
            )

            assert result.unavailable == {}, (
                result.unavailable
            )

            assert result.current_weather is not None

            assert result.weather_forecast is not None

            assert result.air_quality is not None

            assert result.air_quality_forecast is not None

            assert result.weather_alerts is not None

            # 独立验证日照 API
            sun = SunlightTool(
                client
            ).get_sunlight(location)

            assert sun.source.provider == "qweather"

        finally:

            service.close()


# ==========================================
# 28. 可选真实 Tavily API 测试
# ==========================================

@pytest.mark.skipif(
    not LIVE_ENABLED,
    reason="未启用真实 API 测试",
)
@pytest.mark.live
def test_live_tavily():

    assert settings.tavily_enabled

    with TavilyClient() as client:

        tool = WebSearchTool(
            client
        )

        result = tool.search(

            "WHO physical activity guidelines",

            authoritative_only=True,

            max_results=3,
        )

        assert result.source.provider == "tavily"

        assert result.results

        assert len(result.results) <= 3