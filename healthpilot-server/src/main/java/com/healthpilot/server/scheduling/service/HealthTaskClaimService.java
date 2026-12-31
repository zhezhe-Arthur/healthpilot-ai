package com.healthpilot.server.scheduling.service;

import com.healthpilot.server.scheduling.dto.HealthTaskClaim;
import com.healthpilot.server.scheduling.entity.HealthTaskScheduleEntity;
import com.healthpilot.server.scheduling.enums.HealthTaskScheduleStatus;
import com.healthpilot.server.scheduling.repository.HealthTaskScheduleRepository;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.time.Clock;
import java.time.Duration;
import java.time.LocalDateTime;
import java.time.ZoneOffset;

import java.util.List;
import java.util.Objects;
import java.util.Optional;

@Service
public class HealthTaskClaimService {

    // 1. 最大执行次数
    private static final int MAX_ATTEMPTS = 3;

    // 2. 单次任务领取租约
    private static final Duration LEASE_DURATION =
            Duration.ofMinutes(4);

    // 3. 单次维护数量
    private static final int MAINTENANCE_BATCH_SIZE = 100;

    private final HealthTaskScheduleRepository scheduleRepository;

    private final Clock clock;

    public HealthTaskClaimService(
            HealthTaskScheduleRepository scheduleRepository,
            @Qualifier("healthSchedulingClock") Clock clock
    ) {

        this.scheduleRepository = scheduleRepository;

        this.clock = clock;
    }


    /**
     * 4. 领取一个已经到期的任务。
     *
     * 使用独立短事务，
     * 不在该事务中调用外部服务。
     */
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public Optional<HealthTaskClaim> claimNext() {

        List<HealthTaskScheduleEntity> candidates =
                scheduleRepository.findDueTasksForUpdate(
                        nowUtc(),
                        1
                );

        if (candidates.isEmpty()) {

            return Optional.empty();
        }

        HealthTaskScheduleEntity task =
                candidates.get(0);

        // 获取锁之后重新读取当前时间。
        LocalDateTime now = nowUtc();

        // 查询期间任务可能已经过期。
        if (!task.getExpiresAtUtc().isAfter(now)) {

            task.expire(now);

            return Optional.empty();
        }

        // 防止超出允许的执行次数。
        if (task.failIfAttemptsExhausted(
                MAX_ATTEMPTS
        )) {

            return Optional.empty();
        }

        // 计算本次领取租约。
        LocalDateTime leaseUntil =
                now.plus(LEASE_DURATION);

        // 租约不得超过任务自身的有效期。
        if (leaseUntil.isAfter(
                task.getExpiresAtUtc()
        )) {

            leaseUntil = task.getExpiresAtUtc();
        }

        // PENDING -> PROCESSING
        String claimToken = task.claim(
                now,
                leaseUntil
        );

        scheduleRepository.saveAndFlush(task);

        return Optional.of(
                new HealthTaskClaim(
                        task.getId(),
                        claimToken,
                        task.getAttemptCount(),
                        leaseUntil
                )
        );
    }


    /**
     * 5. 恢复租约超时的任务。
     *
     * 服务崩溃、线程异常退出等情况，
     * 都可以通过该方法恢复。
     */
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public int recoverExpiredLeases() {

        LocalDateTime now = nowUtc();

        List<HealthTaskScheduleEntity> tasks =
                scheduleRepository
                        .findExpiredLeasesForUpdate(
                                now,
                                MAINTENANCE_BATCH_SIZE
                        );

        for (HealthTaskScheduleEntity task : tasks) {

            task.recoverExpiredLease(
                    now,
                    MAX_ATTEMPTS
            );
        }

        return tasks.size();
    }


    /**
     * 6. 清理已经超过有效期的待执行任务。
     */
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public int expirePendingTasks() {

        LocalDateTime now = nowUtc();

        List<HealthTaskScheduleEntity> tasks =
                scheduleRepository
                        .findExpiredTasksForUpdate(
                                now,
                                MAINTENANCE_BATCH_SIZE
                        );

        for (HealthTaskScheduleEntity task : tasks) {

            task.expire(now);
        }

        return tasks.size();
    }


    /**
     * 7. 记录任务执行失败。
     *
     * 返回 false 表示领取凭证已经失效，
     * 不能再修改任务状态。
     */
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public boolean recordFailure(
            HealthTaskClaim claim
    ) {

        HealthTaskScheduleEntity task =
                scheduleRepository
                        .findForUpdate(
                                claim.scheduleId()
                        )
                        .orElse(null);

        if (task == null) {

            return false;
        }

        LocalDateTime now = nowUtc();

        // 防止已取消、重新配置或已完成任务被旧线程覆盖。
        if (task.getStatus()
                != HealthTaskScheduleStatus.PROCESSING

                || !Objects.equals(
                task.getClaimToken(),
                claim.claimToken()
        )

                || task.getLeaseExpiresAtUtc() == null

                || !task.getLeaseExpiresAtUtc()
                .isAfter(now)) {

            return false;
        }

        LocalDateTime nextRetryAt =
                calculateNextRetryAt(
                        now,
                        task.getAttemptCount()
                );

        task.recordFailure(
                claim.claimToken(),
                now,
                nextRetryAt,
                MAX_ATTEMPTS,
                "EXECUTION_ERROR"
        );

        return true;
    }


    /**
     * 8. 计算下一次重试时间。
     */
    private LocalDateTime calculateNextRetryAt(
            LocalDateTime now,
            int attemptCount
    ) {

        return switch (attemptCount) {

            case 1 -> now.plusSeconds(30);

            case 2 -> now.plusMinutes(2);

            default -> null;
        };
    }


    /**
     * 9. 获取 UTC 时间。
     */
    private LocalDateTime nowUtc() {

        return LocalDateTime.ofInstant(
                clock.instant(),
                ZoneOffset.UTC
        );
    }
}