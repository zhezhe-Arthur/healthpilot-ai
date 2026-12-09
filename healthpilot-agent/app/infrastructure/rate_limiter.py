
import logging
from dataclasses import dataclass
from uuid import uuid4

from redis.exceptions import RedisError

from app.config import settings
from app.infrastructure.cache import build_cache_key
from app.infrastructure.redis_client import get_redis_client


logger = logging.getLogger(__name__)

# 1. 限流服务不可用异常
class RateLimiterUnavailableError(RuntimeError):
    """Redis 限流服务不可用。"""
    pass


# 2. 限流执行结果
@dataclass(frozen=True)
class RateLimitResult:

    # 是否允许当前请求
    allowed: bool

    # 最大请求数量
    limit: int

    # 剩余请求数量
    remaining: int

    # 被拒绝后建议等待的秒数
    retry_after: int


# 3. Redis Lua 原子限流脚本
SLIDING_WINDOW_SCRIPT = """
local key = KEYS[1]

-- 最大请求数量
local limit = tonumber(ARGV[1])

-- 窗口时间（毫秒）
local window_ms = tonumber(ARGV[2])

-- 本次请求唯一标识
local request_id = ARGV[3]

-- 使用 Redis 服务器时间
-- 避免多个 Python 服务器时间不一致
local server_time = redis.call('TIME')

local now = tonumber(server_time[1]) * 1000
    + math.floor(tonumber(server_time[2]) / 1000)

local cutoff = now - window_ms

-- 删除窗口之外的请求记录
redis.call(
    'ZREMRANGEBYSCORE',
    key,
    '-inf',
    cutoff
)

-- 统计窗口内的请求数量
local count = redis.call('ZCARD', key)

-- 如果已经达到限流阈值
if count >= limit then

    -- 阈值降低时需等 count-limit+1 条过期，取零起始的 count-limit 位置。
    local index = count - limit

    local oldest = redis.call(
        'ZRANGE',
        key,
        index,
        index,
        'WITHSCORES'
    )

    local oldest_time = tonumber(oldest[2])

    -- 计算最早记录何时过期
    local retry_ms = oldest_time + window_ms - now

    local retry_after = math.max(
        1,
        math.ceil(retry_ms / 1000)
    )

    -- 拒绝请求
    return {0, 0, retry_after}
end

-- 未达到阈值，记录本次请求
redis.call(
    'ZADD',
    key,
    now,
    request_id
)

-- 设置 Key 过期时间
-- 防止长期不活跃的用户记录占用内存
redis.call('PEXPIRE', key, window_ms)

-- 允许请求，返回剩余数量
return {1, limit - count - 1, 0}
"""


# 4. 滑动窗口限流器
class SlidingWindowRateLimiter:

    def check(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> RateLimitResult:
        """
        检查当前请求是否允许执行。

        如果允许，则原子地消耗一个请求名额。
        """

        # 参数校验
        if not isinstance(key, str) or not key.strip():
            raise ValueError("限流 Key 不能为空")

        if type(limit) is not int or limit <= 0:
            raise ValueError("limit 必须为正整数")

        if (
            type(window_seconds) is not int
            or window_seconds <= 0
        ):
            raise ValueError(
                "window_seconds 必须为正整数"
            )

        # 每次调用生成独立的请求 ID
        request_id = uuid4().hex

        # 转换为毫秒
        window_ms = window_seconds * 1000

        try:

            client = get_redis_client()

            # 执行 Lua 脚本
            result = client.eval(
                SLIDING_WINDOW_SCRIPT,
                1,
                key,
                limit,
                window_ms,
                request_id,
            )

        except RedisError as exc:

            logger.error(
                "Redis 限流服务不可用：%s",
                type(exc).__name__,
            )

            # 限流服务不同于普通缓存
            # Redis 不可用时，不允许无限请求
            raise RateLimiterUnavailableError(
                "请求限流服务暂时不可用"
            ) from exc

        # 不用 bool("0") 等宽松转换判断放行；异常协议统一 Fail-Closed。
        if (
            not isinstance(result, (list, tuple))
            or len(result) != 3
            or any(type(value) is not int for value in result)
            or not (
                (result[0] == 1 and 0 <= result[1] < limit and result[2] == 0)
                or (result[0] == 0 and result[1] == 0 and 1 <= result[2] <= window_seconds)
            )
        ):
            logger.error("Redis 限流返回格式无效")
            raise RateLimiterUnavailableError("请求限流服务暂时不可用")

        allowed, remaining, retry_after = result

        return RateLimitResult(
            allowed=bool(allowed),
            limit=limit,
            remaining=int(remaining),
            retry_after=int(retry_after),
        )


# 5. 共享限流器实例
rate_limiter = SlidingWindowRateLimiter()


# 6. AI Chat 业务限流入口
def check_chat_rate_limit(
    user_id: int,
) -> RateLimitResult:
    """
    根据用户 ID 对 AI Chat 接口进行限流。

    user_id 必须来自可信的身份认证结果。
    """

    if type(user_id) is not int or user_id <= 0:
        raise ValueError("用户 ID 不合法")

    limit = settings.rate_limit_chat_max_requests

    # 开发环境可以通过配置关闭限流
    if not settings.rate_limit_enabled:

        return RateLimitResult(
            allowed=True,
            limit=limit,
            remaining=limit,
            retry_after=0,
        )

    key = build_cache_key(
        "rate_limit",
        "chat",
        user_id,
    )

    return rate_limiter.check(
        key,
        limit=limit,
        window_seconds=(
            settings.rate_limit_chat_window_seconds
        ),
    )


# 8. 请求超额异常
class RateLimitExceededError(RuntimeError):

    def __init__(
        self,
        scope: str,
        result: RateLimitResult,
    ):

        self.scope = scope
        self.result = result

        super().__init__(
            f"{scope} 请求频率超过限制"
        )


# 9. 统一请求限流入口
def enforce_chat_rate_limit(
    user_id: int,
) -> None:
    """
    按顺序执行：

    1. 用户级限流
    2. 全局限流

    任意一层不允许通过，
    立即抛出异常。
    """

    # 第一层：用户级限流
    user_result = check_chat_rate_limit(
        user_id
    )

    if not user_result.allowed:

        raise RateLimitExceededError(
            scope="user",
            result=user_result,
        )

    # 第二层：全局限流
    global_result = check_global_rate_limit()

    if not global_result.allowed:

        raise RateLimitExceededError(
            scope="global",
            result=global_result,
        )

# 7. 全局 AI 接口限流
def check_global_rate_limit() -> RateLimitResult:
    """
    控制整个 AI 服务的请求频率。

    所有用户、线程、进程和服务器
    共同使用一个 Redis 限流 Key。
    """

    limit = settings.rate_limit_global_max_requests

    # 开发环境允许关闭限流
    if not settings.rate_limit_enabled:

        return RateLimitResult(
            allowed=True,
            limit=limit,
            remaining=limit,
            retry_after=0,
        )

    # 全局限流不区分用户
    key = build_cache_key(
        "rate_limit",
        "chat",
        "global",
    )

    return rate_limiter.check(
        key,
        limit=limit,
        window_seconds=(
            settings.rate_limit_global_window_seconds
        ),
    )
