package com.healthpilot.server.auth.security.service;

import com.healthpilot.server.auth.security.SessionService;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;

import org.springframework.stereotype.Service;

import java.time.Instant;

/**
 * 内部服务统一认证组件。
 */
@Service
public class InternalServiceAuthenticator {

    private final ServiceJwtVerifier serviceJwtVerifier;

    private final DelegationJwtService delegationJwtService;

    private final RedisReplayProtection replayProtection;

    private final SessionService sessionService;


    public InternalServiceAuthenticator(

            ServiceJwtVerifier serviceJwtVerifier,

            DelegationJwtService delegationJwtService,

            RedisReplayProtection replayProtection,

            SessionService sessionService
    ) {

        this.serviceJwtVerifier = serviceJwtVerifier;

        this.delegationJwtService = delegationJwtService;

        this.replayProtection = replayProtection;

        this.sessionService = sessionService;
    }


    /**
     * 经过验证的内部服务认证上下文。
     */
    public record InternalAuthenticationContext(

            String serviceName,

            Long userId,

            String sessionId,

            String scope,

            String serviceJti,

            Instant serviceExpiresAt,

            String delegationJti,

            Instant delegationExpiresAt
    ) {
    }


    /**
     * 完整内部服务认证。
     */
    public InternalAuthenticationContext authenticate(

            String serviceToken,

            String delegationToken
    ) {

        // 1. 验证Python服务JWT
        Claims serviceClaims =
                serviceJwtVerifier.verify(
                        serviceToken
                );

        // 2. 提取可信委托凭证摘要
        String delegationHash =
                serviceClaims.get(
                        "delegation_sha256",
                        String.class
                );

        // 3. 验证用户委托授权
        DelegationJwtService.DelegatedUserContext delegatedUser =
                delegationJwtService.verify(

                        delegationToken,

                        delegationHash
                );

        // 4. 校验服务身份
        String serviceName =
                serviceClaims.getSubject();

        if (!serviceName.equals(
                delegatedUser.delegate()
        )) {

            throw new JwtException(
                    "服务身份与委托授权不匹配"
            );
        }

        // 5. 每次回调都按登录会话和用户核对归属、撤销状态与有效期
        if (!sessionService.isSessionActive(
                delegatedUser.sessionId(),
                delegatedUser.userId()
        )) {
            throw new JwtException("用户登录会话已失效");
        }

        // 6. 获取Service JWT信息
        String serviceJti =
                serviceClaims.getId();

        Instant serviceExpiresAt =
                serviceClaims
                        .getExpiration()
                        .toInstant();

        // 7. Redis原子消费Service JWT
        replayProtection.consume(

                serviceName,

                serviceJti,

                serviceExpiresAt
        );

        // 8. 数据库和 Redis 等待期间凭证可能过期，最终检查不再加时钟容差
        Instant now = Instant.now();
        if (!now.isBefore(serviceExpiresAt)
                || !now.isBefore(delegatedUser.expiresAt())) {
            throw new JwtException("内部服务认证凭证已过期");
        }

        // 9. 构建可信认证上下文
        return new InternalAuthenticationContext(

                serviceName,

                delegatedUser.userId(),

                delegatedUser.sessionId(),

                delegatedUser.scope(),

                serviceJti,

                serviceExpiresAt,

                delegatedUser.jti(),

                delegatedUser.expiresAt()
        );
    }
}
