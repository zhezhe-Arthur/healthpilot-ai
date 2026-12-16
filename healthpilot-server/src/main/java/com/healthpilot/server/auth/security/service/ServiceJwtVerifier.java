package com.healthpilot.server.auth.security.service;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.JwtParser;
import io.jsonwebtoken.Jwts;

import java.nio.file.Path;
import java.security.interfaces.RSAPublicKey;
import java.time.Instant;
import java.util.Date;
import java.util.Set;
import java.util.UUID;

/**
 * Python -> Java 服务 JWT 验证器。
 */
public class ServiceJwtVerifier {

    // JWT 解析及验签对象
    private final JwtParser parser;

    // 最大有效期
    private final long maxTtlSeconds;

    // 允许的时间偏差
    private final long leewaySeconds;

    private final String audience;

    /**
     * 初始化服务 JWT 验证器。
     */
    public ServiceJwtVerifier(
            String publicKeyPath,
            String issuer,
            String audience,
            String subject,
            long maxTtlSeconds,
            long leewaySeconds
    ) {

        // 1. 校验配置
        if (maxTtlSeconds <= 0
                || maxTtlSeconds > 60) {

            throw new IllegalArgumentException(
                    "服务JWT最大有效期必须在1到60秒之间"
            );
        }

        if (leewaySeconds < 0
                || leewaySeconds > 10) {

            throw new IllegalArgumentException(
                    "服务JWT时间容差不合法"
            );
        }

        if (issuer == null || issuer.isBlank()
                || audience == null || audience.isBlank()
                || subject == null || subject.isBlank()) {

            throw new IllegalArgumentException(
                    "服务JWT身份配置不能为空"
            );
        }

        // 2. 加载 RSA 公钥
        RSAPublicKey publicKey;

        try {
            publicKey = RsaKeyLoader.loadPublicKey(
                    Path.of(publicKeyPath)
            );
        } catch (Exception ex) {
            throw new IllegalStateException(
                    "Python服务RSA公钥加载失败",
                    ex
            );
        }

        // 3. 初始化 JWT Parser
        this.parser = Jwts.parser()
                // 配置验签公钥
                .verifyWith(publicKey)
                // 只允许 RS256 签名算法
                .sig()
                .clear()
                .add(Jwts.SIG.RS256)
                .and()

                // 校验签发方
                .requireIssuer(issuer)

                // 校验接收方
                .requireAudience(audience)

                // 校验服务主体
                .requireSubject(subject)

                // 校验令牌类型
                .require("token_type", "service")

                // 允许的时间偏差
                .clockSkewSeconds(leewaySeconds)

                // 创建不可变 Parser
                .build();

        this.audience = audience;

        this.maxTtlSeconds = maxTtlSeconds;

        this.leewaySeconds = leewaySeconds;
    }

    /**
     * 验证服务 JWT。
     *
     * 注意：这里只验证服务身份及令牌声明，
     * 不代表已经获得用户数据访问权限。
     */
    public Claims verify(String token) {

        // 1. 基础格式校验
        if (token == null
                || token.isBlank()
                || token.length() > 8192) {

            throw new JwtException(
                    "服务JWT格式不合法"
            );
        }

        // 2. 验证签名并解析 Payload
        Claims claims = parser
                .parseSignedClaims(token)
                .getPayload();

        // 3. 当前契约只允许一个指定接收方
        if (!Set.of(audience).equals(
                claims.getAudience())) {

            throw new JwtException(
                    "服务JWT接收方不合法"
            );
        }

        // 4. 获取签发时间及过期时间
        Date issuedAt = claims.getIssuedAt();

        Date expiration = claims.getExpiration();

        if (issuedAt == null || expiration == null) {

            throw new JwtException(
                    "服务JWT缺少时间声明"
            );
        }

        // 5. 转换为 Unix 时间戳
        long issuedAtSeconds =
                issuedAt.toInstant().getEpochSecond();

        long expirationSeconds =
                expiration.toInstant().getEpochSecond();

        long now = Instant.now().getEpochSecond();

        // 6. 校验签发时间
        if (issuedAtSeconds > now + leewaySeconds) {

            throw new JwtException(
                    "服务JWT签发时间不合法"
            );
        }

        // 7. 校验令牌有效期长度
        long duration =
                expirationSeconds - issuedAtSeconds;

        if (duration <= 0
                || duration > maxTtlSeconds) {

            throw new JwtException(
                    "服务JWT有效期不合法"
            );
        }

        // 8. 校验 JWT 唯一标识
        validateJti(claims.getId());

        // 9. 校验用户委托凭证摘要格式
        String delegationHash = claims.get(
                "delegation_sha256",
                String.class
        );

        if (delegationHash == null
                || !delegationHash.matches("[0-9a-f]{64}")) {

            throw new JwtException(
                    "用户委托凭证摘要不合法"
            );
        }

        // 10. 返回已验签的声明
        return claims;
    }

    /**
     * 校验标准小写 UUID4。
     */
    private void validateJti(String jti) {

        if (jti == null || jti.length() != 36) {

            throw new JwtException(
                    "服务JWT唯一标识不合法"
            );
        }

        try {

            UUID uuid = UUID.fromString(jti);

            if (!uuid.toString().equals(jti)
                    || uuid.version() != 4
                    || uuid.variant() != 2) {

                throw new JwtException(
                        "服务JWT唯一标识格式不合法"
                );
            }

        } catch (IllegalArgumentException ex) {

            throw new JwtException(
                    "服务JWT唯一标识不合法",
                    ex
            );
        }
    }
}