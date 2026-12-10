package com.healthpilot.server.agent;

import com.healthpilot.server.agent.client.AgentClient;
import com.healthpilot.server.agent.dto.ChatRequest;
import com.healthpilot.server.agent.exception.AgentClientException;
import com.healthpilot.server.agent.service.AgentService;
import com.healthpilot.server.auth.security.service.ServiceJwtIssuer;
import com.healthpilot.server.common.exception.GlobalExceptionHandler;
import com.healthpilot.server.config.AgentClientConfig;
import com.sun.net.httpserver.HttpServer;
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
import java.util.Base64;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.*;

/** 真实JDK HTTP/1.1传输至独立可控上游，不访问运行中的服务或模型。 */
class AgentHttpBoundaryTest {
    @TempDir Path directory;
    HttpServer server;
    AgentClient client;
    KeyPair key;
    volatile int status = 200;
    volatile String retryAfter = "7";
    volatile boolean waitForRelease;
    final CountDownLatch release = new CountDownLatch(1);
    final AtomicInteger calls = new AtomicInteger();
    final CopyOnWriteArrayList<String> tokens = new CopyOnWriteArrayList<>();
    final CopyOnWriteArrayList<String> requests = new CopyOnWriteArrayList<>();
    volatile String body = """
        {"status":"READY","thread_id":"11111111-1111-4111-8111-111111111111",
         "intent":"GREETING","data":"你好，测试","messages":[],"memory_candidates":[],"adjustment_target":null}
        """;

    @BeforeEach
    void start() throws Exception {
        var generator = KeyPairGenerator.getInstance("RSA");
        generator.initialize(2048);
        key = generator.generateKeyPair();
        var pem = directory.resolve("test-only.pem");
        Files.writeString(pem, "-----BEGIN PRIVATE KEY-----\n"
                + Base64.getEncoder().encodeToString(key.getPrivate().getEncoded())
                + "\n-----END PRIVATE KEY-----\n");
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/api/v1/agent/chat", exchange -> {
            calls.incrementAndGet();
            tokens.add(exchange.getRequestHeaders().getFirst("Authorization").substring(7));
            requests.add(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            try {
                if (waitForRelease) release.await(3, TimeUnit.SECONDS);
                byte[] data = body.getBytes(StandardCharsets.UTF_8);
                exchange.getResponseHeaders().set("Content-Type", "application/json; charset=UTF-8");
                exchange.getResponseHeaders().set("Retry-After", retryAfter);
                exchange.sendResponseHeaders(status, data.length);
                exchange.getResponseBody().write(data);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            } finally { exchange.close(); }
        });
        server.start();
        client = new AgentClient(new AgentClientConfig().agentRestClient(
                "http://127.0.0.1:" + server.getAddress().getPort(), 1, 1),
                new ServiceJwtIssuer(pem.toString(), "healthpilot-java", "healthpilot-agent", 30));
    }

    @AfterEach void stop() { release.countDown(); if (server != null) server.stop(0); }

    @Test void signedRequestsUseIndependentJtiAndUtf8() {
        for (int i = 0; i < 2; i++) assertEquals("你好，测试", client.chat(10086L, "中文请求", null).data());
        var parser = Jwts.parser().verifyWith(key.getPublic()).requireIssuer("healthpilot-java")
                .requireAudience("healthpilot-agent").build();
        var first = parser.parseSignedClaims(tokens.get(0)).getPayload();
        var second = parser.parseSignedClaims(tokens.get(1)).getPayload();
        assertEquals("10086", first.getSubject());
        assertEquals("service", first.get("token_type"));
        assertEquals(30000, first.getExpiration().getTime() - first.getIssuedAt().getTime());
        assertNotEquals(first.getId(), second.getId());
        assertTrue(requests.stream().allMatch(r -> r.contains("中文请求") && r.contains("thread_id") && !r.contains("user_id")));
        assertEquals(2, calls.get());
    }

    @ParameterizedTest
    @CsvSource({"401,502,AGENT_AUTH_FAILED", "403,403,AGENT_ACCESS_DENIED", "422,502,AGENT_INVALID_REQUEST",
                "429,429,AGENT_RATE_LIMITED", "503,503,AGENT_UNAVAILABLE", "500,502,AGENT_HTTP_ERROR"})
    void upstreamErrorsAreConvertedWithoutRetryOrSensitiveBody(int upstream, int downstream, String code) {
        status = upstream;
        body = "{\"message\":\"SENSITIVE_UPSTREAM_BODY\"}";
        var error = assertThrows(AgentClientException.class, () -> client.chat(10086L, "测试", null));
        assertEquals(code, error.getCode());
        var response = new GlobalExceptionHandler().handleAgentClientException(error);
        assertEquals(downstream, response.getStatusCode().value());
        assertFalse(response.getBody().toString().contains("SENSITIVE_UPSTREAM_BODY"));
        assertEquals(upstream == 429 ? "7" : null, response.getHeaders().getFirst("Retry-After"));
        assertEquals(1, calls.get());
    }

    @ParameterizedTest @ValueSource(strings={"REVIEW", "REJECT"})
    void nonReadyDataIsRemovedByJavaAdapter(String result) {
        body = body.replace("READY", result).replace("\"memory_candidates\":[]", "\"memory_candidates\":[{\"value\":\"sensitive\"}]")
                .replace("\"adjustment_target\":null", "\"adjustment_target\":{\"planId\":1}");
        var response = new AgentService(client).chat(10086L, new ChatRequest("测试", null));
        assertNull(response.data());
        assertTrue(response.memoryCandidates().isEmpty());
        assertNull(response.adjustmentTarget());
    }

    @Test void malformedNewSessionIsRejected() {
        body = body.replace("11111111-1111-4111-8111-111111111111", "not-a-uuid");
        assertEquals("AGENT_INVALID_RESPONSE", assertThrows(AgentClientException.class,
                () -> client.chat(10086L, "测试", null)).getCode());
    }

    @Test void networkTimeoutDoesNotRetryPost() {
        waitForRelease = true;
        var error = assertThrows(AgentClientException.class, () -> client.chat(10086L, "测试", null));
        assertEquals("AGENT_NETWORK_ERROR", error.getCode());
        assertEquals(1, calls.get());
    }
}
