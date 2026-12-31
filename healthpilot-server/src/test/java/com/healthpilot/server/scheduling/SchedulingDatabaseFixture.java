package com.healthpilot.server.scheduling;

import com.healthpilot.server.healthplan.dto.ConfirmHealthPlanRequest;
import com.healthpilot.server.healthplan.dto.HealthPlanItemInput;
import com.healthpilot.server.healthplan.dto.HealthPlanResponse;
import com.healthpilot.server.healthplan.dto.SaveHealthPlanDraftRequest;
import com.healthpilot.server.healthplan.service.HealthPlanService;
import com.healthpilot.server.scheduling.dto.UpdateHealthReminderSettingsRequest;
import com.healthpilot.server.scheduling.repository.HealthTaskScheduleRepository;
import com.healthpilot.server.scheduling.service.HealthReminderSettingsService;
import com.healthpilot.server.user.entity.UserEntity;
import com.healthpilot.server.user.repository.UserRepository;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;

import java.math.BigDecimal;
import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.Mockito.when;

@SpringBootTest(properties = {"healthpilot.scheduling.enabled=false", "healthpilot.scheduling.initialize-on-startup=false"})
abstract class SchedulingDatabaseFixture {
    static final LocalDate WEEK = LocalDate.of(2026, 10, 26);
    static final Instant START = Instant.parse("2026-10-26T07:00:00Z");

    @Autowired JdbcTemplate db;
    @Autowired UserRepository users;
    @Autowired HealthPlanService plans;
    @Autowired HealthReminderSettingsService settings;
    @Autowired HealthTaskScheduleRepository schedules;
    @MockitoBean(name = "healthSchedulingClock") Clock clock;

    private final List<Long> testUsers = new ArrayList<>();
    private final List<Long> testRegions = new ArrayList<>();
    long user;

    @BeforeEach
    void initSchedulingFixture() {
        assertEquals("healthpilot_test_db", db.queryForObject("SELECT DATABASE()", String.class));
        when(clock.getZone()).thenReturn(ZoneOffset.UTC);
        setTime(START);
        user = anotherUser();
    }

    @AfterEach
    void cleanSchedulingFixture() {
        for (long id : testUsers) {
            db.update("DELETE FROM users WHERE id = ?", id);
        }
        for (int index = testRegions.size() - 1; index >= 0; index--) {
            db.update("DELETE FROM geo_regions WHERE id = ?", testRegions.get(index));
        }
    }

    long anotherUser() {
        long id = users.saveAndFlush(new UserEntity("schedule-" + UUID.randomUUID() + "@example.invalid", "synthetic")).getId();
        testUsers.add(id);
        return id;
    }

    void setTime(Instant instant) {
        when(clock.instant()).thenReturn(instant);
    }

    long geoRegion(Long parentId, String level, String timezone) {
        String key = "schedule-" + UUID.randomUUID();
        db.update("""
                INSERT INTO geo_regions (region_key, parent_id, level, country_code, source, name,
                    latitude, longitude, timezone, selectable, enabled, dataset_version)
                VALUES (?, ?, ?, 'CN', 'TEST', ?, ?, ?, ?, ?, TRUE, 'schedule-test')
                """, key, parentId, level, key, parentId == null ? null : 31.22,
                parentId == null ? null : 121.47, timezone, parentId != null);
        long id = db.queryForObject("SELECT id FROM geo_regions WHERE region_key = ?", Long.class, key);
        testRegions.add(id);
        return id;
    }

    SaveHealthPlanDraftRequest draft(HealthPlanItemInput... items) {
        return new SaveHealthPlanDraftRequest(WEEK, "合成计划", List.of(items));
    }

    HealthPlanItemInput item(String category, String weekdays, int order) {
        return new HealthPlanItemInput(category, "合成任务 " + order, "合成说明", weekdays,
                BigDecimal.ONE, "次", order);
    }

    HealthPlanResponse confirm(long owner, HealthPlanItemInput... items) {
        var saved = plans.saveDraft(owner, draft(items));
        return plans.confirm(owner, saved.id(), new ConfirmHealthPlanRequest(saved.version()));
    }

    UpdateHealthReminderSettingsRequest reminder(boolean enabled, String zone, String time, Long version) {
        var value = LocalTime.parse(time);
        return new UpdateHealthReminderSettingsRequest(enabled, zone, value, value, value, value, value, version);
    }
}
