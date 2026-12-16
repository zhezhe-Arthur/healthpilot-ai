
package com.healthpilot.server.agent;

import com.healthpilot.server.agent.controller.AgentController;
import com.healthpilot.server.agent.service.AgentService;
import com.healthpilot.server.agent.dto.ChatRequest;
import com.healthpilot.server.agent.dto.ChatResponse;
import com.healthpilot.server.agent.exception.AgentClientException;

import com.healthpilot.server.auth.security.AuthenticatedUser;
import com.healthpilot.server.common.exception.GlobalExceptionHandler;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

import org.springframework.http.MediaType;

import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.method.annotation.AuthenticationPrincipalArgumentResolver;

import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.util.List;

import static org.mockito.Mockito.*;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

class AgentControllerTest {

    private static final String SESSION_ID =
            "22222222-2222-4222-8222-222222222222";

    private MockMvc mockMvc;

    private AgentService agentService;

    private static final String URL =
            "/api/v1/agent/chat";

    private static final String THREAD_ID =
            "550e8400-e29b-41d4-a716-446655440000";

    @BeforeEach
    void setUp() {

        agentService = mock(
                AgentService.class
        );

        AgentController controller =
                new AgentController(agentService);

        // 构造已认证用户
        AuthenticatedUser user =
                new AuthenticatedUser(
                        10086L,
                        "test@example.com",
                        SESSION_ID
                );

        // 注入Spring Security认证上下文
        SecurityContextHolder.getContext()
                .setAuthentication(
                        new UsernamePasswordAuthenticationToken(
                                user,
                                null,
                                List.of()
                        )
                );

        // 独立Controller测试
        mockMvc = MockMvcBuilders

                .standaloneSetup(controller)

                // 注册认证参数解析器
                .setCustomArgumentResolvers(
                        new AuthenticationPrincipalArgumentResolver()
                )

                // 注册全局异常处理器
                .setControllerAdvice(
                        new GlobalExceptionHandler()
                )

                .build();
    }

    @AfterEach
    void tearDown() {

        SecurityContextHolder.clearContext();
    }

    // 1. 正常请求
    @Test
    void shouldChatSuccessfully()
            throws Exception {

        when(agentService.chat(
                eq(10086L),
                eq(SESSION_ID),
                any(ChatRequest.class)
        )).thenReturn(

                new ChatResponse(
                        "READY",
                        THREAD_ID,
                        "HEALTH_CHAT",
                        "您好",
                        List.of(),
                        List.of(),
                        null
                )
        );

        mockMvc.perform(

                        post(URL)
                                .contentType(
                                        MediaType.APPLICATION_JSON
                                )
                                .content("""
                                {
                                    "message": "你好",
                                    "threadId": null
                                }
                                """)
                )

                .andExpect(status().isOk())

                .andExpect(jsonPath("$.code").value(0))

                .andExpect(
                        jsonPath("$.data.status")
                                .value("READY")
                )

                .andExpect(
                        jsonPath("$.data.threadId")
                                .value(THREAD_ID)
                );

        // 确认使用认证上下文中的用户ID和登录会话ID
        verify(agentService).chat(
                eq(10086L),
                eq(SESSION_ID),
                any(ChatRequest.class)
        );
    }

    // 2. 拒绝空白消息
    @Test
    void shouldRejectBlankMessage()
            throws Exception {

        mockMvc.perform(

                        post(URL)
                                .contentType(
                                        MediaType.APPLICATION_JSON
                                )
                                .content("""
                                {"message":"   "}
                                """)
                )

                .andExpect(status().isBadRequest())

                .andExpect(jsonPath("$.code").value(400));

        verifyNoInteractions(agentService);
    }

    // 3. 拒绝非法会话ID
    @Test
    void shouldRejectInvalidThreadId()
            throws Exception {

        mockMvc.perform(

                        post(URL)
                                .contentType(
                                        MediaType.APPLICATION_JSON
                                )
                                .content("""
                                {
                                    "message":"你好",
                                    "threadId":"invalid-thread"
                                }
                                """)
                )

                .andExpect(status().isBadRequest());

        verifyNoInteractions(agentService);
    }

    // 4. 内部认证失败不能返回前端401
    @Test
    void shouldConvertAgent401To502()
            throws Exception {

        when(agentService.chat(
                anyLong(),
                eq(SESSION_ID),
                any(ChatRequest.class)
        )).thenThrow(

                new AgentClientException(
                        401,
                        "AGENT_AUTH_FAILED",
                        "认证失败",
                        null,
                        null
                )
        );

        mockMvc.perform(

                        post(URL)
                                .contentType(
                                        MediaType.APPLICATION_JSON
                                )
                                .content("""
                                {"message":"你好"}
                                """)
                )

                .andExpect(status().isBadGateway())

                .andExpect(jsonPath("$.code").value(502));
    }

    // 5. 会话权限不足
    @Test
    void shouldHandleForbidden()
            throws Exception {

        when(agentService.chat(
                anyLong(),
                eq(SESSION_ID),
                any(ChatRequest.class)
        )).thenThrow(

                new AgentClientException(
                        403,
                        "AGENT_ACCESS_DENIED",
                        "无权访问",
                        null,
                        null
                )
        );

        mockMvc.perform(

                        post(URL)
                                .contentType(
                                        MediaType.APPLICATION_JSON
                                )
                                .content("""
                                {"message":"你好"}
                                """)
                )

                .andExpect(status().isForbidden())

                .andExpect(jsonPath("$.code").value(403));
    }

    // 6. 限流与Retry-After响应
    @Test
    void shouldHandleRateLimit()
            throws Exception {

        when(agentService.chat(
                anyLong(),
                eq(SESSION_ID),
                any(ChatRequest.class)
        )).thenThrow(

                new AgentClientException(
                        429,
                        "AGENT_RATE_LIMITED",
                        "请求过于频繁",
                        "15",
                        null
                )
        );

        mockMvc.perform(

                        post(URL)
                                .contentType(
                                        MediaType.APPLICATION_JSON
                                )
                                .content("""
                                {"message":"你好"}
                                """)
                )

                .andExpect(status().isTooManyRequests())

                .andExpect(
                        header().string("Retry-After", "15")
                )

                .andExpect(jsonPath("$.code").value(429));
    }

    // 7. Agent服务不可用
    @Test
    void shouldHandleUnavailable()
            throws Exception {

        when(agentService.chat(
                anyLong(),
                eq(SESSION_ID),
                any(ChatRequest.class)
        )).thenThrow(

                new AgentClientException(
                        503,
                        "AGENT_UNAVAILABLE",
                        "服务不可用",
                        null,
                        null
                )
        );

        mockMvc.perform(

                        post(URL)
                                .contentType(
                                        MediaType.APPLICATION_JSON
                                )
                                .content("""
                                {"message":"你好"}
                                """)
                )

                .andExpect(status().isServiceUnavailable())

                .andExpect(jsonPath("$.code").value(503));
    }
}
