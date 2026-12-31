package com.healthpilot.server.scheduling;

import com.healthpilot.server.auth.security.JwtService;
import com.healthpilot.server.auth.security.SessionService;
import com.healthpilot.server.scheduling.entity.HealthNotificationEntity;
import com.healthpilot.server.scheduling.enums.HealthNotificationType;
import com.healthpilot.server.scheduling.repository.HealthNotificationRepository;
import com.healthpilot.server.scheduling.service.HealthNotificationService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.webmvc.test.autoconfigure.MockMvcPrint;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@AutoConfigureMockMvc(print = MockMvcPrint.NONE)
class HealthNotificationModuleTest extends SchedulingDatabaseFixture {
    private static final String NOTIFICATIONS = "/api/v1/health-notifications";
    private static final String SETTINGS = "/api/v1/health-reminder-settings";

    @Autowired MockMvc mvc;
    @Autowired JwtService jwt;
    @Autowired SessionService sessions;
    @Autowired HealthNotificationRepository repository;
    @Autowired HealthNotificationService notifications;

    @Test
    void cursorUnreadAndBatchReadAreIsolatedByOwnerAndCutoff() throws Exception {
        var own = seedNotifications(user, "1,2,3");
        long other = anotherUser();
        var foreign = seedNotifications(other, "1").get(0);
        var bearer = bearer(user, sessions.createSession(user).sessionId());
        mvc.perform(get(NOTIFICATIONS).header("Authorization", bearer).param("limit", "1"))
                .andExpect(status().isOk()).andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.data.notifications[0].id").value(own.get(2).toString()))
                .andExpect(jsonPath("$.data.notifications[0].createdAt").value(START.toString()))
                .andExpect(jsonPath("$.data.hasNext").value(true))
                .andExpect(jsonPath("$.data.nextBeforeId").value(own.get(2).toString()));
        mvc.perform(get(NOTIFICATIONS).header("Authorization", bearer)
                        .param("beforeId", own.get(2).toString()).param("limit", "1"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.notifications[0].id").value(own.get(1).toString()));
        mvc.perform(get(NOTIFICATIONS).header("Authorization", bearer).param("limit", "101"))
                .andExpect(status().isBadRequest());
        mvc.perform(patch(NOTIFICATIONS + "/" + foreign + "/read").header("Authorization", bearer))
                .andExpect(status().isNotFound());
        mvc.perform(patch(NOTIFICATIONS + "/read-all").header("Authorization", bearer)
                        .param("throughId", own.get(1).toString()))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.updatedCount").value(2));
        mvc.perform(get(NOTIFICATIONS).header("Authorization", bearer).param("unreadOnly", "true"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.notifications.length()").value(1))
                .andExpect(jsonPath("$.data.notifications[0].id").value(own.get(2).toString()));
        mvc.perform(get(NOTIFICATIONS + "/unread-count").header("Authorization", bearer))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.unreadCount").value(1));
        assertEquals(1L, notifications.getUnreadCount(other).unreadCount());
    }

    @Test
    void firstReadTimestampIsPreserved() {
        long id = seedNotifications(user, "1").get(0);
        assertEquals(START, notifications.markRead(user, id).readAt());
        setTime(START.plusSeconds(60));
        assertEquals(START, notifications.markRead(user, id).readAt());
    }

    @Test
    void settingsRequireAuthenticationAndRejectStaleVersion() throws Exception {
        mvc.perform(get(SETTINGS)).andExpect(status().isUnauthorized());
        String sessionId = sessions.createSession(user).sessionId();
        String bearer = bearer(user, sessionId);
        mvc.perform(get(SETTINGS).header("Authorization", bearer))
                .andExpect(status().isOk()).andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.data.enabled").value(true));
        String body = """
                {"enabled":true,"timezoneId":"Asia/Shanghai","bodyTime":"08:00","mentalTime":"10:00",
                 "dietTime":"12:00","sleepTime":"22:00","goalTime":"19:00"}
                """;
        mvc.perform(put(SETTINGS).header("Authorization", bearer).contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.version").value(0));
        mvc.perform(put(SETTINGS).header("Authorization", bearer).contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isConflict());
        sessions.revokeSession(sessionId, user);
        mvc.perform(get(SETTINGS).header("Authorization", bearer)).andExpect(status().isUnauthorized());
        mvc.perform(get(NOTIFICATIONS).header("Authorization", bearer)).andExpect(status().isUnauthorized());
    }

    private List<Long> seedNotifications(long owner, String weekdays) {
        var plan = confirm(owner, item("DIET", weekdays, 0));
        return schedules.findByPlanItemIdIn(List.of(plan.items().get(0).id())).stream()
                .map(task -> repository.saveAndFlush(new HealthNotificationEntity(task.getId(),
                        HealthNotificationType.TASK_REMINDER, "测试", "合成数据",
                        LocalDateTime.ofInstant(START, ZoneOffset.UTC))).getId())
                .sorted().toList();
    }

    private String bearer(long owner, String sessionId) {
        return "Bearer " + jwt.generateToken(owner, sessionId);
    }
}
