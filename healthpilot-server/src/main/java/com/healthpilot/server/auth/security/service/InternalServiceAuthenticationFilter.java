package com.healthpilot.server.auth.security;

import com.healthpilot.server.auth.security.service.InternalServiceAuthenticator;

import com.healthpilot.server.auth.security.service.RedisReplayProtection
        .ReplayProtectionUnavailableException;

import io.jsonwebtoken.JwtException;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.springframework.dao.DataAccessException;
import org.springframework.security.authentication
        .UsernamePasswordAuthenticationToken;

import org.springframework.security.core.authority.SimpleGrantedAuthority;

import org.springframework.security.core.context.SecurityContext;
import org.springframework.security.core.context.SecurityContextHolder;

import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.Enumeration;
import java.util.Arrays;


/**
 * Python -> Java 内部服务认证过滤器。
 */
public class InternalServiceAuthenticationFilter
        extends OncePerRequestFilter {

    private static final String DELEGATION_HEADER =
            "X-User-Delegation";

    private final InternalServiceAuthenticator authenticator;


    public InternalServiceAuthenticationFilter(
            InternalServiceAuthenticator authenticator
    ) {

        this.authenticator = authenticator;
    }


    @Override
    protected void doFilterInternal(

            HttpServletRequest request,

            HttpServletResponse response,

            FilterChain filterChain

    ) throws ServletException, IOException {

        InternalServiceAuthenticator.InternalAuthenticationContext
                authenticationContext;

        try {

            // 1. 提取 Python Service JWT
            String serviceToken =
                    extractServiceToken(request);

            // 2. 提取 Java Delegation JWT
            String delegationToken =
                    extractDelegationToken(request);

            // 3. 执行完整的内部服务认证
            authenticationContext =
                    authenticator.authenticate(
                            serviceToken,
                            delegationToken
                    );

        } catch (ReplayProtectionUnavailableException | DataAccessException ex) {

            // Redis 或 MySQL 不可用，拒绝业务执行
            SecurityContextHolder.clearContext();

            writeError(
                    response,
                    503,
                    "内部服务认证暂时不可用"
            );

            return;

        } catch (JwtException | IllegalArgumentException ex) {

            // 凭证无效、重放或登录会话已失效
            SecurityContextHolder.clearContext();

            writeError(
                    response,
                    401,
                    "内部服务认证失败"
            );

            return;
        }

        // 4. 将Scope转换为Spring Security权限
        var authorities = Arrays.stream(authenticationContext.scope().split(" "))
                .map(scope -> new SimpleGrantedAuthority("SCOPE_" + scope))
                .toList();

        // 5. 创建Spring Security认证对象
        var authentication =
                UsernamePasswordAuthenticationToken.authenticated(

                        authenticationContext,

                        null,

                        authorities
                );

        // 6. 创建独立的安全上下文
        SecurityContext securityContext =
                SecurityContextHolder.createEmptyContext();

        securityContext.setAuthentication(
                authentication
        );

        // 7. 将认证结果放入当前请求的安全上下文
        SecurityContextHolder.setContext(
                securityContext
        );

        // 8. 继续执行后续过滤器
        filterChain.doFilter(
                request,
                response
        );
    }


    /**
     * 提取Authorization中的Service JWT。
     */
    private String extractServiceToken(
            HttpServletRequest request
    ) {

        String header = readSingleHeader(
                request,
                "Authorization"
        );

        if (header.length() <= 7
                || !header.regionMatches(
                true,
                0,
                "Bearer ",
                0,
                7
        )) {

            throw new JwtException(
                    "服务认证方式不合法"
            );
        }

        return validateTokenFormat(
                header.substring(7)
        );
    }


    /**
     * 提取用户委托JWT。
     */
    private String extractDelegationToken(
            HttpServletRequest request
    ) {

        return validateTokenFormat(
                readSingleHeader(
                        request,
                        DELEGATION_HEADER
                )
        );
    }


    /**
     * 读取唯一的认证请求头。
     */
    private String readSingleHeader(

            HttpServletRequest request,

            String headerName
    ) {

        Enumeration<String> headers =
                request.getHeaders(headerName);

        if (headers == null
                || !headers.hasMoreElements()) {

            throw new JwtException(
                    "缺少内部服务认证凭证"
            );
        }

        String value = headers.nextElement();

        if (headers.hasMoreElements()) {

            throw new JwtException(
                    "存在重复的认证请求头"
            );
        }

        return value;
    }


    /**
     * 校验JWT三段式结构。
     */
    private String validateTokenFormat(
            String token
    ) {

        if (token == null
                || token.length() > 8192
                || !token.matches(
                "[A-Za-z0-9_-]+\\."
                        + "[A-Za-z0-9_-]+\\."
                        + "[A-Za-z0-9_-]+"
        )) {

            throw new JwtException(
                    "JWT格式不合法"
            );
        }

        return token;
    }


    /**
     * 输出统一的认证异常响应。
     */
    private void writeError(

            HttpServletResponse response,

            int status,

            String message

    ) throws IOException {

        response.setStatus(status);

        response.setCharacterEncoding("UTF-8");

        response.setContentType("application/json");

        response.getWriter().write(

                "{\"code\":" + status

                        + ",\"message\":\"" + message

                        + "\",\"data\":null}"
        );
    }
}
