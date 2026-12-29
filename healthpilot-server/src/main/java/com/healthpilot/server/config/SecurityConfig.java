package com.healthpilot.server.config;

import com.healthpilot.server.auth.security.JwtAuthenticationFilter;
import com.healthpilot.server.auth.security.JwtService;
import com.healthpilot.server.auth.security.SessionService;

import com.healthpilot.server.auth.security.service.DelegationJwtService;

import com.healthpilot.server.auth.security
        .InternalServiceAuthenticationFilter;

import com.healthpilot.server.auth.security.service
        .InternalServiceAuthenticator;

import com.healthpilot.server.user.repository.UserRepository;

import jakarta.servlet.http.HttpServletResponse;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import org.springframework.core.annotation.Order;

import org.springframework.http.HttpMethod;

import org.springframework.security.config.annotation.web.builders.HttpSecurity;

import org.springframework.security.config.annotation.web.configuration
        .EnableWebSecurity;

import org.springframework.security.config.annotation.web.configurers
        .AbstractHttpConfigurer;

import org.springframework.security.config.http.SessionCreationPolicy;

import org.springframework.security.web.SecurityFilterChain;

import org.springframework.security.web.authentication.logout.LogoutFilter;

import java.io.IOException;


@Configuration
@EnableWebSecurity
public class SecurityConfig {


    /**
     * Python内部服务安全过滤链。
     */
    @Bean
    @Order(1)
    public SecurityFilterChain internalServiceFilterChain(

            HttpSecurity http,

            InternalServiceAuthenticator authenticator

    ) throws Exception {

        // 1. 创建内部服务认证过滤器
        InternalServiceAuthenticationFilter internalFilter =

                new InternalServiceAuthenticationFilter(
                        authenticator
                );

        return http

                // 2. 只处理内部服务接口
                .securityMatcher(
                        "/internal",
                        "/internal/**"
                )

                // 3. 禁用不需要的认证方式
                .csrf(AbstractHttpConfigurer::disable)

                .formLogin(AbstractHttpConfigurer::disable)

                .httpBasic(AbstractHttpConfigurer::disable)

                .logout(AbstractHttpConfigurer::disable)

                .requestCache(AbstractHttpConfigurer::disable)

                // 4. 无状态认证
                .sessionManagement(session ->

                        session.sessionCreationPolicy(
                                SessionCreationPolicy.STATELESS
                        )
                )

                // 5. 内部接口授权规则
                .authorizeHttpRequests(auth -> auth

                        // 查询当前委托用户的健康画像
                        .requestMatchers(

                                HttpMethod.GET,

                                "/internal/api/v1/health-profile"

                        ).hasAuthority(

                                "SCOPE_" + DelegationJwtService.HEALTH_PROFILE_READ
                        )
                        .requestMatchers(HttpMethod.GET, "/internal/api/v1/health-goals")
                        .hasAuthority("SCOPE_" + DelegationJwtService.HEALTH_GOALS_READ)

                        // 查询当前委托用户的所在地
                        .requestMatchers(
                                HttpMethod.GET,
                                "/internal/api/v1/user-location"
                        ).hasAuthority(
                                "SCOPE_"
                                        + DelegationJwtService.USER_LOCATION_READ
                        )

                        // 查询当前委托用户的长期记忆
                        .requestMatchers(

                                HttpMethod.GET,

                                "/internal/api/v1/memories",

                                "/internal/api/v1/memories/by-key"

                        ).hasAuthority(

                                "SCOPE_"
                                        + DelegationJwtService.USER_MEMORIES_READ
                        )

                        // 未明确授权的内部接口全部禁止访问
                        .anyRequest().denyAll()
                )

                // 6. 统一权限异常处理
                .exceptionHandling(exception -> exception

                        .authenticationEntryPoint(

                                (request, response, e) ->

                                        writeError(
                                                response,
                                                401,
                                                "内部服务认证失败"
                                        )
                        )

                        .accessDeniedHandler(

                                (request, response, e) ->

                                        writeError(
                                                response,
                                                403,
                                                "没有内部业务访问权限"
                                        )
                        )
                )

                // 7. 注册内部服务认证过滤器
                .addFilterAfter(

                        internalFilter,

                        LogoutFilter.class
                )

                .build();
    }


    /**
     * 普通用户安全过滤链。
     */
    @Bean
    @Order(2)
    public SecurityFilterChain securityFilterChain(

            HttpSecurity http,

            JwtService jwtService,

            SessionService sessionService,

            UserRepository userRepository

    ) throws Exception {

        JwtAuthenticationFilter jwtFilter =

                new JwtAuthenticationFilter(

                        jwtService,

                        sessionService,

                        userRepository
                );

        return http

                .csrf(AbstractHttpConfigurer::disable)

                .formLogin(AbstractHttpConfigurer::disable)

                .httpBasic(AbstractHttpConfigurer::disable)

                .logout(AbstractHttpConfigurer::disable)

                .sessionManagement(session ->

                        session.sessionCreationPolicy(
                                SessionCreationPolicy.STATELESS
                        )
                )

                .authorizeHttpRequests(auth -> auth

                        // 防御性限制：普通用户链不允许内部接口
                        .requestMatchers(
                                "/internal",
                                "/internal/**"
                        ).denyAll()

                        // 保留原有公开认证入口
                        .requestMatchers(

                                HttpMethod.POST,

                                "/api/v1/auth/register",

                                "/api/v1/auth/login",

                                "/api/v1/auth/refresh"

                        ).permitAll()

                        // 保留健康检查接口
                        .requestMatchers(

                                HttpMethod.GET,

                                "/api/v1/health"

                        ).permitAll()

                        .requestMatchers("/error").permitAll()

                        // 其他普通业务接口要求认证
                        .anyRequest().authenticated()
                )

                .exceptionHandling(exception -> exception

                        .authenticationEntryPoint(

                                (request, response, e) ->

                                        writeError(
                                                response,
                                                401,
                                                "未登录或登录已过期"
                                        )
                        )

                        .accessDeniedHandler(

                                (request, response, e) ->

                                        writeError(
                                                response,
                                                403,
                                                "没有访问权限"
                                        )
                        )
                )

                .addFilterAfter(

                        jwtFilter,

                        LogoutFilter.class
                )

                .build();
    }


    /**
     * 统一安全异常响应。
     */
    private static void writeError(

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
