package com.healthpilot.server.auth.security.service;

import io.jsonwebtoken.JwtException;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataAccessException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.time.Instant;

/**
 * Python -> Java 服务JWT防重放组件。
 */
@Service
public class RedisReplayProtection {

    private static final Logger logger =
            LoggerFactory.getLogger(
                    RedisReplayProtection.class
            );

    private final StringRedisTemplate redisTemplate;

    private final String keyPrefix;

    private final long leewaySeconds;


    public RedisReplayProtection(

            StringRedisTemplate redisTemplate,

            @Value("${service-replay.key-prefix}")
            String keyPrefix,

            @Value("${inbound-service-jwt.leeway-seconds}")
            long leewaySeconds
    ) {

        if (keyPrefix == null || keyPrefix.isBlank()) {

            throw new IllegalArgumentException(
                    "防重放Key前缀不能为空"
            );
        }

        if (leewaySeconds < 0 || leewaySeconds > 10) {

            throw new IllegalArgumentException(
                    "防重放时间容差不合法"
            );
        }

        this.redisTemplate = redisTemplate;

        this.keyPrefix = keyPrefix;

        this.leewaySeconds = leewaySeconds;
    }


    /**
     * JWT重复使用异常。
     */
    public static class ReplayAttackException
            extends JwtException {

        public ReplayAttackException(String message) {

            super(message);
        }
    }


    /**
     * 防重放服务不可用异常。
     */
    public static class ReplayProtectionUnavailableException
            extends RuntimeException {

        public ReplayProtectionUnavailableException(
                String message
        ) {

            super(message);
        }

        public ReplayProtectionUnavailableException(
                String message,
                Throwable cause
        ) {

            super(message, cause);
        }
    }


    /**
     * 生成防重放Redis Key。
     */
    private String buildReplayKey(
            String serviceName,
            String jti
    ) {

        return keyPrefix

                + ":" + serviceName

                + ":" + jti;
    }


    /**
     * 计算JWT剩余有效期。
     */
    private Duration calculateTtl(
            Instant expiresAt
    ) {

        Instant now = Instant.now();
        if (!now.isBefore(expiresAt)) {
            throw new JwtException("服务JWT已经过期");
        }

        // 容差只延长防重放记录的保存时间，不延长服务访问权限。
        Duration remaining = Duration.between(now, expiresAt.plusSeconds(leewaySeconds));

        // 向上取整，避免防重放记录提前过期
        long ttlSeconds = remaining.getSeconds();

        if (remaining.getNano() > 0) {

            ttlSeconds++;
        }

        return Duration.ofSeconds(ttlSeconds);
    }


    /**
     * 原子消费经过认证的Service JWT。
     *
     * 必须在JWT签名及用户委托授权验证成功后调用。
     */
    public void consume(

            String serviceName,

            String jti,

            Instant expiresAt
    ) {

        // 1. 基础参数校验
        if (serviceName == null
                || serviceName.isBlank()
                || jti == null
                || jti.isBlank()
                || expiresAt == null) {

            throw new JwtException(
                    "防重放认证参数不合法"
            );
        }

        // 2. 生成Redis Key
        String key = buildReplayKey(

                serviceName,

                jti
        );

        // 3. 计算Redis TTL
        Duration ttl = calculateTtl(
                expiresAt
        );

        Boolean result;

        try {

            // 4. Redis原子写入
            result = redisTemplate

                    .opsForValue()

                    .setIfAbsent(
                            key,
                            "1",
                            ttl
                    );

        } catch (DataAccessException ex) {

            logger.error(
                    "服务JWT防重放组件不可用：{}",
                    ex.getClass().getSimpleName()
            );

            throw new ReplayProtectionUnavailableException(
                    "服务认证暂时不可用",
                    ex
            );
        }

        // 5. 首次使用JWT
        if (Boolean.TRUE.equals(result)) {

            return;
        }

        // 6. JWT已经被使用
        if (Boolean.FALSE.equals(result)) {

            logger.warn(
                    "检测到服务JWT重复使用"
            );

            throw new ReplayAttackException(
                    "服务JWT已经被使用"
            );
        }

        // 7. Redis返回非预期结果
        logger.error(
                "服务JWT防重放组件返回异常结果"
        );

        throw new ReplayProtectionUnavailableException(
                "服务认证暂时不可用"
        );
    }
}
