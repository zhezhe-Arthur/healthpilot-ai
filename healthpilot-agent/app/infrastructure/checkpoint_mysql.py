import logging

from collections.abc import Iterator
from contextlib import contextmanager

import pymysql

from pymysql.connections import Connection
from pymysql.cursors import DictCursor

from langgraph.checkpoint.mysql.pymysql import (
    PyMySQLSaver,
)

from app.config import settings


logger = logging.getLogger(__name__)


# 1. Checkpointer 配置异常
class CheckpointConfigurationError(RuntimeError):
    """Checkpointer 数据库配置异常。"""

    pass


# 2. Checkpointer 数据库连接异常
class CheckpointConnectionError(RuntimeError):
    """Checkpointer 数据库连接失败。"""

    pass


# 3. 校验数据库配置
def validate_checkpoint_config() -> None:
    """
    校验 Checkpointer 数据库运行配置。
    """

    if not settings.checkpoint_mysql_host.strip():
        raise CheckpointConfigurationError(
            "Checkpointer 数据库地址不能为空"
        )

    if not settings.checkpoint_mysql_database.strip():
        raise CheckpointConfigurationError(
            "Checkpointer 数据库名称不能为空"
        )

    if not settings.checkpoint_mysql_user.strip():
        raise CheckpointConfigurationError(
            "Checkpointer 数据库用户名不能为空"
        )

    password = (
        settings.checkpoint_mysql_password
        .get_secret_value()
    )

    if not password:
        raise CheckpointConfigurationError(
            "Checkpointer 数据库密码不能为空"
        )


# 4. 创建 MySQL 数据库连接
def create_checkpoint_connection() -> Connection:
    """
    创建独立的 MySQL 数据库连接。

    调用方负责管理连接生命周期。
    """

    # 校验数据库配置
    validate_checkpoint_config()

    try:
        connection = pymysql.connect(
            host=settings.checkpoint_mysql_host,

            port=settings.checkpoint_mysql_port,

            user=settings.checkpoint_mysql_user,

            password=(
                settings.checkpoint_mysql_password
                .get_secret_value()
            ),

            database=settings.checkpoint_mysql_database,

            charset="utf8mb4",

            # 自动提交事务
            autocommit=True,

            # 使用字典游标
            cursorclass=DictCursor,

            # 数据库连接超时
            connect_timeout=(
                settings.checkpoint_mysql_connect_timeout
            ),

            # 数据库读取超时
            read_timeout=(
                settings.checkpoint_mysql_read_timeout
            ),

            # 数据库写入超时
            write_timeout=(
                settings.checkpoint_mysql_write_timeout
            ),
        )

        return connection

    except pymysql.MySQLError as exc:

        # 不记录数据库密码及完整连接信息
        logger.error(
            "Checkpointer 数据库连接失败：%s",
            type(exc).__name__,
        )

        raise CheckpointConnectionError(
            "Checkpointer 数据库连接失败"
        ) from exc


# 5. 管理 MySQL 数据库连接生命周期
@contextmanager
def checkpoint_connection() -> Iterator[Connection]:
    """
    使用上下文管理器管理 MySQL 连接。

    无论业务执行成功还是发生异常，
    都尝试释放数据库连接。
    """

    connection = create_checkpoint_connection()

    try:

        yield connection

    finally:

        if connection.open:

            connection.close()


# 6. 创建 MySQL Checkpointer
@contextmanager
def open_mysql_checkpointer() -> Iterator[PyMySQLSaver]:
    """
    创建 MySQL 持久化 Checkpointer。

    Checkpointer 与数据库连接共享生命周期。

    本函数不负责初始化数据库表结构。
    """

    with checkpoint_connection() as connection:

        checkpointer = PyMySQLSaver(
            connection
        )

        logger.info(
            "MySQL Checkpointer 已创建"
        )

        yield checkpointer