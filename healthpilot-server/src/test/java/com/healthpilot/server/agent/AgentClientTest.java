
package com.healthpilot.server.agent;

import com.healthpilot.server.agent.client.AgentClient;
import com.healthpilot.server.agent.dto.AgentChatResponse;
import com.healthpilot.server.agent.exception.AgentClientException;

import com.healthpilot.server.auth.security.service.ServiceJwtIssuer;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;

import org.springframework.test.web.client.MockRestServiceServer;

import org.springframework.web.client.RestClient;

import static org.junit.jupiter.api.Assertions.*;

import static org.mockito.Mockito.*;

import static org.springframework.test.web.client.match.MockRestRequestMatchers.*;

import static org.springframework.test.web.client.response.MockRestResponseCreators.*;

class AgentClientTest {

    private MockRestServiceServer server;

    private ServiceJwtIssuer jwtIssuer;

    private AgentClient agentClient;

    private static final String CHAT_URL =
            "http://127.0.0.1:8000/api/v1/agent/chat";

    private static final String RESPONSE_JSON = """
            {
                "status": "READY",
                "thread_id": "11111111-1111-4111-8111-111111111111",
                "intent": "HEALTH_CHAT",
                "data": "你好",
                "messages": [],
                "memory_candidates": [],
                "adjustment_target": null
            }
            """;

    // ======================================
    // 公共测试环境
    // ======================================

    @BeforeEach
    void setUp() {

        RestClient.Builder builder =
                RestClient.builder()
                        .baseUrl(
                                "http://127.0.0.1:8000"
                        );

        // 将HTTP请求拦截到Mock服务器
        server = MockRestServiceServer
                .bindTo(builder)
                .build();

        // 模拟JWT签发器
        jwtIssuer = mock(
                ServiceJwtIssuer.class
        );

        when(jwtIssuer.issue(10086L))
                .thenReturn("test-service-token");

        agentClient = new AgentClient(
                builder.build(),
                jwtIssuer
        );
    }


    // ======================================
    // 1. 正常请求及响应
    // ======================================

    @Test
    void shouldCallAgentSuccessfully() {

        server.expect(
                        requestTo(CHAT_URL)
                )

                .andExpect(
                        method(HttpMethod.POST)
                )

                .andExpect(
                        header(
                                HttpHeaders.AUTHORIZATION,
                                "Bearer test-service-token"
                        )
                )

                .andExpect(
                        content().json("""
                                {
                                    "message": "你好",
                                    "thread_id": null
                                }
                                """)
                )

                .andRespond(
                        withSuccess(
                                RESPONSE_JSON,
                                MediaType.APPLICATION_JSON
                        )
                );

        AgentChatResponse response =
                agentClient.chat(
                        10086L,
                        "你好",
                        null
                );

        assertEquals(
                "READY",
                response.status()
        );

        assertEquals(
                "11111111-1111-4111-8111-111111111111",
                response.thread_id()
        );

        assertEquals(
                "你好",
                response.data()
        );

        server.verify();

        verify(jwtIssuer).issue(10086L);
    }


    // ======================================
    // 2. 每次请求独立签发JWT
    // ======================================

    @Test
    void shouldIssueNewTokenForEveryRequest() {

        when(jwtIssuer.issue(10086L))
                .thenReturn(
                        "token-a",
                        "token-b"
                );

        server.expect(requestTo(CHAT_URL))

                .andExpect(
                        header(
                                HttpHeaders.AUTHORIZATION,
                                "Bearer token-a"
                        )
                )

                .andRespond(
                        withSuccess(
                                RESPONSE_JSON,
                                MediaType.APPLICATION_JSON
                        )
                );

        server.expect(requestTo(CHAT_URL))

                .andExpect(
                        header(
                                HttpHeaders.AUTHORIZATION,
                                "Bearer token-b"
                        )
                )

                .andRespond(
                        withSuccess(
                                RESPONSE_JSON,
                                MediaType.APPLICATION_JSON
                        )
                );

        agentClient.chat(
                10086L,
                "第一条消息",
                null
        );

        agentClient.chat(
                10086L,
                "第二条消息",
                "11111111-1111-4111-8111-111111111111"
        );

        verify(
                jwtIssuer,
                times(2)
        ).issue(10086L);

        server.verify();
    }


    // ======================================
    // 3. Python认证失败
    // ======================================

    @Test
    void shouldHandleUnauthorized() {

        server.expect(requestTo(CHAT_URL))

                .andRespond(
                        withStatus(
                                HttpStatus.UNAUTHORIZED
                        )
                );

        AgentClientException exception =
                assertThrows(
                        AgentClientException.class,

                        () -> agentClient.chat(
                                10086L,
                                "你好",
                                null
                        )
                );

        assertEquals(
                401,
                exception.getUpstreamStatus()
        );

        assertEquals(
                "AGENT_AUTH_FAILED",
                exception.getCode()
        );

        server.verify();
    }


    // ======================================
    // 4. Python拒绝会话访问
    // ======================================

    @Test
    void shouldHandleForbidden() {

        server.expect(requestTo(CHAT_URL))

                .andRespond(
                        withStatus(
                                HttpStatus.FORBIDDEN
                        )
                );

        AgentClientException exception =
                assertThrows(
                        AgentClientException.class,

                        () -> agentClient.chat(
                                10086L,
                                "你好",
                                "other-thread"
                        )
                );

        assertEquals(
                "AGENT_ACCESS_DENIED",
                exception.getCode()
        );

        server.verify();
    }


    // ======================================
    // 5. Python请求限流
    // ======================================

    @Test
    void shouldHandleRateLimit() {

        server.expect(requestTo(CHAT_URL))

                .andRespond(
                        withStatus(
                                HttpStatus.TOO_MANY_REQUESTS
                        )
                                .header(
                                        "Retry-After",
                                        "15"
                                )
                );

        AgentClientException exception =
                assertThrows(
                        AgentClientException.class,

                        () -> agentClient.chat(
                                10086L,
                                "你好",
                                null
                        )
                );

        assertEquals(
                429,
                exception.getUpstreamStatus()
        );

        assertEquals(
                "AGENT_RATE_LIMITED",
                exception.getCode()
        );

        assertEquals(
                "15",
                exception.getRetryAfter()
        );

        server.verify();
    }


    // ======================================
    // 6. Python服务不可用
    // ======================================

    @Test
    void shouldHandleUnavailable() {

        server.expect(requestTo(CHAT_URL))

                .andRespond(
                        withStatus(
                                HttpStatus.SERVICE_UNAVAILABLE
                        )
                );

        AgentClientException exception =
                assertThrows(
                        AgentClientException.class,

                        () -> agentClient.chat(
                                10086L,
                                "你好",
                                null
                        )
                );

        assertEquals(
                "AGENT_UNAVAILABLE",
                exception.getCode()
        );

        server.verify();
    }


    // ======================================
    // 7. 拒绝非法输入
    // ======================================

    @Test
    void shouldRejectInvalidInput() {

        assertThrows(
                IllegalArgumentException.class,

                () -> agentClient.chat(
                        0L,
                        "你好",
                        null
                )
        );

        assertThrows(
                IllegalArgumentException.class,

                () -> agentClient.chat(
                        10086L,
                        "",
                        null
                )
        );

        // 参数校验失败不应该签发JWT
        verifyNoInteractions(jwtIssuer);
    }


    // ======================================
    // 8. 拒绝无效响应结构
    // ======================================

    @Test
    void shouldRejectInvalidResponse() {

        server.expect(requestTo(CHAT_URL))

                .andRespond(
                        withSuccess(
                                "{}",
                                MediaType.APPLICATION_JSON
                        )
                );

        AgentClientException exception =
                assertThrows(
                        AgentClientException.class,

                        () -> agentClient.chat(
                                10086L,
                                "你好",
                                null
                        )
                );

        assertEquals(
                "AGENT_INVALID_RESPONSE",
                exception.getCode()
        );

        server.verify();
    }


    // ======================================
    // 9. 拒绝非预期会话ID
    // ======================================

    @Test
    void shouldRejectUnexpectedThreadId() {

        server.expect(requestTo(CHAT_URL))

                .andRespond(
                        withSuccess(
                                RESPONSE_JSON,
                                MediaType.APPLICATION_JSON
                        )
                );

        AgentClientException exception =
                assertThrows(
                        AgentClientException.class,

                        () -> agentClient.chat(
                                10086L,
                                "你好",
                                "expected-thread"
                        )
                );

        assertEquals(
                "AGENT_THREAD_MISMATCH",
                exception.getCode()
        );

        server.verify();
    }
}
