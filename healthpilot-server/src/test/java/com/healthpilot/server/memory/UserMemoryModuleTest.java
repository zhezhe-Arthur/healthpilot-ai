package com.healthpilot.server.memory;

import com.healthpilot.server.agent.client.AgentClient;
import com.healthpilot.server.agent.entity.AgentConversation;
import com.healthpilot.server.agent.entity.AgentMessage;
import com.healthpilot.server.agent.repository.AgentConversationRepository;
import com.healthpilot.server.agent.repository.AgentMessageRepository;
import com.healthpilot.server.auth.security.JwtService;
import com.healthpilot.server.auth.security.SessionService;
import com.healthpilot.server.auth.security.service.DelegationJwtService;
import com.healthpilot.server.auth.security.service.RedisReplayProtection;
import com.healthpilot.server.decision.dto.DecisionResponse;
import com.healthpilot.server.decision.dto.MemoryChangeProposal;
import com.healthpilot.server.decision.dto.ResolveDecisionRequest;
import com.healthpilot.server.decision.enums.DecisionStatus;
import com.healthpilot.server.decision.enums.DecisionType;
import com.healthpilot.server.decision.service.DecisionService;
import com.healthpilot.server.decision.service.MemoryDecisionProposalService;
import com.healthpilot.server.memory.dto.CreateUserMemoryRequest;
import com.healthpilot.server.memory.dto.MemoryVersionRequest;
import com.healthpilot.server.memory.dto.UpdateUserMemoryRequest;
import com.healthpilot.server.memory.dto.UserMemoryResponse;
import com.healthpilot.server.memory.enums.MemoryCategory;
import com.healthpilot.server.memory.enums.MemorySource;
import com.healthpilot.server.memory.enums.MemoryStatus;
import com.healthpilot.server.memory.service.MemoryService;
import com.healthpilot.server.support.IsolatedTestInitializer;
import com.healthpilot.server.user.entity.UserEntity;
import com.healthpilot.server.user.repository.UserRepository;
import io.jsonwebtoken.Jwts;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.webmvc.test.autoconfigure.MockMvcPrint;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;
import tools.jackson.databind.json.JsonMapper;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Date;
import java.util.HexFormat;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
@AutoConfigureMockMvc(print = MockMvcPrint.NONE)
class UserMemoryModuleTest {
    private static final String MINE = "/api/v1/memories";
    private static final String INTERNAL = "/internal/api/v1/memories";
    private static final String KEY = "sleep.preference";
    private static final LocalDate OBSERVED = LocalDate.of(2026, 11, 15);
    private static final String CONTENT = "合成样本：偏好规律作息";

    @Autowired private JdbcTemplate db;
    @Autowired private MockMvc mvc;
    @Autowired private UserRepository users;
    @Autowired private SessionService sessions;
    @Autowired private JwtService access;
    @Autowired private DelegationJwtService grants;
    @Autowired private MemoryService memories;
    @Autowired private AgentConversationRepository conversations;
    @Autowired private AgentMessageRepository messages;
    @Autowired private MemoryDecisionProposalService proposals;
    @Autowired private DecisionService decisions;
    @Autowired private PlatformTransactionManager transactionManager;
    @Autowired private JsonMapper json;
    @MockitoBean private AgentClient agentClient;
    @MockitoBean private RedisReplayProtection replay;

    private final List<Long> createdUsers = new ArrayList<>();
    private Login a;
    private Login b;

    @BeforeEach
    void setUp() {
        assertEquals("healthpilot_test_db", db.queryForObject("SELECT DATABASE()", String.class));
        a = login();
        b = login();
    }

    @AfterEach
    void cleanUp() {
        for (long id : createdUsers) {
            db.update("DELETE FROM decision_requests WHERE user_id = ?", id);
            assertEquals(1, db.update("DELETE FROM users WHERE id = ?", id));
            assertEquals(0L, countMemories(id));
        }
    }

    @Test
    void migrationEnforcesOwnerKeyAndStatusInDatabase() {
        assertEquals(1L, db.queryForObject("""
                SELECT COUNT(*) FROM flyway_schema_history WHERE version = '13' AND success = 1
                """, Long.class));
        var first = memories.createConfirmed(a.id(), sample());
        var second = memories.createConfirmed(b.id(), sample());
        assertNotEquals(first.id(), second.id());
        assertEquals(CONTENT, memories.getMemory(a.id(), Long.valueOf(first.id())).content());
        assertEquals(OBSERVED, first.observedDate());
        assertEquals(0L, first.version());
        expectStatus(409, () -> memories.createConfirmed(a.id(), sample()));
        assertThrows(DataIntegrityViolationException.class, () -> db.update("""
                INSERT INTO user_memories (user_id, category, memory_key, content, source, status, confirmed_at)
                SELECT user_id, category, memory_key, content, source, status, confirmed_at
                  FROM user_memories WHERE id = ?
                """, Long.valueOf(first.id())));
        assertThrows(DataIntegrityViolationException.class, () -> db.update("""
                UPDATE user_memories SET user_id = -1 WHERE id = ?
                """, Long.valueOf(first.id())));
        assertThrows(DataIntegrityViolationException.class, () -> db.update("""
                UPDATE user_memories SET status = 'INVALID' WHERE id = ?
                """, Long.valueOf(first.id())));
    }

    @Test
    void userControllerRoundTripsPagingUpdateAndLifecycle() throws Exception {
        var created = mvc.perform(user(post(MINE), a).contentType(MediaType.APPLICATION_JSON)
                        .content(json.writeValueAsString(sample())))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.data.content").value(CONTENT))
                .andExpect(jsonPath("$.data.observedDate").value(OBSERVED.toString()))
                .andExpect(jsonPath("$.data.version").value(0)).andReturn();
        String id = json.readTree(created.getResponse().getContentAsString()).path("data").path("id").asString();
        memories.createConfirmed(a.id(), new CreateUserMemoryRequest(
                MemoryCategory.HEALTH_CONSTRAINT, "motion.constraint", CONTENT, MemorySource.USER_STATEMENT, null));
        mvc.perform(user(get(MINE), a).param("category", "PREFERENCE").param("size", "1"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.memories.length()").value(1))
                .andExpect(jsonPath("$.data.memories[0].id").value(id)).andExpect(jsonPath("$.data.hasNext").value(false));
        mvc.perform(user(get(MINE + "/" + id), b)).andExpect(status().isNotFound());
        var update = new UpdateUserMemoryRequest(
                0L, MemoryCategory.PREFERENCE, "合成更新", MemorySource.USER_STATEMENT, OBSERVED);
        mvc.perform(user(put(MINE + "/" + id), a).contentType(MediaType.APPLICATION_JSON)
                        .content(json.writeValueAsString(update)))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.version").value(1));
        expectStatus(409, () -> memories.updateConfirmed(a.id(), Long.valueOf(id), update));
        expectStatus(404, () -> memories.deactivate(b.id(), Long.valueOf(id), new MemoryVersionRequest(1L)));
        var inactive = memories.deactivate(a.id(), Long.valueOf(id), new MemoryVersionRequest(1L));
        assertEquals(MemoryStatus.INACTIVE, inactive.status());
        assertEquals(2L, inactive.version());
        assertEquals(inactive, memories.deactivate(a.id(), Long.valueOf(id), new MemoryVersionRequest(2L)));
        var active = memories.reactivate(a.id(), Long.valueOf(id), new MemoryVersionRequest(2L));
        assertEquals(MemoryStatus.ACTIVE, active.status());
        assertEquals(3L, active.version());
        assertEquals(active, memories.reactivate(a.id(), Long.valueOf(id), new MemoryVersionRequest(3L)));
        mvc.perform(user(delete(MINE + "/" + id), a).param("version", "2"))
                .andExpect(status().isConflict());
        mvc.perform(user(delete(MINE + "/" + id), a).param("version", "3"))
                .andExpect(status().isOk());
        mvc.perform(user(get(MINE + "/" + id), a)).andExpect(status().isNotFound());
    }

    @ParameterizedTest
    @CsvSource({"content, ''", "content, oversized", "category, INVALID", "memoryKey, BAD KEY",
            "memoryKey, oversized", "source, AI_INFERENCE"})
    void invalidPublicMemoryIsRejected(String field, String value) throws Exception {
        var payload = json.createObjectNode();
        payload.put("category", "PREFERENCE").put("memoryKey", KEY).put("content", CONTENT)
                .put("source", "USER_STATEMENT");
        payload.put(field, "oversized".equals(value) ? "a".repeat(1001) : value);
        mvc.perform(user(post(MINE), a).contentType(MediaType.APPLICATION_JSON)
                        .content(json.writeValueAsString(payload))).andExpect(status().isBadRequest());
        assertEquals(0L, countMemories(a.id()));
    }

    @Test
    void internalReadsOnlyActiveOwnedMemoriesAndMatchesContract() throws Exception {
        var active = memories.createConfirmed(a.id(), sample());
        var hidden = memories.createConfirmed(a.id(), new CreateUserMemoryRequest(
                MemoryCategory.PREFERENCE, "sleep.hidden", "停用样本", MemorySource.USER_STATEMENT, null));
        memories.deactivate(a.id(), Long.valueOf(hidden.id()), new MemoryVersionRequest(hidden.version()));
        var other = memories.createConfirmed(b.id(), sample());
        String grant = chatGrant(a);
        mvc.perform(internal(get(INTERNAL), grant, Instant.now()).param("category", "PREFERENCE")
                        .param("size", "1").param("userId", Long.toString(b.id())))
                .andExpect(status().isOk()).andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.data.memories.length()").value(1))
                .andExpect(jsonPath("$.data.memories[0].id").value(active.id()))
                .andExpect(jsonPath("$.data.memories[0].userId").doesNotExist())
                .andExpect(jsonPath("$.data.memories[0].status").doesNotExist())
                .andExpect(jsonPath("$.data.memories[0].observedDate").value(OBSERVED.toString()))
                .andExpect(jsonPath("$.data.size").value(1)).andExpect(jsonPath("$.data.hasNext").value(false));
        mvc.perform(internal(get(INTERNAL + "/by-key"), chatGrant(b), Instant.now()).param("memoryKey", KEY))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.id").value(other.id()));
        mvc.perform(internal(get(INTERNAL + "/by-key"), grant, Instant.now()).param("memoryKey", hidden.memoryKey()))
                .andExpect(status().isNotFound());
        memories.delete(a.id(), Long.valueOf(active.id()), active.version());
        mvc.perform(internal(get(INTERNAL + "/by-key"), grant, Instant.now()).param("memoryKey", KEY))
                .andExpect(status().isNotFound());
    }

    @Test
    void internalRejectsMissingScopeExpiredServiceRevokedSessionAndUserCredential() throws Exception {
        String grant = chatGrant(a);
        mvc.perform(internal(get(INTERNAL), grants.issue(a.id(), a.sid()), Instant.now()))
                .andExpect(status().isForbidden());
        mvc.perform(internal(post(INTERNAL), grant, Instant.now())).andExpect(status().isForbidden());
        mvc.perform(user(get(INTERNAL), a).header("X-User-Delegation", grant)).andExpect(status().isUnauthorized());
        mvc.perform(internal(get(INTERNAL), grant, Instant.now().minusSeconds(90)))
                .andExpect(status().isUnauthorized());
        sessions.revokeSession(a.sid(), a.id());
        mvc.perform(internal(get(INTERNAL), grant, Instant.now())).andExpect(status().isUnauthorized());
    }

    @Test
    void approvalPublishesOnceAndKeepsPersistedVersionAndResult() {
        long source = source(a, sample(), null);
        var pending = proposals.createMemoryDecision(a.id(), source);
        assertEquals(DecisionType.MEMORY_CHANGE, pending.decisionType());
        assertEquals(DecisionStatus.PENDING, pending.status());
        assertEquals(pending.id(), proposals.createMemoryDecision(a.id(), source).id());
        expectStatus(404, () -> proposals.createMemoryDecision(b.id(), source));
        assertEquals(0L, countMemories(a.id()));
        var first = approve(pending);
        var repeated = approve(pending);
        assertSingleApproval(first, repeated);
        verifyNoInteractions(agentClient);
    }

    @Test
    void concurrentApprovalPublishesExactlyOneMemory() throws Exception {
        var pending = proposals.createMemoryDecision(a.id(), source(a, sample(), null));
        var gate = new CyclicBarrier(2);
        var pool = Executors.newFixedThreadPool(2);
        try {
            var left = pool.submit(() -> { gate.await(5, TimeUnit.SECONDS); return approve(pending); });
            var right = pool.submit(() -> { gate.await(5, TimeUnit.SECONDS); return approve(pending); });
            assertSingleApproval(left.get(15, TimeUnit.SECONDS), right.get(15, TimeUnit.SECONDS));
        } finally {
            pool.shutdownNow();
        }
        verifyNoInteractions(agentClient);
    }

    @Test
    void approvedChangeUpdatesOnlyTheExpectedVersion() {
        var memory = memories.createConfirmed(a.id(), sample());
        var change = new CreateUserMemoryRequest(MemoryCategory.PREFERENCE, KEY, "合成变更",
                MemorySource.USER_STATEMENT, OBSERVED);
        var pending = proposals.createMemoryDecision(a.id(), source(a, change, memory));
        assertEquals(CONTENT, memories.findByKey(a.id(), KEY).orElseThrow().content());
        var approved = approve(pending);
        assertEquals(DecisionStatus.APPROVED, approved.status());
        var updated = memories.findByKey(a.id(), KEY).orElseThrow();
        assertEquals(memory.id(), updated.id());
        assertEquals("合成变更", updated.content());
        assertEquals(memory.version() + 1, updated.version());
        assertEquals(1L, countMemories(a.id()));
        verifyNoInteractions(agentClient);
    }

    @Test
    void staleExpiredAndRejectedDecisionsDoNotWrite() {
        var memory = memories.createConfirmed(a.id(), sample());
        var pendingChange = proposals.createMemoryDecision(a.id(), source(a, sample(), memory));
        memories.updateConfirmed(a.id(), Long.valueOf(memory.id()), new UpdateUserMemoryRequest(
                memory.version(), MemoryCategory.PREFERENCE, "用户已修改", MemorySource.USER_STATEMENT, OBSERVED));
        assertEquals(DecisionStatus.STALE, approve(pendingChange).status());
        assertEquals("用户已修改", memories.findByKey(a.id(), KEY).orElseThrow().content());
        var newMemory = new CreateUserMemoryRequest(MemoryCategory.PREFERENCE, "sleep.other", CONTENT,
                MemorySource.USER_STATEMENT, null);
        var expired = proposals.createMemoryDecision(a.id(), source(a, newMemory, null));
        db.update("""
                UPDATE decision_requests SET created_at = UTC_TIMESTAMP() - INTERVAL 2 DAY,
                    expires_at = UTC_TIMESTAMP() - INTERVAL 1 DAY WHERE id = ?
                """, Long.valueOf(expired.id()));
        assertEquals(DecisionStatus.EXPIRED, approve(expired).status());
        var rejected = proposals.createMemoryDecision(a.id(), source(a, newMemory, null));
        assertEquals(DecisionStatus.REJECTED, decisions.rejectDecision(a.id(), Long.valueOf(rejected.id()),
                new ResolveDecisionRequest(rejected.version())).status());
        assertEquals(1L, countMemories(a.id()));
        verifyNoInteractions(agentClient);
    }

    @Test
    void approvalAndMemoryBothRollBackOnTransactionFailure() {
        var pending = proposals.createMemoryDecision(a.id(), source(a, sample(), null));
        new TransactionTemplate(transactionManager).executeWithoutResult(tx -> {
            assertEquals(DecisionStatus.APPROVED, approve(pending).status());
            assertEquals(1L, countMemories(a.id()));
            tx.setRollbackOnly();
        });
        assertEquals(0L, countMemories(a.id()));
        assertEquals(DecisionStatus.PENDING, decisions.getDecision(a.id(), Long.valueOf(pending.id())).status());
        verifyNoInteractions(agentClient);
    }

    private void assertSingleApproval(DecisionResponse first, DecisionResponse second) {
        assertEquals(DecisionStatus.APPROVED, first.status());
        assertEquals(first.status(), second.status());
        assertEquals(first.id(), second.id());
        assertEquals(first.version(), second.version());
        assertEquals(first.version(), db.queryForObject(
                "SELECT version FROM decision_requests WHERE id = ?", Long.class, Long.valueOf(first.id())));
        assertEquals(first.resultReference(), second.resultReference());
        assertEquals(first.resultReference(), json.readTree(db.queryForObject(
                "SELECT result_reference FROM decision_requests WHERE id = ?", String.class, Long.valueOf(first.id()))));
        assertEquals(1L, countMemories(a.id()));
        var memory = memories.findByKey(a.id(), KEY).orElseThrow();
        assertEquals(memory.id(), first.resultReference().path("memoryId").asString());
        assertEquals(0L, memory.version());
        assertEquals(0L, first.resultReference().path("version").asLong());
    }

    private long source(Login owner, CreateUserMemoryRequest request, UserMemoryResponse target) {
        var conversation = conversations.saveAndFlush(
                new AgentConversation(owner.id(), UUID.randomUUID().toString(), "合成记忆验收"));
        var payload = json.createObjectNode();
        payload.set("memoryChange", json.valueToTree(new MemoryChangeProposal(
                request, target == null ? null : Long.valueOf(target.id()), target == null ? null : target.version())));
        return messages.saveAndFlush(AgentMessage.createAssistantMessage(
                conversation.getId(), "合成候选", "HEALTH_CHAT", "READY", payload)).getId();
    }

    private Login login() {
        long id = users.saveAndFlush(new UserEntity("memory-" + UUID.randomUUID() + "@example.com", "synthetic")).getId();
        createdUsers.add(id);
        String sid = sessions.createSession(id).sessionId();
        return new Login(id, sid, access.generateToken(id, sid));
    }

    private String chatGrant(Login account) {
        return grants.issueForChat(account.id(), account.sid());
    }

    private MockHttpServletRequestBuilder user(MockHttpServletRequestBuilder request, Login login) {
        return request.header("Authorization", "Bearer " + login.accessToken());
    }

    private MockHttpServletRequestBuilder internal(
            MockHttpServletRequestBuilder request, String grant, Instant issuedAt) throws Exception {
        String hash = HexFormat.of().formatHex(
                MessageDigest.getInstance("SHA-256").digest(grant.getBytes(StandardCharsets.US_ASCII)));
        String token = Jwts.builder().issuer("healthpilot-agent")
                .audience().add("healthpilot-java-internal").and()
                .subject("healthpilot-agent").claim("token_type", "service").claim("delegation_sha256", hash)
                .id(UUID.randomUUID().toString()).issuedAt(Date.from(issuedAt))
                .expiration(Date.from(issuedAt.plusSeconds(30)))
                .signWith(IsolatedTestInitializer.pythonTestKey(), Jwts.SIG.RS256).compact();
        return request.header("Authorization", "Bearer " + token).header("X-User-Delegation", grant);
    }

    private DecisionResponse approve(DecisionResponse pending) {
        return decisions.approveDecision(a.id(), Long.valueOf(pending.id()), new ResolveDecisionRequest(pending.version()));
    }

    private long countMemories(long userId) {
        return db.queryForObject("SELECT COUNT(*) FROM user_memories WHERE user_id = ?", Long.class, userId);
    }

    private void expectStatus(int status, Runnable action) {
        assertEquals(status, assertThrows(ResponseStatusException.class, action::run).getStatusCode().value());
    }

    private CreateUserMemoryRequest sample() {
        return new CreateUserMemoryRequest(MemoryCategory.PREFERENCE, KEY, CONTENT, MemorySource.USER_STATEMENT, OBSERVED);
    }

    private record Login(long id, String sid, String accessToken) { }
}
