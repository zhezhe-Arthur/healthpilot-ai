
import json

from unittest.mock import Mock

import pytest

from redis.exceptions import ConnectionError

from app.infrastructure import cache
from app.config import settings


# ==========================================
# 公共 Mock 客户端
# ==========================================

@pytest.fixture
def client(monkeypatch):

    mock_client = Mock()

    monkeypatch.setattr(
        cache,
        "get_redis_client",
        lambda: mock_client,
    )

    return mock_client


# ==========================================
# 1. Key 生成
# ==========================================

def test_build_cache_key():

    key = cache.build_cache_key(
        "health_profile",
        10086,
    )

    assert key == (
        f"{settings.cache_key_prefix}"
        ":health_profile:10086"
    )


# ==========================================
# 2. 无效 Key 参数
# ==========================================

@pytest.mark.parametrize(
    "parts",
    [
        (),
        ("",),
        ("   ",),
        ("a:b",),
    ],
)
def test_invalid_key(parts):

    with pytest.raises(ValueError):

        cache.build_cache_key(*parts)


# ==========================================
# 3. 缓存命中
# ==========================================

def test_cache_hit(client):

    client.get.return_value = (
        '{"weight": 75}'
    )

    result = cache.get_json("test:key")

    assert result == {"weight": 75}


# ==========================================
# 4. 缓存未命中
# ==========================================

def test_cache_miss(client):

    client.get.return_value = None

    assert cache.get_json("test:key") is None


# ==========================================
# 5. 有效的空数据
# ==========================================

@pytest.mark.parametrize(
    "value",
    [[], {}, False, 0, ""],
)
def test_empty_value_hit(client, value):

    client.get.return_value = (
        json.dumps(value)
    )

    result = cache.get_json("test:key")

    assert result is not None

    assert result == value


# ==========================================
# 6. Redis 读取失败时降级
# ==========================================

def test_get_connection_error(client):

    client.get.side_effect = ConnectionError(
        "Redis unavailable"
    )

    assert cache.get_json("test:key") is None


# ==========================================
# 7. 缓存数据损坏
# ==========================================

def test_invalid_json(client):

    client.get.return_value = "{invalid"

    assert cache.get_json("test:key") is None


# ==========================================
# 8. 正常写入 JSON
# ==========================================

def test_set_json(client):

    client.set.return_value = True

    result = cache.set_json(
        "test:key",
        {"weight": 75},
        ttl=60,
    )

    assert result is True

    client.set.assert_called_once_with(
        "test:key",
        '{"weight": 75}',
        ex=60,
    )


# ==========================================
# 9. 默认 TTL
# ==========================================

def test_default_ttl(client):

    client.set.return_value = True

    cache.set_json(
        "test:key",
        {"weight": 75},
    )

    assert (
        client.set.call_args.kwargs["ex"]
        == settings.cache_default_ttl
    )


# ==========================================
# 10. 无效 TTL
# ==========================================

@pytest.mark.parametrize(
    "ttl",
    [0, -1, 1.5, True],
)
def test_invalid_ttl(client, ttl):

    with pytest.raises(ValueError):

        cache.set_json(
            "test:key",
            {"weight": 75},
            ttl=ttl,
        )

    client.set.assert_not_called()


# ==========================================
# 11. 禁止直接缓存 None
# ==========================================

def test_set_none(client):

    with pytest.raises(ValueError):

        cache.set_json(
            "test:key",
            None,
        )

    client.set.assert_not_called()


# ==========================================
# 12. 无法序列化的数据
# ==========================================

def test_invalid_value(client):

    result = cache.set_json(
        "test:key",
        object(),
    )

    assert result is False

    client.set.assert_not_called()


# ==========================================
# 13. Redis 写入失败
# ==========================================

def test_set_connection_error(client):

    client.set.side_effect = ConnectionError(
        "Redis unavailable"
    )

    result = cache.set_json(
        "test:key",
        {"weight": 75},
    )

    assert result is False


# ==========================================
# 14. 删除缓存成功
# ==========================================

@pytest.mark.parametrize(
    "deleted_count",
    [0, 1],
)
def test_delete_cache(client, deleted_count):

    client.delete.return_value = deleted_count

    assert cache.delete_cache("test:key") is True


# ==========================================
# 15. 删除缓存失败
# ==========================================

def test_delete_connection_error(client):

    client.delete.side_effect = ConnectionError(
        "Redis unavailable"
    )

    assert cache.delete_cache("test:key") is False
