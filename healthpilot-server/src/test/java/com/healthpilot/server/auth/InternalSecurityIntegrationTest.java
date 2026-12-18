package com.healthpilot.server.auth;

import com.healthpilot.server.auth.security.JwtService;
import com.healthpilot.server.auth.security.SessionService;
import com.healthpilot.server.auth.security.service.*;
import com.healthpilot.server.auth.security.service.InternalServiceAuthenticator.InternalAuthenticationContext;
import com.healthpilot.server.support.IsolatedTestInitializer;
import com.healthpilot.server.user.entity.UserEntity;
import com.healthpilot.server.user.repository.UserRepository;
import io.jsonwebtoken.Jwts;
import org.junit.jupiter.api.*;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.http.HttpMethod;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.transaction.annotation.Transactional;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.*;

import static org.hamcrest.Matchers.containsString;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
@AutoConfigureMockMvc(printOnlyOnFailure = false, print = org.springframework.boot.webmvc.test.autoconfigure.MockMvcPrint.NONE)
@Transactional
class InternalSecurityIntegrationTest {
    static final String PATH = "/internal/api/v1/health-profile";
    static final String GOALS = "/internal/api/v1/health-goals";
    @Autowired MockMvc mvc;
    @Autowired UserRepository users;
    @Autowired JwtService access;
    @Autowired SessionService sessions;
    @Autowired DelegationJwtService grants;
    @Autowired JdbcTemplate db;
    @MockitoBean RedisReplayProtection replay;
    @MockitoSpyBean InternalServiceAuthenticator authenticator;

    record Login(long id, String sid, String grant, String access) {}

    Login login() {
        long id = users.saveAndFlush(new UserEntity("internal-" + UUID.randomUUID() + "@example.com",
                "synthetic")).getId();
        String sid = sessions.createSession(id).sessionId();
        return new Login(id, sid, grants.issue(id, sid), access.generateToken(id, sid));
    }

    String service(String grant) throws Exception {
        Instant now = Instant.now();
        String hash = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                .digest(grant.getBytes(StandardCharsets.US_ASCII)));
        return Jwts.builder().issuer("healthpilot-agent").audience().add("healthpilot-java-internal")
                .and().subject("healthpilot-agent").claim("token_type", "service")
                .claim("delegation_sha256", hash).id(UUID.randomUUID().toString())
                .issuedAt(Date.from(now)).expiration(Date.from(now.plusSeconds(30)))
                .signWith(IsolatedTestInitializer.pythonTestKey(), Jwts.SIG.RS256).compact();
    }

    MockHttpServletRequestBuilder signed(String grant) throws Exception {
        return get(PATH).header("Authorization", "Bearer " + service(grant)).header("X-User-Delegation", grant);
    }

    void profile(Login user, String notes) throws Exception {
        mvc.perform(post("/api/v1/health-profile").header("Authorization", "Bearer " + user.access())
                .contentType("application/json").content("""
                  {"birthYear":1990,"heightCm":175.50,"healthNotes":"%s","timezone":"Asia/Shanghai"}
                  """.formatted(notes))).andExpect(status().isCreated());
    }

    @Test void identityOnlyFromPrincipalAndRealJavaWireTypes() throws Exception {
        assertEquals("healthpilot_test_db", db.queryForObject("SELECT DATABASE()", String.class));
        Login a = login(), b = login();
        profile(a, "测试甲");
        profile(b, "测试乙");
        mvc.perform(signed(a.grant()).param("userId", String.valueOf(b.id())))
                .andExpect(status().isOk()).andExpect(header().string("Cache-Control", containsString("no-store")))
                .andExpect(jsonPath("$.code").value(0))
                .andExpect(jsonPath("$.data.healthNotes").value("测试甲"))
                .andExpect(jsonPath("$.data.heightCm").isNumber())
                .andExpect(jsonPath("$.data.heightCm").value(175.5))
                .andExpect(jsonPath("$.data.createdAt").isString())
                .andExpect(jsonPath("$.data.updatedAt").isString())
                .andExpect(jsonPath("$.data.sleepSchedule").hasJsonPath())
                .andExpect(jsonPath("$.data.sleepSchedule").isEmpty())
                .andExpect(jsonPath("$.data.userId").doesNotExist());
        mvc.perform(signed(b.grant())).andExpect(status().isOk())
                .andExpect(jsonPath("$.data.healthNotes").value("测试乙"));
        mvc.perform(signed(a.grant())).andExpect(status().isOk());
        verify(replay, times(3)).consume(eq("healthpilot-agent"), anyString(), any());
        mvc.perform(get(PATH)).andExpect(status().isUnauthorized());
    }

    MockHttpServletRequestBuilder goals(String grant) throws Exception {
        return get(GOALS).header("Authorization", "Bearer " + service(grant))
                .header("X-User-Delegation", grant);
    }

    void addGoal(Login user, String title) throws Exception {
        mvc.perform(post("/api/v1/health-goals").header("Authorization", "Bearer " + user.access())
                .contentType("application/json").content("""
                  {"category":"EXERCISE","title":"%s","targetValue":12.5,"targetUnit":"分钟"}
                  """.formatted(title))).andExpect(status().isCreated());
    }

    @Test void chatGrantReadsOnlyOwnersActiveGoals() throws Exception {
        Login a = login(), b = login();
        String grant = grants.issueForChat(a.id(), a.sid());
        mvc.perform(goals(grant)).andExpect(status().isOk()).andExpect(jsonPath("$.data").isEmpty());
        addGoal(a, "甲目标");
        addGoal(b, "乙目标");
        for (String state : List.of("PAUSED", "COMPLETED", "CANCELLED")) {
            addGoal(a, state);
            assertEquals(1, db.update("UPDATE health_goals SET status=? WHERE user_id=? AND title=?",
                    state, a.id(), state));
        }
        mvc.perform(goals(grant).param("userId", String.valueOf(b.id())).param("status", "PAUSED"))
                .andExpect(status().isOk()).andExpect(header().string("Cache-Control", containsString("no-store")))
                .andExpect(jsonPath("$.data.length()").value(1))
                .andExpect(jsonPath("$.data[0].title").value("甲目标"))
                .andExpect(jsonPath("$.data[0].status").value("ACTIVE"))
                .andExpect(jsonPath("$.data[0].targetValue").value(12.5))
                .andExpect(jsonPath("$.data[0].userId").doesNotExist());
        verify(replay, times(2)).consume(eq("healthpilot-agent"), anyString(), any());
        sessions.revokeSession(a.sid(), a.id());
        mvc.perform(goals(grant)).andExpect(status().isUnauthorized());
    }

    @Test void goalEndpointRequiresServiceAndSeparateReadScope() throws Exception {
        Login user = login();
        String grant = grants.issueForChat(user.id(), user.sid());
        mvc.perform(get(GOALS).header("Authorization", "Bearer " + user.access())
                .header("X-User-Delegation", grant)).andExpect(status().isUnauthorized());
        mvc.perform(goals(user.grant())).andExpect(status().isForbidden());
        mvc.perform(post(GOALS).header("Authorization", "Bearer " + service(grant))
                .header("X-User-Delegation", grant)).andExpect(status().isForbidden());
        doReturn(new InternalAuthenticationContext("agent", user.id(), user.sid(),
                "health-goals:read", "s", Instant.MAX, "d", Instant.MAX))
                .when(authenticator).authenticate(anyString(), anyString());
        mvc.perform(signed(grant)).andExpect(status().isForbidden());
        mvc.perform(goals(grant)).andExpect(status().isOk());
    }

    @Test void business404Stays404() throws Exception {
        mvc.perform(signed(login().grant())).andExpect(status().isNotFound());
    }

    @Test void mismatchedDelegationAndSessionsDoNotConsume() throws Exception {
        Login a = login(), b = login();
        mvc.perform(get(PATH).header("Authorization", "Bearer " + service(a.grant()))
                .header("X-User-Delegation", b.grant())).andExpect(status().isUnauthorized());
        mvc.perform(signed(grants.issue(a.id(), b.sid()))).andExpect(status().isUnauthorized());
        mvc.perform(signed(grants.issue(a.id(), UUID.randomUUID().toString()))).andExpect(status().isUnauthorized());
        verifyNoInteractions(replay);
    }

    @ParameterizedTest @ValueSource(strings={"logout","all","expired"})
    void revokedSessionStopsBeforeRedis(String action) throws Exception {
        Login user = login();
        switch(action) {
            case "logout" -> sessions.revokeSession(user.sid(), user.id());
            case "all" -> sessions.revokeAllSessions(user.id());
            case "expired" -> db.update("UPDATE auth_sessions SET expires_at = ? WHERE id = ?",
                    java.sql.Timestamp.valueOf(java.time.LocalDateTime.now(java.time.ZoneOffset.UTC)
                            .minusMinutes(1)), user.sid());
        }
        assertFalse(sessions.isSessionActive(user.sid(), user.id()));
        mvc.perform(signed(user.grant())).andExpect(status().isUnauthorized());
        verifyNoInteractions(replay);
    }

    @Test void accessAndServiceHaveSeparateChains() throws Exception {
        Login user = login();
        mvc.perform(get(PATH).header("Authorization", "Bearer " + user.access())
                .header("X-User-Delegation", user.grant())).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/v1/health-profile").header("Authorization", "Bearer " + service(user.grant())))
                .andExpect(status().isUnauthorized());
        mvc.perform(get("/api/v1/health")).andExpect(status().isOk());
        verifyNoInteractions(replay);
    }

    @ParameterizedTest @ValueSource(strings={"POST","PATCH","DELETE"})
    void exactPathAndMethodOnly(String method) throws Exception {
        Login user = login();
        mvc.perform(request(HttpMethod.valueOf(method), PATH)
                .header("Authorization", "Bearer " + service(user.grant()))
                .header("X-User-Delegation", user.grant())).andExpect(status().isForbidden());
        mvc.perform(get("/internal/not-open").header("Authorization", "Bearer " + service(user.grant()))
                .header("X-User-Delegation", user.grant())).andExpect(status().isForbidden());
    }

    @Test void scopeStillRequiredAfterAuthentication() throws Exception {
        // 验签固定要求只读权限。仅替代已认证结果，独立验证真实授权过滤链。
        doReturn(new InternalAuthenticationContext("agent", 1L, UUID.randomUUID().toString(),
                "different", "s", Instant.MAX, "d", Instant.MAX))
                .when(authenticator).authenticate(anyString(), anyString());
        mvc.perform(signed(login().grant())).andExpect(status().isForbidden());
    }

    @Test void unavailableDependenciesDoNotReachController() throws Exception {
        Login user = login();
        doThrow(new RedisReplayProtection.ReplayProtectionUnavailableException("synthetic"))
                .when(replay).consume(anyString(), anyString(), any());
        mvc.perform(signed(user.grant())).andExpect(status().isServiceUnavailable());
        doThrow(new DataAccessResourceFailureException("synthetic"))
                .when(authenticator).authenticate(anyString(), anyString());
        mvc.perform(signed(user.grant())).andExpect(status().isServiceUnavailable());
        verify(replay).consume(anyString(), anyString(), any());
    }
}
