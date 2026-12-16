package com.healthpilot.server.auth;

import com.healthpilot.server.auth.security.service.DelegationJwtService;
import com.healthpilot.server.auth.security.service.ServiceJwtVerifier;

import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.Jwts;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.MessageDigest;

import java.time.Instant;

import java.util.Base64;
import java.util.Date;
import java.util.HexFormat;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.*;

class DelegationJwtServiceTest {

    private static final String SESSION_ID =
            "22222222-2222-4222-8222-222222222222";

    @TempDir
    Path tempDir;

    private KeyPair keyPair;

    private DelegationJwtService service;

    @BeforeEach
    void setUp() throws Exception {

        // 1. 生成独立测试密钥
        KeyPairGenerator generator =
                KeyPairGenerator.getInstance("RSA");

        generator.initialize(2048);

        keyPair = generator.generateKeyPair();

        // 2. 构造密钥文件
        Path privatePath =
                tempDir.resolve("private.pem");

        Path publicPath =
                tempDir.resolve("public.pem");

        Files.writeString(
                privatePath,
                toPem(
                        "PRIVATE KEY",
                        keyPair.getPrivate().getEncoded()
                )
        );

        Files.writeString(
                publicPath,
                toPem(
                        "PUBLIC KEY",
                        keyPair.getPublic().getEncoded()
                )
        );

        // 3. 初始化委托授权服务
        service = new DelegationJwtService(
                privatePath.toString(),
                publicPath.toString(),
                "healthpilot-java",
                "healthpilot-java-delegation",
                "healthpilot-agent",
                180,
                3
        );
    }

    private String toPem(
            String type,
            byte[] content
    ) {

        return "-----BEGIN " + type + "-----\n"

                + Base64.getMimeEncoder(
                64,
                new byte[]{'\n'}
        ).encodeToString(content)

                + "\n-----END " + type + "-----\n";
    }

    /**
     * 模拟 Python 计算委托JWT摘要。
     */
    private String sha256(String token)
            throws Exception {

        MessageDigest digest =
                MessageDigest.getInstance("SHA-256");

        return HexFormat.of().formatHex(
                digest.digest(
                        token.getBytes(
                                StandardCharsets.US_ASCII
                        )
                )
        );
    }

    /**
     * 构造不同声明的测试JWT。
     */
    private String issueCustomToken(
            String scope,
            String audience,
            String tokenType,
            Instant issuedAt,
            Instant expiration
    ) {

        return Jwts.builder()

                .issuer("healthpilot-java")

                .audience()
                .add(audience)
                .and()

                .subject("10086")

                .claim("sid", SESSION_ID)

                .claim("token_type", tokenType)

                .claim("delegate", "healthpilot-agent")

                .claim("scope", scope)

                .issuedAt(Date.from(issuedAt))

                .expiration(Date.from(expiration))

                .id(UUID.randomUUID().toString())

                .signWith(
                        keyPair.getPrivate(),
                        Jwts.SIG.RS256
                )

                .compact();
    }

    @Test
    void shouldVerifyValidDelegation()
            throws Exception {

        String token = service.issue(10086L, SESSION_ID);

        var context = service.verify(
                token,
                sha256(token)
        );

        assertEquals(10086L, context.userId());
        assertEquals(SESSION_ID, context.sessionId());

        assertEquals(
                "healthpilot-agent",
                context.delegate()
        );

        assertEquals(
                "health-profile:read",
                context.scope()
        );

        assertNotNull(context.jti());
    }

    @Test
    void shouldRejectWrongBinding() {

        String token = service.issue(10086L, SESSION_ID);

        assertThrows(
                JwtException.class,

                () -> service.verify(
                        token,
                        "a".repeat(64)
                )
        );
    }

    @Test
    void shouldRejectAnotherUserDelegation()
            throws Exception {

        String firstToken = service.issue(10086L, SESSION_ID);

        String secondToken = service.issue(10087L, SESSION_ID);

        String firstHash = sha256(firstToken);

        assertThrows(
                JwtException.class,

                () -> service.verify(
                        secondToken,
                        firstHash
                )
        );
    }

    @Test
    void shouldRejectUnauthorizedScope()
            throws Exception {

        Instant now = Instant.now();

        String token = issueCustomToken(
                "health-plan:write",
                "healthpilot-java-delegation",
                "delegation",
                now,
                now.plusSeconds(180)
        );

        String hash = sha256(token);

        assertThrows(
                JwtException.class,
                () -> service.verify(token, hash)
        );
    }

    @Test
    void shouldRejectWrongAudience()
            throws Exception {

        Instant now = Instant.now();

        String token = issueCustomToken(
                "health-profile:read",
                "healthpilot-agent",
                "delegation",
                now,
                now.plusSeconds(180)
        );

        String hash = sha256(token);

        assertThrows(
                JwtException.class,
                () -> service.verify(token, hash)
        );
    }

    @Test
    void shouldRejectWrongTokenType()
            throws Exception {

        Instant now = Instant.now();

        String token = issueCustomToken(
                "health-profile:read",
                "healthpilot-java-delegation",
                "service",
                now,
                now.plusSeconds(180)
        );

        String hash = sha256(token);

        assertThrows(
                JwtException.class,
                () -> service.verify(token, hash)
        );
    }

    @Test
    void shouldRejectExpiredDelegation()
            throws Exception {

        Instant now = Instant.now();

        String token = issueCustomToken(
                "health-profile:read",
                "healthpilot-java-delegation",
                "delegation",
                now.minusSeconds(200),
                now.minusSeconds(20)
        );

        String hash = sha256(token);

        assertThrows(
                JwtException.class,
                () -> service.verify(token, hash)
        );
    }

    @Test
    void shouldRejectExcessiveTtl()
            throws Exception {

        Instant now = Instant.now();

        String token = issueCustomToken(
                "health-profile:read",
                "healthpilot-java-delegation",
                "delegation",
                now,
                now.plusSeconds(3600)
        );

        String hash = sha256(token);

        assertThrows(
                JwtException.class,
                () -> service.verify(token, hash)
        );
    }

    @Test
    void shouldRejectInvalidUserId() {

        assertThrows(
                IllegalArgumentException.class,
                () -> service.issue(null, SESSION_ID)
        );

        assertThrows(
                IllegalArgumentException.class,
                () -> service.issue(0L, SESSION_ID)
        );

        assertThrows(
                IllegalArgumentException.class,
                () -> service.issue(-1L, SESSION_ID)
        );
    }
}
