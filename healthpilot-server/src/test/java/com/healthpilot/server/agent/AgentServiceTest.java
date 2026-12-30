
package com.healthpilot.server.agent;

import com.healthpilot.server.agent.client.AgentClient;
import com.healthpilot.server.agent.dto.AgentChatResponse;
import com.healthpilot.server.agent.dto.ChatRequest;
import com.healthpilot.server.agent.dto.ChatResponse;
import com.healthpilot.server.agent.service.AgentService;
import com.healthpilot.server.agent.exception.AgentClientException;
import com.healthpilot.server.agent.repository.AgentFirstTurnRepository;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import com.healthpilot.server.agent.service.ConversationService;
import com.healthpilot.server.agent.service.MessageService;
import com.healthpilot.server.agent.service.AgentHistoryMapper;

class AgentServiceTest {

    private static final String SESSION_ID =
            "22222222-2222-4222-8222-222222222222";

    private AgentClient agentClient;
    private AgentFirstTurnRepository firstTurns;

    private AgentService agentService;

    private static final String THREAD_ID =
            "550e8400-e29b-41d4-a716-446655440000";

    @BeforeEach
    void setUp() {

        agentClient = mock(AgentClient.class);

        firstTurns = mock(AgentFirstTurnRepository.class);
        when(firstTurns.reserve(eq(10086L), anyString())).thenReturn(THREAD_ID);
        agentService = new AgentService(
                agentClient,
                mock(ConversationService.class),
                mock(MessageService.class),
                mock(AgentHistoryMapper.class),
                mock(com.healthpilot.server.agent.service.AgentMemoryApprovalService.class),
                firstTurns
        );
    }

    // 1. 正常业务调用
    @Test
    void shouldChatSuccessfully() {

        when(agentClient.chatFirstTurn(
                10086L,
                SESSION_ID,
                "你好",
                THREAD_ID
        )).thenReturn(

                new AgentChatResponse(
                        "READY",
                        THREAD_ID,
                        "HEALTH_CHAT",
                        "您好",
                        List.of(),
                        List.of(),
                        null
                )
        );

        ChatResponse response =
                agentService.chat(
                        10086L,
                        SESSION_ID,
                        new ChatRequest(" 你好 ", null)
                );

        assertEquals("READY", response.status());

        assertEquals(THREAD_ID, response.threadId());

        assertEquals("您好", response.data());

        verify(agentClient).chatFirstTurn(
                10086L,
                SESSION_ID,
                "你好",
                THREAD_ID
        );
    }

    // 2. 继续已有会话
    @Test
    void shouldContinueExistingThread() {

        when(agentClient.chat(
                10086L,
                SESSION_ID,
                "继续",
                THREAD_ID
        )).thenReturn(

                new AgentChatResponse(
                        "READY",
                        THREAD_ID,
                        "HEALTH_CHAT",
                        "继续回答",
                        List.of(),
                        List.of(),
                        null
                )
        );

        ChatResponse response =
                agentService.chat(
                        10086L,
                        SESSION_ID,
                        new ChatRequest("继续", THREAD_ID)
                );

        assertEquals(THREAD_ID, response.threadId());

        verify(agentClient).chat(
                10086L,
                SESSION_ID,
                "继续",
                THREAD_ID
        );
    }

    // 3. REVIEW状态不得泄露业务数据
    @Test
    void shouldHideReviewData() {

        when(agentClient.chatFirstTurn(
                10086L,
                SESSION_ID,
                "生成计划",
                THREAD_ID
        )).thenReturn(

                new AgentChatResponse(
                        "REVIEW",
                        THREAD_ID,
                        "GENERATE_PLAN",
                        "不应返回的数据",
                        List.of("需要补充健康资料"),
                        List.of(Map.of("test", "value")),
                        Map.of("planId", 1)
                )
        );

        ChatResponse response =
                agentService.chat(
                        10086L,
                        SESSION_ID,
                        new ChatRequest("生成计划", null)
                );

        assertEquals("REVIEW", response.status());

        assertNull(response.data());

        assertTrue(response.memoryCandidates().isEmpty());

        assertNull(response.adjustmentTarget());

        assertEquals(
                List.of("需要补充健康资料"),
                response.messages()
        );
    }

    // 4. REJECT状态不得泄露业务数据
    @Test
    void shouldHideRejectedData() {

        when(agentClient.chatFirstTurn(
                10086L,
                SESSION_ID,
                "测试",
                THREAD_ID
        )).thenReturn(

                new AgentChatResponse(
                        "REJECT",
                        THREAD_ID,
                        null,
                        "不应返回的数据",
                        List.of("安全审查未通过"),
                        List.of(Map.of("test", "value")),
                        Map.of("planId", 1)
                )
        );

        ChatResponse response =
                agentService.chat(
                        10086L,
                        SESSION_ID,
                        new ChatRequest("测试", null)
                );

        assertEquals("REJECT", response.status());

        assertNull(response.data());

        assertTrue(response.memoryCandidates().isEmpty());

        assertNull(response.adjustmentTarget());
    }

    // 5. 远程异常继续向上传递
    @Test
    void shouldPropagateAgentException() {

        AgentClientException failure =
                new AgentClientException(
                        429,
                        "AGENT_RATE_LIMITED",
                        "请求过于频繁",
                        "15",
                        null
                );

        when(agentClient.chatFirstTurn(
                10086L,
                SESSION_ID,
                "你好",
                THREAD_ID
        )).thenThrow(failure);

        AgentClientException exception =
                assertThrows(
                        AgentClientException.class,
                        () -> agentService.chat(
                                10086L,
                                SESSION_ID,
                                new ChatRequest("你好", null)
                        )
                );

        assertSame(failure, exception);
    }
}
