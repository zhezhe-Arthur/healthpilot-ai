package com.healthpilot.server.auth;

import com.healthpilot.server.auth.security.service.ServiceJwtVerifier;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.Jwts;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.file.Files;
import java.nio.file.Path;

import java.security.KeyPair;
import java.security.KeyPairGenerator;

import java.time.Instant;

import java.util.Base64;
import java.util.Date;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.*;

class ServiceJwtVerifierTest {

    @TempDir
    Path tempDir;

    private KeyPair keyPair;

    private ServiceJwtVerifier verifier;

    @BeforeEach
    void setUp() throws Exception {

        // 1. 生成独立的测试密钥
        KeyPairGenerator generator =
                KeyPairGenerator.getInstance("RSA");

        generator.initialize(2048);

        keyPair = generator.generateKeyPair();

        // 2. 将公钥转换为 PEM
        String publicPem =
                "-----BEGIN PUBLIC KEY-----\n"
                        + Base64.getMimeEncoder(
                        64,
                        new byte[]{'\n'}
                ).encodeToString(
                        keyPair.getPublic().getEncoded()
                )
                        + "\n-----END PUBLIC KEY-----\n";

        Path publicKeyPath =
                tempDir.resolve("public.pem");

        Files.writeString(
                publicKeyPath,
                publicPem
        );

        // 3. 初始化验证器
        verifier = new ServiceJwtVerifier(
                publicKeyPath.toString(),
                "healthpilot-agent",
                "healthpilot-java-internal",
                "healthpilot-agent",
                30,
                3
        );
    }

    /**
     * 模拟 Python 签发服务 JWT。
     */
    private String issueToken(
            String issuer,
            long ttl
    ) {

        Instant now = Instant.now();

        return Jwts.builder()

                .issuer(issuer)

                .audience()
                .add("healthpilot-java-internal")
                .and()

                .subject("healthpilot-agent")

                .claim("token_type", "service")

                .claim(
                        "delegation_sha256",
                        "a".repeat(64)
                )

                .issuedAt(Date.from(now))

                .expiration(
                        Date.from(now.plusSeconds(ttl))
                )

                .id(UUID.randomUUID().toString())

                .signWith(
                        keyPair.getPrivate(),
                        Jwts.SIG.RS256
                )

                .compact();
    }

    @Test
    void shouldVerifyValidToken() {

        String token = issueToken(
                "healthpilot-agent",
                30
        );

        Claims claims = verifier.verify(token);

        assertEquals(
                "healthpilot-agent",
                claims.getSubject()
        );

        assertNotNull(claims.getId());

        assertEquals(
                "service",
                claims.get("token_type", String.class)
        );
    }

    @Test
    void shouldRejectWrongIssuer() {

        String token = issueToken(
                "unknown-service",
                30
        );

        assertThrows(
                JwtException.class,
                () -> verifier.verify(token)
        );
    }

    @Test
    void shouldRejectExcessiveTtl() {

        String token = issueToken(
                "healthpilot-agent",
                300
        );

        assertThrows(
                JwtException.class,
                () -> verifier.verify(token)
        );
    }

    @Test
    void shouldRejectExpiredToken() {

        String token = issueToken(
                "healthpilot-agent",
                -60
        );

        assertThrows(
                JwtException.class,
                () -> verifier.verify(token)
        );
    }

    @Test
    void shouldRejectInvalidToken() {

        assertThrows(
                JwtException.class,
                () -> verifier.verify("invalid-token")
        );
    }
}