from unittest.mock import Mock
from uuid import UUID, uuid1, uuid4

import pytest

from app.infrastructure import thread_ownership as ownership
from app.infrastructure.thread_ownership_repository import (
    ThreadOwnershipStorageError,
)


# ==========================================
# 一、公共测试环境
# ==========================================

@pytest.fixture
def thread_id():
    """服务端签发的标准 UUID4。"""
    return str(uuid4())


@pytest.fixture
def repository():
    """模拟 MySQL 会话归属仓库，默认创建成功且归属成立。"""
    repo = Mock()
    repo.create.return_value = True
    repo.is_owner.return_value = True
    return repo


# ==========================================
# 1. 创建新会话
# ==========================================

def test_create_owned_thread_returns_uuid4(repository):
    thread_id = ownership.create_owned_thread(10086, repository)

    assert UUID(thread_id).version == 4

    repository.create.assert_called_once()
    args = repository.create.call_args
    assert args.kwargs["user_id"] == 10086
    assert args.kwargs["thread_id"] == thread_id


# ==========================================
# 2. 合法用户访问自己的持久化会话
# ==========================================

def test_access_own_thread(repository, thread_id):
    ownership.require_thread_owner(10086, thread_id, repository)

    repository.is_owner.assert_called_once_with(
        thread_id=thread_id,
        user_id=10086,
    )


# ==========================================
# 3. 禁止跨用户访问、认领或覆盖已有会话
# ==========================================

def test_access_other_user_thread(repository, thread_id):
    repository.is_owner.return_value = False

    with pytest.raises(ownership.ThreadAccessDeniedError):
        ownership.require_thread_owner(10086, thread_id, repository)

    repository.create.assert_not_called()


# ==========================================
# 4. 未知会话不得访问，也不得自动认领
# ==========================================

def test_unknown_thread_denied(repository, thread_id):
    repository.is_owner.return_value = False

    with pytest.raises(ownership.ThreadAccessDeniedError):
        ownership.require_thread_owner(10086, thread_id, repository)

    repository.create.assert_not_called()


# ==========================================
# 5. 会话归属查询失败时必须 fail closed
# ==========================================

def test_owner_lookup_unavailable(repository, thread_id):
    repository.is_owner.side_effect = ThreadOwnershipStorageError("db down")

    with pytest.raises(ownership.ThreadOwnershipUnavailableError):
        ownership.require_thread_owner(10086, thread_id, repository)


# ==========================================
# 6. 会话归属写入失败时禁止创建会话
# ==========================================

def test_create_thread_unavailable(repository):
    repository.create.side_effect = ThreadOwnershipStorageError("db down")

    with pytest.raises(ownership.ThreadOwnershipUnavailableError):
        ownership.create_owned_thread(10086, repository)


# ==========================================
# 7. 会话 ID 冲突时重新生成
# ==========================================

def test_thread_id_collision(repository, monkeypatch):
    first = str(uuid4())
    second = str(uuid4())

    monkeypatch.setattr(
        ownership,
        "create_thread_id",
        Mock(side_effect=[first, second]),
    )

    repository.create.side_effect = [False, True]

    result = ownership.create_owned_thread(10086, repository)

    assert result == second
    assert repository.create.call_count == 2


# ==========================================
# 8. 连续会话 ID 冲突时终止
# ==========================================

def test_thread_collision_exhausted(repository):
    repository.create.return_value = False

    with pytest.raises(ownership.ThreadOwnershipUnavailableError):
        ownership.create_owned_thread(10086, repository)

    assert repository.create.call_count == 3


# ==========================================
# 9. 非法会话 ID
# ==========================================

@pytest.mark.parametrize(
    "invalid_id",
    [
        "",
        "abc",
        "thread-10086",
        "a:b:c",
        str(uuid1()),           # 可解析但不是 UUID4
        str(uuid4()).upper(),   # 大小写不一致
        None,                   # 非字符串
    ],
)
def test_invalid_thread_id(repository, invalid_id):
    with pytest.raises(ownership.ThreadAccessDeniedError):
        ownership.require_thread_owner(10086, invalid_id, repository)

    repository.is_owner.assert_not_called()


# ==========================================
# 10. 非法用户 ID
# ==========================================

@pytest.mark.parametrize(
    "user_id",
    [
        None,
        0,
        -1,
        True,
        "10086",
        1.5,
        9223372036854775808,
    ],
)
def test_invalid_user_id(repository, user_id):
    with pytest.raises(ValueError):
        ownership.create_owned_thread(user_id, repository)

    repository.create.assert_not_called()


# ==========================================
# 11. 统一入口自动创建新会话
# ==========================================

def test_resolve_new_thread(repository):
    thread_id = ownership.resolve_owned_thread(10086, None, repository)

    assert UUID(thread_id).version == 4
    repository.create.assert_called_once()


# ==========================================
# 12. 统一入口恢复已有会话
# ==========================================

def test_resolve_existing_thread(repository, thread_id):
    result = ownership.resolve_owned_thread(10086, thread_id, repository)

    assert result == thread_id
    repository.is_owner.assert_called_once()
    repository.create.assert_not_called()


# ==========================================
# 13. 归属仓库未初始化时禁止创建或恢复
# ==========================================

def test_resolve_without_repository():
    with pytest.raises(ownership.ThreadOwnershipUnavailableError):
        ownership.resolve_owned_thread(10086, None, None)


# ==========================================
# 14. 服务重启后合法持久化会话继续可用
# ==========================================

def test_persisted_session_available_after_restart(thread_id):
    """MySQL 持久化不绑定进程 epoch，重启后合法会话仍可访问。"""
    first = Mock()
    first.is_owner.return_value = True

    ownership.require_thread_owner(10086, thread_id, first)

    # 模拟服务重启后的新仓库实例，仍读取同一份持久化归属记录
    restarted = Mock()
    restarted.is_owner.return_value = True

    ownership.require_thread_owner(10086, thread_id, restarted)

    first.create.assert_not_called()
    restarted.create.assert_not_called()


# ==========================================
# 15. 已停用会话不得因持久化而绕过访问控制
# ==========================================

def test_deactivated_session_denied(repository, thread_id):
    repository.is_owner.return_value = False

    with pytest.raises(ownership.ThreadAccessDeniedError):
        ownership.require_thread_owner(10086, thread_id, repository)

    repository.create.assert_not_called()
