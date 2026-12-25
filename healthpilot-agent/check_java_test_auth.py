import getpass
import os
import subprocess
from pathlib import Path

import pymysql


HOST = "127.0.0.1"
PORT = 3306

TEST_USER = "healthpilot_test_runner"
TEST_DATABASE = "healthpilot_test_db"

SERVER_ROOT = Path(
    r"D:\AI\healthpilot-ai\healthpilot-server"
)

MAVEN = Path(
    r"E:\Program Files (x86)\IntelliJ IDEA 2026.1"
    r"\plugins\maven\lib\maven3\bin\mvn.cmd"
)


def run_maven(test_class, env):

    print(f"\n[TEST] {test_class}")

    command = (
        f"& '{MAVEN}' "
        f"'-Dtest={test_class}' "
        "'-DfailIfNoTests=true' "
        "'-DskipTests=false' "
        "'test'; exit $LASTEXITCODE"
    )

    result = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            command,
        ],
        cwd=SERVER_ROOT,
        env=env,
    )

    return result.returncode == 0


def main():

    print("=" * 60)
    print("HealthPilot Java 测试数据库认证检查")
    print("=" * 60)

    if not MAVEN.is_file():

        print("[FAIL] Maven 不存在")
        return 1

    if not SERVER_ROOT.is_dir():

        print("[FAIL] Java 项目目录不存在")
        return 1


    # 1. 连接 MySQL 管理员账号

    root_password = getpass.getpass(
        "输入 MySQL root 密码: "
    )

    admin = pymysql.connect(
        host=HOST,
        port=PORT,
        user="root",
        password=root_password,
        autocommit=True,
        connect_timeout=5,
    )

    del root_password

    try:

        with admin.cursor() as cursor:

            cursor.execute("""
                SELECT
                    CURRENT_USER(),
                    @@server_uuid,
                    @@port
            """)

            print(
                "[PASS] MySQL 管理员认证成功:",
                cursor.fetchone(),
            )


            # 2. 确认独立测试账号

            cursor.execute("""
                           SELECT Host, account_locked
                           FROM mysql.user
                           WHERE User = %s
                           """, (TEST_USER,))

            accounts = cursor.fetchall()

            print("当前测试账号:", accounts)

            if accounts != (("localhost", "N"),):

                print(
                    "[FAIL] 测试账号 Host 或锁定状态异常"
                )
                return 1


            # 3. 用户明确确认重设测试账号密码

            print("\n仅重新设置独立测试账号密码：")
            print("healthpilot_test_runner@localhost")
            print("不会修改正式数据库账号。")

            if input("输入 RESET 确认: ") != "RESET":

                print("操作已取消")
                return 1


            # 4. 安全输入新的测试密码

            password = getpass.getpass(
                "设置新的测试账号密码: "
            )

            confirm = getpass.getpass(
                "再次输入新密码: "
            )

            if password != confirm:

                print("[FAIL] 两次密码不一致")
                return 1

            if len(password) < 16:

                print("[FAIL] 请使用至少16位强密码")
                return 1

            del confirm


            # 5. 只修改测试账号密码

            cursor.execute("""
                ALTER USER
                'healthpilot_test_runner'@'localhost'
                IDENTIFIED BY %s
            """, (password,))

            print("[PASS] 测试账号密码已更新")

    finally:

        admin.close()


    # 6. 使用同一个变量直接认证

    connection = pymysql.connect(
        host=HOST,
        port=PORT,
        user=TEST_USER,
        password=password,
        connect_timeout=5,
    )

    try:

        print("[PASS] Python MySQL 账号认证成功")

        connection.select_db(TEST_DATABASE)

        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT DATABASE(), CURRENT_USER()
            """)

            database, account = cursor.fetchone()

            assert database == TEST_DATABASE

            print("[PASS] 测试库访问成功")
            print("当前数据库:", database)
            print("认证身份:", account)

    finally:

        connection.close()


    # 7. 将完全相同的密码传给 Maven

    env = os.environ.copy()

    env["DB_USERNAME"] = TEST_USER
    env["DB_PASSWORD"] = password
    env["TEST_DB_PASSWORD"] = password
    env["HP_TEST_DB_USER"] = TEST_USER
    env["HP_TEST_DB_PASSWORD"] = password

    env["DB_URL"] = (
        "jdbc:mysql://127.0.0.1:3306/"
        "healthpilot_test_db"
    )

    # 删除可能存在的额外 Flyway 连接覆盖配置
    for name in (
            "SPRING_FLYWAY_URL",
            "SPRING_FLYWAY_USER",
            "SPRING_FLYWAY_PASSWORD",
    ):
        env.pop(name, None)


    # 8. 先执行单独的 JDBC 测试

    passed = run_maven(
        "DecisionJdbcPreflightTest",
        env,
    )

    if not passed:

        print("[FAIL] Java JDBC 认证检查失败")
        return 1

    print("[PASS] Java JDBC 认证通过")


    # 9. JDBC 成功后运行集中测试

    passed = run_maven(
        "DecisionModuleTest",
        env,
    )

    if not passed:

        print("[FAIL] 决策模块集中测试未通过")
        return 1

    print("=" * 60)
    print("[PASS] Java 决策模块集中测试通过")
    print("=" * 60)

    return 0


if __name__ == "__main__":

    try:

        raise SystemExit(main())

    except pymysql.MySQLError as error:

        print("[FAIL] MySQL 错误代码:", error.args[0])
        raise SystemExit(1)