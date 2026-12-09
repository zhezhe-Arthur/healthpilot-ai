
from unittest.mock import Mock

import pytest

from app.infrastructure import cache


# ==========================================
# 公共 Mock 环境
# ==========================================

@pytest.fixture
def cache_mocks(monkeypatch):
    """
    模拟 Redis 缓存读取和写入。

    默认：
        缓存未命中
        缓存写入成功
    """

    get_mock = Mock(return_value=None)
    set_mock = Mock(return_value=True)

    monkeypatch.setattr(
        cache,
        "get_json",
        get_mock,
    )

    monkeypatch.setattr(
        cache,
        "set_json",
        set_mock,
    )

    return get_mock, set_mock


# ==========================================
# 一、Cache Aside 基础测试
# ==========================================

# 1. 缓存命中
def test_cache_hit(cache_mocks):

    get_mock, set_mock = cache_mocks

    get_mock.return_value = {
        "found": True,
        "data": {
            "weight": 75,
        },
    }

    loader = Mock()

    result = cache.get_or_load(
        "test:profile",
        loader,
    )

    assert result == {"weight": 75}

    # 验证使用新的包装缓存 Key
    get_mock.assert_called_once_with(
        "test:profile:entry:v1"
    )

    # 缓存命中，不查询原始数据源
    loader.assert_not_called()

    # 不重复写入缓存，也不刷新 TTL
    set_mock.assert_not_called()


# 2. 缓存未命中
def test_cache_miss(cache_mocks):

    get_mock, set_mock = cache_mocks

    loader = Mock(
        return_value={"weight": 75}
    )

    result = cache.get_or_load(
        "test:profile",
        loader,
        ttl=60,
    )

    assert result == {"weight": 75}

    # 只查询一次原始数据源
    loader.assert_called_once_with()

    # 第一次查询 + Double Check
    assert get_mock.call_count == 2

    # 验证新的缓存包装结构
    set_mock.assert_called_once_with(
        "test:profile:entry:v1",
        {
            "found": True,
            "data": {"weight": 75},
        },
        ttl=60,
    )


# 3. 缓存写入失败仍然返回数据
def test_cache_write_failure(cache_mocks):

    get_mock, set_mock = cache_mocks

    set_mock.return_value = False

    loader = Mock(
        return_value={"weight": 75}
    )

    result = cache.get_or_load(
        "test:profile",
        loader,
    )

    assert result == {"weight": 75}

    loader.assert_called_once()

    set_mock.assert_called_once()


# 4. 原始数据源异常
def test_loader_failure(cache_mocks):

    get_mock, set_mock = cache_mocks

    loader = Mock(
        side_effect=RuntimeError(
            "Java API unavailable"
        )
    )

    # 数据源异常必须向外传播
    with pytest.raises(
        RuntimeError,
        match="Java API unavailable",
    ):

        cache.get_or_load(
            "test:profile",
            loader,
        )

    loader.assert_called_once()

    # 加载失败，不允许写入缓存
    set_mock.assert_not_called()


# 5. 特殊值仍然属于有效缓存
@pytest.mark.parametrize(
    "value",
    [[], {}, False, 0, ""],
)
def test_empty_cache_hit(
    cache_mocks,
    value,
):

    get_mock, set_mock = cache_mocks

    get_mock.return_value = {
        "found": True,
        "data": value,
    }

    loader = Mock()

    result = cache.get_or_load(
        "test:key",
        loader,
    )

    assert result == value

    # 防止 False 和 0 等类型被错误转换
    assert type(result) is type(value)

    loader.assert_not_called()

    set_mock.assert_not_called()


# ==========================================
# 二、Double Check 二次检查
# ==========================================

# 6. 第一次未命中，第二次命中
def test_double_check_hit(cache_mocks):

    get_mock, set_mock = cache_mocks

    # 模拟其他线程已经完成缓存回填
    get_mock.side_effect = [
        None,
        {
            "found": True,
            "data": {"weight": 75},
        },
    ]

    loader = Mock()

    result = cache.get_or_load(
        "test:profile",
        loader,
    )

    assert result == {"weight": 75}

    assert get_mock.call_count == 2

    # 二次检查成功，不再查询数据源
    loader.assert_not_called()

    set_mock.assert_not_called()


# ==========================================
# 三、Negative Cache 空值缓存
# ==========================================

# 7. 命中空值缓存
def test_negative_cache_hit(cache_mocks):

    get_mock, set_mock = cache_mocks

    get_mock.return_value = {
        "found": False,
        "data": None,
    }

    loader = Mock()

    result = cache.get_or_load(
        "test:negative",
        loader,
        cache_none=True,
    )

    assert result is None

    loader.assert_not_called()

    set_mock.assert_not_called()


# 8. 写入空值缓存
def test_write_negative_cache(cache_mocks):

    get_mock, set_mock = cache_mocks

    loader = Mock(return_value=None)

    result = cache.get_or_load(
        "test:negative",
        loader,
        cache_none=True,
    )

    assert result is None

    loader.assert_called_once()

    set_mock.assert_called_once_with(
        "test:negative:entry:v1",
        {
            "found": False,
            "data": None,
        },
        ttl=cache.settings.cache_negative_ttl,
    )


# 9. 默认关闭空值缓存
def test_negative_cache_disabled(cache_mocks):

    get_mock, set_mock = cache_mocks

    loader = Mock(return_value=None)

    result = cache.get_or_load(
        "test:negative",
        loader,
    )

    assert result is None

    loader.assert_called_once()

    set_mock.assert_not_called()


# 10. 关闭空值缓存时忽略已有的空值记录
def test_ignore_negative_cache_when_disabled(
    cache_mocks,
):

    get_mock, set_mock = cache_mocks

    get_mock.return_value = {
        "found": False,
        "data": None,
    }

    loader = Mock(
        return_value={"weight": 75}
    )

    result = cache.get_or_load(
        "test:negative",
        loader,
        ttl=60,
        cache_none=False,
    )

    assert result == {"weight": 75}

    loader.assert_called_once()

    # 使用真实数据覆盖旧的空值缓存
    set_mock.assert_called_once_with(
        "test:negative:entry:v1",
        {
            "found": True,
            "data": {"weight": 75},
        },
        ttl=60,
    )


# 11. 数据源异常不能写入空值缓存
def test_error_not_negative_cached(
    cache_mocks,
):

    get_mock, set_mock = cache_mocks

    loader = Mock(
        side_effect=RuntimeError(
            "Java API unavailable"
        )
    )

    with pytest.raises(RuntimeError):

        cache.get_or_load(
            "test:error",
            loader,
            cache_none=True,
        )

    loader.assert_called_once()

    set_mock.assert_not_called()


# ==========================================
# 四、TTL Jitter 随机过期时间
# ==========================================

# 12. 随机 TTL 范围
def test_ttl_jitter():

    base = cache.settings.cache_default_ttl

    jitter = cache.settings.cache_ttl_jitter

    for _ in range(100):

        ttl = cache.calculate_cache_ttl()

        assert base <= ttl <= base + jitter


# 13. 验证随机 TTL 的最大边界
def test_ttl_jitter_maximum(monkeypatch):

    base = cache.settings.cache_default_ttl

    jitter = cache.settings.cache_ttl_jitter

    random_mock = Mock(
        return_value=jitter
    )

    monkeypatch.setattr(
        cache.random,
        "randint",
        random_mock,
    )

    ttl = cache.calculate_cache_ttl()

    assert ttl == base + jitter

    random_mock.assert_called_once_with(
        0,
        jitter,
    )


# 14. 显式 TTL 不增加随机值
def test_explicit_ttl(monkeypatch):

    random_mock = Mock()

    monkeypatch.setattr(
        cache.random,
        "randint",
        random_mock,
    )

    assert cache.calculate_cache_ttl(60) == 60

    random_mock.assert_not_called()


# 15. 普通缓存使用随机 TTL
def test_default_cache_uses_jitter(
    cache_mocks,
    monkeypatch,
):

    get_mock, set_mock = cache_mocks

    ttl_mock = Mock(return_value=350)

    monkeypatch.setattr(
        cache,
        "calculate_cache_ttl",
        ttl_mock,
    )

    loader = Mock(
        return_value={"weight": 75}
    )

    result = cache.get_or_load(
        "test:profile",
        loader,
    )

    assert result == {"weight": 75}

    ttl_mock.assert_called_once_with(None)

    set_mock.assert_called_once_with(
        "test:profile:entry:v1",
        {
            "found": True,
            "data": {"weight": 75},
        },
        ttl=350,
    )


# ==========================================
# 五、缓存格式校验
# ==========================================

# 16. 异常缓存格式视为未命中
@pytest.mark.parametrize(
    "invalid_entry",
    [
        None,
        [],
        "invalid",
        {"weight": 75},
        {"found": True},
        {"found": True, "data": None},
        {"found": False, "data": 75},
        {"found": 1, "data": 75},
        {
            "found": True,
            "data": 75,
            "extra": "invalid",
        },
    ],
)
def test_invalid_cache_entry(
    cache_mocks,
    invalid_entry,
):

    get_mock, set_mock = cache_mocks

    get_mock.return_value = invalid_entry

    hit, data = cache.read_cache_entry(
        "test:profile:entry:v1"
    )

    assert hit is False

    assert data is None


# ==========================================
# 六、缓存失效
# ==========================================

# 17. 删除包装缓存成功
def test_invalidate_cache_entry(monkeypatch):

    delete_mock = Mock(return_value=True)

    monkeypatch.setattr(
        cache,
        "delete_cache",
        delete_mock,
    )

    assert cache.invalidate_cache_entry(
        "test:profile"
    ) is True

    delete_mock.assert_called_once_with(
        "test:profile:entry:v1"
    )


# 18. 删除包装缓存失败
def test_invalidate_cache_entry_failure(
    monkeypatch,
):

    delete_mock = Mock(return_value=False)

    monkeypatch.setattr(
        cache,
        "delete_cache",
        delete_mock,
    )

    assert cache.invalidate_cache_entry(
        "test:profile"
    ) is False

    delete_mock.assert_called_once_with(
        "test:profile:entry:v1"
    )


# ==========================================
# 七、参数合法性校验
# ==========================================

# 19. 无效缓存 Key
@pytest.mark.parametrize(
    "key",
    ["", "   ", None, 123],
)
def test_invalid_key(cache_mocks, key):

    get_mock, set_mock = cache_mocks

    loader = Mock()

    with pytest.raises(ValueError):

        cache.get_or_load(
            key,
            loader,
        )

    get_mock.assert_not_called()

    loader.assert_not_called()

    set_mock.assert_not_called()


# 20. 无效 loader
def test_invalid_loader(cache_mocks):

    get_mock, set_mock = cache_mocks

    with pytest.raises(TypeError):

        cache.get_or_load(
            "test:profile",
            None,
        )

    get_mock.assert_not_called()

    set_mock.assert_not_called()


# 21. 无效 TTL
@pytest.mark.parametrize(
    "ttl",
    [0, -1, 1.5, True],
)
def test_invalid_ttl(cache_mocks, ttl):

    get_mock, set_mock = cache_mocks

    loader = Mock()

    with pytest.raises(ValueError):

        cache.get_or_load(
            "test:profile",
            loader,
            ttl=ttl,
        )

    get_mock.assert_not_called()

    loader.assert_not_called()

    set_mock.assert_not_called()


# 22. 无效空值缓存配置
@pytest.mark.parametrize(
    "cache_none",
    [None, 1, "true"],
)
def test_invalid_cache_none(
    cache_mocks,
    cache_none,
):

    get_mock, set_mock = cache_mocks

    loader = Mock()

    with pytest.raises(TypeError):

        cache.get_or_load(
            "test:profile",
            loader,
            cache_none=cache_none,
        )

    get_mock.assert_not_called()

    loader.assert_not_called()

    set_mock.assert_not_called()



# ==========================================
# 八、缓存一致性与写入协调
# ==========================================

# 1. 先更新数据源，再删除缓存
def test_update_and_invalidate(monkeypatch):

    operations = []

    def update():

        operations.append("update")

        return {"weight": 73}

    def invalidate(key):

        operations.append("invalidate")

        return True

    updater = Mock(side_effect=update)

    invalidate_mock = Mock(
        side_effect=invalidate
    )

    monkeypatch.setattr(
        cache,
        "invalidate_cache_entry",
        invalidate_mock,
    )

    result = cache.update_and_invalidate(
        "test:profile",
        updater,
    )

    assert result == {"weight": 73}

    assert operations == [
        "update",
        "invalidate",
    ]

    updater.assert_called_once_with()

    invalidate_mock.assert_called_once_with(
        "test:profile"
    )


# 2. 数据源更新失败，不删除缓存
def test_update_failure(monkeypatch):

    updater = Mock(
        side_effect=RuntimeError(
            "MySQL update failed"
        )
    )

    invalidate_mock = Mock()

    monkeypatch.setattr(
        cache,
        "invalidate_cache_entry",
        invalidate_mock,
    )

    with pytest.raises(
        RuntimeError,
        match="MySQL update failed",
    ):

        cache.update_and_invalidate(
            "test:profile",
            updater,
        )

    updater.assert_called_once()

    invalidate_mock.assert_not_called()


# 3. 缓存删除失败仍然返回更新结果
def test_update_invalidation_failure(
    monkeypatch,
    caplog,
):

    updater = Mock(
        return_value={"weight": 73}
    )

    invalidate_mock = Mock(
        return_value=False
    )

    monkeypatch.setattr(
        cache,
        "invalidate_cache_entry",
        invalidate_mock,
    )

    result = cache.update_and_invalidate(
        "test:profile",
        updater,
    )

    assert result == {"weight": 73}

    updater.assert_called_once()

    invalidate_mock.assert_called_once()

    assert "缓存失效失败" in caplog.text


# 4. updater 返回 None 仍然删除缓存
def test_update_returns_none(monkeypatch):

    updater = Mock(return_value=None)

    invalidate_mock = Mock(
        return_value=True
    )

    monkeypatch.setattr(
        cache,
        "invalidate_cache_entry",
        invalidate_mock,
    )

    result = cache.update_and_invalidate(
        "test:profile",
        updater,
    )

    assert result is None

    invalidate_mock.assert_called_once_with(
        "test:profile"
    )


# 5. 无效 Key 不允许更新数据源
@pytest.mark.parametrize(
    "key",
    ["", "   ", None, 123],
)
def test_update_invalid_key(key):

    updater = Mock()

    with pytest.raises(ValueError):

        cache.update_and_invalidate(
            key,
            updater,
        )

    updater.assert_not_called()


# 6. 无效 updater
def test_invalid_updater():

    with pytest.raises(TypeError):

        cache.update_and_invalidate(
            "test:profile",
            None,
        )
