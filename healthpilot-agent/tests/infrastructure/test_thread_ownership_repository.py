import pytest

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.infrastructure.thread_ownership_repository import (
    ThreadOwnershipRepository,
    ThreadOwnershipStorageError,
)


# ==========================================
# 一、SQLAlchemy Engine 测试替身
# ==========================================

class _Result:
    """模拟 SQL 执行结果，仅提供被测代码使用的最小接口。"""

    def __init__(self, scalar=None, rowcount=1):
        self._scalar = scalar
        self.rowcount = rowcount

    def scalar_one_or_none(self):
        return self._scalar


class _Connection:
    """记录执行参数并按配置返回结果或抛出异常。"""

    def __init__(self, result=None, error=None):
        self._result = result
        self._error = error
        self.params = []

    def execute(self, statement, params=None):
        self.params.append(params)
        if self._error is not None:
            raise self._error
        return self._result


class _Transaction:
    def __init__(self, connection):
        self._connection = connection

    def __enter__(self):
        return self._connection

    def __exit__(self, *exc):
        return False


class _FakeEngine:
    def __init__(self, connection):
        self._connection = connection

    def execution_options(self, **kwargs):
        return self

    def begin(self):
        return _Transaction(self._connection)

    def connect(self):
        return _Transaction(self._connection)


def make_repo(result=None, error=None):
    connection = _Connection(result=result, error=error)
    engine = _FakeEngine(connection)
    return ThreadOwnershipRepository(engine), connection


def duplicate_key_error():
    """MySQL 1062 主键或唯一键冲突。"""
    return IntegrityError(
        "INSERT ...",
        {"thread_id": "x", "user_id": 1},
        Exception(1062, "Duplicate entry"),
    )


def fk_error():
    """非 1062 的数据完整性异常。"""
    return IntegrityError(
        "INSERT ...",
        {"thread_id": "x", "user_id": 1},
        Exception(1452, "Foreign key constraint"),
    )


# ==========================================
# 二、构造函数
# ==========================================

def test_init_requires_engine():
    with pytest.raises(ValueError):
        ThreadOwnershipRepository(None)


# ==========================================
# 三、create
# ==========================================

def test_create_success():
    repo, connection = make_repo()
    assert repo.create("thread-1", 10086) is True
    assert connection.params == [{"thread_id": "thread-1", "user_id": 10086}]


def test_create_duplicate_key_returns_false():
    repo, _ = make_repo(error=duplicate_key_error())
    assert repo.create("thread-1", 10086) is False


def test_create_other_integrity_error_fails_closed():
    repo, _ = make_repo(error=fk_error())
    with pytest.raises(ThreadOwnershipStorageError):
        repo.create("thread-1", 10086)


def test_create_sqlalchemy_error_fails_closed():
    repo, _ = make_repo(error=SQLAlchemyError("db down"))
    with pytest.raises(ThreadOwnershipStorageError):
        repo.create("thread-1", 10086)


# ==========================================
# 四、is_owner
# ==========================================

def test_is_owner_true():
    repo, connection = make_repo(result=_Result(scalar=1))
    assert repo.is_owner("thread-1", 10086) is True
    assert connection.params == [{"thread_id": "thread-1", "user_id": 10086}]


def test_is_owner_false():
    repo, _ = make_repo(result=_Result(scalar=None))
    assert repo.is_owner("thread-1", 10086) is False


def test_is_owner_sqlalchemy_error_fails_closed():
    repo, _ = make_repo(error=SQLAlchemyError("db down"))
    with pytest.raises(ThreadOwnershipStorageError):
        repo.is_owner("thread-1", 10086)


# ==========================================
# 五、deactivate
# ==========================================

def test_deactivate_returns_true_when_row_updated():
    repo, connection = make_repo(result=_Result(rowcount=1))
    assert repo.deactivate("thread-1", 10086) is True
    assert connection.params == [{"thread_id": "thread-1", "user_id": 10086}]


def test_deactivate_returns_false_when_no_row():
    repo, _ = make_repo(result=_Result(rowcount=0))
    assert repo.deactivate("thread-1", 10086) is False


def test_deactivate_sqlalchemy_error_fails_closed():
    repo, _ = make_repo(error=SQLAlchemyError("db down"))
    with pytest.raises(ThreadOwnershipStorageError):
        repo.deactivate("thread-1", 10086)
