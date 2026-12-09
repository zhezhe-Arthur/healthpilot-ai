
import json
import logging
import random
from dataclasses import dataclass, field
from threading import Lock
from weakref import WeakValueDictionary

from typing import Any, Callable, TypeVar, cast

from redis.exceptions import RedisError

from app.config import settings

from app.infrastructure.redis_client import get_redis_client

from app.infrastructure.singleflight import cache_singleflight

logger = logging.getLogger(__name__)

# 定义通用泛型
T = TypeVar("T")


@dataclass
class _FillState:
    version: int = 0
    lock: Any = field(default_factory=Lock)


_fill_states: WeakValueDictionary[str, _FillState] = WeakValueDictionary()
_fill_states_lock = Lock()


def _fill_state(key: str) -> _FillState:
    # 只有进行中的填充/失效持有强引用，不为历史 Key 永久保存锁。
    with _fill_states_lock:
        state = _fill_states.get(key)
        if state is None:
            state = _FillState()
            _fill_states[key] = state
        return state


def _reject_json_constant(value: str):
    raise ValueError("非标准 JSON 数值")

# 1. 统一生成缓存 Key
def build_cache_key(*parts: str | int) -> str:
    """
    根据业务参数生成统一的缓存 Key。

    示例：

    build_cache_key("health_profile", 10086)

    返回：

    healthpilot:v1:health_profile:10086
    """

    normalized_parts = [
        str(part).strip()
        for part in parts
    ]

    # 不允许空的 Key 组成部分
    # 不允许组成部分包含分隔符
    if not normalized_parts or any(
        not part or ":" in part
        for part in normalized_parts
    ):

        raise ValueError("缓存 Key 参数不合法")

    return ":".join([
        settings.cache_key_prefix,
        *normalized_parts,
    ])



# 2. 读取 JSON 缓存
def get_json(key: str) -> Any | None:
    """
    读取 Redis 中的 JSON 缓存。

    缓存命中：
        返回反序列化后的数据。

    缓存未命中：
        返回 None。

    Redis 不可用：
        返回 None，允许业务回退到数据源。
    """

    try:

        client = get_redis_client()

        raw = client.get(key)

        # 缓存不存在
        if raw is None:

            return None

        # JSON 字符串转换为 Python 对象
        return json.loads(raw, parse_constant=_reject_json_constant)

    except RedisError as exc:

        # Redis 故障不阻止正常业务
        logger.warning(
            "读取缓存失败：%s",
            type(exc).__name__,
        )

        return None

    except (ValueError, RecursionError):

        # Redis 中存在无法解析的数据
        logger.warning("缓存 JSON 数据格式错误")

        return None


# 3. 写入 JSON 缓存
def set_json(
    key: str,
    value: Any,
    *,
    ttl: int | None = None,
) -> bool:
    """
    将 Python 对象转换为 JSON，
    并保存到 Redis。

    返回 True：
        缓存写入成功。

    返回 False：
        缓存写入失败。
    """

    # 本模块使用 None 表示缓存未命中，
    # 因此暂不允许直接缓存 None。
    if value is None:

        raise ValueError("不能缓存 None")

    # 未指定 TTL 时使用默认配置
    if ttl is None:

        ttl = settings.cache_default_ttl

    # 防止无效的有效期
    if type(ttl) is not int or ttl <= 0:

        raise ValueError("TTL 必须为正整数")

    try:

        # Python 对象转换为 JSON 字符串
        raw = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
        )

    except (TypeError, ValueError, RecursionError):

        logger.warning("缓存数据无法序列化")

        return False

    try:

        client = get_redis_client()

        # 写入缓存的同时设置过期时间
        result = client.set(
            key,
            raw,
            ex=ttl,
        )

        return bool(result)

    except RedisError as exc:

        logger.warning(
            "写入缓存失败：%s",
            type(exc).__name__,
        )

        return False



# 4. 删除缓存
def delete_cache(key: str) -> bool:
    """
    删除指定缓存。

    True：
        Redis 删除命令执行成功。
        即使 Key 本来就不存在，也返回 True。

    False：
        Redis 删除命令执行失败。
    """

    try:
        client = get_redis_client()
        client.delete(key)
        return True

    except RedisError as exc:

        logger.warning(
            "删除缓存失败：%s",
            type(exc).__name__,
        )

        return False



# 5. Cache Aside 旁路缓存

def get_or_load(
    key: str,
    loader: Callable[[], T],
    *,
    ttl: int | None = None,
    cache_none: bool = False,
) -> T:
    """
    完整的旁路缓存读取机制。

    支持：

    1. Cache Aside
    2. SingleFlight
    3. Double Check
    4. Negative Cache
    5. TTL Jitter
    6. Redis 故障降级
    """

    # 1. 参数校验
    if not isinstance(key, str) or not key.strip():
        raise ValueError("缓存 Key 不能为空")

    if not callable(loader):
        raise TypeError("loader 必须是可调用对象")

    if ttl is not None and (
        type(ttl) is not int or ttl <= 0
    ):
        raise ValueError("TTL 必须为正整数")

    if type(cache_none) is not bool:
        raise TypeError("cache_none 必须为布尔值")

    # 使用新格式的独立命名空间，
    # 避免与原来的普通 JSON 缓存冲突。
    entry_key = f"{key}:entry:v1"

    # 2. 第一次查询缓存
    hit, cached = read_cache_entry(entry_key)

    if hit and (cached is not None or cache_none):
        return cast(T, cached)

    # 3. 定义共享加载任务
    def load_and_cache() -> T:

        state = _fill_state(entry_key)
        with state.lock:
            version = state.version

        def store(value: Any, ttl: int) -> None:
            # 同进程内与失效操作互斥：读取期间发生过失效就不再回填。
            # 已开始的调用仍可能返回旧快照；这不是跨进程强一致性。
            with state.lock:
                if state.version == version:
                    set_json(entry_key, value, ttl=ttl)

        # Double Check
        hit_again, cached_again = (
            read_cache_entry(entry_key)
        )

        if hit_again and (
            cached_again is not None
            or cache_none
        ):
            return cast(T, cached_again)

        # 查询原始数据源
        # 异常继续向业务层传播
        value = loader()

        # 4. 空值缓存
        if value is None:

            if cache_none:

                store(
                    {
                        "found": False,
                        "data": None,
                    },
                    ttl=settings.cache_negative_ttl,
                )

            return value

        # 5. 普通数据缓存

        store(
            {
                "found": True,
                "data": value,
            },
            ttl=calculate_cache_ttl(ttl),
        )

        return value

    # 6. SingleFlight 请求合并
    return cache_singleflight.run(
        entry_key,
        load_and_cache,
        timeout=settings.cache_singleflight_timeout,
    )


def calculate_cache_ttl(
    ttl: int | None = None,
) -> int:
    """
    为默认缓存有效期增加随机时间，
    避免大量缓存同时过期。

    显式指定 TTL 时保持原值。
    """

    if ttl is not None:

        if type(ttl) is not int or ttl <= 0:
            raise ValueError("TTL 必须为正整数")

        return ttl

    return (
        settings.cache_default_ttl
        + random.randint(
            0,
            settings.cache_ttl_jitter,
        )
    )

def read_cache_entry(
    key: str,
) -> tuple[bool, Any]:
    """
    返回：
        (是否命中缓存, 实际数据)

    普通缓存：
        (True, data)

    空值缓存：
        (True, None)

    缓存未命中：
        (False, None)
    """

    cached = get_json(key)

    # 缓存格式不正确
    if not isinstance(cached, dict):
        return False, None

    # 检查包装结构
    if set(cached) != {"found", "data"}:
        return False, None

    found = cached["found"]
    data = cached["data"]

    # 原始数据明确不存在
    if found is False and data is None:
        return True, None

    # 原始数据存在
    if found is True and data is not None:
        return True, data

    # 缓存格式异常
    return False, None

def invalidate_cache_entry(key: str) -> bool:
    """
    删除 Cache Aside 使用的包装缓存。

    应在权威数据源成功提交修改之后调用。
    """

    entry_key = f"{key}:entry:v1"
    state = _fill_state(entry_key)
    with state.lock:
        state.version += 1
        return delete_cache(entry_key)



# Cache Aside 写入协调
def update_and_invalidate(
    key: str,
    updater: Callable[[], T],
) -> T:
    """
    更新权威数据源，并使对应缓存失效。

    执行顺序：

    1. 调用 updater 更新原始数据源。
    2. 确认原始数据源更新成功。
    3. 删除对应 Redis 缓存。
    4. 返回更新结果。

    注意：

    updater 必须保证数据库事务已经提交。
    更新失败必须抛出异常。
    """

    # 1. 参数校验
    if not isinstance(key, str) or not key.strip():

        raise ValueError("缓存 Key 不能为空")

    if not callable(updater):

        raise TypeError("updater 必须是可调用对象")

    # 2. 更新权威数据源
    # 例如调用 Java API 更新健康档案。
    # 更新失败时，异常直接向外传播。
    result = updater()

    # 3. 删除对应缓存
    invalidated = invalidate_cache_entry(key)

    if not invalidated:

        # 数据库已经更新成功，
        # 不能因为缓存删除失败，
        # 就错误地认为数据库更新失败。

        logger.error(
            "数据源更新成功，但缓存失效失败"
        )

    # 4. 返回更新结果
    return result




