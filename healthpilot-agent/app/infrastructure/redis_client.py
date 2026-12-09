
from redis import (
    Redis,
    BlockingConnectionPool,
)

from app.config import settings
from redis.backoff import NoBackoff
from redis.retry import Retry


# ==========================================
# 1. 创建 Redis 连接池
# ==========================================

redis_pool = BlockingConnectionPool.from_url(

    # Redis 服务连接地址
    settings.redis_url,

    # 最大连接数量
    max_connections=(
        settings.redis_max_connections
    ),

    # 获取连接的最大等待时间
    timeout=(
        settings.redis_pool_timeout
    ),

    # TCP 连接超时时间
    socket_connect_timeout=(
        settings.redis_connect_timeout
    ),

    # 网络读写超时时间
    socket_timeout=(
        settings.redis_socket_timeout
    ),

    # 连接健康检查间隔
    health_check_interval=(
        settings.redis_health_check_interval
    ),

    # 自动将 bytes 转换为字符串
    decode_responses=True,
    # EVAL 已执行但响应丢失时不能自动重试，否则会再次消耗额度。
    retry=Retry(NoBackoff(), 0),
)


# ==========================================
# 2. 创建共享 Redis 客户端
# ==========================================

redis_client = Redis(
    connection_pool=redis_pool,
)


# ==========================================
# 3. 获取 Redis 客户端
# ==========================================

def get_redis_client() -> Redis:
    """
    返回当前进程共享的 Redis 客户端。

    不重复创建客户端。
    不重复创建连接池。
    """

    return redis_client


# ==========================================
# 4. 检查 Redis 服务
# ==========================================

def ping_redis() -> bool:
    """
    检查 Redis 服务是否可用。

    连接异常交给调用方处理。
    """

    return bool(redis_client.ping())


# ==========================================
# 5. 关闭 Redis 连接资源
# ==========================================

def close_redis() -> None:
    """
    应用关闭时调用。

    关闭客户端，并断开连接池中的连接。
    """

    try:
        redis_client.close()

    finally:
        redis_pool.disconnect()
