
package com.healthpilot.server.auth.security.service;

import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.JwtBuilder;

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
     * 签发普通服务JWT。
     *
     * 不包含反向业务访问授权。
     */
    public String issue(Long userId) {

        return issueInternal(
                userId,
                null
        );
    }


    /**
     * 签发包含用户委托凭证的服务JWT。
     */
    public String issue(
            Long userId,
            String delegationToken
    ) {

        // 校验委托凭证基本格式
        if (delegationToken == null
                || delegationToken.length() > 8192
                || !delegationToken.matches(
                "[A-Za-z0-9_-]+\\."
                        + "[A-Za-z0-9_-]+\\."
                        + "[A-Za-z0-9_-]+"
        )) {

            throw new IllegalArgumentException(
                    "用户委托凭证格式不合法"
            );
        }

        return issueInternal(
                userId,
                delegationToken
        );
    }
    /**
     * 签发后台调度环境查询专用 JWT。
     */
    public String issueForScheduledEnvironment(
            Long userId
    ) {

        return issueInternal(
                userId,
                null,
                "scheduled_environment"
        );
    }

    private String issueInternal(
            Long userId,
            String delegationToken
    ) {

        return issueInternal(
                userId,
                delegationToken,
                null
        );
    }
    /**
     * 服务JWT统一签发逻辑。
     */
    private String issueInternal(
            Long userId,
            String delegationToken,
            String purpose
    ) {

        // 1. 校验用户身份
        if (userId == null || userId <= 0) {

            throw new IllegalArgumentException(
                    "用户ID不合法"
            );
        }

        // 2. 获取签发时间
        Instant now = Instant.now();

        // 3. 构造JWT
        JwtBuilder builder = Jwts.builder()

                .header()
                .type("JWT")
                .and()

                .subject(userId.toString())

                .issuer(issuer)

                .audience()
                .add(audience)
                .and()

                .claim("token_type", "service")

                .issuedAt(Date.from(now))

                .expiration(
                        Date.from(
                                now.plusSeconds(expirationSeconds)
                        )
                )

                .id(UUID.randomUUID().toString());

        // 4. 添加用户委托凭证
        if (delegationToken != null) {

            builder.claim(
                    "delegation_token",
                    delegationToken
            );
        }
        if (purpose != null) {

            builder.claim(
                    "purpose",
                    purpose
            );
        }

        // 5. 使用Java私钥签名
        return builder

                .signWith(
                        signingKey,
                        Jwts.SIG.RS256
                )

                .compact();
    }

}
