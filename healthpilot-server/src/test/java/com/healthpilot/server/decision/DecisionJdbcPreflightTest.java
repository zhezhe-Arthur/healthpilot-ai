package com.healthpilot.server.decision;

import org.junit.jupiter.api.Test;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.ResultSet;
import java.sql.Statement;

import static org.junit.jupiter.api.Assertions.*;

class DecisionJdbcPreflightTest {

    @Test
    void shouldConnectToTestDatabase() throws Exception {

        String username =
                System.getenv("HP_TEST_DB_USER");

        String password =
                System.getenv("HP_TEST_DB_PASSWORD");

        String url =
                "jdbc:mysql://127.0.0.1:3306/healthpilot_test_db";

        System.out.println("==============================");
        System.out.println("JDBC 数据库独立连接检查");
        System.out.println("==============================");

        System.out.println("Database URL: " + url);
        System.out.println("Username: " + username);

        assertNotNull(username, "数据库用户名未传入");
        assertNotNull(password, "数据库密码未传入");
        assertFalse(password.isEmpty(), "数据库密码为空");

        System.out.println("[PASS] JVM 已收到数据库凭证");

        // 检查环境变量是否一致，不输出密码
        assertTrue(
                password.equals(System.getenv("DB_PASSWORD")),
                "DB_PASSWORD 与 HP_TEST_DB_PASSWORD 不一致"
        );

        assertTrue(
                password.equals(System.getenv("TEST_DB_PASSWORD")),
                "TEST_DB_PASSWORD 与 HP_TEST_DB_PASSWORD 不一致"
        );

        System.out.println("[PASS] 数据库密码环境变量一致");

        // 排除 JVM 系统属性覆盖环境变量的情况
        for (String key : new String[]{
                "DB_PASSWORD",
                "TEST_DB_PASSWORD"
        }) {

            String property = System.getProperty(key);

            assertTrue(
                    property == null || password.equals(property),
                    key + " 存在不一致的 JVM 系统属性"
            );
        }

        System.out.println("[PASS] JVM 系统属性检查通过");

        // 绕过 Spring、Flyway、HikariCP，直接连接 MySQL
        try (
                Connection connection =
                        DriverManager.getConnection(
                                url,
                                username,
                                password
                        );

                Statement statement =
                        connection.createStatement();

                ResultSet result =
                        statement.executeQuery(
                                "SELECT DATABASE(), USER(), CURRENT_USER()"
                        )
        ) {

            assertTrue(result.next());

            assertEquals(
                    "healthpilot_test_db",
                    result.getString(1)
            );

            System.out.println("[PASS] MySQL JDBC 连接成功");

            System.out.println(
                    "当前数据库: " + result.getString(1)
            );

            System.out.println(
                    "连接身份: " + result.getString(2)
            );

            System.out.println(
                    "认证身份: " + result.getString(3)
            );
        }

        System.out.println("==============================");
        System.out.println("[PASS] JDBC 独立连接检查通过");
        System.out.println("==============================");
    }
}