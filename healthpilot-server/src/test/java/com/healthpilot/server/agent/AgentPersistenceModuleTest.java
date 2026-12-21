package com.healthpilot.server.agent;

import com.healthpilot.server.agent.client.AgentClient;
import com.healthpilot.server.agent.controller.AgentController;
import com.healthpilot.server.agent.controller.AgentConversationController;
import com.healthpilot.server.agent.dto.*;
import com.healthpilot.server.agent.repository.AgentConversationRepository;
import com.healthpilot.server.agent.service.*;

import com.healthpilot.server.auth.security.AuthenticatedUser;
import com.healthpilot.server.common.exception.GlobalExceptionHandler;

import jakarta.persistence.EntityManagerFactory;

import org.flywaydb.core.Flyway;

import org.junit.jupiter.api.*;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.context.annotation.*;
import org.springframework.data.jpa.repository.config.EnableJpaRepositories;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.springframework.orm.jpa.JpaTransactionManager;
import org.springframework.orm.jpa.LocalContainerEntityManagerFactoryBean;
import org.springframework.orm.jpa.vendor.HibernateJpaVendorAdapter;

import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.method.annotation.AuthenticationPrincipalArgumentResolver;

import org.springframework.test.context.junit.jupiter.SpringJUnitConfig;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import org.springframework.transaction.annotation.EnableTransactionManagement;
import org.springframework.validation.beanvalidation.LocalValidatorFactoryBean;
import org.springframework.web.server.ResponseStatusException;

import tools.jackson.databind.json.JsonMapper;

import javax.sql.DataSource;

import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

/**
 * HealthPilot AI Java Agent 持久化模块集中测试。
 *
 * 真实 MySQL
 * 真实 JPA
 * 真实业务 Service
 * 模拟 Python Agent
 */
@SpringJUnitConfig(AgentPersistenceModuleTest.TestConfig.class)
class AgentPersistenceModuleTest {

    private static final String URL =
            "/api/v1/agent/conversations";

    private static final String CHAT_URL =
            "/api/v1/agent/chat";

    private static final String SESSION_ID =
            "22222222-2222-4222-8222-222222222222";

    @Autowired
    private JdbcTemplate jdbcTemplate;

    @Autowired
    private AgentClient agentClient;

    @Autowired
    private AgentService agentService;

    @Autowired
    private ConversationService conversationService;

    @Autowired
    private MessageService messageService;

    @Autowired
    private LocalValidatorFactoryBean validator;

    private MockMvc mockMvc;

    private Long userA;

    private Long userB;

    private String emailA;

    private String emailB;

    private String threadId;


    // =================================================
    // 独立测试配置
    // =================================================

    @Configuration
    @EnableTransactionManagement
    @EnableJpaRepositories(
            basePackageClasses = AgentConversationRepository.class
    )
    @Import({
            AgentService.class,
            ConversationService.class,
            MessageService.class,
            AgentHistoryMapper.class
    })
    static class TestConfig {

        @Bean
        public DataSource dataSource() {

            String username =
                    System.getenv("HP_TEST_DB_USER");

            String password =
                    System.getenv("HP_TEST_DB_PASSWORD");

            if (username == null || username.isBlank()
                    || password == null) {

                throw new IllegalStateException(
                        "请通过集中测试脚本设置测试数据库账号和密码"
                );
            }

            DriverManagerDataSource dataSource =
                    new DriverManagerDataSource();

            dataSource.setDriverClassName(
                    "com.mysql.cj.jdbc.Driver"
            );

            // 固定测试库，不允许从正式配置读取地址
            dataSource.setUrl(
                    "jdbc:mysql://127.0.0.1:3306/healthpilot_test_db"
            );

            dataSource.setUsername(username);
            dataSource.setPassword(password);

            return dataSource;
        }

        @Bean
        public Flyway flyway(DataSource dataSource) {

            Flyway flyway = Flyway.configure()
                    .dataSource(dataSource)
                    .locations("classpath:db/migration")
                    .cleanDisabled(true)
                    .load();

            flyway.migrate();

            return flyway;
        }

        @Bean
        @DependsOn("flyway")
        public LocalContainerEntityManagerFactoryBean
        entityManagerFactory(DataSource dataSource) {

            var factory =
                    new LocalContainerEntityManagerFactoryBean();

            factory.setDataSource(dataSource);

            factory.setPackagesToScan(
                    "com.healthpilot.server.agent.entity"
            );

            factory.setJpaVendorAdapter(
                    new HibernateJpaVendorAdapter()
            );

            factory.setJpaPropertyMap(
                    Map.of(
                            "hibernate.hbm2ddl.auto", "validate",
                            "hibernate.type.json_format_mapper", "jackson3",
                            "hibernate.show_sql", "false"
                    )
            );

            return factory;
        }

        @Bean
        public JpaTransactionManager transactionManager(
                EntityManagerFactory entityManagerFactory
        ) {

            return new JpaTransactionManager(
                    entityManagerFactory
            );
        }

        @Bean
        public JdbcTemplate jdbcTemplate(
                DataSource dataSource
        ) {
            return new JdbcTemplate(dataSource);
        }

        @Bean
        public JsonMapper jsonMapper() {
            return JsonMapper.builder().build();
        }

        @Bean
        public LocalValidatorFactoryBean validator() {
            return new LocalValidatorFactoryBean();
        }

        /**
         * 禁止连接真实 Python Agent。
         */
        @Bean
        public AgentClient agentClient() {
            return mock(AgentClient.class);
        }
    }


    // =================================================
    // 测试环境初始化
    // =================================================

    @BeforeEach
    void setUp() {

        reset(agentClient);

        assertEquals(
                "healthpilot_test_db",
                jdbcTemplate.queryForObject(
                        "SELECT DATABASE()",
                        String.class
                )
        );

        String uniqueId = UUID.randomUUID().toString();

        emailA = "agent-test-a-" + uniqueId + "@example.invalid";

        emailB = "agent-test-b-" + uniqueId + "@example.invalid";

        threadId = UUID.randomUUID().toString();

        userA = createUser(emailA);

        userB = createUser(emailB);

        authenticate(userA, emailA);

        mockMvc = MockMvcBuilders
                .standaloneSetup(
                        new AgentController(agentService),
                        new AgentConversationController(
                                conversationService,
                                messageService
                        )
                )
                .setCustomArgumentResolvers(
                        new AuthenticationPrincipalArgumentResolver()
                )
                .setControllerAdvice(
                        new GlobalExceptionHandler()
                )
                .setValidator(validator)
                .build();
    }

    private Long createUser(String email) {

        jdbcTemplate.update(
                """
                INSERT INTO users (email, password_hash)
                VALUES (?, ?)
                """,
                email,
                "test-password-not-for-login"
        );

        return jdbcTemplate.queryForObject(
                "SELECT id FROM users WHERE email = ?",
                Long.class,
                email
        );
    }

    private void authenticate(Long userId, String email) {

        AuthenticatedUser user =
                new AuthenticatedUser(
                        userId,
                        email,
                        SESSION_ID
                );

        SecurityContextHolder.getContext()
                .setAuthentication(
                        new UsernamePasswordAuthenticationToken(
                                user,
                                null,
                                List.of()
                        )
                );
    }


    // =================================================
    // 测试数据清理
    // =================================================

    @AfterEach
    void tearDown() {

        SecurityContextHolder.clearContext();

        // 根据本轮生成的唯一邮箱清理测试用户。
        // 外键 CASCADE 同步清理会话和消息。
        if (emailA != null) {
            jdbcTemplate.update(
                    "DELETE FROM users WHERE email = ?",
                    emailA
            );
        }

        if (emailB != null) {
            jdbcTemplate.update(
                    "DELETE FROM users WHERE email = ?",
                    emailB
            );
        }
    }


    // =================================================
    // 公共辅助方法
    // =================================================

    private AgentChatResponse readyResponse(String content) {

        return new AgentChatResponse(
                "READY",
                threadId,
                "HEALTH_CHAT",
                content,
                List.of(),
                List.of(),
                null
        );
    }

    private void createFirstTurn() {

        when(agentClient.chat(
                userA,
                SESSION_ID,
                "你好",
                null
        )).thenReturn(
                readyResponse("您好")
        );

        agentService.chat(
                userA,
                SESSION_ID,
                new ChatRequest("你好", null)
        );
    }

    private Long countConversations(String targetThreadId) {

        return jdbcTemplate.queryForObject(
                """
                SELECT COUNT(*)
                FROM agent_conversations
                WHERE thread_id = ?
                """,
                Long.class,
                targetThreadId
        );
    }

    private Long countMessages(String targetThreadId) {

        return jdbcTemplate.queryForObject(
                """
                SELECT COUNT(*)
                FROM agent_messages m
                JOIN agent_conversations c
                  ON m.conversation_id = c.id
                WHERE c.thread_id = ?
                """,
                Long.class,
                targetThreadId
        );
    }


    // =================================================
    // 1. 数据库迁移检查
    // =================================================

    @Test
    void databaseStructureShouldBeReady() {

        Integer count = jdbcTemplate.queryForObject(
                """
                SELECT COUNT(*)
                FROM information_schema.tables
                WHERE table_schema = DATABASE()
                  AND table_name IN (
                      'agent_conversations',
                      'agent_messages'
                  )
                """,
                Integer.class
        );

        assertEquals(2, count);

        Integer migrations = jdbcTemplate.queryForObject(
                """
                SELECT COUNT(*)
                FROM flyway_schema_history
                WHERE version = '7'
                  AND success = 1
                """,
                Integer.class
        );

        assertEquals(1, migrations);

        System.out.println(
                "[PASS] Flyway V7 与数据库结构检查"
        );
    }


    // =================================================
    // 2. 创建首轮会话
    // =================================================

    @Test
    void shouldPersistFirstTurn() {

        createFirstTurn();

        assertEquals(1L, countConversations(threadId));

        assertEquals(2L, countMessages(threadId));

        MessagePageResponse page =
                messageService.listMessages(
                        userA,
                        threadId,
                        null,
                        20
                );

        assertEquals(2, page.messages().size());

        assertEquals(
                "USER",
                page.messages().get(0).role().name()
        );

        assertEquals(
                "你好",
                page.messages().get(0).content()
        );

        assertEquals(
                "ASSISTANT",
                page.messages().get(1).role().name()
        );

        assertEquals(
                "您好",
                page.messages().get(1).content()
        );

        System.out.println(
                "[PASS] 首轮会话及双向消息持久化"
        );
    }


    // =================================================
    // 3. 已有会话与游标分页
    // =================================================

    @Test
    void shouldContinueConversationAndPaginate() {

        createFirstTurn();

        when(agentClient.chat(
                userA,
                SESSION_ID,
                "继续",
                threadId
        )).thenReturn(
                readyResponse("继续回答")
        );

        agentService.chat(
                userA,
                SESSION_ID,
                new ChatRequest("继续", threadId)
        );

        assertEquals(1L, countConversations(threadId));

        assertEquals(4L, countMessages(threadId));

        MessagePageResponse latest =
                messageService.listMessages(
                        userA,
                        threadId,
                        null,
                        2
                );

        assertEquals(2, latest.messages().size());

        assertTrue(latest.hasNext());

        assertNotNull(latest.nextBeforeId());

        assertEquals(
                "继续",
                latest.messages().get(0).content()
        );

        assertEquals(
                "继续回答",
                latest.messages().get(1).content()
        );

        MessagePageResponse previous =
                messageService.listMessages(
                        userA,
                        threadId,
                        latest.nextBeforeId(),
                        2
                );

        assertEquals(2, previous.messages().size());

        assertFalse(previous.hasNext());

        assertEquals(
                "你好",
                previous.messages().get(0).content()
        );

        assertEquals(
                "您好",
                previous.messages().get(1).content()
        );

        System.out.println(
                "[PASS] 多轮会话及历史消息游标分页"
        );
    }


    // =================================================
    // 4. 会话列表、详情及重命名
    // =================================================

    @Test
    void shouldDisplayDefaultTitlesBeforeOpeningHistory() throws Exception {
        String second = UUID.randomUUID().toString();
        String other = UUID.randomUUID().toString();
        String empty = UUID.randomUUID().toString();
        messageService.saveFirstTurn(userA, threadId, null, "改善\n 睡眠", "回复",
                "HEALTH_CHAT", "READY", null);
        messageService.saveTurn(userA, threadId, "后续问题", "回复",
                "HEALTH_CHAT", "READY", null);
        String longTitle = "🙂".repeat(33);
        messageService.saveFirstTurn(userA, second, "新会话", longTitle, "回复",
                "HEALTH_CHAT", "READY", null);
        messageService.saveFirstTurn(userB, other, null, "其他用户内容", "回复",
                "HEALTH_CHAT", "READY", null);
        conversationService.createConversation(userA, empty, null);

        Map<String, String> titles = conversationService.listConversations(userA, 0, 20)
                .conversations().stream()
                .collect(java.util.stream.Collectors.toMap(
                        ConversationSummaryResponse::threadId, ConversationSummaryResponse::title));
        assertEquals(Map.of(
                threadId, "改善 睡眠", second, "🙂".repeat(32), empty, "新会话"), titles);
        assertEquals("改善 睡眠", conversationService.getConversation(userA, threadId).title());
        assertEquals("新会话", jdbcTemplate.queryForObject(
                "SELECT title FROM agent_conversations WHERE thread_id = ?", String.class, threadId));
        conversationService.renameConversation(userA, threadId, "自定义标题");
        assertEquals("自定义标题", conversationService.getConversation(userA, threadId).title());
        mockMvc.perform(get(URL))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.conversations[?(@.threadId == '" + threadId + "')].title")
                        .value(org.hamcrest.Matchers.contains("自定义标题")));
        verifyNoInteractions(agentClient);
    }

    @Test
    void shouldManageConversationThroughController()
            throws Exception {

        createFirstTurn();

        mockMvc.perform(get(URL))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andExpect(
                        jsonPath("$.data.conversations[0].threadId")
                                .value(threadId)
                );

        mockMvc.perform(get(URL + "/" + threadId))
                .andExpect(status().isOk())
                .andExpect(
                        jsonPath("$.data.threadId")
                                .value(threadId)
                );

        mockMvc.perform(
                        patch(URL + "/" + threadId)
                                .contentType("application/json")
                                .content("""
                                {"title":"测试健康会话"}
                                """)
                )
                .andExpect(status().isOk())
                .andExpect(
                        jsonPath("$.data.title")
                                .value("测试健康会话")
                );

        assertEquals(
                "测试健康会话",
                conversationService
                        .getConversation(userA, threadId)
                        .title()
        );

        mockMvc.perform(
                        get(URL + "/" + threadId + "/messages")
                )
                .andExpect(status().isOk())
                .andExpect(
                        jsonPath("$.data.messages[0].content")
                                .value("你好")
                );

        verify(agentClient, times(1)).chat(
                userA,
                SESSION_ID,
                "你好",
                null
        );

        verifyNoMoreInteractions(agentClient);

        System.out.println(
                "[PASS] 会话列表、详情、重命名与历史消息接口"
        );
    }


    // =================================================
    // 5. 用户隔离
    // =================================================

    @Test
    void shouldRejectCrossUserAccess() throws Exception {

        createFirstTurn();

        authenticate(userB, emailB);

        mockMvc.perform(get(URL))
                .andExpect(status().isOk())
                .andExpect(
                        jsonPath("$.data.conversations").isEmpty()
                );

        mockMvc.perform(get(URL + "/" + threadId))
                .andExpect(status().isNotFound());

        mockMvc.perform(
                        get(URL + "/" + threadId + "/messages")
                )
                .andExpect(status().isNotFound());

        mockMvc.perform(
                        patch(URL + "/" + threadId)
                                .contentType("application/json")
                                .content("""
                                {"title":"非法修改"}
                                """)
                )
                .andExpect(status().isNotFound());

        mockMvc.perform(delete(URL + "/" + threadId))
                .andExpect(status().isNotFound());

        mockMvc.perform(
                        post(CHAT_URL)
                                .contentType("application/json")
                                .content("""
                                {
                                    "message":"非法继续",
                                    "threadId":"%s"
                                }
                                """.formatted(threadId))
                )
                .andExpect(status().isNotFound());

        verify(agentClient, times(1)).chat(
                userA,
                SESSION_ID,
                "你好",
                null
        );

        verifyNoMoreInteractions(agentClient);

        assertEquals(2L, countMessages(threadId));

        System.out.println(
                "[PASS] 跨用户访问、修改、删除及聊天全部拒绝"
        );
    }


    // =================================================
    // 6. 逻辑删除
    // =================================================

    @Test
    void shouldRejectDeletedConversation() throws Exception {

        createFirstTurn();

        mockMvc.perform(delete(URL + "/" + threadId))
                .andExpect(status().isOk());

        mockMvc.perform(get(URL))
                .andExpect(status().isOk())
                .andExpect(
                        jsonPath("$.data.conversations").isEmpty()
                );

        mockMvc.perform(
                        get(URL + "/" + threadId + "/messages")
                )
                .andExpect(status().isNotFound());

        var exception = assertThrows(
                ResponseStatusException.class,
                () -> agentService.chat(
                        userA,
                        SESSION_ID,
                        new ChatRequest("继续", threadId)
                )
        );

        assertEquals(
                404,
                exception.getStatusCode().value()
        );

        // 逻辑删除没有物理删除消息
        assertEquals(1L, countConversations(threadId));

        assertEquals(2L, countMessages(threadId));

        verify(agentClient, times(1)).chat(
                userA,
                SESSION_ID,
                "你好",
                null
        );

        verifyNoMoreInteractions(agentClient);

        System.out.println(
                "[PASS] 逻辑删除及删除后的访问保护"
        );
    }


    // =================================================
    // 7. REVIEW 安全响应持久化
    // =================================================

    @Test
    void shouldNotPersistHiddenReviewData() {

        when(agentClient.chat(
                userA,
                SESSION_ID,
                "生成计划",
                null
        )).thenReturn(
                new AgentChatResponse(
                        "REVIEW",
                        threadId,
                        "GENERATE_PLAN",
                        "SENSITIVE_HIDDEN_DATA",
                        List.of("需要补充健康资料"),
                        List.of(
                                Map.of("secret", "hidden")
                        ),
                        Map.of("planId", 999)
                )
        );

        ChatResponse response = agentService.chat(
                userA,
                SESSION_ID,
                new ChatRequest("生成计划", null)
        );

        assertNull(response.data());

        assertTrue(response.memoryCandidates().isEmpty());

        assertNull(response.adjustmentTarget());

        MessagePageResponse page =
                messageService.listMessages(
                        userA,
                        threadId,
                        null,
                        20
                );

        MessageResponse assistant =
                page.messages().get(1);

        assertEquals(
                "REVIEW",
                assistant.responseStatus()
        );

        assertTrue(
                assistant.content()
                        .contains("需要补充健康资料")
        );

        assertFalse(
                assistant.content()
                        .contains("SENSITIVE_HIDDEN_DATA")
        );

        assertNull(assistant.responsePayload());

        Integer payloadCount =
                jdbcTemplate.queryForObject(
                        """
                        SELECT COUNT(*)
                        FROM agent_messages m
                        JOIN agent_conversations c
                          ON m.conversation_id = c.id
                        WHERE c.thread_id = ?
                          AND m.response_payload IS NOT NULL
                        """,
                        Integer.class,
                        threadId
                );

        assertEquals(0, payloadCount);

        System.out.println(
                "[PASS] REVIEW 隐藏业务数据未进入历史记录"
        );
    }


    // =================================================
    // 8. 健康计划 JSON 保存与恢复
    // =================================================

    @Test
    void shouldPersistStructuredPlan() throws Exception {

        Map<String, Object> plan = Map.of(
                "weekStartDate", "2026-12-21",
                "aiSummary", "测试健康计划",
                "items", List.of(
                        Map.of(
                                "category", "BODY",
                                "title", "测试任务",
                                "description", "仅用于数据库测试",
                                "scheduledWeekdays", "1,3,5",
                                "targetQuantity", 20,
                                "targetUnit", "分钟",
                                "sortOrder", 0
                        )
                )
        );

        when(agentClient.chat(
                userA,
                SESSION_ID,
                "制定健康计划",
                null
        )).thenReturn(
                new AgentChatResponse(
                        "READY",
                        threadId,
                        "GENERATE_PLAN",
                        plan,
                        List.of(),
                        List.of(),
                        null
                )
        );

        agentService.chat(
                userA,
                SESSION_ID,
                new ChatRequest("制定健康计划", null)
        );

        MessagePageResponse page =
                messageService.listMessages(
                        userA,
                        threadId,
                        null,
                        20
                );

        var payload =
                page.messages().get(1).responsePayload();

        assertNotNull(payload);

        assertEquals(
                "2026-12-21",
                payload.get("weekStartDate").asString()
        );

        assertEquals(
                "测试任务",
                payload.get("items")
                        .get(0)
                        .get("title")
                        .asString()
        );

        mockMvc.perform(
                        get(URL + "/" + threadId + "/messages")
                )
                .andExpect(status().isOk())
                .andExpect(
                        jsonPath(
                                "$.data.messages[1].responsePayload.items[0].title"
                        ).value("测试任务")
                );

        System.out.println(
                "[PASS] 结构化健康计划 JSON 写入、读取及接口恢复"
        );
    }


    // =================================================
    // 9. 首轮保存失败的事务原子性
    // =================================================

    @Test
    void shouldRollbackInvalidFirstTurn() {

        String failedThreadId =
                UUID.randomUUID().toString();

        assertThrows(
                RuntimeException.class,
                () -> messageService.saveFirstTurn(
                        userA,
                        failedThreadId,
                        "事务测试",
                        "测试用户消息", // 新增这个参数
                        null,
                        "HEALTH_CHAT",
                        "READY",
                        null
                )
        );

        assertEquals(
                0L,
                countConversations(failedThreadId)
        );

        assertEquals(
                0L,
                countMessages(failedThreadId)
        );

        System.out.println(
                "[PASS] 保存失败后无残留会话及消息"
        );
    }


    // =================================================
    // 10. 参数校验与统一异常
    // =================================================

    @Test
    void shouldRejectInvalidParameters() throws Exception {

        createFirstTurn();

        mockMvc.perform(
                        get(URL)
                                .param("page", "-1")
                )
                .andExpect(status().isBadRequest());

        mockMvc.perform(
                        get(URL)
                                .param("page", "abc")
                )
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value(400));

        mockMvc.perform(
                        get(URL)
                                .param("size", "0")
                )
                .andExpect(status().isBadRequest());

        mockMvc.perform(
                        get(URL + "/" + threadId + "/messages")
                                .param("beforeId", "invalid")
                )
                .andExpect(status().isBadRequest());

        mockMvc.perform(
                        patch(URL + "/" + threadId)
                                .contentType("application/json")
                                .content("""
                                {"title":"   "}
                                """)
                )
                .andExpect(status().isBadRequest());

        System.out.println(
                "[PASS] 分页、游标、标题及参数类型校验"
        );
    }


    // =================================================
    // 11. 上游失败不保存聊天记录
    // =================================================

    @Test
    void shouldNotPersistWhenAgentFails() {

        when(agentClient.chat(
                userA,
                SESSION_ID,
                "测试失败",
                null
        )).thenThrow(
                new IllegalStateException("模拟上游失败")
        );

        assertThrows(
                IllegalStateException.class,
                () -> agentService.chat(
                        userA,
                        SESSION_ID,
                        new ChatRequest("测试失败", null)
                )
        );

        Integer count =
                jdbcTemplate.queryForObject(
                        """
                        SELECT COUNT(*)
                        FROM agent_conversations
                        WHERE user_id = ?
                        """,
                        Integer.class,
                        userA
                );

        assertEquals(0, count);

        System.out.println(
                "[PASS] 上游调用失败不创建历史会话"
        );
    }
}
