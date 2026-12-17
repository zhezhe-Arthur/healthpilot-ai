from getpass import getpass

import pymysql

from pymysql.cursors import DictCursor

from langgraph.checkpoint.mysql.pymysql import (
    PyMySQLSaver,
)

from app.config import settings

# 1. Checkpointer 所需的数据表
EXPECTED_TABLES = {
    "checkpoint_migrations",
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
}

# 2. 初始化 Checkpointer 数据库
def init_checkpoint_database() -> None:
    """
    初始化 LangGraph Checkpointer 数据表。

    使用独立的数据库迁移账号执行，
    不使用 Agent 日常运行账号。
    """

    database = settings.checkpoint_mysql_database

    # 防止误操作其他业务数据库
    if database != "healthpilot_agent":
        raise RuntimeError(
            "目标数据库名称不正确，停止初始化"
        )

    print("开始初始化 Checkpointer 数据库")

    print(
        f"数据库地址："
        f"{settings.checkpoint_mysql_host}"
    )

    print(f"目标数据库：{database}")

    # 临时输入迁移账号密码
    password = getpass(
        "请输入数据库迁移账号密码："
    )

    if not password:
        raise ValueError(
            "数据库密码不能为空"
        )

    # 3. 创建数据库连接
    connection = pymysql.connect(
        host=settings.checkpoint_mysql_host,

        port=settings.checkpoint_mysql_port,

        user="healthpilot_agent_migrator",

        password=password,

        database=database,

        charset="utf8mb4",

        autocommit=True,

        cursorclass=DictCursor,

        connect_timeout=(
            settings.checkpoint_mysql_connect_timeout
        ),

        read_timeout=60,

        write_timeout=60,
    )

    try:

        # 4. 创建 MySQL Checkpointer
        checkpointer = PyMySQLSaver(
            connection
        )

        # 5. 执行数据库初始化及版本迁移
        checkpointer.setup()

        print("Checkpointer 数据库迁移执行完成")

        # 6. 检查数据表
        with connection.cursor() as cursor:

            cursor.execute(
                """
                SELECT TABLE_NAME AS table_name
                FROM information_schema.TABLES
                WHERE TABLE_SCHEMA = %s
                """,
                (database,),
            )

            rows = cursor.fetchall()

            existing_tables = {
                row["table_name"]
                for row in rows
            }

            missing_tables = (
                EXPECTED_TABLES - existing_tables
            )

            if missing_tables:

                raise RuntimeError(
                    f"缺少必要数据表：{missing_tables}"
                )

            print("已创建以下数据表：")

            for table in sorted(EXPECTED_TABLES):

                print(f"  - {table}")

            # 7. 检查数据库迁移版本
            cursor.execute(
                """
                SELECT v
                FROM checkpoint_migrations
                ORDER BY v
                """
            )

            versions = [
                row["v"]
                for row in cursor.fetchall()
            ]

            expected_versions = list(
                range(len(checkpointer.MIGRATIONS))
            )

            if versions != expected_versions:

                raise RuntimeError(
                    "Checkpointer 数据库迁移版本不完整"
                )

            print(
                f"当前迁移版本：{versions[-1]}"
            )

        print("Checkpointer 数据库初始化成功")

    finally:

        # 8. 释放数据库连接
        if connection.open:

            connection.close()


# 9. 脚本执行入口
if __name__ == "__main__":

    try:

        init_checkpoint_database()

    except pymysql.MySQLError as exc:

        print(
            "数据库初始化失败，"
            f"异常类型：{type(exc).__name__}，"
            f"错误代码：{exc.args[0]}"
        )

        raise SystemExit(1) from None