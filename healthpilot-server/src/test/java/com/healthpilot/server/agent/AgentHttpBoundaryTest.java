package com.healthpilot.server.agent;

import com.healthpilot.server.agent.client.AgentClient;
import com.healthpilot.server.agent.dto.ChatRequest;
import com.healthpilot.server.agent.dto.AgentResumeAckRequest;
import com.healthpilot.server.agent.dto.AgentResumeRequest;
import com.healthpilot.server.agent.entity.AgentMessage;
import com.healthpilot.server.agent.repository.AgentMessageRepository;
import com.healthpilot.server.agent.repository.AgentFirstTurnRepository;
import com.healthpilot.server.agent.exception.AgentClientException;
import com.healthpilot.server.agent.service.AgentMemoryApprovalService;
import com.healthpilot.server.agent.service.AgentResumeService;
import com.healthpilot.server.agent.service.AgentResumeTransactionService;
import com.healthpilot.server.agent.service.AgentService;
import com.healthpilot.server.decision.enums.DecisionStatus;
import com.healthpilot.server.decision.enums.DecisionType;

import com.healthpilot.server.auth.security.service.ServiceJwtIssuer;
import com.healthpilot.server.auth.security.service.DelegationJwtService;

import com.healthpilot.server.common.exception.GlobalExceptionHandler;
import com.healthpilot.server.config.AgentClientConfig;

import com.sun.net.httpserver.HttpServer;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.Jwts;

import org.junit.jupiter.api.*;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;

import java.net.InetSocketAddress;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.interfaces.RSAPublicKey;

import java.util.Base64;
import java.util.List;
import java.util.Optional;

import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.*;
import com.healthpilot.server.agent.service.ConversationService;
import com.healthpilot.server.agent.service.MessageService;
import com.healthpilot.server.agent.service.AgentHistoryMapper;

import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.never;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;

/**
 * 真实HTTP通信及JWT认证边界测试。
 *
 * 不访问实际Python服务、MySQL或模型。
 */
class AgentHttpBoundaryTest {

    @Test
    void resumeUsesCommittedMessageWhenConcurrentAckAlreadyClearedPythonState() {
        var upstream = mock(AgentClient.class);
        var transactions = mock(AgentResumeTransactionService.class);
        var messages = mock(AgentMessageRepository.class);
        String thread = "11111111-1111-4111-8111-111111111111";
        String proposal = "33333333-3333-4333-8333-333333333333";
        var request = new AgentResumeRequest(
                thread, proposal, "42", 1L, DecisionType.MEMORY_CHANGE,
                DecisionStatus.REJECTED, null, "2026-12-29T00:00:00Z");
        when(transactions.prepare(7L, 42L))
                .thenReturn(Optional.of(new AgentResumeTransactionService.ResumeWork(request, 2L, null)))
                .thenReturn(Optional.of(new AgentResumeTransactionService.ResumeWork(request, 2L, 99L)));
        when(upstream.resume(7L, SESSION_ID, request)).thenThrow(
                new AgentClientException(409, "AGENT_APPROVAL_CONFLICT", "审批已清理", null, null));
        var committed = mock(AgentMessage.class);
        when(committed.getId()).thenReturn(99L);
        when(committed.getContent()).thenReturn("已完成。");
        when(messages.findById(99L)).thenReturn(Optional.of(committed));
        var service = new AgentResumeService(upstream, transactions, messages);
        assertEquals("99", service.resumeIfPending(7L, SESSION_ID, 42L).orElseThrow().id());
        verify(upstream).acknowledgeResume(7L, SESSION_ID, new AgentResumeAckRequest(thread, proposal, "42", 1L));
        verify(transactions, never()).complete(anyLong(), anyLong(), any(), any());
    }

    @Test
    void approvalWireContractCarriesProposalAndFreshCredentialsForResumeAndAck() {
        String thread = "11111111-1111-4111-8111-111111111111";
        String proposal = "33333333-3333-4333-8333-333333333333";
        body = """
                {"status":"WAITING_APPROVAL","thread_id":"%s","intent":"HEALTH_CHAT","data":null,
                 "messages":[],"memory_candidates":[],"adjustment_target":null,
                 "approval_request":{"proposalId":"%s","decisionType":"MEMORY_CHANGE",
                   "memoryChange":{"targetId":null,"targetVersion":null,
                     "memory":{"category":"PREFERENCE","memoryKey":"sleep.preference",
                               "content":"合成偏好","source":"USER_STATEMENT","observedDate":null}}}}
                """.formatted(thread, proposal);
        var waiting = client.chatFirstTurn(10086L, SESSION_ID, "合成偏好", thread);
        assertEquals(proposal, waiting.approval_request().proposalId());
        body = """
                {"proposalId":"%s","decisionId":"42","decisionVersion":1,
                 "response":{"status":"READY","thread_id":"%s","intent":"HEALTH_CHAT","data":"已处理",
                             "messages":[],"memory_candidates":[],"adjustment_target":null}}
                """.formatted(proposal, thread);
        var request = new AgentResumeRequest(
                thread, proposal, "42", 1L, DecisionType.MEMORY_CHANGE,
                DecisionStatus.REJECTED, null, "2026-12-29T00:00:00Z");
        var result = client.resume(10086L, SESSION_ID, request);
        assertEquals("已处理", result.response().data());
        client.acknowledgeResume(10086L, SESSION_ID,
                new AgentResumeAckRequest(thread, proposal, "42", 1L));
        assertEquals(List.of("/api/v1/agent/chat", "/api/v1/agent/resume", "/api/v1/agent/resume/ack"), paths);
        assertEquals(3, tokens.stream().map(this::verifyServiceToken).map(Claims::getId).distinct().count());
        assertTrue(requests.get(0).contains("\"initial_thread_id\":\"" + thread + "\""));
        assertTrue(requests.get(1).contains("\"decisionVersion\":1"));
        assertTrue(requests.get(2).contains("\"proposalId\":\"" + proposal + "\""));
    }

    private static final String SESSION_ID =
            "22222222-2222-4222-8222-222222222222";

    @TempDir
    Path directory;

    HttpServer server;

    AgentClient client;

    KeyPair key;

    volatile int status = 200;

    volatile String retryAfter = "7";

    volatile boolean waitForRelease;

    final CountDownLatch release =
            new CountDownLatch(1);

    final AtomicInteger calls =
            new AtomicInteger();

    final CopyOnWriteArrayList<String> tokens =
            new CopyOnWriteArrayList<>();

    final CopyOnWriteArrayList<String> requests =
            new CopyOnWriteArrayList<>();
    final CopyOnWriteArrayList<String> paths = new CopyOnWriteArrayList<>();

    volatile String body = """
            {
                "status":"READY",
                "thread_id":"11111111-1111-4111-8111-111111111111",
                "intent":"GREETING",
                "data":"你好，测试",
                "messages":[],
                "memory_candidates":[],
                "adjustment_target":null
            }
            """;


    // ==========================================
    // 公共测试环境
    // ==========================================

    @BeforeEach
    void start() throws Exception {

        // 1. 生成独立测试RSA密钥
        var generator =
                KeyPairGenerator.getInstance("RSA");

        generator.initialize(2048);

        key = generator.generateKeyPair();

        // 2. 保存临时私钥
        var privatePem =
                directory.resolve("test-private.pem");

        Files.writeString(
                privatePem,

                "-----BEGIN PRIVATE KEY-----\n"

                        + Base64.getEncoder()
                        .encodeToString(
                                key.getPrivate().getEncoded()
                        )

                        + "\n-----END PRIVATE KEY-----\n"
        );

        // 3. 保存临时公钥
        var publicPem =
                directory.resolve("test-public.pem");

        Files.writeString(
                publicPem,

                "-----BEGIN PUBLIC KEY-----\n"

                        + Base64.getEncoder()
                        .encodeToString(
                                key.getPublic().getEncoded()
                        )

                        + "\n-----END PUBLIC KEY-----\n"
        );

        // 4. 初始化真实服务JWT签发器
        var serviceJwtIssuer =
                new ServiceJwtIssuer(
                        privatePem.toString(),
                        "healthpilot-java",
                        "healthpilot-agent",
                        30
                );

        // 5. 初始化真实委托JWT服务
        var delegationJwtService =
                new DelegationJwtService(
                        privatePem.toString(),
                        publicPem.toString(),
                        "healthpilot-java",
                        "healthpilot-java-delegation",
                        "healthpilot-agent",
                        180,
                        3
                );

        // 6. 创建独立HTTP服务器
        server = HttpServer.create(
                new InetSocketAddress(
                        "127.0.0.1",
                        0
                ),
                0
        );

        // 7. 模拟Python Agent接口
        server.createContext(
                "/api/v1/agent/",

                exchange -> {

                    calls.incrementAndGet();
                    paths.add(exchange.getRequestURI().getPath());

                    // 保存收到的认证凭证
                    tokens.add(
                            exchange.getRequestHeaders()
                                    .getFirst("Authorization")
                                    .substring(7)
                    );

                    // 保存请求内容
                    requests.add(
                            new String(
                                    exchange.getRequestBody()
                                            .readAllBytes(),
                                    StandardCharsets.UTF_8
                            )
                    );

                    try {

                        // 模拟HTTP响应阻塞
                        if (waitForRelease) {

                            release.await(
                                    3,
                                    TimeUnit.SECONDS
                            );
                        }

                        byte[] data = body.getBytes(
                                StandardCharsets.UTF_8
                        );

                        exchange.getResponseHeaders().set(
                                "Content-Type",
                                "application/json; charset=UTF-8"
                        );

                        exchange.getResponseHeaders().set(
                                "Retry-After",
                                retryAfter
                        );

                        exchange.sendResponseHeaders(
                                status,
                                data.length
                        );

                        exchange.getResponseBody()
                                .write(data);

                    } catch (InterruptedException e) {

                        Thread.currentThread().interrupt();

                    } finally {

                        exchange.close();
                    }
                }
        );

        // 8. 启动测试HTTP服务器
        server.start();

        // 9. 创建AgentClient
        client = new AgentClient(

                new AgentClientConfig().agentRestClient(
                        "http://127.0.0.1:"
                                + server.getAddress().getPort(),
                        1,
                        1
                ),

                serviceJwtIssuer,

                delegationJwtService
        );
    }


    // ==========================================
    // 测试资源释放
    // ==========================================

    @AfterEach
    void stop() {

        release.countDown();

        if (server != null) {

            server.stop(0);
        }
    }


    // ==========================================
    // 服务JWT验签
    // ==========================================

    private Claims verifyServiceToken(String token) {

        return Jwts.parser()

                .verifyWith(
                        (RSAPublicKey) key.getPublic()
                )

                .sig()
                .clear()
                .add(Jwts.SIG.RS256)
                .and()

                .requireIssuer("healthpilot-java")

                .requireAudience("healthpilot-agent")

                .require("token_type", "service")

                .build()

                .parseSignedClaims(token)

                .getPayload();
    }


    // ==========================================
    // 委托JWT验签
    // ==========================================

    private Claims verifyDelegationToken(String token) {

        return Jwts.parser()

                .verifyWith(
                        (RSAPublicKey) key.getPublic()
                )

                .sig()
                .clear()
                .add(Jwts.SIG.RS256)
                .and()

                .requireIssuer("healthpilot-java")

                .requireAudience(
                        "healthpilot-java-delegation"
                )

                .require("token_type", "delegation")

                .require("delegate", "healthpilot-agent")

                .require(
                        "scope",
                        "health-profile:read health-goals:read"
                                + " user-location:read user-memories:read"
                )

                .build()

                .parseSignedClaims(token)

                .getPayload();
    }


    // ==========================================
    // 1. 验证真实JWT签名及UTF-8请求
    // ==========================================

    @Test
    void signedRequestsUseIndependentJtiAndUtf8() {

        // 1. 连续发送两次请求
        for (int i = 0; i < 2; i++) {

            assertEquals(
                    "你好，测试",

                    client.chat(
                            10086L,
                            SESSION_ID,
                            "中文请求",
                            null
                    ).data()
            );
        }

        // 2. 验证外层服务JWT
        Claims first =
                verifyServiceToken(tokens.get(0));

        Claims second =
                verifyServiceToken(tokens.get(1));

        assertEquals(
                "10086",
                first.getSubject()
        );

        assertEquals(
                "10086",
                second.getSubject()
        );

        assertEquals(
                "service",
                first.get("token_type")
        );

        // 3. 验证服务JWT有效期
        assertEquals(
                30000L,

                first.getExpiration().getTime()
                        - first.getIssuedAt().getTime()
        );

        // 4. 验证服务JWT唯一性
        assertNotNull(first.getId());

        assertNotNull(second.getId());

        assertNotEquals(
                first.getId(),
                second.getId()
        );

        // 5. 提取两个委托JWT
        String firstDelegationToken =
                first.get(
                        "delegation_token",
                        String.class
                );

        String secondDelegationToken =
                second.get(
                        "delegation_token",
                        String.class
                );

        assertNotNull(firstDelegationToken);

        assertNotNull(secondDelegationToken);

        // 6. 验证内层委托JWT
        Claims firstDelegation =
                verifyDelegationToken(
                        firstDelegationToken
                );

        Claims secondDelegation =
                verifyDelegationToken(
                        secondDelegationToken
                );

        // 7. 验证内外JWT属于同一个用户
        assertEquals(
                first.getSubject(),
                firstDelegation.getSubject()
        );

        assertEquals(
                second.getSubject(),
                secondDelegation.getSubject()
        );

        assertEquals(SESSION_ID, firstDelegation.get("sid", String.class));
        assertEquals(SESSION_ID, secondDelegation.get("sid", String.class));

        // 8. 验证委托权限范围
        assertEquals(
                "health-profile:read health-goals:read"
                        + " user-location:read user-memories:read",
                firstDelegation.get("scope")
        );

        assertEquals(
                "healthpilot-agent",
                firstDelegation.get("delegate")
        );

        // 9. 验证委托JWT有效期
        assertEquals(
                180000L,

                firstDelegation.getExpiration().getTime()
                        - firstDelegation.getIssuedAt().getTime()
        );

        // 10. 验证委托JWT唯一性
        assertNotNull(firstDelegation.getId());

        assertNotNull(secondDelegation.getId());

        assertNotEquals(
                firstDelegation.getId(),
                secondDelegation.getId()
        );

        // 11. 验证请求体不存在认证凭证或用户ID
        assertTrue(
                requests.stream().allMatch(

                        request ->
                                request.contains("中文请求")

                                        && request.contains("thread_id")

                                        && !request.contains("user_id")
                                        && !request.contains(SESSION_ID)

                                        && !request.contains("delegation_token")

                                        && !request.contains("delegation_sha256")
                )
        );

        assertEquals(2, calls.get());
    }


    // ==========================================
    // 2. HTTP异常映射及禁止重试
    // ==========================================

    @ParameterizedTest
    @CsvSource({
            "401,502,AGENT_AUTH_FAILED",
            "403,403,AGENT_ACCESS_DENIED",
            "422,502,AGENT_INVALID_REQUEST",
            "429,429,AGENT_RATE_LIMITED",
            "503,503,AGENT_UNAVAILABLE",
            "500,502,AGENT_HTTP_ERROR"
    })
    void upstreamErrorsAreConvertedWithoutRetryOrSensitiveBody(
            int upstream,
            int downstream,
            String code
    ) {

        status = upstream;

        body = """
                {
                    "message":"SENSITIVE_UPSTREAM_BODY"
                }
                """;

        var error = assertThrows(

                AgentClientException.class,

                () -> client.chat(
                        10086L,
                        SESSION_ID,
                        "测试",
                        null
                )
        );

        assertEquals(
                code,
                error.getCode()
        );

        var response = new GlobalExceptionHandler()
                .handleAgentClientException(error);

        assertEquals(
                downstream,
                response.getStatusCode().value()
        );

        // 上游敏感异常内容不能传递给前端
        assertFalse(
                response.getBody()
                        .toString()
                        .contains("SENSITIVE_UPSTREAM_BODY")
        );

        assertEquals(
                upstream == 429 ? "7" : null,

                response.getHeaders()
                        .getFirst("Retry-After")
        );

        // 禁止自动重试
        assertEquals(
                1,
                calls.get()
        );
    }


    // ==========================================
    // 3. 非READY状态禁止返回业务数据
    // ==========================================

    @ParameterizedTest
    @ValueSource(strings = {
            "REVIEW",
            "REJECT"
    })
    void nonReadyDataIsRemovedByJavaAdapter(
            String result
    ) {

        body = body

                .replace("READY", result)

                .replace(
                        "\"memory_candidates\":[]",
                        "\"memory_candidates\":[{\"value\":\"sensitive\"}]"
                )

                .replace(
                        "\"adjustment_target\":null",
                        "\"adjustment_target\":{\"planId\":1}"
                );

        var reservations = mock(AgentFirstTurnRepository.class);
        when(reservations.reserve(10086L, "测试")).thenReturn("11111111-1111-4111-8111-111111111111");
        var response = new AgentService(
                client,
                mock(ConversationService.class),
                mock(MessageService.class),
                mock(AgentHistoryMapper.class),
                mock(AgentMemoryApprovalService.class),
                reservations
        ).chat(
                10086L,
                SESSION_ID,
                new ChatRequest("测试", null)
        );

        assertNull(response.data());

        assertTrue(
                response.memoryCandidates().isEmpty()
        );

        assertNull(
                response.adjustmentTarget()
        );
    }


    // ==========================================
    // 4. 拒绝非法会话标识
    // ==========================================

    @Test
    void malformedNewSessionIsRejected() {

        body = body.replace(
                "11111111-1111-4111-8111-111111111111",
                "not-a-uuid"
        );

        var error = assertThrows(

                AgentClientException.class,

                () -> client.chat(
                        10086L,
                        SESSION_ID,
                        "测试",
                        null
                )
        );

        assertEquals(
                "AGENT_INVALID_RESPONSE",
                error.getCode()
        );
    }


    // ==========================================
    // 5. HTTP超时禁止自动重试
    // ==========================================

    @Test
    void networkTimeoutDoesNotRetryPost() {

        waitForRelease = true;

        var error = assertThrows(

                AgentClientException.class,

                () -> client.chat(
                        10086L,
                        SESSION_ID,
                        "测试",
                        null
                )
        );

        assertEquals(
                "AGENT_NETWORK_ERROR",
                error.getCode()
        );

        assertEquals(
                1,
                calls.get()
        );
    }
}
