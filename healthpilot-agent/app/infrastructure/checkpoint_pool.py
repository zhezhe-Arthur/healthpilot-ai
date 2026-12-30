import logging

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.pool import PoolProxiedConnection

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, URL
from sqlalchemy.exc import SQLAlchemyError

from dataclasses import dataclass

from langgraph.checkpoint.mysql.pymysql import (
    PyMySQLSaver,
)

from app.config import settings

from app.infrastructure.checkpoint_mysql import (
    validate_checkpoint_config,
)


logger = logging.getLogger(__name__)


# 1. Checkpointer 连接池异常
class CheckpointPoolError(RuntimeError):
    """Checkpointer 数据库连接池异常。"""

    pass


# 2. 创建数据库连接池
def create_checkpoint_engine() -> Engine:
    """
    创建 Checkpointer 专用数据库引擎。

    SQLAlchemy Engine 内部管理数据库连接池。
    """

    # 校验数据库配置
    validate_checkpoint_config()

    # 构建数据库连接地址
    database_url = URL.create(
        drivername="mysql+pymysql",

        username=settings.checkpoint_mysql_user,

        password=(
            settings.checkpoint_mysql_password
            .get_secret_value()
        ),

        host=settings.checkpoint_mysql_host,

        port=settings.checkpoint_mysql_port,

        database=settings.checkpoint_mysql_database,

        query={
            "charset": "utf8mb4",
        },
    )

    # 创建数据库引擎
    engine = create_engine(
        database_url,

        # 连接池常驻容量
        pool_size=settings.checkpoint_mysql_pool_size,

        # 最大临时连接数量
        max_overflow=(
            settings.checkpoint_mysql_max_overflow
        ),

        # 等待连接超时时间
        pool_timeout=(
            settings.checkpoint_mysql_pool_timeout
        ),

        # 连接回收时间
        pool_recycle=(
            settings.checkpoint_mysql_pool_recycle
        ),

        # 获取连接时检查连接是否有效
        pool_pre_ping=True,

        # Checkpointer 使用自动提交模式
        isolation_level="AUTOCOMMIT",

        # PyMySQL 连接参数
        connect_args={
            "connect_timeout": (
                settings.checkpoint_mysql_connect_timeout
            ),

            "read_timeout": (
                settings.checkpoint_mysql_read_timeout
            ),

            "write_timeout": (
                settings.checkpoint_mysql_write_timeout
            ),
        },

        # 禁止输出 SQL 调试日志
        echo=False,

        # 隐藏 SQL 参数
        hide_parameters=True,
    )

    return engine


# 3. 检查数据库连接与迁移状态
def verify_checkpoint_database(
    engine: Engine,
) -> None:
    """
    检查运行账号能否访问数据库，
    并确认 Checkpointer 数据表已经初始化。
    """

    try:

        with engine.connect() as connection:

            # 检查数据库连接
            connection.exec_driver_sql(
                "SELECT 1"
            )

            # 检查迁移版本
            result = connection.exec_driver_sql(
                """
                SELECT v
                FROM checkpoint_migrations
                ORDER BY v
                """
            )

            versions = list(
                result.scalars()
            )

            expected_versions = list(
                range(len(PyMySQLSaver.MIGRATIONS))
            )

            if versions != expected_versions:

                raise CheckpointPoolError(
                    "Checkpointer 数据库迁移版本不匹配"
                )

            # 检查核心数据表是否存在且可以读取
            for table in (
                "checkpoints",
                "checkpoint_blobs",
                "checkpoint_writes",
                "agent_safe_checkpoints",
                "agent_pending_clarifications",
                "agent_thread_ownership",
                "agent_pending_interrupts",
            ):

                connection.exec_driver_sql(
                    f"SELECT 1 FROM `{table}` LIMIT 0"
                )

        logger.info(
            "Checkpointer 数据库连接及迁移检查通过"
        )

    except SQLAlchemyError as exc:

        logger.error(
            "Checkpointer 数据库检查失败：%s",
            type(exc).__name__,
        )

        raise CheckpointPoolError(
            "Checkpointer 数据库不可用"
        ) from exc


# 4. 管理数据库连接池生命周期
@contextmanager
def open_checkpoint_engine() -> Iterator[Engine]:
    """
    创建、检查并释放 Checkpointer 数据库连接池。
    """

    engine = create_checkpoint_engine()

    try:

        # 启动阶段检查数据库
        verify_checkpoint_database(
            engine
        )

        logger.info(
            "Checkpointer MySQL 连接池初始化成功"
        )

        # 将数据库引擎交给调用方
        yield engine

    finally:

        # 释放连接池中的空闲连接
        engine.dispose()

        logger.info(
            "Checkpointer MySQL 连接池已释放"
        )

# 5. 创建基于连接池的 MySQL Checkpointer
def create_pooled_checkpointer(
    engine: Engine,
) -> PyMySQLSaver:
    """
    创建使用 SQLAlchemy 连接池的 MySQL Checkpointer。

    通过连接工厂函数按需获取数据库连接，
    避免 Checkpointer 长期独占单个数据库连接。
    """

    # 5.1 定义数据库连接工厂
    def connection_factory() -> PoolProxiedConnection:
        """
        每次调用时从连接池借用一个数据库连接。

        连接使用结束后，
        由 Checkpointer 的连接管理逻辑归还连接。
        """

        return engine.raw_connection()

    # 5.2 将连接工厂注入 Checkpointer
    checkpointer = PyMySQLSaver(
        connection_factory
    )

    logger.info(
        "基于 MySQL 连接池的 Checkpointer 创建成功"
    )

    return checkpointer


# Checkpoint 持久化共享资源
@dataclass(frozen=True)
class CheckpointResources:
    """
    应用级 Checkpointer 持久化资源。
    """

    # SQLAlchemy 数据库引擎
    engine: Engine

    # LangGraph MySQL Checkpointer
    checkpointer: PyMySQLSaver

# 6. 统一管理持久化生命周期
@contextmanager
def open_persistent_checkpointer(
) -> Iterator[CheckpointResources]:
    """
    创建并管理共享数据库引擎及 Checkpointer。
    """

    with open_checkpoint_engine() as engine:

        # 创建基于连接池的 Checkpointer
        checkpointer = create_pooled_checkpointer(
            engine
        )

        # 组装应用级共享资源
        resources = CheckpointResources(
            engine=engine,

            checkpointer=checkpointer,
        )

        try:

            logger.info(
                "Checkpointer 持久化资源已就绪"
            )

            yield resources

        finally:

            logger.info(
                "Checkpointer 持久化资源生命周期结束"
            )
