package com.healthpilot.server.decision;

import com.healthpilot.server.agent.client.AgentClient;
import com.healthpilot.server.agent.dto.AgentChatResponse;
import com.healthpilot.server.agent.dto.ChatRequest;
import com.healthpilot.server.agent.dto.ChatResponse;
import com.healthpilot.server.agent.service.AgentService;
import com.healthpilot.server.agent.service.MessageService;
import com.healthpilot.server.auth.security.JwtService;
import com.healthpilot.server.auth.security.SessionService;
import com.healthpilot.server.auth.security.service.RedisReplayProtection;
import com.healthpilot.server.decision.dto.CreatePlanDecisionCommand;
import com.healthpilot.server.decision.dto.DecisionResponse;
import com.healthpilot.server.decision.dto.ResolveDecisionRequest;
import com.healthpilot.server.decision.enums.DecisionStatus;
import com.healthpilot.server.decision.enums.DecisionType;
import com.healthpilot.server.decision.service.DecisionService;
import com.healthpilot.server.healthplan.dto.ConfirmHealthPlanRequest;
import com.healthpilot.server.healthplan.dto.HealthPlanItemInput;
import com.healthpilot.server.healthplan.dto.HealthPlanResponse;
import com.healthpilot.server.healthplan.dto.SaveHealthPlanDraftRequest;
import com.healthpilot.server.healthplan.service.HealthPlanService;
import com.healthpilot.server.user.entity.UserEntity;
import com.healthpilot.server.user.repository.UserRepository;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.webmvc.test.autoconfigure.MockMvcPrint;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;

import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.math.BigDecimal;
import java.sql.Timestamp;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import static org.hamcrest.Matchers.containsString;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

/**
 * 18.10 Java HITL 集中验收。
 * 真实 MySQL / Flyway / JPA / 事务 / Security / MockMvc；
 * Python Agent 为 Mockito 替身，不启动 Python，不调用任何模型。
 *
 * 不在测试类上使用 @Transactional：必须验证真实提交、独立事务和并发。
 * 每例仅清理自己创建的用户及关联记录。不得清库。
 */
@SpringBootTest(properties = {

        "spring.datasource.url=jdbc:mysql://127.0.0.1:3306/healthpilot_test_db",

        "spring.datasource.username=${DB_USERNAME:healthpilot_app}",

        "spring.datasource.password=${TEST_DB_PASSWORD}",

        "spring.datasource.hikari.jdbc-url=jdbc:mysql://127.0.0.1:3306/healthpilot_test_db",

        "spring.flyway.enabled=true",

        "spring.flyway.clean-disabled=true",

        "spring.jpa.hibernate.ddl-auto=validate",

        "spring.jpa.properties.hibernate.type.json_format_mapper=jackson3",

        "spring.sql.init.mode=never"
})
@AutoConfigureMockMvc(print = MockMvcPrint.NONE)
class DecisionModuleTest {

    private static final String BASE = "/api/v1/decisions";
    private static final String CHAT = "/api/v1/agent/chat";
    private static final String CONVERSATIONS = "/api/v1/agent/conversations";
    // 固定周一；每个测试用户隔离，不依赖运行当天。
    private static final LocalDate WEEK = LocalDate.of(2026, 12, 28);
    private static final String MESSAGE = "生成集中测试候选方案";
    private static final String ORIGINAL = "测试任务 A";
    private static final String ADJUSTED = "测试任务 B";
    private static final JsonMapper RESULT_JSON = JsonMapper.builder()
            .enable(DeserializationFeature.USE_BIG_INTEGER_FOR_INTS)
            .enable(DeserializationFeature.USE_BIG_DECIMAL_FOR_FLOATS)
            .build();

    @Autowired private MockMvc mvc;
    @Autowired private JdbcTemplate db;
    @Autowired private UserRepository users;
    @Autowired private JwtService jwt;
    @Autowired private SessionService sessions;
    @Autowired private AgentService agent;
    @Autowired private MessageService messages;
    @Autowired private DecisionService decisions;
    @Autowired private HealthPlanService plans;
    @Autowired private PlatformTransactionManager txManager;

    @MockitoBean private AgentClient agentClient;
    @MockitoBean private RedisReplayProtection replayProtection;

    private final List<Long> createdUsers = new ArrayList<>();
    private boolean testDatabaseConfirmed;
    private Login a;
    private Login b;

    record Login(long id, String sid, String token) {}
    record Proposal(String threadId, DecisionResponse decision) {
        long id() { return Long.parseLong(decision.id()); }
        long messageId() { return Long.parseLong(decision.sourceMessageId()); }
    }

    @BeforeEach
    void setUp() {
        assertEquals("healthpilot_test_db",
                db.queryForObject("SELECT DATABASE()", String.class),
                "必须连接测试数据库");
        testDatabaseConfirmed = true;
        a = newLogin();
        b = newLogin();
    }

    @AfterEach
    void cleanUp() {
        if (!testDatabaseConfirmed) return;
        // 只删除本用例生成的具体用户 ID，外键级联清理业务与会话记录。
        for (Long id : createdUsers) {
            db.update("DELETE FROM decision_requests WHERE user_id = ?", id);
            assertEquals(1, db.update("DELETE FROM users WHERE id = ?", id));
            assertEquals(0L, count("SELECT COUNT(*) FROM decision_requests WHERE user_id = ?", id));
            assertEquals(0L, count("SELECT COUNT(*) FROM health_plans WHERE user_id = ?", id));
            assertEquals(0L, count("SELECT COUNT(*) FROM agent_conversations WHERE user_id = ?", id));
        }
    }

    // ----------------------------------------------------
    // 一、数据库与 Agent 候选创建
    // ----------------------------------------------------

    @Test
    void flywayAndSchemaAreReady() {
        assertEquals(1L, count("""
                SELECT COUNT(*) FROM flyway_schema_history
                WHERE version = '12' AND success = 1
                """));
        assertEquals(1L, count("""
                SELECT COUNT(*) FROM information_schema.tables
                WHERE table_schema = DATABASE() AND table_name = 'decision_requests'
                """));
        assertEquals(16L, count("""
                SELECT COUNT(*) FROM information_schema.columns
                WHERE table_schema = DATABASE()
                  AND table_name = 'decision_requests'
                  AND column_name IN (
                    'id','user_id','source_message_id','candidate_index','decision_type',
                    'status','target_id','target_version','title','reason','payload',
                    'result_reference','expires_at','resolved_at','version','created_at'
                  )
                """));
        assertEquals(1L, count("""
                SELECT COUNT(*) FROM information_schema.columns
                WHERE table_schema = DATABASE() AND table_name = 'decision_requests'
                  AND column_name = 'updated_at'
                """));
        assertEquals("json", db.queryForObject("""
                SELECT data_type FROM information_schema.columns
                WHERE table_schema = DATABASE()
                  AND table_name = 'decision_requests' AND column_name = 'payload'
                """, String.class));
    }

    @Test
    void readyPlanCreatesPendingDecisionButNoPlan() {
        Proposal p = proposeCreate(a);
        assertEquals(DecisionType.PLAN_CREATE, p.decision().decisionType());
        assertEquals(DecisionStatus.PENDING, p.decision().status());
        assertEquals(0L, p.decision().version());
        assertNull(p.decision().resultReference());
        assertEquals(1L, decisionCount(a));
        assertEquals(0L, planCount(a));
        assertEquals(2L, messageCount(p.threadId()));
        assertEquals("ASSISTANT", db.queryForObject(
                "SELECT role FROM agent_messages WHERE id = ?", String.class, p.messageId()));
        assertEquals(ORIGINAL, p.decision().payload().get("items").get(0).get("title").asString());
        assertEquals("PENDING", rawStatus(p));
    }

    @ParameterizedTest
    @ValueSource(strings = {"REVIEW", "REJECT"})
    void nonReadyAgentResponseCannotCreateDecision(String status) {
        String thread = UUID.randomUUID().toString();
        stub(a, null, thread, status, "GENERATE_PLAN", planPayload(ORIGINAL), null);
        ChatResponse reply = agent.chat(a.id(), a.sid(), new ChatRequest(MESSAGE, null));
        assertNull(reply.data());
        assertNull(reply.decision());
        assertEquals(0L, decisionCount(a));
        assertEquals(0L, planCount(a));
        assertEquals(2L, messageCount(thread));
        assertTrue(messages.listMessages(a.id(), thread, null, 20)
                .messages().stream().allMatch(m -> m.decisions().isEmpty()));
    }

    @Test
    void normalHealthChatDoesNotCreateDecision() {
        String thread = UUID.randomUUID().toString();
        stub(a, null, thread, "READY", "HEALTH_CHAT", "测试普通回复", null);
        ChatResponse reply = agent.chat(a.id(), a.sid(), new ChatRequest(MESSAGE, null));
        assertNull(reply.decision());
        assertEquals(0L, decisionCount(a));
        assertEquals(2L, messageCount(thread));
    }

    @Test
    void duplicateDecisionCreationIsIdempotent() {
        Proposal p = proposeCreate(a);
        DecisionResponse repeat = decisions.createPlanDecision(a.id(),
                new CreatePlanDecisionCommand(p.messageId(), null, null));
        assertEquals(p.decision().id(), repeat.id());
        assertEquals(1L, decisionCount(a));
        assertEquals(0L, planCount(a));
    }

    @Test
    void existingConversationCanReceivePlanDecision() {
        String thread = UUID.randomUUID().toString();
        stub(a, null, thread, "READY", "HEALTH_CHAT", "测试普通回复", null);
        agent.chat(a.id(), a.sid(), new ChatRequest(MESSAGE, null));
        stub(a, thread, thread, "READY", "GENERATE_PLAN", planPayload(ORIGINAL), null);
        ChatResponse reply = agent.chat(a.id(), a.sid(), new ChatRequest(MESSAGE, thread));
        assertNotNull(reply.decision());
        assertEquals(thread, reply.threadId());
        assertEquals(4L, messageCount(thread));
        assertEquals(1L, decisionCount(a));
        assertEquals(0L, planCount(a));
    }

    @Test
    void decisionCreationFailureRollsBackNewConversationAndMessages() {
        plans.saveDraft(a.id(), draft(ORIGINAL));
        String thread = UUID.randomUUID().toString();
        stub(a, null, thread, "READY", "GENERATE_PLAN", planPayload(ADJUSTED), null);
        assertThrows(ResponseStatusException.class,
                () -> agent.chat(a.id(), a.sid(), new ChatRequest(MESSAGE, null)));
        assertEquals(0L, count("SELECT COUNT(*) FROM agent_conversations WHERE thread_id = ?", thread));
        assertEquals(0L, messageCount(thread));
        assertEquals(0L, decisionCount(a));
        assertEquals(1L, planCount(a));
        assertEquals(ORIGINAL, plans.getByWeek(a.id(), WEEK).items().get(0).title());
    }

    // ----------------------------------------------------
    // 二、审批执行、拒绝、版本、状态机
    // ----------------------------------------------------

    @Test
    void approveCreatesConfirmedPlanAndReturnsReference() {
        Proposal p = proposeCreate(a);
        DecisionResponse result = approve(a, p);
        assertEquals(DecisionStatus.APPROVED, result.status());
        assertNotNull(result.resolvedAt());
        assertTrue(result.version() > p.decision().version());
        assertEquals("APPROVED", rawStatus(p));
        assertEquals(1L, planCount(a));

        HealthPlanResponse plan = plans.getByWeek(a.id(), WEEK);
        assertEquals("CONFIRMED", plan.status());
        assertEquals(1, plan.items().size());
        assertEquals(ORIGINAL, plan.items().get(0).title());
        assertEquals(plan.id().toString(), result.resultReference().get("planId").asString());
        assertEquals("CONFIRMED", result.resultReference().get("status").asString());
        // 审批不允许再次调用 Python Agent。
        verify(agentClient, times(1)).chatFirstTurn(eq(a.id()), eq(a.sid()), eq(MESSAGE), anyString());
        verifyNoMoreInteractions(agentClient);
    }

    @Test
    void repeatedApprovalDoesNotExecuteTwiceEvenWithOriginalVersion() {
        Proposal p = proposeCreate(a);
        DecisionResponse first = approve(a, p);
        assertEquals(DecisionStatus.APPROVED, first.status());
        assertEquals(p.decision().version() + 1, first.version());
        assertPersistedApproval(p, first);

        DecisionResponse second = approve(a, p);
        assertEquals(DecisionStatus.APPROVED, second.status());
        assertEquals(first.id(), second.id());
        assertEquals(first.version(), second.version());
        assertEquals(first.updatedAt(), second.updatedAt());
        assertSameResultReference(first.resultReference(), second.resultReference());
        assertPersistedApproval(p, second);
        assertEquals(1L, planCount(a));
        assertEquals(1L, itemCount(a));
    }

    @Test
    void rejectionIsIdempotentAndNeverWritesPlan() {
        Proposal p = proposeCreate(a);
        DecisionResponse first = reject(a, p);
        DecisionResponse second = reject(a, p);
        assertEquals(DecisionStatus.REJECTED, first.status());
        assertEquals(first.version(), second.version());
        assertNull(second.resultReference());
        assertNotNull(second.resolvedAt());
        assertEquals("REJECTED", rawStatus(p));
        assertEquals(0L, planCount(a));
    }

    @Test
    void terminalDecisionCannotBeReversed() {
        Proposal p = proposeCreate(a);
        approve(a, p);
        assertHttp(409, () -> reject(a, p));

        Proposal other = proposeCreate(b);
        reject(b, other);
        assertHttp(409, () -> approve(b, other));
        assertEquals("APPROVED", rawStatus(p));
        assertEquals("REJECTED", rawStatus(other));
        assertEquals(1L, planCount(a));
        assertEquals(0L, planCount(b));
    }

    @Test
    void wrongDecisionVersionDoesNotExecute() {
        Proposal p = proposeCreate(a);
        assertHttp(409, () -> decisions.approveDecision(a.id(), p.id(),
                new ResolveDecisionRequest(p.decision().version() + 1)));
        assertEquals("PENDING", rawStatus(p));
        assertEquals(0L, planCount(a));
    }

    @Test
    void expiredDecisionIsExcludedFromPendingAndCannotExecute() {
        Proposal p = proposeCreate(a);
        // 修改本用例的时间夹具，满足 expires_at > created_at，
        // 无需等待24小时，也不修改全局时钟。
        LocalDateTime now = LocalDateTime.now(ZoneOffset.UTC);
        assertEquals(1, db.update("""
                UPDATE decision_requests SET created_at = ?, expires_at = ?
                WHERE id = ? AND user_id = ?
                """, Timestamp.valueOf(now.minusHours(2)),
                Timestamp.valueOf(now.minusHours(1)), p.id(), a.id()));

        assertEquals(DecisionStatus.EXPIRED, decisions.getDecision(a.id(), p.id()).status());
        assertEquals("PENDING", rawStatus(p), "只读查询不应写库");
        assertTrue(decisions.listDecisions(a.id(), DecisionStatus.PENDING, 0, 20).isEmpty());
        assertEquals(1, decisions.listDecisions(a.id(), DecisionStatus.EXPIRED, 0, 20)
                .getNumberOfElements());

        DecisionResponse result = approve(a, p);
        assertEquals(DecisionStatus.EXPIRED, result.status());
        assertEquals("EXPIRED", rawStatus(p));
        assertNotNull(result.resolvedAt());
        assertEquals(0L, planCount(a));
    }

    @Test
    void unimplementedDecisionTypeFailsClosed() {
        Proposal p = proposeCreate(a);
        // 仅构造尚未注册 PROFILE_UPDATE 执行器的测试夹具。
        assertEquals(1, db.update("""
                UPDATE decision_requests SET decision_type = 'PROFILE_UPDATE'
                WHERE id = ? AND user_id = ?
                """, p.id(), a.id()));
        assertHttp(501, () -> approve(a, p));
        assertEquals("PENDING", rawStatus(p));
        assertEquals(0L, planCount(a));
    }

    // ----------------------------------------------------
    // 三、计划创建与草稿调整，业务目标版本校验
    // ----------------------------------------------------

    @Test
    void createCannotOverwritePlanCreatedAfterProposal() {
        Proposal p = proposeCreate(a);
        HealthPlanResponse manual = plans.saveDraft(a.id(), draft(ADJUSTED));

        DecisionResponse result = approve(a, p);
        assertEquals(DecisionStatus.STALE, result.status());
        assertEquals("STALE", rawStatus(p));

        HealthPlanResponse stored = plans.getByWeek(a.id(), WEEK);
        assertEquals(manual.id(), stored.id());
        assertEquals(manual.version(), stored.version());
        assertEquals("DRAFT", stored.status());
        assertEquals(ADJUSTED, stored.items().get(0).title());
    }

    @Test
    void adjustmentUpdatesOriginalDraftAndConfirmsIt() {
        HealthPlanResponse draft = plans.saveDraft(a.id(), draft(ORIGINAL));
        Proposal p = proposeUpdate(a, draft);
        assertEquals(DecisionType.PLAN_UPDATE, p.decision().decisionType());
        assertEquals(draft.id().toString(), p.decision().targetId());
        assertEquals(draft.version(), p.decision().targetVersion());
        assertEquals("DRAFT", plans.getByWeek(a.id(), WEEK).status());

        DecisionResponse result = approve(a, p);
        assertEquals(DecisionStatus.APPROVED, result.status());

        HealthPlanResponse stored = plans.getByWeek(a.id(), WEEK);
        assertEquals(draft.id(), stored.id(), "调整不得新建第二份计划");
        assertTrue(stored.version() > draft.version());
        assertEquals("CONFIRMED", stored.status());
        assertEquals(ADJUSTED, stored.items().get(0).title());
        assertEquals(1L, planCount(a));
        assertEquals(1L, itemCount(a));
    }

    @Test
    void adjustmentBecomesStaleIfDraftVersionChanges() {
        HealthPlanResponse original = plans.saveDraft(a.id(), draft(ORIGINAL));
        Proposal p = proposeUpdate(a, original);
        HealthPlanResponse newer = plans.saveDraft(a.id(), draft("测试用户最新任务"));

        DecisionResponse result = approve(a, p);
        assertEquals(DecisionStatus.STALE, result.status());
        assertEquals("STALE", rawStatus(p));

        HealthPlanResponse stored = plans.getByWeek(a.id(), WEEK);
        assertEquals(newer.version(), stored.version());
        assertEquals("DRAFT", stored.status());
        assertEquals("测试用户最新任务", stored.items().get(0).title());
    }

    @Test
    void adjustmentCannotOverwriteAlreadyConfirmedPlan() {
        HealthPlanResponse original = plans.saveDraft(a.id(), draft(ORIGINAL));
        Proposal p = proposeUpdate(a, original);
        plans.confirm(a.id(), original.id(), new ConfirmHealthPlanRequest(original.version()));

        assertEquals(DecisionStatus.STALE, approve(a, p).status());
        HealthPlanResponse stored = plans.getByWeek(a.id(), WEEK);
        assertEquals("CONFIRMED", stored.status());
        assertEquals(ORIGINAL, stored.items().get(0).title());
    }

    @Test
    void missingAdjustmentTargetCannotCreateDecision() {
        String thread = UUID.randomUUID().toString();
        stub(a, null, thread, "READY", "ADJUST_PLAN", planPayload(ADJUSTED), null);
        assertHttp(502, () -> agent.chat(a.id(), a.sid(), new ChatRequest(MESSAGE, null)));
        assertEquals(0L, decisionCount(a));
        assertEquals(0L, messageCount(thread));
    }

    @Test
    void foreignPlanCannotBeUsedAsAdjustmentTarget() {
        HealthPlanResponse other = plans.saveDraft(b.id(), draft(ORIGINAL));
        String thread = UUID.randomUUID().toString();
        stub(a, null, thread, "READY", "ADJUST_PLAN", planPayload(ADJUSTED), target(other));
        assertThrows(ResponseStatusException.class,
                () -> agent.chat(a.id(), a.sid(), new ChatRequest(MESSAGE, null)));
        assertEquals(0L, decisionCount(a));
        assertEquals(0L, planCount(a));
        assertEquals(0L, messageCount(thread));
        assertEquals(ORIGINAL, plans.getByWeek(b.id(), WEEK).items().get(0).title());
    }

    // ----------------------------------------------------
    // 四、独立事务回滚与并发
    // ----------------------------------------------------

    @Test
    void outerTransactionFailureRollsBackBothPlanAndApproval() {
        Proposal p = proposeCreate(a);
        TransactionTemplate tx = new TransactionTemplate(txManager);

        // 确认两个业务写入都已经执行，再制造外层事务失败。
        IllegalStateException forced = assertThrows(IllegalStateException.class, () ->
                tx.executeWithoutResult(status -> {
                    DecisionResponse result = approve(a, p);
                    assertEquals(DecisionStatus.APPROVED, result.status());
                    assertEquals(1L, planCount(a));
                    assertEquals("APPROVED", rawStatus(p));
                    throw new IllegalStateException("forced-test-rollback");
                }));
        assertEquals("forced-test-rollback", forced.getMessage());

        // 在新的独立事务/连接中读取，不能只检查内存实体。
        assertEquals("PENDING", rawStatus(p));
        assertEquals(0L, planCount(a));
        assertEquals(0L, itemCount(a));
        DecisionResponse recovered = decisions.getDecision(a.id(), p.id());
        assertEquals(p.decision().version(), recovered.version());
        assertNull(recovered.resultReference());
        assertEquals(DecisionStatus.APPROVED, approve(a, p).status());
    }

    @Test
    void concurrentApprovalExecutesOnlyOnce() throws Exception {
        Proposal p = proposeCreate(a);
        List<DecisionResponse> results = race(
                () -> approve(a, p),
                () -> approve(a, p));

        assertEquals(DecisionStatus.APPROVED, results.get(0).status());
        assertEquals(DecisionStatus.APPROVED, results.get(1).status());
        assertEquals(results.get(0).id(), results.get(1).id());
        assertSameResultReference(results.get(0).resultReference(), results.get(1).resultReference());
        assertEquals(results.get(0).version(), results.get(1).version());
        assertEquals(p.decision().version() + 1, results.get(0).version());
        assertPersistedApproval(p, results.get(0));
        assertEquals(1L, planCount(a));
        assertEquals(1L, itemCount(a));
    }

    private void assertPersistedApproval(Proposal proposal, DecisionResponse response) {
        assertEquals(proposal.decision().id(), response.id());
        assertEquals("APPROVED", rawStatus(proposal));
        assertEquals(response.version(), db.queryForObject(
                "SELECT version FROM decision_requests WHERE id = ?", Long.class, proposal.id()));
        String persistedReference = db.queryForObject(
                "SELECT result_reference FROM decision_requests WHERE id = ?", String.class, proposal.id());
        assertSameResultReference(response.resultReference(), RESULT_JSON.readTree(persistedReference));
    }

    private static void assertSameResultReference(JsonNode first, JsonNode second) {
        assertNotNull(first);
        assertNotNull(second);
        assertTrue(first.isObject());
        assertTrue(second.isObject());
        // 同一 JSON 文档不因整型节点宽度或对象字段顺序不同而不等。
        assertEquals(RESULT_JSON.readTree(first.toString()), RESULT_JSON.readTree(second.toString()));
    }

    @Test
    void concurrentApproveAndRejectHaveOneWinner() throws Exception {
        Proposal p = proposeCreate(a);
        List<String> results = race(
                () -> resolveOutcome(() -> approve(a, p)),
                () -> resolveOutcome(() -> reject(a, p)));

        assertEquals(1L, results.stream().filter("HTTP_409"::equals).count());

        String finalStatus = rawStatus(p);
        assertTrue(List.of("APPROVED", "REJECTED").contains(finalStatus));
        assertTrue(results.contains(finalStatus));
        assertEquals("APPROVED".equals(finalStatus) ? 1L : 0L, planCount(a));
    }

    // ----------------------------------------------------
    // 五、真实 Security 过滤链、REST 契约与历史恢复
    // ----------------------------------------------------

    @Test
    void unauthenticatedCannotReadOrApprove() throws Exception {
        Proposal p = proposeCreate(a);
        mvc.perform(get(BASE)).andExpect(status().isUnauthorized());
        mvc.perform(get(BASE + "/" + p.id())).andExpect(status().isUnauthorized());
        mvc.perform(post(BASE + "/" + p.id() + "/approve")
                        .contentType(MediaType.APPLICATION_JSON).content(versionBody(p)))
                .andExpect(status().isUnauthorized());
        assertEquals("PENDING", rawStatus(p));
        assertEquals(0L, planCount(a));
    }

    @Test
    void revokedSessionCannotApprove() throws Exception {
        Proposal p = proposeCreate(a);
        sessions.revokeSession(a.sid(), a.id());
        mvc.perform(auth(post(BASE + "/" + p.id() + "/approve"), a)
                        .contentType(MediaType.APPLICATION_JSON).content(versionBody(p)))
                .andExpect(status().isUnauthorized());
        assertEquals("PENDING", rawStatus(p));
        assertEquals(0L, planCount(a));
    }

    @Test
    void otherUserCannotReadApproveRejectOrListForeignDecision() throws Exception {
        Proposal p = proposeCreate(a);

        mvc.perform(auth(get(BASE + "/" + p.id()), b))
                .andExpect(status().isNotFound());
        mvc.perform(auth(post(BASE + "/" + p.id() + "/approve"), b)
                        .contentType(MediaType.APPLICATION_JSON).content(versionBody(p)))
                .andExpect(status().isNotFound());
        mvc.perform(auth(post(BASE + "/" + p.id() + "/reject"), b)
                        .contentType(MediaType.APPLICATION_JSON).content(versionBody(p)))
                .andExpect(status().isNotFound());
        mvc.perform(auth(get(BASE).param("userId", Long.toString(a.id())), b))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.decisions").isEmpty());

        assertEquals("PENDING", rawStatus(p));
        assertEquals(0L, planCount(a));
        assertEquals(0L, planCount(b));
    }

    @Test
    void invalidRestParametersAndNoPublicCreationEndpoint() throws Exception {
        Proposal p = proposeCreate(a);

        mvc.perform(auth(get(BASE).param("page", "-1"), a))
                .andExpect(status().isBadRequest());
        mvc.perform(auth(get(BASE).param("size", "51"), a))
                .andExpect(status().isBadRequest());
        mvc.perform(auth(get(BASE).param("status", "UNKNOWN"), a))
                .andExpect(status().isBadRequest());
        mvc.perform(auth(post(BASE + "/" + p.id() + "/approve"), a)
                        .contentType(MediaType.APPLICATION_JSON).content("{}"))
                .andExpect(status().isBadRequest());
        mvc.perform(auth(post(BASE + "/" + p.id() + "/approve"), a)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"version\":-1}"))
                .andExpect(status().isBadRequest());
        mvc.perform(auth(post(BASE), a).contentType(MediaType.APPLICATION_JSON)
                        .content("{}"))
                .andExpect(status().isMethodNotAllowed());

        assertEquals("PENDING", rawStatus(p));
        assertEquals(0L, planCount(a));
    }

    @Test
    void restChatListDetailApprovalAndHistoryUsePersistedDecision() throws Exception {
        String thread = UUID.randomUUID().toString();
        stub(a, null, thread, "READY", "GENERATE_PLAN", planPayload(ORIGINAL), null);

        mvc.perform(auth(post(CHAT), a).contentType(MediaType.APPLICATION_JSON)
                        .content("{\"message\":\"" + MESSAGE + "\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.decision.status").value("PENDING"))
                .andExpect(jsonPath("$.data.decision.id").isString());

        DecisionResponse d = decisions.listDecisions(a.id(), DecisionStatus.PENDING, 0, 20)
                .getContent().get(0);
        Proposal p = new Proposal(thread, d);

        mvc.perform(auth(get(BASE).param("status", "PENDING").param("size", "1"), a))
                .andExpect(status().isOk())
                .andExpect(header().string("Cache-Control", containsString("no-store")))
                .andExpect(jsonPath("$.data.decisions[0].id").value(d.id()))
                .andExpect(jsonPath("$.data.hasNext").value(false));
        mvc.perform(auth(get(BASE + "/" + p.id()), a))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("PENDING"))
                .andExpect(jsonPath("$.data.expiresAt").isString());

        mvc.perform(auth(post(BASE + "/" + p.id() + "/approve"), a)
                        .contentType(MediaType.APPLICATION_JSON).content(versionBody(p)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("APPROVED"))
                .andExpect(jsonPath("$.data.resultReference.status").value("CONFIRMED"));

        // 使用同一用户的新登录会话，模拟手机或重新登录后恢复历史。
        String newSid = sessions.createSession(a.id()).sessionId();
        Login mobile = new Login(a.id(), newSid, jwt.generateToken(a.id(), newSid));

        mvc.perform(auth(get(CONVERSATIONS + "/" + thread + "/messages"), mobile))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.messages[0].decisions").isEmpty())
                .andExpect(jsonPath("$.data.messages[1].decisions[0].id").value(d.id()))
                .andExpect(jsonPath("$.data.messages[1].decisions[0].status").value("APPROVED"));

        mvc.perform(auth(get(BASE).param("status", "PENDING"), mobile))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.decisions").isEmpty());
        assertEquals(1L, planCount(a));
    }

    @Test
    void restRejectAndHistoryRestoreRejectedStatus() throws Exception {
        Proposal p = proposeCreate(a);

        mvc.perform(auth(post(BASE + "/" + p.id() + "/reject"), a)
                        .contentType(MediaType.APPLICATION_JSON).content(versionBody(p)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("REJECTED"));

        mvc.perform(auth(get(CONVERSATIONS + "/" + p.threadId() + "/messages"), a))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.messages[1].decisions[0].status").value("REJECTED"));

        assertEquals(0L, planCount(a));
    }

    // ----------------------------------------------------
    // 测试辅助方法
    // ----------------------------------------------------

    private Login newLogin() {
        Long id = users.saveAndFlush(new UserEntity(
                        "decision-test-" + UUID.randomUUID() + "@example.invalid", "synthetic"))
                .getId();
        createdUsers.add(id);
        String sid = sessions.createSession(id).sessionId();
        return new Login(id, sid, jwt.generateToken(id, sid));
    }

    private Map<String, Object> planPayload(String title) {
        return Map.of(
                "weekStartDate", WEEK.toString(),
                "aiSummary", "仅用于测试的虚构计划",
                "items", List.of(Map.of(
                        "category", "BODY",
                        "title", title,
                        "description", "数据库测试夹具",
                        "scheduledWeekdays", "1,3,5",
                        "targetQuantity", 20,
                        "targetUnit", "分钟",
                        "sortOrder", 0
                ))
        );
    }

    private SaveHealthPlanDraftRequest draft(String title) {
        return new SaveHealthPlanDraftRequest(
                WEEK, "仅用于测试的虚构计划",
                List.of(new HealthPlanItemInput("BODY", title, "数据库测试夹具",
                        "1,3,5", new BigDecimal("20"), "分钟", 0))
        );
    }

    private Map<String, Object> target(HealthPlanResponse plan) {
        return Map.of("planId", plan.id(), "version", plan.version(), "status", plan.status());
    }

    private void stub(Login login, String requestThread, String responseThread,
                      String status, String intent, Object data, Map<String, Object> target) {
        var reply = requestThread == null
                ? agentClient.chatFirstTurn(eq(login.id()), eq(login.sid()), eq(MESSAGE), anyString())
                : agentClient.chat(login.id(), login.sid(), MESSAGE, requestThread);
        when(reply)
                .thenReturn(new AgentChatResponse(status, responseThread, intent,
                        data, List.of(), List.of(), target));
    }

    private Proposal proposeCreate(Login login) {
        return propose(login, "GENERATE_PLAN", ORIGINAL, null);
    }

    private Proposal proposeUpdate(Login login, HealthPlanResponse plan) {
        return propose(login, "ADJUST_PLAN", ADJUSTED, target(plan));
    }

    private Proposal propose(Login login, String intent, String title, Map<String, Object> target) {
        String thread = UUID.randomUUID().toString();
        stub(login, null, thread, "READY", intent, planPayload(title), target);
        ChatResponse response = agent.chat(login.id(), login.sid(), new ChatRequest(MESSAGE, null));
        assertEquals("READY", response.status());
        assertEquals(thread, response.threadId());
        assertNotNull(response.decision(), "READY计划必须返回已持久化的决策");
        return new Proposal(thread, response.decision());
    }

    private DecisionResponse approve(Login login, Proposal p) {
        return decisions.approveDecision(login.id(), p.id(),
                new ResolveDecisionRequest(p.decision().version()));
    }

    private DecisionResponse reject(Login login, Proposal p) {
        return decisions.rejectDecision(login.id(), p.id(),
                new ResolveDecisionRequest(p.decision().version()));
    }

    private long count(String sql, Object... args) {
        return db.queryForObject(sql, Long.class, args);
    }

    private long decisionCount(Login login) {
        return count("SELECT COUNT(*) FROM decision_requests WHERE user_id = ?", login.id());
    }

    private long planCount(Login login) {
        return count("SELECT COUNT(*) FROM health_plans WHERE user_id = ?", login.id());
    }

    private long itemCount(Login login) {
        return count("""
                SELECT COUNT(*) FROM health_plan_items i
                JOIN health_plans p ON p.id = i.plan_id WHERE p.user_id = ?
                """, login.id());
    }

    private long messageCount(String thread) {
        return count("""
                SELECT COUNT(*) FROM agent_messages m
                JOIN agent_conversations c ON c.id = m.conversation_id WHERE c.thread_id = ?
                """, thread);
    }

    private String rawStatus(Proposal p) {
        return db.queryForObject("SELECT status FROM decision_requests WHERE id = ?",
                String.class, p.id());
    }

    private String versionBody(Proposal p) {
        return "{\"version\":" + p.decision().version() + "}";
    }

    private MockHttpServletRequestBuilder auth(MockHttpServletRequestBuilder request, Login login) {
        return request.header("Authorization", "Bearer " + login.token());
    }

    private void assertHttp(int status, org.junit.jupiter.api.function.Executable action) {
        ResponseStatusException exception = assertThrows(ResponseStatusException.class, action);
        assertEquals(status, exception.getStatusCode().value());
    }

    private String resolveOutcome(Callable<DecisionResponse> action) throws Exception {
        try {
            return action.call().status().name();
        } catch (ResponseStatusException ex) {
            return "HTTP_" + ex.getStatusCode().value();
        }
    }

    private <T> List<T> race(Callable<T> first, Callable<T> second) throws Exception {
        ExecutorService pool = Executors.newFixedThreadPool(2);
        CountDownLatch ready = new CountDownLatch(2);
        CountDownLatch start = new CountDownLatch(1);
        try {
            Future<T> a = pool.submit(() -> {
                ready.countDown();
                if (!start.await(10, TimeUnit.SECONDS)) throw new IllegalStateException("start timeout");
                return first.call();
            });
            Future<T> b = pool.submit(() -> {
                ready.countDown();
                if (!start.await(10, TimeUnit.SECONDS)) throw new IllegalStateException("start timeout");
                return second.call();
            });

            assertTrue(ready.await(10, TimeUnit.SECONDS), "两个并发任务必须就绪");
            start.countDown();
            return List.of(a.get(60, TimeUnit.SECONDS), b.get(60, TimeUnit.SECONDS));
        } finally {
            start.countDown();
            pool.shutdownNow();
            assertTrue(pool.awaitTermination(65, TimeUnit.SECONDS), "并发任务未能结束");
        }
    }
}
