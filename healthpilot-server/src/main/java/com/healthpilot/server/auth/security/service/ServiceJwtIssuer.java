
package com.healthpilot.server.auth.security.service;

import io.jsonwebtoken.Jwts;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.nio.file.Path;
import java.security.interfaces.RSAPrivateKey;
import java.time.Instant;
import java.util.Date;
import java.util.UUID;

/**
 * Java 调用 Python Agent 时的服务JWT签发器。
 */
@Service
public class ServiceJwtIssuer {

    // RSA 签名私钥
    private final RSAPrivateKey signingKey;

    // 签发方
    private final String issuer;

    // 接收方
    private final String audience;

    // 服务令牌有效期
    private final long expirationSeconds;

    /**
     * 初始化服务JWT签发器。
     */
    public ServiceJwtIssuer(
            @Value("${service-jwt.private-key-path}")
            String privateKeyPath,

            @Value("${service-jwt.issuer}")
            String issuer,

            @Value("${service-jwt.audience}")
            String audience,

            @Value("${service-jwt.expiration-seconds}")
            long expirationSeconds
    ) {

        // 校验有效期
        if (expirationSeconds <= 0
                || expirationSeconds > 60) {

            throw new IllegalArgumentException(
                    "服务JWT有效期必须在1到60秒之间"
            );
        }

        if (issuer == null || issuer.isBlank()) {

            throw new IllegalArgumentException(
                    "服务JWT签发方不能为空"
            );
        }

        if (audience == null || audience.isBlank()) {

            throw new IllegalArgumentException(
                    "服务JWT接收方不能为空"
            );
        }

        // 初始化时加载一次私钥
        try {

            this.signingKey =
                    RsaKeyLoader.loadPrivateKey(
                            Path.of(privateKeyPath)
                    );

        } catch (Exception ex) {

            throw new IllegalStateException(
                    "服务JWT私钥加载失败",
                    ex
            );
        }

        this.issuer = issuer;
        this.audience = audience;
        this.expirationSeconds = expirationSeconds;
    }

    /**
     * 根据已经认证的用户ID签发服务JWT。
     */
    public String issue(Long userId) {

        // 校验用户ID
        if (userId == null || userId <= 0) {

            throw new IllegalArgumentException(
                    "用户ID不合法"
            );
        }

        Instant now = Instant.now();

        return Jwts.builder()

                // JWT Header
                .header()
                .type("JWT")
                .and()

                // 用户ID
                .subject(userId.toString())

                // 签发方
                .issuer(issuer)

                // 接收方
                .audience()
                .add(audience)
                .and()

                // 服务令牌类型
                .claim("token_type", "service")

                // 签发时间
                .issuedAt(Date.from(now))

                // 过期时间
                .expiration(
                        Date.from(
                                now.plusSeconds(expirationSeconds)
                        )
                )

                // 令牌唯一标识
                .id(UUID.randomUUID().toString())

                // 使用RSA私钥进行RS256签名
                .signWith(signingKey, Jwts.SIG.RS256)

                // 生成完整JWT
                .compact();
    }
}
