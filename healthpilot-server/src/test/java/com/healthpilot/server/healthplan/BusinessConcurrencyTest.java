package com.healthpilot.server.healthplan;

import com.healthpilot.server.healthplan.dto.*;
import com.healthpilot.server.healthplan.exception.HealthPlanBusinessException;
import com.healthpilot.server.healthplan.service.HealthPlanService;
import com.healthpilot.server.healthprofile.entity.HealthProfileEntity;
import com.healthpilot.server.healthprofile.repository.HealthProfileRepository;
import com.healthpilot.server.user.entity.UserEntity;
import com.healthpilot.server.user.repository.UserRepository;
import com.healthpilot.server.weeklyassessment.dto.*;
import com.healthpilot.server.weeklyassessment.exception.WeeklyAssessmentBusinessException;
import com.healthpilot.server.weeklyassessment.service.WeeklyAssessmentService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.*;
import static org.junit.jupiter.api.Assertions.*;

/** Real independent MySQL transactions; synthetic users in healthpilot_test_db only. */
@SpringBootTest
@ActiveProfiles("test")
class BusinessConcurrencyTest {
    @Autowired HealthPlanService plans;
    @Autowired WeeklyAssessmentService assessments;
    @Autowired UserRepository users;
    @Autowired HealthProfileRepository profiles;
    @Autowired JdbcTemplate jdbc;
    @Autowired PlatformTransactionManager transactions;
    Long userId;
    static final LocalDate WEEK = LocalDate.of(2026, 11, 2);

    @BeforeEach void setup() {
        assertEquals("healthpilot_test_db", jdbc.queryForObject("SELECT DATABASE()", String.class));
        userId = users.saveAndFlush(new UserEntity("business-" + UUID.randomUUID() + "@example.invalid", "test-hash")).getId();
        profiles.saveAndFlush(new HealthProfileEntity(userId, "Asia/Shanghai"));
    }
    SaveHealthPlanDraftRequest draft(String title) {
        return new SaveHealthPlanDraftRequest(WEEK, "不变的虚构摘要", List.of(
                new HealthPlanItemInput("BODY", title, null, "1,3", new BigDecimal("10.00"), "分钟", 0)));
    }
    static void await(CountDownLatch latch) {
        try { assertTrue(latch.await(5, TimeUnit.SECONDS), "Worker did not reach synchronization boundary"); }
        catch (InterruptedException e) { Thread.currentThread().interrupt(); throw new AssertionError(e); }
    }
    void race(boolean replaceFirst) throws Exception {
        var original = plans.saveDraft(userId, draft("原条目"));
        var leaderReady = new CountDownLatch(1);
        var followerStarted = new CountDownLatch(1);
        var pool = Executors.newFixedThreadPool(2);
        try {
            var first = pool.submit(() -> new TransactionTemplate(transactions).execute(status -> {
                var result = replaceFirst ? plans.saveDraft(userId, draft("新条目"))
                        : plans.confirm(userId, original.id(), new ConfirmHealthPlanRequest(original.version()));
                leaderReady.countDown(); await(followerStarted);
                return result;
            }));
            var second = pool.submit(() -> {
                await(leaderReady); followerStarted.countDown();
                try {
                    if (replaceFirst) plans.confirm(userId, original.id(), new ConfirmHealthPlanRequest(original.version()));
                    else plans.saveDraft(userId, draft("不允许的新条目"));
                    return null;
                } catch (HealthPlanBusinessException e) { return e.getReason(); }
            });
            var winner = first.get(10, TimeUnit.SECONDS);
            assertEquals(replaceFirst ? HealthPlanBusinessException.Reason.VERSION_CONFLICT
                    : HealthPlanBusinessException.Reason.PLAN_CONFIRMED, second.get(10, TimeUnit.SECONDS));
            assertEquals(winner, plans.getByWeek(userId, WEEK));
        } finally { pool.shutdownNow(); assertTrue(pool.awaitTermination(5, TimeUnit.SECONDS)); }
    }
    @Test void replacementBeforeConfirmationRejectsOldVersion() throws Exception { race(true); }
    @Test void confirmationBeforeReplacementCannotOverwriteConfirmedItems() throws Exception { race(false); }

    @Test void duplicateConcurrentAssessmentHasOneCompleteWinnerAndBusinessConflict() throws Exception {
        var barrier = new CyclicBarrier(2);
        var input = new CreateWeeklyAssessmentRequest(WEEK,
                new WeeklyFeedbackInput("most", "same", "normal", "虚构反馈"), null);
        var pool = Executors.newFixedThreadPool(2);
        try {
            Callable<Object> create = () -> {
                barrier.await(5, TimeUnit.SECONDS);
                try { return assessments.create(userId, input); }
                catch (WeeklyAssessmentBusinessException e) { return e.getReason(); }
            };
            var a = pool.submit(create); var b = pool.submit(create);
            var results = List.of(a.get(10, TimeUnit.SECONDS), b.get(10, TimeUnit.SECONDS));
            assertEquals(1, results.stream().filter(WeeklyAssessmentResponse.class::isInstance).count());
            assertTrue(results.contains(WeeklyAssessmentBusinessException.Reason.ALREADY_EXISTS));
            for (String table : List.of("health_weekly_feedbacks", "health_profile_snapshots")) {
                assertEquals(1, jdbc.queryForObject("SELECT COUNT(*) FROM " + table + " WHERE user_id = ?", Integer.class, userId));
            }
            assertEquals(results.stream().filter(WeeklyAssessmentResponse.class::isInstance).findFirst().orElseThrow(), assessments.get(userId, WEEK));
        } finally { pool.shutdownNow(); assertTrue(pool.awaitTermination(5, TimeUnit.SECONDS)); }
    }
}
