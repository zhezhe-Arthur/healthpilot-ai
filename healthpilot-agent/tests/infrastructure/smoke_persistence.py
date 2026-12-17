"""Python Checkpoint 持久化独立测试。仅用于本地开发环境。"""

import sys
from getpass import getpass
from uuid import uuid4
from typing import TypedDict
from traceback import extract_tb

from sqlalchemy import create_engine, text, URL, event

from langgraph.checkpoint.mysql.pymysql import PyMySQLSaver
from langgraph.graph import StateGraph, START, END

from app.infrastructure.thread_ownership_repository import (
    ThreadOwnershipRepository,
)


# 1. 数据库配置
HOST = "127.0.0.1"
PORT = 3306
USER = "healthpilot_agent"
DATABASE = "healthpilot_agent"


# 2. Checkpoint 数据表
CHECKPOINT_TABLES = (
    "checkpoint_writes",
    "checkpoint_blobs",
    "checkpoints",
)

REQUIRED_TABLES = {
    *CHECKPOINT_TABLES,
    "checkpoint_migrations",
    "agent_safe_checkpoints",
    "agent_pending_clarifications",
    "agent_thread_ownership",
}


# 3. 测试结果检查
def check(ok, label):

    if not ok:
        raise RuntimeError(label)

    print("[PASS]", label)


# 4. 模拟 Agent 状态
class State(TypedDict, total=False):

    count: int
    tick: int


# 5. 创建数据库连接池
def create_pool(password):

    url = URL.create(
        "mysql+pymysql",
        username=USER,
        password=password,
        host=HOST,
        port=PORT,
        database=DATABASE,
    )

    engine = create_engine(
        url,
        isolation_level="AUTOCOMMIT",
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 5,
            "charset": "utf8mb4",
        },
    )

    # 每次从连接池获取连接时，统一排序规则
    @event.listens_for(engine, "checkout")
    def configure_connection(
        dbapi_connection,
        connection_record,
        connection_proxy,
    ):

        with dbapi_connection.cursor() as cursor:

            cursor.execute(
                "SET NAMES utf8mb4 "
                "COLLATE utf8mb4_unicode_ci"
            )

            cursor.execute(
                "SELECT @@collation_connection"
            )

            collation = cursor.fetchone()[0]

            if collation != "utf8mb4_unicode_ci":

                raise RuntimeError(
                    f"数据库连接排序规则设置失败：{collation}"
                )

    return engine


# 6. 创建模拟 Agent
def create_graph(connection):

    builder = StateGraph(State)

    builder.add_node(
        "step",
        lambda state: {
            "count": state.get("count", 0) + 1
        },
    )

    builder.add_edge(START, "step")

    builder.add_edge("step", END)

    saver = PyMySQLSaver(
        connection.connection.driver_connection
    )

    return builder.compile(
        checkpointer=saver
    )


# 7. 输出数据库字符集诊断信息
def inspect_collation(connection):

    print("\n" + "=" * 60)
    print("数据库字符集与排序规则检查")
    print("=" * 60)

    result = connection.exec_driver_sql(
        """
        SELECT
            @@character_set_client,
            @@character_set_connection,
            @@character_set_results,
            @@collation_connection,
            @@collation_database,
            @@collation_server
        """
    ).mappings().one()

    print("\n连接配置：")

    for key, value in result.items():
        print(f"  {key}: {value}")

    print("\n数据表排序规则：")

    rows = connection.execute(
        text(
            """
            SELECT
                TABLE_NAME,
                TABLE_COLLATION
            FROM information_schema.TABLES
            WHERE TABLE_SCHEMA = :database
            ORDER BY TABLE_NAME
            """
        ),
        {"database": DATABASE},
    )

    for row in rows:
        print(f"  {row[0]}: {row[1]}")

    print("\n字段排序规则：")

    rows = connection.execute(
        text(
            """
            SELECT
                TABLE_NAME,
                COLUMN_NAME,
                CHARACTER_SET_NAME,
                COLLATION_NAME
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = :database
              AND COLLATION_NAME IS NOT NULL
            ORDER BY TABLE_NAME, ORDINAL_POSITION
            """
        ),
        {"database": DATABASE},
    )

    for row in rows:

        print(
            f"  {row[0]}.{row[1]}: "
            f"{row[2]} / {row[3]}"
        )

    print("=" * 60)


# 8. 清理测试数据
def cleanup(engine, thread_id, user_id):

    transactional_engine = engine.execution_options(
        isolation_level="READ COMMITTED"
    )

    with transactional_engine.begin() as connection:

        for table in CHECKPOINT_TABLES:

            connection.execute(
                text(
                    f"""
                    DELETE FROM {table}
                    WHERE thread_id = :thread_id
                    """
                ),
                {"thread_id": thread_id},
            )

        connection.execute(
            text(
                """
                DELETE FROM agent_thread_ownership
                WHERE thread_id = :thread_id
                  AND user_id = :user_id
                """
            ),
            {
                "thread_id": thread_id,
                "user_id": user_id,
            },
        )

    print("[PASS] 清理临时数据")


# 9. 执行持久化测试
def run():

    print("=" * 60)
    print("HealthPilot AI Checkpoint 持久化测试")
    print("=" * 60)

    password = getpass(
        "本地 healthpilot_agent 运行账号密码："
    )

    thread_id = str(uuid4())

    user_id = (
        8_000_000_000_000_000_000
        + uuid4().int % 10**15
    )

    print(f"\n本次临时 thread_id = {thread_id}")
    print(f"本次临时 user_id = {user_id}")

    config = {
        "configurable": {
            "thread_id": thread_id
        }
    }

    owned = False
    failed = False

    engine = create_pool(password)

    stage = "初始化"

    try:

        # 10. 检查数据库结构
        stage = "数据库结构检查"

        print(f"\n[TEST] {stage}")

        with engine.connect() as connection:

            names = set(
                connection.exec_driver_sql(
                    "SHOW TABLES"
                ).scalars()
            )

            missing = REQUIRED_TABLES - names

            if missing:
                print("缺少数据表：", sorted(missing))

            check(
                not missing,
                "7 张表可见",
            )

            version = connection.exec_driver_sql(
                "SELECT MAX(v) FROM checkpoint_migrations"
            ).scalar()

            check(
                version is not None and version >= 21,
                "迁移版本至少为 21",
            )

            # 输出排序规则诊断信息
            inspect_collation(connection)

        # 11. 创建会话归属
        stage = "会话归属创建"

        print(f"\n[TEST] {stage}")

        repository = ThreadOwnershipRepository(engine)

        owned = repository.create(
            thread_id=thread_id,
            user_id=user_id,
        )

        check(
            owned is True,
            "新建会话归属",
        )

        check(
            repository.create(
                thread_id=thread_id,
                user_id=user_id + 1,
            ) is False,
            "重复创建被拒绝",
        )

        # 12. 首轮 Checkpoint 写入
        stage = "首轮 Checkpoint 写入"

        print(f"\n[TEST] {stage}")

        with engine.connect() as connection:

            graph = create_graph(connection)

            result = graph.invoke(
                {"count": 0},
                config,
            )

            print("首轮执行结果：", result)

            check(
                result["count"] == 1,
                "首轮写入",
            )

            snapshot = graph.get_state(config)

            check(
                snapshot.values.get("count") == 1,
                "首轮状态读取",
            )

        # 13. 模拟连接池重建
        stage = "连接池重建"

        print(f"\n[TEST] {stage}")

        engine.dispose()

        engine = create_pool(password)

        repository = ThreadOwnershipRepository(engine)

        check(
            repository.is_owner(
                thread_id=thread_id,
                user_id=user_id,
            ),
            "重连后原用户有权访问",
        )

        # 14. 验证用户隔离
        stage = "用户隔离"

        print(f"\n[TEST] {stage}")

        check(
            not repository.is_owner(
                thread_id=thread_id,
                user_id=user_id + 1,
            ),
            "其他用户无权访问",
        )

        # 15. 恢复历史状态
        stage = "Checkpoint 状态恢复"

        print(f"\n[TEST] {stage}")

        with engine.connect() as connection:

            graph = create_graph(connection)

            snapshot = graph.get_state(config)

            print("恢复后的状态：", snapshot.values)

            check(
                snapshot.values.get("count") == 1,
                "新图恢复首轮状态",
            )

            # 16. 第二轮执行
            stage = "第二轮 Checkpoint 写入"

            print(f"\n[TEST] {stage}")

            result = graph.invoke(
                {"tick": 2},
                config,
            )

            print("第二轮执行结果：", result)

            check(
                result["count"] == 2,
                "第二轮执行",
            )

            check(
                graph.get_state(config).values.get("count") == 2,
                "第二轮状态已保存",
            )

        # 17. 停用会话
        stage = "会话停用"

        print(f"\n[TEST] {stage}")

        repository.deactivate(
            thread_id=thread_id,
            user_id=user_id,
        )

        check(
            not repository.is_owner(
                thread_id=thread_id,
                user_id=user_id,
            ),
            "停用后拒绝访问",
        )

    except Exception as exc:

        failed = True

        print("\n" + "=" * 60)
        print("[FAIL] 持久化测试失败")
        print("=" * 60)

        print(f"失败阶段：{stage}")
        print(f"异常类型：{type(exc).__name__}")

        # 获取 SQLAlchemy 包装前的原始数据库异常
        cause = getattr(exc, "orig", exc)

        print(f"原始异常类型：{type(cause).__name__}")

        if cause.args:

            print(f"错误代码：{cause.args[0]}")

        print(f"完整错误详情：{cause}")

        print("\n测试脚本调用位置：")

        for frame in extract_tb(exc.__traceback__):

            if frame.filename.endswith(
                "smoke_persistence.py"
            ):

                print(
                    f"  第 {frame.lineno} 行："
                    f"{frame.line}"
                )

        print("=" * 60)

    finally:

        # 18. 清理临时测试数据
        print("\n[TEST] 清理测试数据")

        try:

            if owned is True:

                cleanup(
                    engine,
                    thread_id,
                    user_id,
                )

        except Exception as exc:

            failed = True

            print(
                "[FAIL] 清理测试数据失败：",
                getattr(exc, "orig", exc),
            )

        finally:

            engine.dispose()

            print("[PASS] 数据库连接池已释放")

    # 19. 输出最终测试结果
    print("\n" + "=" * 60)

    if failed:

        print("[FAIL] Python/MySQL 持久化测试未通过")

        print("=" * 60)

        return 1

    print("[PASS] Python/MySQL 基础持久化测试全部通过")

    print("=" * 60)

    return 0


if __name__ == "__main__":

    sys.exit(run())