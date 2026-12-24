package com.healthpilot.server.location;

import com.jayway.jsonpath.JsonPath;

import com.healthpilot.server.auth.security.JwtService;
import com.healthpilot.server.auth.security.SessionService;
import com.healthpilot.server.auth.security.service.DelegationJwtService;
import com.healthpilot.server.auth.security.service.RedisReplayProtection;
import com.healthpilot.server.geo.importer.support.GeoAliasNormalizer;
import com.healthpilot.server.support.IsolatedTestInitializer;
import com.healthpilot.server.user.entity.UserEntity;
import com.healthpilot.server.user.repository.UserRepository;

import io.jsonwebtoken.Jwts;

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
import org.springframework.transaction.annotation.Transactional;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.sql.Timestamp;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.Date;
import java.util.HexFormat;
import java.util.List;
import java.util.Set;
import java.util.Map;
import java.util.UUID;

import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.nullValue;
import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

/**
 * 用户所在地管理及 Python 内部所在地接口集中验收。
 *
 * 只使用 healthpilot_test_db 与测试密钥，
 * 地理样本由本类在事务内写入并随事务回滚。
 */
@SpringBootTest
@AutoConfigureMockMvc(print = MockMvcPrint.NONE)
@Transactional
class InternalUserLocationTest {

    private static final String INTERNAL = "/internal/api/v1/user-location";

    private static final String MINE = "/api/v1/user-location";

    private static final String PROFILE =
            "/internal/api/v1/health-profile";

    private static final String GOALS = "/internal/api/v1/health-goals";

    @Autowired
    private MockMvc mvc;

    @Autowired
    private UserRepository users;

    @Autowired
    private JwtService access;

    @Autowired
    private SessionService sessions;

    @Autowired
    private DelegationJwtService grants;

    @Autowired
    private JdbcTemplate db;

    @MockitoBean
    private RedisReplayProtection replay;

    private long country;

    private long province;

    private long city;

    private long district;

    private long disabledCity;

    private long tokyo;

    @BeforeEach
    void seed() {

        assertEquals(
                "healthpilot_test_db",
                db.queryForObject("SELECT DATABASE()", String.class),
                "集成测试必须连接测试库"
        );

        country = region(
                "test-loc-cn", null, "COUNTRY", "CN",
                "中国", null, null, false, true
        );

        province = region(
                "test-loc-cn-gd", country, "PROVINCE", "CN",
                "广东省", null, null, false, true
        );

        city = region(
                "test-loc-cn-gd-sz", province, "CITY", "CN",
                "深圳市", 22.5455, 114.0545, true, true
        );

        district = region(
                "test-loc-cn-gd-sz-ns", city, "DISTRICT", "CN",
                "南山区", 22.5333, 113.9304, true, true
        );

        disabledCity = region(
                "test-loc-cn-gd-zh", province, "CITY", "CN",
                "珠海市", 22.2707, 113.5767, false, false
        );

        long japan = region(
                "test-loc-jp", null, "COUNTRY", "JP",
                "日本", null, null, false, true
        );

        tokyo = region(
                "test-loc-jp-tokyo", japan, "CITY", "JP",
                "东京", 35.6895, 139.6917, true, true
        );
    }

    // ==========================================
    // 1. 用户所在地管理
    // ==========================================

    @Test
    void firstSaveThenUpdateKeepsOneRecord() throws Exception {

        Login user = login();

        mvc.perform(put(MINE)
                        .header("Authorization", "Bearer " + user.access())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"regionId\":" + city + "}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andExpect(jsonPath("$.data.configured").value(true))
                .andExpect(jsonPath("$.data.available").value(true))
                .andExpect(jsonPath("$.data.regionId").value((int) city))
                .andExpect(jsonPath("$.data.location.region.regionKey").value("test-loc-cn-gd-sz"))
                .andExpect(jsonPath("$.data.location.fullName").value("中国 / 广东省 / 深圳市"))
                .andExpect(jsonPath("$.data.location.timezone").value("Asia/Shanghai"))
                .andExpect(jsonPath("$.data.version").value(0));

        mvc.perform(get(MINE).header("Authorization", "Bearer " + user.access()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.available").value(true))
                .andExpect(jsonPath("$.data.regionId").value((int) city));

        mvc.perform(put(MINE)
                        .header("Authorization", "Bearer " + user.access())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"regionId\":" + district + "}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.regionId").value((int) district))
                .andExpect(jsonPath("$.data.location.fullName")
                        .value("中国 / 广东省 / 深圳市 / 南山区"))
                .andExpect(jsonPath("$.data.version").value(1));

        assertEquals(
                1,
                db.queryForObject(
                        "SELECT COUNT(*) FROM user_locations WHERE user_id = ?",
                        Integer.class,
                        user.id()
                ),
                "每个用户只保留一条所在地记录"
        );

        assertEquals(
                List.of(district),
                db.queryForList(
                        "SELECT region_id FROM user_locations WHERE user_id = ?",
                        Long.class,
                        user.id()
                )
        );
    }

    @Test
    void readsNotConfiguredStateBeforeFirstSave() throws Exception {

        Login user = login();

        mvc.perform(get(MINE).header("Authorization", "Bearer " + user.access()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.configured").value(false))
                .andExpect(jsonPath("$.data.available").value(false))
                .andExpect(jsonPath("$.data.regionId").value(nullValue()))
                .andExpect(jsonPath("$.data.location").value(nullValue()));
    }

    @Test
    void rejectsUnknownDisabledOrUnselectableRegion() throws Exception {

        Login user = login();

        for (long invalid : new long[]{999_999_999L, disabledCity, country, province}) {

            mvc.perform(put(MINE)
                            .header("Authorization", "Bearer " + user.access())
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("{\"regionId\":" + invalid + "}"))
                    .andExpect(status().isBadRequest());
        }

        for (String body : List.of("{}", "{\"regionId\":null}", "{\"regionId\":0}", "{\"regionId\":-5}")) {

            mvc.perform(put(MINE)
                            .header("Authorization", "Bearer " + user.access())
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(body))
                    .andExpect(status().isBadRequest());
        }

        assertEquals(
                0,
                db.queryForObject(
                        "SELECT COUNT(*) FROM user_locations WHERE user_id = ?",
                        Integer.class,
                        user.id()
                ),
                "非法区域不得写入所在地"
        );
    }

    @Test
    void keepsRecordButReportsUnavailableAfterRegionDisabled() throws Exception {

        Login user = login();

        setLocation(user, city);

        // 区域从正式地理库停用：同步取消可选状态。
        assertEquals(1, db.update(
                "UPDATE geo_regions SET enabled = FALSE, selectable = FALSE WHERE id = ?",
                city
        ));

        mvc.perform(get(MINE).header("Authorization", "Bearer " + user.access()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.configured").value(true))
                .andExpect(jsonPath("$.data.available").value(false))
                .andExpect(jsonPath("$.data.regionId").value((int) city))
                .andExpect(jsonPath("$.data.location").value(nullValue()));

        assertEquals(
                1,
                db.queryForObject(
                        "SELECT COUNT(*) FROM user_locations WHERE user_id = ? AND region_id = ?",
                        Integer.class,
                        user.id(),
                        city
                ),
                "历史所在地记录必须保留"
        );
    }

    @Test
    void isolatesLocationsBetweenUsers() throws Exception {

        Login a = login();
        Login b = login();

        setLocation(a, city);
        setLocation(b, tokyo);

        mvc.perform(get(MINE).header("Authorization", "Bearer " + a.access()))
                .andExpect(jsonPath("$.data.location.region.regionKey").value("test-loc-cn-gd-sz"));

        mvc.perform(get(MINE).header("Authorization", "Bearer " + b.access()))
                .andExpect(jsonPath("$.data.location.region.regionKey").value("test-loc-jp-tokyo"));

        assertEquals(
                2,
                db.queryForObject("SELECT COUNT(*) FROM user_locations", Integer.class)
        );
    }

    // ==========================================
    // 2. 内部所在地接口
    // ==========================================

    @Test
    void internalReturnsMinimalLocationForChatGrant() throws Exception {

        Login user = login();

        setLocation(user, city);

        String grant = grants.issueForChat(user.id(), user.sid());

        String body = mvc.perform(internal(grant))
                .andExpect(status().isOk())
                .andExpect(header().string("Cache-Control", containsString("no-store")))
                .andExpect(jsonPath("$.code").value(0))
                .andExpect(jsonPath("$.data.configured").value(true))
                .andExpect(jsonPath("$.data.available").value(true))
                .andExpect(jsonPath("$.data.location.regionKey").value("test-loc-cn-gd-sz"))
                .andExpect(jsonPath("$.data.location.name").value("深圳市"))
                .andExpect(jsonPath("$.data.location.country").value("中国"))
                .andExpect(jsonPath("$.data.location.countryCode").value("CN"))
                .andExpect(jsonPath("$.data.location.province").value("广东省"))
                .andExpect(jsonPath("$.data.location.administrativeArea").value(nullValue()))
                .andExpect(jsonPath("$.data.location.latitude").value(22.5455))
                .andExpect(jsonPath("$.data.location.longitude").value(114.0545))
                .andExpect(jsonPath("$.data.location.timezone").value("Asia/Shanghai"))
                .andReturn().getResponse().getContentAsString();

        // 只暴露环境查询所需字段，不泄露内部标识与时间戳。
        for (String hidden : List.of(
                "userId", "regionId", "path", "confirmedAt",
                "version", "createdAt", "updatedAt", "email"
        )) {

            assertFalse(
                    body.contains("\"" + hidden + "\""),
                    "内部响应不得包含字段：" + hidden
            );
        }

        Map<String, Object> location = JsonPath.read(body, "$.data.location");

        assertEquals(
                Set.of("regionKey", "name", "country", "countryCode",
                        "province", "administrativeArea",
                        "latitude", "longitude", "timezone"),
                location.keySet(),
                "内部所在地字段必须与 Python Schema 一致"
        );
    }

    @Test
    void internalReturnsAdministrativeAreaForDistrict() throws Exception {

        Login user = login();

        setLocation(user, district);

        mvc.perform(internal(grants.issueForChat(user.id(), user.sid())))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.location.name").value("南山区"))
                .andExpect(jsonPath("$.data.location.province").value("广东省"))
                .andExpect(jsonPath("$.data.location.administrativeArea").value("深圳市"));
    }

    @Test
    void internalDistinguishesNotConfiguredAndInvalidStates() throws Exception {

        Login unset = login();

        mvc.perform(internal(grants.issueForChat(unset.id(), unset.sid())))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.configured").value(false))
                .andExpect(jsonPath("$.data.available").value(false))
                .andExpect(jsonPath("$.data.location").doesNotExist());

        Login stale = login();

        setLocation(stale, city);

        db.update("UPDATE geo_regions SET enabled = FALSE, selectable = FALSE WHERE id = ?", city);

        mvc.perform(internal(grants.issueForChat(stale.id(), stale.sid())))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.configured").value(true))
                .andExpect(jsonPath("$.data.available").value(false))
                .andExpect(jsonPath("$.data.location").doesNotExist());
    }

    @Test
    void internalRequiresUserLocationScope() throws Exception {

        Login user = login();

        setLocation(user, city);

        // 旧的单权限委托（仅画像）不得读取所在地。
        mvc.perform(internal(grants.issue(user.id(), user.sid())))
                .andExpect(status().isForbidden());

        // 聊天委托的三项权限允许读取。
        mvc.perform(internal(grants.issueForChat(user.id(), user.sid())))
                .andExpect(status().isOk());
    }

    @Test
    void internalRejectsUserAccessTokenAndUnboundDelegation() throws Exception {

        Login user = login();

        setLocation(user, city);

        mvc.perform(get(INTERNAL)
                        .header("Authorization", "Bearer " + user.access())
                        .header("X-User-Delegation", grants.issueForChat(user.id(), user.sid())))
                .andExpect(status().isUnauthorized());

        // Service JWT 绑定的委托摘要与请求头委托不一致。
        mvc.perform(get(INTERNAL)
                        .header("Authorization", "Bearer " + service(grants.issue(user.id(), user.sid())))
                        .header("X-User-Delegation", grants.issueForChat(user.id(), user.sid())))
                .andExpect(status().isUnauthorized());

        mvc.perform(get(INTERNAL)
                        .header("Authorization", "Bearer " + service(user.grant())))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void internalIgnoresQueryParametersForIdentity() throws Exception {

        Login a = login();
        Login b = login();

        setLocation(a, city);
        setLocation(b, tokyo);

        // 尝试通过查询参数指定其他用户，仍必须返回当前委托用户的数据。
        mvc.perform(internal(grants.issueForChat(a.id(), a.sid()))
                        .param("userId", String.valueOf(b.id()))
                        .param("regionId", String.valueOf(tokyo))
                        .param("user_id", String.valueOf(b.id())))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.location.regionKey").value("test-loc-cn-gd-sz"));
    }

    @Test
    void internalRejectsRevokedSession() throws Exception {

        Login user = login();

        setLocation(user, city);

        String grant = grants.issueForChat(user.id(), user.sid());

        sessions.revokeSession(user.sid(), user.id());

        mvc.perform(internal(grant)).andExpect(status().isUnauthorized());
    }

    @Test
    void internalRejectsExpiredSession() throws Exception {

        Login user = login();

        setLocation(user, city);

        db.update(
                "UPDATE auth_sessions SET expires_at = ? WHERE id = ?",
                Timestamp.valueOf(LocalDateTime.now(ZoneOffset.UTC).minusMinutes(1)),
                user.sid()
        );

        mvc.perform(internal(grants.issueForChat(user.id(), user.sid())))
                .andExpect(status().isUnauthorized());
    }

    @ParameterizedTest
    @ValueSource(strings = {"POST", "PUT", "PATCH", "DELETE"})
    void internalIsReadOnly(String method) throws Exception {

        Login user = login();

        String grant = grants.issueForChat(user.id(), user.sid());

        mvc.perform(request(
                        org.springframework.http.HttpMethod.valueOf(method), INTERNAL)
                        .header("Authorization", "Bearer " + service(grant))
                        .header("X-User-Delegation", grant))
                .andExpect(status().isForbidden());
    }

    // ==========================================
    // 3. 原有委托权限回归
    // ==========================================

    @Test
    void existingProfileAndGoalDelegationsStillWork() throws Exception {

        Login user = login();

        // 仅画像权限的旧委托仍可访问画像接口（未保存画像时为业务 404）。
        mvc.perform(get(PROFILE)
                        .header("Authorization", "Bearer " + service(user.grant()))
                        .header("X-User-Delegation", user.grant()))
                .andExpect(status().isNotFound());

        // 聊天三项权限包含目标读取。
        String grant = grants.issueForChat(user.id(), user.sid());

        mvc.perform(get(GOALS)
                        .header("Authorization", "Bearer " + service(grant))
                        .header("X-User-Delegation", grant))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data").isEmpty());

        // 聊天三项权限同样包含画像读取。
        mvc.perform(get(PROFILE)
                        .header("Authorization", "Bearer " + service(grant))
                        .header("X-User-Delegation", grant))
                .andExpect(status().isNotFound());
    }

    // ==========================================
    // 4. 测试辅助方法
    // ==========================================

    record Login(long id, String sid, String grant, String access) {
    }

    private Login login() {

        long id = users.saveAndFlush(new UserEntity(
                "location-" + UUID.randomUUID() + "@example.com",
                "synthetic"
        )).getId();

        String sid = sessions.createSession(id).sessionId();

        return new Login(id, sid, grants.issue(id, sid), access.generateToken(id, sid));
    }

    private void setLocation(Login user, long regionId) throws Exception {

        mvc.perform(put(MINE)
                        .header("Authorization", "Bearer " + user.access())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"regionId\":" + regionId + "}"))
                .andExpect(status().isOk());
    }

    private MockHttpServletRequestBuilder internal(String grant) throws Exception {

        return get(INTERNAL)
                .header("Authorization", "Bearer " + service(grant))
                .header("X-User-Delegation", grant);
    }

    private String service(String grant) throws Exception {

        Instant now = Instant.now();

        String hash = HexFormat.of().formatHex(
                MessageDigest.getInstance("SHA-256")
                        .digest(grant.getBytes(StandardCharsets.US_ASCII))
        );

        return Jwts.builder()
                .issuer("healthpilot-agent")
                .audience().add("healthpilot-java-internal").and()
                .subject("healthpilot-agent")
                .claim("token_type", "service")
                .claim("delegation_sha256", hash)
                .id(UUID.randomUUID().toString())
                .issuedAt(Date.from(now))
                .expiration(Date.from(now.plusSeconds(30)))
                .signWith(IsolatedTestInitializer.pythonTestKey(), Jwts.SIG.RS256)
                .compact();
    }

    private long region(
            String regionKey,
            Long parentId,
            String level,
            String countryCode,
            String nameZh,
            Double latitude,
            Double longitude,
            boolean selectable,
            boolean enabled
    ) {

        db.update("""
                INSERT INTO geo_regions (
                    region_key, parent_id, level, country_code,
                    source, name, name_zh, name_en,
                    latitude, longitude, timezone, population,
                    selectable, enabled, dataset_version
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                regionKey, parentId, level, countryCode,
                "TEST", nameZh, nameZh, null,
                latitude, longitude,
                latitude == null ? null : "Asia/Shanghai",
                null, selectable, enabled,
                "user-location-module-test"
        );

        db.update(
                "INSERT INTO geo_region_aliases (region_id, alias, normalized_alias)"
                        + " SELECT id, ?, ? FROM geo_regions WHERE region_key = ?",
                nameZh,
                GeoAliasNormalizer.normalize(nameZh),
                regionKey
        );

        return db.queryForObject(
                "SELECT id FROM geo_regions WHERE region_key = ?",
                Long.class,
                regionKey
        );
    }
}
