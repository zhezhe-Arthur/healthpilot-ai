from getpass import getpass

import pymysql


# 1. 数据库连接配置
HOST = "127.0.0.1"
PORT = 3306
USER = "healthpilot_agent"
DATABASE = "healthpilot_agent"


# 2. 持久化模块所需的数据表
REQUIRED_TABLES = {
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
    "checkpoint_migrations",
    "agent_safe_checkpoints",
    "agent_pending_clarifications",
    "agent_thread_ownership",
}


def main() -> int:

    print("=" * 60)
    print("HealthPilot AI 数据库连接与权限检查")
    print("=" * 60)

    print(f"数据库地址：{HOST}:{PORT}")
    print(f"数据库账号：{USER}")
    print(f"目标数据库：{DATABASE}")

    password = getpass("\n请输入数据库运行账号密码：")

    connection = None
    stage = "MySQL 登录"

    try:

        # 3. 建立连接
        # 暂时不指定数据库，单独验证账号密码
        connection = pymysql.connect(
            host=HOST,
            port=PORT,
            user=USER,
            password=password,
            charset="utf8mb4",
            connect_timeout=5,
            read_timeout=5,
            write_timeout=5,
            autocommit=True,
        )

        print("\n[PASS] MySQL 登录成功")

        with connection.cursor() as cursor:

            # 4. 检查实际登录身份
            stage = "登录身份检查"

            cursor.execute(
                "SELECT USER(), CURRENT_USER()"
            )

            login_user, current_user = cursor.fetchone()

            print(f"连接身份：{login_user}")
            print(f"认证身份：{current_user}")

            # 5. 查询当前账号权限
            stage = "数据库权限查询"

            cursor.execute("SHOW GRANTS")

            print("\n当前账号权限：")

            for row in cursor.fetchall():
                print(f"  {row[0]}")

            # 6. 尝试访问目标数据库
            stage = "目标数据库访问"

            cursor.execute("USE `healthpilot_agent`")

            print(f"\n[PASS] 数据库 {DATABASE} 访问成功")

            # 7. 检查当前数据库
            cursor.execute("SELECT DATABASE()")

            print(
                f"当前数据库：{cursor.fetchone()[0]}"
            )

            # 8. 查询全部数据表
            stage = "持久化数据表检查"

            cursor.execute("SHOW TABLES")

            existing_tables = {
                row[0]
                for row in cursor.fetchall()
            }

            print(
                f"\n当前数据表数量：{len(existing_tables)}"
            )

            # 9. 检查必需的数据表
            for table in sorted(REQUIRED_TABLES):

                if table in existing_tables:
                    print(f"[PASS] {table}")
                else:
                    print(f"[FAIL] {table} 不存在")

            missing_tables = (
                REQUIRED_TABLES - existing_tables
            )

            if missing_tables:

                print("\n缺少以下数据表：")

                for table in sorted(missing_tables):
                    print(f"  - {table}")

                return 1

            # 10. 检查数据表读取权限
            stage = "数据表读取权限检查"

            print("\n开始检查数据表读取权限：")

            for table in sorted(REQUIRED_TABLES):

                # 表名来自固定白名单，不接受外部输入
                cursor.execute(
                    f"SELECT 1 FROM `{table}` LIMIT 1"
                )

                cursor.fetchall()

                print(f"[PASS] {table} SELECT 权限")

            # 11. 检查 Checkpoint 迁移版本
            stage = "Checkpoint 迁移版本检查"

            cursor.execute(
                "SELECT MAX(v) FROM checkpoint_migrations"
            )

            version = cursor.fetchone()[0]

            print(f"\nCheckpoint 当前迁移版本：{version}")

            if version is None or version < 21:

                print("[FAIL] Checkpoint 迁移版本低于 21")

                return 1

            print("[PASS] Checkpoint 迁移版本检查通过")

        print("\n" + "=" * 60)
        print("[PASS] 数据库基础检查全部通过")
        print("=" * 60)

        return 0

    except pymysql.MySQLError as exc:

        error_code = (
            exc.args[0]
            if exc.args
            else "UNKNOWN"
        )

        print("\n" + "=" * 60)
        print("[FAIL] 数据库检查失败")
        print(f"失败阶段：{stage}")
        print(f"错误类型：{type(exc).__name__}")
        print(f"错误代码：{error_code}")
        print(f"错误详情：{exc}")

        if error_code == 1044:
            print("原因：当前账号没有目标数据库访问权限。")

        elif error_code == 1045:
            print("原因：账号密码错误或登录身份不匹配。")

        elif error_code == 1142:
            print("原因：当前账号缺少对应的表操作权限。")

        elif error_code == 1049:
            print("原因：目标数据库不存在。")

        elif error_code == 2003:
            print("原因：无法连接 MySQL 服务。")

        print("=" * 60)

        return 1

    finally:

        # 12. 释放数据库连接
        if connection is not None:

            connection.close()

            print("\n数据库连接已关闭")


if __name__ == "__main__":
    raise SystemExit(main())