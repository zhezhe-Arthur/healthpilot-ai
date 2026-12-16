package com.healthpilot.server.config;

import com.healthpilot.server.auth.security.service.DelegationJwtService;
import com.healthpilot.server.auth.security.service.ServiceJwtVerifier;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class ServiceAuthConfig {

    /**
     * 用户委托授权服务。
     */
    @Bean
    public DelegationJwtService delegationJwtService(

            @Value("${delegation-jwt.private-key-path}")
            String privateKeyPath,

            @Value("${delegation-jwt.public-key-path}")
            String publicKeyPath,

            @Value("${delegation-jwt.issuer}")
            String issuer,

            @Value("${delegation-jwt.audience}")
            String audience,

            @Value("${delegation-jwt.delegate}")
            String delegate,

            @Value("${delegation-jwt.expiration-seconds}")
            long expirationSeconds,

            @Value("${delegation-jwt.leeway-seconds}")
            long leewaySeconds
    ) {

        return new DelegationJwtService(
                privateKeyPath,
                publicKeyPath,
                issuer,
                audience,
                delegate,
                expirationSeconds,
                leewaySeconds
        );
    }


    /**
     * Python -> Java 入站服务JWT验证器。
     */
    @Bean
    public ServiceJwtVerifier serviceJwtVerifier(

            @Value("${inbound-service-jwt.public-key-path}")
            String publicKeyPath,

            @Value("${inbound-service-jwt.issuer}")
            String issuer,

            @Value("${inbound-service-jwt.audience}")
            String audience,

            @Value("${inbound-service-jwt.subject}")
            String subject,

            @Value("${inbound-service-jwt.max-ttl-seconds}")
            long maxTtlSeconds,

            @Value("${inbound-service-jwt.leeway-seconds}")
            long leewaySeconds
    ) {

        return new ServiceJwtVerifier(
                publicKeyPath,
                issuer,
                audience,
                subject,
                maxTtlSeconds,
                leewaySeconds
        );
    }
}