package com.healthpilot.server.scheduling;

import com.healthpilot.server.healthplan.dto.ConfirmHealthPlanRequest;
import com.healthpilot.server.scheduling.dto.UpdateHealthReminderSettingsRequest;
import com.healthpilot.server.scheduling.entity.HealthTaskScheduleEntity;
import com.healthpilot.server.scheduling.enums.HealthTaskScheduleStatus;
import com.healthpilot.server.scheduling.runner.HealthTaskInitializationRunner;
import com.healthpilot.server.healthplan.repository.HealthPlanRepository;
import com.healthpilot.server.scheduling.service.HealthTaskScheduleService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.DefaultApplicationArguments;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.time.Instant;
import java.time.LocalDateTime;
import java.time.LocalTime;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;

class HealthTaskScheduleModuleTest extends SchedulingDatabaseFixture {
    @Autowired HealthTaskScheduleService synchronization;
    @Autowired HealthPlanRepository planRepository;
    @Autowired PlatformTransactionManager transactions;

    @Test
    void draftDoesNotScheduleAndConfirmedWeekdaysRemainUnique() {
        var saved = plans.saveDraft(user, draft(item("BODY", "1,3,7", 0)));
        long item = saved.items().get(0).id();
        assertTrue(schedules.findByPlanItemIdIn(List.of(item)).isEmpty());
        var confirmed = plans.confirm(user, saved.id(), new ConfirmHealthPlanRequest(saved.version()));
        assertEquals("CONFIRMED", confirmed.status());
        assertThrows(RuntimeException.class, () -> plans.confirm(user, saved.id(), new ConfirmHealthPlanRequest(confirmed.version())));
        var initializer = new HealthTaskInitializationRunner(planRepository, synchronization, clock);
        initializer.run(new DefaultApplicationArguments());
        initializer.run(new DefaultApplicationArguments());
        var tasks = schedules.findByPlanItemIdIn(List.of(item));
        assertEquals(List.of(WEEK, WEEK.plusDays(2), WEEK.plusDays(6)),
                tasks.stream().map(HealthTaskScheduleEntity::getScheduledDate).sorted().toList());
        assertTrue(tasks.stream().allMatch(task -> task.getStatus() == HealthTaskScheduleStatus.WAITING_CONFIGURATION));
    }

    @Test
    void confirmationAndScheduleShareOneTransaction() {
        var saved = plans.saveDraft(user, draft(item("BODY", "1", 0)));
        long item = saved.items().get(0).id();
        new TransactionTemplate(transactions).executeWithoutResult(transaction -> {
            plans.confirm(user, saved.id(), new ConfirmHealthPlanRequest(saved.version()));
            assertEquals(1, schedules.findByPlanItemIdIn(List.of(item)).size());
            transaction.setRollbackOnly();
        });
        assertEquals("DRAFT", plans.getByWeek(user, WEEK).status());
        assertTrue(schedules.findByPlanItemIdIn(List.of(item)).isEmpty());

        long other = anotherUser();
        var approved = new TransactionTemplate(transactions).execute(transaction ->
                plans.applyApprovedPlan(other, null, null, draft(item("DIET", "2", 0))).orElseThrow());
        assertNotNull(approved);
        assertEquals(WEEK.plusDays(1), schedules.findByPlanItemIdIn(List.of(approved.items().get(0).id()))
                .get(0).getScheduledDate());
    }

    @Test
    void fiveCategoryTimesAndExpiredOccurrenceRespectSettings() {
        var first = settings.updateMySettings(user, new UpdateHealthReminderSettingsRequest(true, "Europe/Paris",
                LocalTime.of(9, 0), LocalTime.of(10, 0), LocalTime.of(11, 0),
                LocalTime.of(12, 0), LocalTime.of(13, 0), null));
        var confirmed = confirm(user, item("BODY", "1", 0), item("MENTAL", "1", 1), item("DIET", "1", 2),
                item("SLEEP", "1", 3), item("GOAL", "1", 4));
        var ids = confirmed.items().stream().map(it -> it.id()).toList();
        var initial = schedules.findByPlanItemIdIn(ids);
        assertEquals(List.of(9, 10, 11, 12, 13), initial.stream().map(t -> t.getScheduledTime().getHour()).sorted().toList());
        assertTrue(initial.stream().allMatch(t -> t.getTimezoneId().equals("Europe/Paris")));
        setTime(Instant.parse("2026-10-27T01:00:00Z"));
        settings.updateMySettings(user, reminder(true, "Europe/Paris", "15:00", first.version()));
        assertTrue(schedules.findByPlanItemIdIn(ids).stream().allMatch(t -> t.getStatus() == HealthTaskScheduleStatus.EXPIRED));
    }

    @Test
    void overlapUsesEarlierOffsetAndLateReminderStopsAtLocalMidnight() {
        var first = settings.updateMySettings(user, reminder(true, "Europe/Paris", "23:55", null));
        var result = confirm(user, item("BODY", "1", 0));
        var task = schedules.findByPlanItemIdIn(List.of(result.items().get(0).id())).get(0);
        assertEquals(LocalDateTime.parse("2026-10-26T23:00:00"), task.getExpiresAtUtc());
        settings.updateMySettings(user, reminder(false, "Europe/Paris", "23:55", first.version()));
        assertEquals(HealthTaskScheduleStatus.DISABLED, schedules.findById(task.getId()).orElseThrow().getStatus());

        long other = anotherUser();
        settings.updateMySettings(other, reminder(true, "America/New_York", "01:30", null));
        var dst = confirm(other, item("BODY", "7", 0));
        var dstTask = schedules.findByPlanItemIdIn(List.of(dst.items().get(0).id())).get(0);
        assertEquals(LocalDateTime.parse("2026-11-01T05:30:00"), dstTask.getScheduledAtUtc());
    }
}
