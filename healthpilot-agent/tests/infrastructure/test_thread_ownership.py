
from unittest.mock import Mock
from uuid import uuid4

import pytest

from redis.exceptions import ConnectionError

from app.infrastructure import (
    thread_ownership as ownership,
)


# ==========================================
# 一、公共测试环境
# ==========================================

@pytest.fixture
def thread_id():

    return str(uuid4())


@pytest.fixture
def redis_mock(monkeypatch):

    client = Mock()

    client.set.return_value = True

    client.get.return_value = ownership._owner_record(10086)

    monkeypatch.setattr(
        ownership,
        "get_redis_client",
        lambda: client,
    )

    return client


# ==========================================
# 1. 创建新会话
# ==========================================

def test_create_owned_thread(redis_mock):

    thread_id = ownership.create_owned_thread(
        10086
    )

    assert thread_id

    redis_mock.set.assert_called_once_with(
        ownership.build_thread_owner_key(
            thread_id
        ),
        ownership._owner_record(10086),
        nx=True,
    )


# ==========================================
# 2. 用户可以访问自己的会话
# ==========================================

def test_access_own_thread(
    redis_mock,
    thread_id,
):

    ownership.require_thread_owner(
        10086,
        thread_id,
    )

    redis_mock.get.assert_called_once_with(
        ownership.build_thread_owner_key(
            thread_id
        )
    )


# ==========================================
# 3. 禁止访问其他用户会话
# ==========================================

def test_access_other_user_thread(
    redis_mock,
    thread_id,
):

    redis_mock.get.return_value = "10087"

    with pytest.raises(
        ownership.ThreadAccessDeniedError
    ):

        ownership.require_thread_owner(
            10086,
            thread_id,
        )


# ==========================================
# 4. 禁止访问不存在的会话
# ==========================================

def test_unknown_thread_denied(
    redis_mock,
    thread_id,
):

    redis_mock.get.return_value = None

    with pytest.raises(
        ownership.ThreadAccessDeniedError
    ):

        ownership.require_thread_owner(
            10086,
            thread_id,
        )

    # 不允许自动认领会话
    redis_mock.set.assert_not_called()


# ==========================================
# 5. Redis查询失败时禁止访问
# ==========================================

def test_owner_lookup_unavailable(
    redis_mock,
    thread_id,
):

    redis_mock.get.side_effect = (
        ConnectionError("Redis unavailable")
    )

    with pytest.raises(
        ownership.ThreadOwnershipUnavailableError
    ):

        ownership.require_thread_owner(
            10086,
            thread_id,
        )


# ==========================================
# 6. Redis写入失败时禁止创建会话
# ==========================================

def test_create_thread_unavailable(
    redis_mock,
):

    redis_mock.set.side_effect = (
        ConnectionError("Redis unavailable")
    )

    with pytest.raises(
        ownership.ThreadOwnershipUnavailableError
    ):

        ownership.create_owned_thread(
            10086
        )


# ==========================================
# 7. UUID冲突时重新生成
# ==========================================

def test_thread_id_collision(
    redis_mock,
    monkeypatch,
):

    first = str(uuid4())

    second = str(uuid4())

    generator = Mock(
        side_effect=[first, second]
    )

    monkeypatch.setattr(
        ownership,
        "create_thread_id",
        generator,
    )

    redis_mock.set.side_effect = [
        None,
        True,
    ]

    result = ownership.create_owned_thread(
        10086
    )

    assert result == second

    assert redis_mock.set.call_count == 2


# ==========================================
# 8. 连续UUID冲突时终止
# ==========================================

def test_thread_collision_exhausted(
    redis_mock,
):

    redis_mock.set.return_value = None

    with pytest.raises(
        ownership.ThreadOwnershipUnavailableError
    ):

        ownership.create_owned_thread(
            10086
        )

    assert redis_mock.set.call_count == 3


# ==========================================
# 9. 非法thread_id
# ==========================================

@pytest.mark.parametrize(
    "invalid_id",
    [
        "",
        "abc",
        "thread-10086",
        "a:b:c",
    ],
)
def test_invalid_thread_id(
    redis_mock,
    invalid_id,
):

    with pytest.raises(
        ownership.ThreadAccessDeniedError
    ):

        ownership.require_thread_owner(
            10086,
            invalid_id,
        )

    redis_mock.get.assert_not_called()


# ==========================================
# 10. 非法用户ID
# ==========================================

@pytest.mark.parametrize(
    "user_id",
    [
        None,
        0,
        -1,
        True,
        "10086",
    ],
)
def test_invalid_user_id(
    redis_mock,
    user_id,
):

    with pytest.raises(ValueError):

        ownership.create_owned_thread(
            user_id
        )

    redis_mock.set.assert_not_called()


# ==========================================
# 11. 自动创建新会话
# ==========================================

def test_resolve_new_thread(redis_mock):

    thread_id = ownership.resolve_owned_thread(
        10086,
        None,
    )

    assert thread_id

    redis_mock.set.assert_called_once()


# ==========================================
# 12. 恢复已有会话
# ==========================================

def test_resolve_existing_thread(
    redis_mock,
    thread_id,
):

    result = ownership.resolve_owned_thread(
        10086,
        thread_id,
    )

    assert result == thread_id

    redis_mock.get.assert_called_once()

    redis_mock.set.assert_not_called()


# ==========================================
# 13. Redis返回异常结果
# ==========================================

def test_invalid_redis_response(redis_mock):

    redis_mock.set.return_value = "OK"

    with pytest.raises(
        ownership.ThreadOwnershipUnavailableError
    ):

        ownership.create_owned_thread(
            10086
        )


def test_restart_rejects_old_owner_without_claiming_or_rewriting(redis_mock, thread_id, monkeypatch):
    ownership.require_thread_owner(10086, thread_id)
    monkeypatch.setattr(ownership, "_STATE_EPOCH", uuid4().hex)
    with pytest.raises(ownership.ThreadAccessDeniedError):
        ownership.require_thread_owner(10086, thread_id)
    redis_mock.set.assert_not_called()


def test_legacy_owner_record_is_not_accepted_as_an_active_session(redis_mock, thread_id):
    redis_mock.get.return_value = "10086"
    with pytest.raises(ownership.ThreadAccessDeniedError):
        ownership.require_thread_owner(10086, thread_id)
    redis_mock.set.assert_not_called()
