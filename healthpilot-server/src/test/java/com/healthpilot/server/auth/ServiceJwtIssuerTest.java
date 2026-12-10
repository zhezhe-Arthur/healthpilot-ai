
package com.healthpilot.server.auth;

import com.healthpilot.server.auth.security.service.ServiceJwtIssuer;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.JwtException;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.file.Files;
import java.nio.file.Path;

import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.interfaces.RSAPublicKey;

import java.util.Base64;

import static org.junit.jupiter.api.Assertions.*;

class ServiceJwtIssuerTest {

    @TempDir
    Path tempDir;

    private KeyPair keyPair;

    private Path privateKeyPath;

    private ServiceJwtIssuer issuer;


    // ==========================================
    // 公共测试环境
    // ==========================================

    @BeforeEach
    void setUp() throws Exception {

        // 生成独立测试密钥
        KeyPairGenerator generator =
                KeyPairGenerator.getInstance("RSA");

        generator.initialize(2048);

        keyPair = generator.generateKeyPair();

        // 转换为PKCS#8 PEM格式
        String privatePem =
                "-----BEGIN PRIVATE KEY-----\n"
                        + Base64.getMimeEncoder(
                        64,
                        new byte[]{'\n'}
                ).encodeToString(
                        keyPair.getPrivate().getEncoded()
                )
                        + "\n-----END PRIVATE KEY-----\n";

        privateKeyPath =
                tempDir.resolve("private.pem");

        Files.writeString(
                privateKeyPath,
                privatePem
        );

        issuer = new ServiceJwtIssuer(
                privateKeyPath.toString(),
                "healthpilot-java",
                "healthpilot-agent",
                60
        );
    }


    // ==========================================
    // 公共验签方法
    // ==========================================

    private Claims verify(String token) {

        return Jwts.parser()

                .verifyWith(
                        (RSAPublicKey) keyPair.getPublic()
                )

                .requireIssuer("healthpilot-java")

                .requireAudience("healthpilot-agent")

                .require("token_type", "service")

                .build()

                .parseSignedClaims(token)

                .getPayload();
    }


    // ==========================================
    // 1. 签发JWT并通过公钥验签
    // ==========================================

    @Test
    void shouldIssueAndVerifyToken() {

        String token = issuer.issue(10086L);

        assertNotNull(token);

        assertEquals(
                3,
                token.split("\\.").length
        );

        Claims claims = verify(token);

        assertEquals(
                "10086",
                claims.getSubject()
        );

        assertEquals(
                "healthpilot-java",
                claims.getIssuer()
        );

        assertTrue(
                claims.getAudience()
                        .contains("healthpilot-agent")
        );

        assertEquals(
                "service",
                claims.get("token_type", String.class)
        );
    }


    // ==========================================
    // 2. 验证签名算法为RS256
    // ==========================================

    @Test
    void shouldUseRs256() {

        String token = issuer.issue(10086L);

        var jwt = Jwts.parser()

                .verifyWith(
                        (RSAPublicKey) keyPair.getPublic()
                )

                .build()

                .parseSignedClaims(token);

        assertEquals(
                "RS256",
                jwt.getHeader().getAlgorithm()
        );
    }


    // ==========================================
    // 3. JWT有效期为60秒
    // ==========================================

    @Test
    void shouldHaveCorrectExpiration() {

        Claims claims = verify(
                issuer.issue(10086L)
        );

        long duration =
                claims.getExpiration().getTime()
                        - claims.getIssuedAt().getTime();

        assertEquals(
                60000L,
                duration
        );
    }


    // ==========================================
    // 4. 每个JWT具有独立的jti
    // ==========================================

    @Test
    void shouldGenerateUniqueJti() {

        Claims first = verify(
                issuer.issue(10086L)
        );

        Claims second = verify(
                issuer.issue(10086L)
        );

        assertNotNull(first.getId());

        assertNotNull(second.getId());

        assertNotEquals(
                first.getId(),
                second.getId()
        );
    }


    // ==========================================
    // 5. 使用错误公钥时验签失败
    // ==========================================

    @Test
    void shouldRejectWrongPublicKey()
            throws Exception {

        KeyPairGenerator generator =
                KeyPairGenerator.getInstance("RSA");

        generator.initialize(2048);

        KeyPair wrongKey =
                generator.generateKeyPair();

        String token = issuer.issue(10086L);

        assertThrows(
                JwtException.class,

                () -> Jwts.parser()

                        .verifyWith(
                                (RSAPublicKey) wrongKey.getPublic()
                        )

                        .build()

                        .parseSignedClaims(token)
        );
    }


    // ==========================================
    // 6. 拒绝非法用户ID
    // ==========================================

    @Test
    void shouldRejectInvalidUserId() {

        assertThrows(
                IllegalArgumentException.class,
                () -> issuer.issue(null)
        );

        assertThrows(
                IllegalArgumentException.class,
                () -> issuer.issue(0L)
        );

        assertThrows(
                IllegalArgumentException.class,
                () -> issuer.issue(-1L)
        );
    }


    // ==========================================
    // 7. 私钥不存在时初始化失败
    // ==========================================

    @Test
    void shouldRejectMissingPrivateKey() {

        assertThrows(
                IllegalStateException.class,

                () -> new ServiceJwtIssuer(
                        tempDir.resolve("missing.pem")
                                .toString(),
                        "healthpilot-java",
                        "healthpilot-agent",
                        60
                )
        );
    }


    // ==========================================
    // 8. 拒绝不合法的有效期
    // ==========================================

    @Test
    void shouldRejectInvalidExpiration() {

        assertThrows(
                IllegalArgumentException.class,

                () -> new ServiceJwtIssuer(
                        privateKeyPath.toString(),
                        "healthpilot-java",
                        "healthpilot-agent",
                        0
                )
        );

        assertThrows(
                IllegalArgumentException.class,

                () -> new ServiceJwtIssuer(
                        privateKeyPath.toString(),
                        "healthpilot-java",
                        "healthpilot-agent",
                        61
                )
        );
    }


// ==========================================
// 9. Java 与 Python 跨语言认证实验
// ==========================================

    @Test
    void shouldKeepTestTokenInMemory() {
        String token = issuer.issue(10086L);
        assertEquals("10086", verify(token).getSubject());
        assertEquals(3, token.split("\\.").length);
    }
}
