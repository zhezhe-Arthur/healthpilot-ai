package com.healthpilot.server.support;

import org.springframework.boot.test.util.TestPropertyValues;
import org.springframework.context.ApplicationContextInitializer;
import org.springframework.context.ConfigurableApplicationContext;

import java.nio.file.Files;
import java.nio.file.Path;
import java.security.KeyPairGenerator;
import java.security.SecureRandom;
import java.util.Base64;

/** 全量测试不得读取开发RSA私钥或连接业务数据库。仅测试classpath注册。 */
public class IsolatedTestInitializer implements ApplicationContextInitializer<ConfigurableApplicationContext> {
    private static final Path PRIVATE_KEY = createTestKey();

    private static Path createTestKey() {
        try {
            var generator = KeyPairGenerator.getInstance("RSA");
            generator.initialize(2048);
            var key = generator.generateKeyPair().getPrivate();
            var path = Files.createTempFile("healthpilot-test-rsa-", ".pem");
            path.toFile().deleteOnExit();
            Files.writeString(path, "-----BEGIN PRIVATE KEY-----\n"
                    + Base64.getMimeEncoder(64, new byte[]{'\n'}).encodeToString(key.getEncoded())
                    + "\n-----END PRIVATE KEY-----\n");
            return path;
        } catch (Exception e) {
            throw new IllegalStateException("Cannot initialize isolated test key", e);
        }
    }

    @Override
    public void initialize(ConfigurableApplicationContext context) {
        byte[] secret = new byte[64];
        new SecureRandom().nextBytes(secret);
        String encoded = Base64.getEncoder().encodeToString(secret);
        TestPropertyValues.of(
                "spring.datasource.url=jdbc:mysql://127.0.0.1:3306/healthpilot_test_db",
                "service-jwt.private-key-path=" + PRIVATE_KEY,
                "jwt.secret-base64=" + encoded,
                "security.login-guard.key-base64=" + encoded,
                "agent.base-url=http://127.0.0.1:9"
        ).applyTo(context);
    }
}
