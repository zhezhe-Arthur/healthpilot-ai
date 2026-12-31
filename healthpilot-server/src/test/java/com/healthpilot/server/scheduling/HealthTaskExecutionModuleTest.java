package com.healthpilot.server.scheduling;

import com.healthpilot.server.auth.security.service.ServiceJwtIssuer;
import com.healthpilot.server.location.dto.InternalUserLocationResponse;
import com.healthpilot.server.location.dto.UserLocationRequest;
import com.healthpilot.server.location.service.UserLocationService;
import com.healthpilot.server.scheduling.client.ReminderEnvironmentClient;
import com.healthpilot.server.scheduling.dto.HealthTaskClaim;
import com.healthpilot.server.scheduling.dto.ReminderEnvironmentResponse;
import com.healthpilot.server.scheduling.enums.HealthNotificationType;
import com.healthpilot.server.scheduling.enums.HealthReminderCategory;
import com.healthpilot.server.scheduling.enums.HealthTaskScheduleStatus;
import com.healthpilot.server.scheduling.executor.DefaultHealthTaskExecutor;
import com.healthpilot.server.scheduling.executor.HealthTaskExecutor;
import com.healthpilot.server.scheduling.scheduler.HealthTaskScheduler;
import com.healthpilot.server.scheduling.service.HealthNotificationComposer;
import com.healthpilot.server.scheduling.service.HealthTaskClaimService;
import com.healthpilot.server.scheduling.service.HealthTaskExecutionService;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.*;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

class HealthTaskExecutionModuleTest {
    private static final InternalUserLocationResponse.Location LOCATION = new InternalUserLocationResponse.Location(
            "sample", "合成地点", "测试国家", "US", null, null, 40.0, -74.0, "America/New_York");

    @Test
    void longDescriptionCannotClipAlertAndUnknownIsDistinctFromNoAlert() {
        var composer = new HealthNotificationComposer();
        var active = new ReminderEnvironmentResponse("sample", "PARTIAL", "晴", null, null, null, null, null, true);
        var draft = composer.compose("测试", "很长".repeat(700), true, active);
        assertEquals(HealthNotificationType.ENVIRONMENT_CAUTION, draft.type());
        assertEquals(1000, draft.content().codePointCount(0, draft.content().length()));
        assertTrue(draft.content().endsWith("再决定是否进行户外活动。"));
        var unavailable = composer.compose("测试", null, true, null);
        assertEquals(HealthNotificationType.ENVIRONMENT_UNAVAILABLE, unavailable.type());
        assertTrue(unavailable.content().contains("气象预警状态未知"));
        var clear = new ReminderEnvironmentResponse("sample", "PARTIAL", null, null, null, null, null, null, false);
        assertFalse(composer.compose("测试", null, true, clear).content().contains("气象预警状态未知"));
    }

    @ParameterizedTest
    @EnumSource(HealthReminderCategory.class)
    void onlyEnvironmentCategoriesUseClient(HealthReminderCategory category) {
        boolean needsEnvironment = category == HealthReminderCategory.BODY || category == HealthReminderCategory.MENTAL;
        var service = mock(HealthTaskExecutionService.class);
        var environment = mock(ReminderEnvironmentClient.class);
        var claim = new HealthTaskClaim(1L, "claim", 1, LocalDateTime.of(2026, 10, 26, 7, 5));
        var context = new HealthTaskExecutionService.ExecutionContext(claim, 2L, 3L, 0L, 4L,
                LocalDate.of(2026, 10, 26), category, "标题", null, needsEnvironment,
                new HealthTaskExecutionService.LocationSnapshot(1L, 0L, LOCATION));
        when(service.prepare(claim)).thenReturn(Optional.of(context));
        new DefaultHealthTaskExecutor(service, environment, new HealthNotificationComposer()).execute(claim);
        verify(environment, times(needsEnvironment ? 1 : 0)).collect(2L, LOCATION);
        verify(service).complete(eq(context), argThat(draft -> draft.type() == (needsEnvironment
                ? HealthNotificationType.ENVIRONMENT_UNAVAILABLE : HealthNotificationType.TASK_REMINDER)));
    }

    @Test
    void clientRejectsInconsistentPayloadAndAcceptsExplicitNoAlert() {
        var builder = RestClient.builder().baseUrl("http://127.0.0.1:8000");
        var server = MockRestServiceServer.bindTo(builder).build();
        var issuer = mock(ServiceJwtIssuer.class);
        when(issuer.issueForScheduledEnvironment(7L)).thenReturn("signed-test-token");
        var client = new ReminderEnvironmentClient(builder.build(), issuer);
        var uri = "http://127.0.0.1:8000/internal/api/v1/environment/reminder";
        server.expect(requestTo(uri)).andExpect(header("Authorization", "Bearer signed-test-token"))
                .andRespond(withSuccess("""
                        {"region_key":"sample","status":"COMPLETE","alert_present":false}
                        """, MediaType.APPLICATION_JSON));
        server.expect(requestTo(uri)).andRespond(withSuccess("""
                {"region_key":"sample","status":"PARTIAL","alert_present":false}
                """, MediaType.APPLICATION_JSON));
        assertNull(client.collect(7L, LOCATION));
        assertEquals(Boolean.FALSE, client.collect(7L, LOCATION).alert_present());
        server.verify();
    }

    @Test
    void schedulerDoesNotQueueBeyondFourWorkers() {
        var pool = mock(ThreadPoolTaskExecutor.class);
        var claims = mock(HealthTaskClaimService.class);
        var pending = new ArrayList<Runnable>();
        doAnswer(call -> { pending.add(call.getArgument(0)); return null; }).when(pool).execute(any(Runnable.class));
        var scheduler = new HealthTaskScheduler(claims, mock(HealthTaskExecutor.class), pool);
        scheduler.poll();
        scheduler.poll();
        assertEquals(4, pending.size());
        pending.get(0).run();
        scheduler.poll();
        assertEquals(5, pending.size());
    }
}

class HealthTaskExecutionDatabaseTest extends SchedulingDatabaseFixture {
    @Autowired HealthTaskClaimService claims;
    @Autowired HealthTaskExecutionService execution;
    @Autowired UserLocationService locations;
    final Instant due = Instant.parse("2026-10-26T08:00:00Z");

    @Test
    void concurrentTransactionsClaimOnceAndRecoveredLeaseRejectsOldToken() throws Exception {
        settings.updateMySettings(user, reminder(true, "UTC", "08:00", null));
        confirm(user, item("BODY", "1", 0));
        assertTrue(claims.claimNext().isEmpty());
        setTime(due);
        var gate = new CyclicBarrier(2);
        var workers = Executors.newFixedThreadPool(2);
        HealthTaskClaim first;
        try {
            var a = workers.submit(() -> { gate.await(5, TimeUnit.SECONDS); return claims.claimNext(); });
            var b = workers.submit(() -> { gate.await(5, TimeUnit.SECONDS); return claims.claimNext(); });
            var results = List.of(a.get(10, TimeUnit.SECONDS), b.get(10, TimeUnit.SECONDS));
            assertEquals(1, results.stream().filter(Optional::isPresent).count());
            first = results.stream().flatMap(Optional::stream).findFirst().orElseThrow();
        } finally {
            workers.shutdownNow();
        }
        var snapshot = execution.prepare(first).orElseThrow();
        assertEquals(1, first.attemptCount());
        assertEquals(LocalDateTime.parse("2026-10-26T08:04"), first.leaseExpiresAtUtc());
        setTime(due.plusSeconds(240));
        assertEquals(1, claims.recoverExpiredLeases());
        var next = claims.claimNext().orElseThrow();
        assertEquals(first.scheduleId(), next.scheduleId());
        assertNotEquals(first.claimToken(), next.claimToken());
        assertEquals(2, next.attemptCount());
        assertFalse(claims.recordFailure(first));
        assertFalse(execution.complete(snapshot, simpleDraft()));
        var retry = execution.prepare(next).orElseThrow();
        assertTrue(execution.complete(retry, simpleDraft()));
        assertFalse(execution.complete(retry, simpleDraft()));
        assertEquals(1, notifications(next));
    }

    @Test
    void retriesAtThirtySecondsAndTwoMinutesThenFails() {
        settings.updateMySettings(user, reminder(true, "UTC", "08:00", null));
        confirm(user, item("DIET", "1", 0));
        setTime(due);
        var first = claims.claimNext().orElseThrow();
        assertTrue(claims.recordFailure(first));
        setTime(due.plusSeconds(29));
        assertTrue(claims.claimNext().isEmpty());
        setTime(due.plusSeconds(30));
        var second = claims.claimNext().orElseThrow();
        assertTrue(claims.recordFailure(second));
        setTime(due.plusSeconds(149));
        assertTrue(claims.claimNext().isEmpty());
        setTime(due.plusSeconds(150));
        var third = claims.claimNext().orElseThrow();
        assertEquals(3, third.attemptCount());
        assertTrue(claims.recordFailure(third));
        assertEquals(HealthTaskScheduleStatus.FAILED, schedules.findById(third.scheduleId()).orElseThrow().getStatus());
    }

    @Test
    void notificationInsertRollsBackIfLeaseExpiresBeforeStateUpdate() {
        settings.updateMySettings(user, reminder(true, "UTC", "08:00", null));
        confirm(user, item("DIET", "1", 0));
        setTime(due);
        var claim = claims.claimNext().orElseThrow();
        var context = execution.prepare(claim).orElseThrow();
        when(clock.instant()).thenReturn(due, due, due.plusSeconds(240));
        assertThrows(IllegalStateException.class, () -> execution.complete(context, simpleDraft()));
        assertEquals(0, notifications(claim));
        assertEquals(HealthTaskScheduleStatus.PROCESSING, schedules.findById(claim.scheduleId()).orElseThrow().getStatus());
    }

    @Test
    void changingRegionWithoutChangingTimezoneInvalidatesOldEnvironment() {
        long country = geoRegion(null, "COUNTRY", null);
        long firstRegion = geoRegion(country, "CITY", "Asia/Shanghai");
        long secondRegion = geoRegion(country, "CITY", "Asia/Shanghai");
        settings.updateMySettings(user, reminder(true, null, "16:00", null));
        var plan = confirm(user, item("BODY", "1", 0));
        long scheduleId = schedules.findByPlanItemIdIn(List.of(plan.items().get(0).id())).get(0).getId();
        assertEquals(HealthTaskScheduleStatus.WAITING_CONFIGURATION, schedules.findById(scheduleId).orElseThrow().getStatus());
        locations.setMyLocation(user, new UserLocationRequest(firstRegion));
        assertEquals("Asia/Shanghai", schedules.findById(scheduleId).orElseThrow().getTimezoneId());
        setTime(due);
        var claim = claims.claimNext().orElseThrow();
        var context = execution.prepare(claim).orElseThrow();
        assertTrue(context.environmentRequired());
        assertEquals(firstRegion, context.location().regionId());
        locations.setMyLocation(user, new UserLocationRequest(secondRegion));
        assertEquals(claim.claimToken(), schedules.findById(scheduleId).orElseThrow().getClaimToken());
        assertThrows(IllegalStateException.class, () -> execution.complete(context, simpleDraft()));
        assertEquals(0, notifications(claim));
    }

    @Test
    void expiredTaskCannotBeClaimed() {
        settings.updateMySettings(user, reminder(true, "UTC", "08:00", null));
        var plan = confirm(user, item("DIET", "1", 0));
        setTime(due.plusSeconds(86400));
        assertTrue(claims.claimNext().isEmpty());
        assertEquals(1, claims.expirePendingTasks());
        assertEquals(HealthTaskScheduleStatus.EXPIRED,
                schedules.findByPlanItemIdIn(List.of(plan.items().get(0).id())).get(0).getStatus());
    }

    private HealthNotificationComposer.NotificationDraft simpleDraft() {
        return new HealthNotificationComposer.NotificationDraft(HealthNotificationType.TASK_REMINDER, "测试", "测试数据");
    }

    private int notifications(HealthTaskClaim claim) {
        return db.queryForObject("SELECT COUNT(*) FROM health_notifications WHERE schedule_id = ?", Integer.class,
                claim.scheduleId());
    }
}
