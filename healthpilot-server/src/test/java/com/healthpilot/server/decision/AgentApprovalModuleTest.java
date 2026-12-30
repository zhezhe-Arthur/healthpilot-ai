package com.healthpilot.server.decision;

import com.healthpilot.server.agent.client.AgentClient;
import com.healthpilot.server.agent.dto.AgentApprovalRequest;
import com.healthpilot.server.agent.dto.AgentChatResponse;
import com.healthpilot.server.agent.dto.AgentResumeRequest;
import com.healthpilot.server.agent.dto.AgentResumeResponse;
import com.healthpilot.server.agent.dto.ChatRequest;
import com.healthpilot.server.agent.exception.AgentClientException;
import com.healthpilot.server.agent.service.AgentResumeService;
import com.healthpilot.server.agent.service.AgentService;
import com.healthpilot.server.agent.service.ConversationService;
import com.healthpilot.server.agent.service.MessageService;
import com.healthpilot.server.auth.security.SessionService;
import com.healthpilot.server.auth.security.service.DelegationJwtService;
import com.healthpilot.server.auth.security.service.ServiceJwtIssuer;
import com.healthpilot.server.config.AgentClientConfig;
import com.healthpilot.server.decision.dto.ResolveDecisionRequest;
import com.healthpilot.server.decision.enums.DecisionStatus;
import com.healthpilot.server.decision.enums.DecisionType;
import com.healthpilot.server.decision.service.DecisionService;
import com.healthpilot.server.memory.dto.CreateUserMemoryRequest;
import com.healthpilot.server.memory.dto.UpdateUserMemoryRequest;
import com.healthpilot.server.memory.enums.MemoryCategory;
import com.healthpilot.server.memory.enums.MemorySource;
import com.healthpilot.server.memory.service.MemoryService;
import com.healthpilot.server.user.entity.UserEntity;
import com.healthpilot.server.user.repository.UserRepository;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.web.server.ResponseStatusException;

import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

@SpringBootTest
class AgentApprovalModuleTest {
    @Autowired private JdbcTemplate db;
    @Autowired private UserRepository users;
    @Autowired private AgentService agent;
    @Autowired private AgentResumeService resume;
    @Autowired private ConversationService conversations;
    @Autowired private MessageService messages;
    @Autowired private DecisionService decisions;
    @Autowired private MemoryService memories;
    @Autowired private ServiceJwtIssuer serviceJwtIssuer;
    @Autowired private DelegationJwtService delegationJwtService;
    @Autowired private SessionService sessions;
    @Value("${delegation-jwt.public-key-path}") private String publicKeyPath;
    @MockitoBean private AgentClient python;

    private final List<Long> usersToDelete = new ArrayList<>();
    private final String thread = UUID.randomUUID().toString();
    private final String proposal = UUID.randomUUID().toString();
    private static final String SESSION = "22222222-2222-4222-8222-222222222222";
    private static final String KEY = "sleep.preference";
    private long userId;

    @BeforeEach
    void useTestDatabase() {
        assertEquals("healthpilot_test_db", db.queryForObject("SELECT DATABASE()", String.class));
        userId = createUser();
    }

    @AfterEach
    void cleanUp() {
        for (long id : usersToDelete) {
            db.update("DELETE FROM decision_requests WHERE user_id = ?", id);
            db.update("DELETE FROM users WHERE id = ?", id);
        }
    }

    @ParameterizedTest
    @EnumSource(value = DecisionStatus.class, names = {"APPROVED", "REJECTED", "EXPIRED", "STALE"})
    void resolvesAndPersistsOneFinalMessage(DecisionStatus expected) {
        var desired = pendingMemory("合成偏好");
        var original = expected == DecisionStatus.STALE
                ? memories.createConfirmed(userId, pendingMemory("合成旧值")) : null;
        var pending = submit(new AgentApprovalRequest.MemoryChange(
                desired, original == null ? null : original.id(), original == null ? null : original.version()));
        long id = Long.parseLong(pending.id());
        assertEquals(DecisionStatus.PENDING, pending.status());
        assertEquals(pending.id(), agent.chat(userId, SESSION, new ChatRequest("保存合成偏好", thread)).decision().id());
        assertEquals(2, messageCount());
        assertEquals(409, assertThrows(ResponseStatusException.class,
                () -> conversations.deleteConversation(userId, thread)).getStatusCode().value());
        assertEquals(404, assertThrows(ResponseStatusException.class,
                () -> resume.resumeIfPending(createUser(), SESSION, id)).getStatusCode().value());
        assertEquals(pending.id(), messages.listMessages(userId, thread, null, 20).messages().get(1).decisions().get(0).id());
        if (expected == DecisionStatus.EXPIRED) {
            db.update("""
                    UPDATE decision_requests SET created_at = UTC_TIMESTAMP() - INTERVAL 2 DAY,
                    expires_at = UTC_TIMESTAMP() - INTERVAL 1 DAY WHERE id = ?
                    """, id);
        }
        if (original != null) {
            memories.updateConfirmed(userId, Long.valueOf(original.id()), new UpdateUserMemoryRequest(
                    original.version(), desired.category(), "用户已更新", desired.source(), null));
        }
        var request = new ResolveDecisionRequest(pending.version());
        var decision = expected == DecisionStatus.REJECTED ? decisions.rejectDecision(userId, id, request)
                : decisions.approveDecision(userId, id, request);
        assertEquals(expected, decision.status());
        assertEquals(decision.version(), (expected == DecisionStatus.REJECTED
                ? decisions.rejectDecision(userId, id, request)
                : decisions.approveDecision(userId, id, request)).version());
        verify(python, never()).resume(anyLong(), anyString(), any());
        if (expected == DecisionStatus.APPROVED) {
            assertEquals(0L, memories.findByKey(userId, KEY).orElseThrow().version());
        } else if (expected == DecisionStatus.STALE) {
            assertEquals("用户已更新", memories.findByKey(userId, KEY).orElseThrow().content());
        } else {
            assertTrue(memories.findByKey(userId, KEY).isEmpty());
        }
        when(python.resume(eq(userId), eq(SESSION), any())).thenAnswer(call -> {
            assertFalse(TransactionSynchronizationManager.isActualTransactionActive());
            AgentResumeRequest received = call.getArgument(2);
            assertEquals(expected, received.status());
            assertEquals(decision.version(), received.decisionVersion());
            return finalReply(received);
        });
        doAnswer(call -> {
            assertFalse(TransactionSynchronizationManager.isActualTransactionActive());
            assertEquals(3, messageCount());
            return null;
        }).when(python).acknowledgeResume(eq(userId), eq(SESSION), any());
        var first = resume.resumeIfPending(userId, SESSION, id).orElseThrow();
        assertEquals("审批已处理。", first.content());
        assertEquals(first.id(), resume.resumeIfPending(userId, SESSION, id).orElseThrow().id());
        verify(python, times(1)).resume(eq(userId), eq(SESSION), any());
        verify(python, times(2)).acknowledgeResume(eq(userId), eq(SESSION), any());
        assertEquals(3, messageCount());
    }

    @Test
    void failureBeforeMessageCommitLeavesTaskRetryableAndDoesNotAck() {
        var pending = submit(new AgentApprovalRequest.MemoryChange(pendingMemory("合成偏好"), null, null));
        long id = Long.parseLong(pending.id());
        decisions.approveDecision(userId, id, new ResolveDecisionRequest(pending.version()));
        when(python.resume(eq(userId), eq(SESSION), any()))
                .thenThrow(new IllegalStateException("模拟上游离线"))
                .thenAnswer(call -> {
                    AgentResumeRequest request = call.getArgument(2);
                    var valid = finalReply(request);
                    return new AgentResumeResponse(valid.proposalId(), valid.decisionId(), valid.decisionVersion(),
                            new AgentChatResponse("READY", UUID.randomUUID().toString(), "HEALTH_CHAT",
                                    "其他会话", List.of(), List.of(), null));
                })
                .thenAnswer(call -> finalReply(call.getArgument(2)));
        for (int attempt = 0; attempt < 2; attempt++) {
            assertThrows(IllegalStateException.class, () -> resume.resumeIfPending(userId, SESSION, id));
            assertEquals(2, messageCount());
        }
        verify(python, never()).acknowledgeResume(anyLong(), anyString(), any());
        assertTrue(resume.resumeIfPending(userId, SESSION, id).isPresent());
        assertEquals(3, messageCount());
    }

    @Test
    void ackFailureRetriesAckWithoutCallingPythonResumeAgain() {
        var pending = submit(new AgentApprovalRequest.MemoryChange(pendingMemory("合成偏好"), null, null));
        long id = Long.parseLong(pending.id());
        decisions.rejectDecision(userId, id, new ResolveDecisionRequest(pending.version()));
        when(python.resume(eq(userId), eq(SESSION), any())).thenAnswer(call -> finalReply(call.getArgument(2)));
        doThrow(new IllegalStateException("模拟 ACK 失败")).doNothing()
                .when(python).acknowledgeResume(eq(userId), eq(SESSION), any());
        String first = resume.resumeIfPending(userId, SESSION, id).orElseThrow().id();
        assertEquals(first, resume.resumeIfPending(userId, SESSION, id).orElseThrow().id());
        assertEquals(3, messageCount());
        assertTrue(memories.findByKey(userId, KEY).isEmpty());
        verify(python, times(1)).resume(eq(userId), eq(SESSION), any());
        verify(python, times(2)).acknowledgeResume(eq(userId), eq(SESSION), any());
    }

    @Test
    void firstTurnTimeoutPreservesReservationAndRecoversExactlyOneApproval() {
        var change = new AgentApprovalRequest.MemoryChange(pendingMemory("合成偏好"), null, null);
        var approval = new AgentApprovalRequest(proposal, DecisionType.MEMORY_CHANGE, change);
        String message = "保存合成偏好";
        var request = new ChatRequest(message, null);
        var requestedThreads = new ArrayList<String>();
        when(python.chatFirstTurn(eq(userId), eq(SESSION), eq(message), anyString())).thenAnswer(call -> {
            String reserved = call.getArgument(3);
            requestedThreads.add(reserved);
            if (requestedThreads.size() == 1) {
                assertEquals(reserved, db.queryForObject(
                        "SELECT thread_id FROM agent_first_turn_reservations WHERE user_id = ?", String.class, userId));
                throw new AgentClientException(null, "AGENT_NETWORK_ERROR", "模拟响应丢失", null, null);
            }
            return new AgentChatResponse("WAITING_APPROVAL", reserved, "HEALTH_CHAT", null, List.of(), List.of(), null,
                    approval);
        });
        assertThrows(AgentClientException.class, () -> agent.chat(userId, SESSION, request));
        assertEquals(1, requestedThreads.size());
        var recovered = agent.chat(userId, SESSION, request);
        assertEquals(List.of(recovered.threadId(), recovered.threadId()), requestedThreads);
        assertEquals(DecisionStatus.PENDING, recovered.decision().status());
        assertEquals(0L, db.queryForObject(
                "SELECT COUNT(*) FROM agent_first_turn_reservations WHERE user_id = ?", Long.class, userId));
        assertEquals(1L, db.queryForObject(
                "SELECT COUNT(*) FROM decision_requests WHERE user_id = ?", Long.class, userId));
    }

    @Test
    @EnabledIfEnvironmentVariable(named = "HITL_AGENT_PROJECT", matches = ".+")
    void recoversBothFailureWindowsAcrossJavaPythonHttp(@TempDir Path directory) throws Exception {
        Path project = Path.of(System.getenv("HITL_AGENT_PROJECT"));
        Path ready = directory.resolve("port.txt");
        Path log = directory.resolve("python.log");
        var builder = new ProcessBuilder(project.resolve(".venv/Scripts/python.exe").toString(), "-m",
                "tests.infrastructure.hitl_http_fixture", ready.toString());
        builder.directory(project.toFile()).redirectErrorStream(true).redirectOutput(log.toFile());
        builder.environment().put("DEEPSEEK_API_KEY", "offline-hitl-test");
        builder.environment().put("SERVICE_JWT_PUBLIC_KEY_PATH", publicKeyPath);
        builder.environment().put("HITL_TEST_MYSQL_PASSWORD", System.getenv("TEST_DB_PASSWORD"));
        builder.environment().put("HITL_TEST_MYSQL_PORT", System.getenv().getOrDefault("TEST_DB_PORT", "3306"));
        builder.environment().put("HITL_TEST_MYSQL_USER", System.getenv().getOrDefault("DB_USERNAME", "healthpilot_test_runner"));
        var process = builder.start();
        try {
            String baseUrl = awaitFixture(process, ready, log);
            var realClient = new AgentClient(new AgentClientConfig().agentRestClient(baseUrl, 4, 12),
                    serviceJwtIssuer, delegationJwtService);
            String session = sessions.createSession(userId).sessionId();
            String message = "记录我的体重";
            var request = new ChatRequest(message, null);
            var proposalIds = new ArrayList<String>();
            var threadIds = new ArrayList<String>();
            when(python.chatFirstTurn(eq(userId), eq(session), eq(message), anyString())).thenAnswer(call -> {
                String reserved = call.getArgument(3);
                threadIds.add(reserved);
                var reply = realClient.chatFirstTurn(userId, session, message, reserved);
                proposalIds.add(reply.approval_request().proposalId());
                if (proposalIds.size() == 1) {
                    throw new AgentClientException(null, "AGENT_NETWORK_ERROR", "模拟 Java 未收到响应", null, null);
                }
                return reply;
            });
            assertEquals(503, assertThrows(AgentClientException.class,
                    () -> agent.chat(userId, session, request)).getUpstreamStatus());
            assertEquals("AGENT_NETWORK_ERROR", assertThrows(AgentClientException.class,
                    () -> agent.chat(userId, session, request)).getCode());
            var waiting = agent.chat(userId, session, request);
            String recoveredThread = waiting.threadId();
            assertEquals(List.of(recoveredThread, recoveredThread, recoveredThread), threadIds);
            assertEquals(2, proposalIds.size());
            assertEquals(proposalIds.get(0), proposalIds.get(1));
            assertEquals(2, messageCount(recoveredThread));
            assertTrue(memories.findByKey(userId, "testing.preference").isEmpty());

            long decisionId = Long.parseLong(waiting.decision().id());
            var approved = decisions.approveDecision(userId, decisionId, new ResolveDecisionRequest(waiting.decision().version()));
            assertEquals(DecisionStatus.APPROVED, approved.status());
            when(python.resume(eq(userId), eq(session), any())).thenAnswer(call ->
                    realClient.resume(userId, session, call.getArgument(2)));
            doAnswer(call -> {
                realClient.acknowledgeResume(userId, session, call.getArgument(2));
                return null;
            }).when(python).acknowledgeResume(eq(userId), eq(session), any());
            var result = resume.resumeIfPending(userId, session, decisionId).orElseThrow();
            assertEquals("测试审批已经处理。", result.content());
            assertEquals(result.id(), resume.resumeIfPending(userId, session, decisionId).orElseThrow().id());
            verify(python, times(1)).resume(eq(userId), eq(session), any());
            assertEquals(3, messageCount(recoveredThread));
            assertEquals("记录我的体重", memories.findByKey(userId, "testing.preference").orElseThrow().content());
        } finally {
            try (var input = process.getOutputStream()) {
                input.write(10);
            } catch (IOException ignored) {
                // A failed startup may already have closed the child stream.
            }
            if (!process.waitFor(10, TimeUnit.SECONDS)) {
                process.destroyForcibly();
            }
        }
    }

    private String awaitFixture(Process process, Path ready, Path log) throws Exception {
        var http = HttpClient.newBuilder().connectTimeout(Duration.ofMillis(250)).build();
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(25);
        while (process.isAlive() && System.nanoTime() < deadline) {
            if (Files.exists(ready)) {
                String origin = "http://127.0.0.1:" + Files.readString(ready).strip();
                try {
                    if (http.send(HttpRequest.newBuilder(URI.create(origin + "/health"))
                            .timeout(Duration.ofSeconds(1)).build(), HttpResponse.BodyHandlers.discarding()).statusCode() == 200) {
                        return origin;
                    }
                } catch (IOException ignored) {
                    // The fixture publishes its port before database startup completes.
                }
            }
            Thread.sleep(100);
        }
        throw new IllegalStateException("Python HTTP fixture did not start. Log: " + log);
    }

    private com.healthpilot.server.decision.dto.DecisionResponse submit(AgentApprovalRequest.MemoryChange change) {
        var reply = new AgentChatResponse("WAITING_APPROVAL", thread, "HEALTH_CHAT", null, List.of(),
                List.of(), null, new AgentApprovalRequest(proposal, DecisionType.MEMORY_CHANGE, change));
        when(python.chat(eq(userId), eq(SESSION), anyString(), nullable(String.class))).thenReturn(reply);
        when(python.chatFirstTurn(eq(userId), eq(SESSION), anyString(), anyString())).thenReturn(reply);
        return agent.chat(userId, SESSION, new ChatRequest("保存合成偏好", null)).decision();
    }

    private AgentResumeResponse finalReply(AgentResumeRequest request) {
        return new AgentResumeResponse(request.proposalId(), request.decisionId(), request.decisionVersion(),
                new AgentChatResponse("READY", thread, "HEALTH_CHAT", "审批已处理。", List.of(), List.of(), null));
    }

    private int messageCount() {
        return messageCount(thread);
    }

    private int messageCount(String threadId) {
        return db.queryForObject("""
                SELECT COUNT(*) FROM agent_messages m
                JOIN agent_conversations c ON c.id = m.conversation_id WHERE c.thread_id = ?
                """, Integer.class, threadId);
    }

    private long createUser() {
        long id = users.saveAndFlush(new UserEntity("hitl-" + UUID.randomUUID() + "@example.com", "synthetic")).getId();
        usersToDelete.add(id);
        return id;
    }

    private CreateUserMemoryRequest pendingMemory(String content) {
        return new CreateUserMemoryRequest(MemoryCategory.PREFERENCE, KEY, content, MemorySource.USER_STATEMENT, null);
    }
}
