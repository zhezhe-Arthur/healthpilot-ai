package com.healthpilot.server.support;

import org.springframework.boot.test.util.TestPropertyValues;

import org.springframework.context.ApplicationContextInitializer;
import org.springframework.context.ConfigurableApplicationContext;

import java.nio.file.Files;
import java.nio.file.Path;

import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.SecureRandom;

import java.util.Base64;


/**
 * 隔离自动化测试环境。
 *
 * 禁止全量测试读取真实开发RSA密钥或连接业务数据库。
 */
public class IsolatedTestInitializer implements
        ApplicationContextInitializer<ConfigurableApplicationContext> {


    // Java服务测试密钥对
    private static final TestKeyPaths JAVA_KEYS =
            createTestKeys("java");

    // Python服务测试密钥对
    private static final TestKeyPaths PYTHON_KEYS =
            createTestKeys("python");

    /** 与入站测试公钥配对，仅供测试构造签名请求。 */
    public static java.security.PrivateKey pythonTestKey() throws Exception {
        return com.healthpilot.server.auth.security.service.RsaKeyLoader
                .loadPrivateKey(PYTHON_KEYS.privateKey());
    }


    /**
     * 测试密钥文件路径。
     */
    private record TestKeyPaths(
            Path privateKey,
            Path publicKey
    ) {
    }


    /**
     * 创建独立RSA测试密钥。
     */
    private static TestKeyPaths createTestKeys(
            String serviceName
    ) {

        try {

            // 1. 创建RSA密钥生成器
            KeyPairGenerator generator =
                    KeyPairGenerator.getInstance("RSA");

            generator.initialize(2048);

            KeyPair keyPair =
                    generator.generateKeyPair();

            // 2. 创建临时私钥文件
            Path privatePath = Files.createTempFile(
                    "healthpilot-test-" + serviceName + "-private-",
                    ".pem"
            );

            // 3. 创建临时公钥文件
            Path publicPath = Files.createTempFile(
                    "healthpilot-test-" + serviceName + "-public-",
                    ".pem"
            );

            // JVM退出时删除临时文件
            privatePath.toFile().deleteOnExit();

            publicPath.toFile().deleteOnExit();

            // 4. 保存私钥
            Files.writeString(

                    privatePath,

                    "-----BEGIN PRIVATE KEY-----\n"

                            + Base64.getMimeEncoder(
                            64,
                            new byte[]{'\n'}
                    ).encodeToString(
                            keyPair.getPrivate()
                                    .getEncoded()
                    )

                            + "\n-----END PRIVATE KEY-----\n"
            );

            // 5. 保存公钥
            Files.writeString(

                    publicPath,

                    "-----BEGIN PUBLIC KEY-----\n"

                            + Base64.getMimeEncoder(
                            64,
                            new byte[]{'\n'}
                    ).encodeToString(
                            keyPair.getPublic()
                                    .getEncoded()
                    )

                            + "\n-----END PUBLIC KEY-----\n"
            );

            return new TestKeyPaths(
                    privatePath,
                    publicPath
            );

        } catch (Exception e) {

            throw new IllegalStateException(
                    "无法初始化独立测试RSA密钥",
                    e
            );
        }
    }


    /**
     * 覆盖Spring Boot测试配置。
     */
    @Override
    public void initialize(
            ConfigurableApplicationContext context
    ) {

        // 1. 生成独立用户JWT测试密钥
        byte[] secret = new byte[64];

        new SecureRandom().nextBytes(secret);

        String encodedSecret =
                Base64.getEncoder()
                        .encodeToString(secret);

        // 2. 生成独立登录防护测试密钥
        byte[] loginGuardSecret = new byte[64];

        new SecureRandom().nextBytes(
                loginGuardSecret
        );

        String encodedLoginGuardSecret =
                Base64.getEncoder()
                        .encodeToString(loginGuardSecret);

        int testPort = Integer.parseInt(System.getenv().getOrDefault("TEST_DB_PORT", "3306"));
        if (testPort < 1 || testPort > 65535) {
            throw new IllegalArgumentException("TEST_DB_PORT 不合法");
        }
        // 3. 覆盖测试环境配置
        TestPropertyValues.of(

                // 独立测试数据库
                "spring.datasource.url="
                        + "jdbc:mysql://127.0.0.1:" + testPort + "/healthpilot_test_db",

                // 普通 Spring 测试只允许替身。真实 Redis 用例单独创建连接。
                "spring.data.redis.url=redis://127.0.0.1:9/0",
                "service-replay.key-prefix=healthpilot:test:" + java.util.UUID.randomUUID(),

                // Java出站服务JWT私钥
                "service-jwt.private-key-path="
                        + JAVA_KEYS.privateKey(),

                // Java委托授权私钥
                "delegation-jwt.private-key-path="
                        + JAVA_KEYS.privateKey(),

                // Java委托授权公钥
                "delegation-jwt.public-key-path="
                        + JAVA_KEYS.publicKey(),

                // Python入站认证公钥
                "inbound-service-jwt.public-key-path="
                        + PYTHON_KEYS.publicKey(),

                // 用户JWT测试密钥
                "jwt.secret-base64="
                        + encodedSecret,

                // 登录防护测试密钥
                "security.login-guard.key-base64="
                        + encodedLoginGuardSecret,

                // 禁止连接真实Python Agent
                "agent.base-url=http://127.0.0.1:9"

        ).applyTo(context);
    }
}
