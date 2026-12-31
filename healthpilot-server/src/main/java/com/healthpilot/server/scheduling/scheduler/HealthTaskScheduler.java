package com.healthpilot.server.scheduling.scheduler;

import com.healthpilot.server.scheduling.config.HealthSchedulingConfig;
import com.healthpilot.server.scheduling.dto.HealthTaskClaim;
import com.healthpilot.server.scheduling.executor.HealthTaskExecutor;
import com.healthpilot.server.scheduling.service.HealthTaskClaimService;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.stereotype.Component;

import java.util.Optional;
import java.util.concurrent.Semaphore;
import java.util.concurrent.RejectedExecutionException;

@Component
@ConditionalOnProperty(
        prefix = "healthpilot.scheduling",
        name = "enabled",
        havingValue = "true"
)
public class HealthTaskScheduler {

    private static final Logger log =
            LoggerFactory.getLogger(
                    HealthTaskScheduler.class
            );

    private final HealthTaskClaimService claimService;

    private final HealthTaskExecutor taskExecutor;

    private final ThreadPoolTaskExecutor workerExecutor;

    // 限制同时执行的任务数量。
    private final Semaphore workerSlots =
            new Semaphore(
                    HealthSchedulingConfig.WORKER_COUNT
            );

    public HealthTaskScheduler(
            HealthTaskClaimService claimService,
            HealthTaskExecutor taskExecutor,
            @Qualifier("healthTaskWorkers")
            ThreadPoolTaskExecutor workerExecutor
    ) {

        this.claimService = claimService;

        this.taskExecutor = taskExecutor;

        this.workerExecutor = workerExecutor;
    }


    /**
     * 1. 定时扫描任务。
     */
    @Scheduled(
            fixedDelayString =
                    "${healthpilot.scheduling.poll-interval-ms:5000}"
    )
    public void poll() {

        try {

            // 先恢复超时任务。
            int recovered =
                    claimService.recoverExpiredLeases();

            // 再清理过期任务。
            int expired =
                    claimService.expirePendingTasks();

            if (recovered > 0 || expired > 0) {

                log.info(
                        "健康调度维护：恢复={}, 过期={}",
                        recovered,
                        expired
                );
            }

        } catch (Exception exception) {

            log.error(
                    "健康调度维护失败：{}",
                    exception.getClass().getSimpleName()
            );

            // 本轮维护异常，等待下次扫描。
            return;
        }

        // 分配可用工作线程。
        for (int i = 0;
             i < HealthSchedulingConfig.WORKER_COUNT;
             i++) {

            if (!workerSlots.tryAcquire()) {

                break;
            }

            try {

                workerExecutor.execute(() -> {

                    try {

                        executeOneTask();

                    } finally {

                        workerSlots.release();
                    }
                });

            } catch (
                    RejectedExecutionException exception
            ) {

                workerSlots.release();

                log.warn(
                        "健康任务工作线程暂不可用"
                );

                break;
            }
        }
    }


    /**
     * 2. 工作线程领取并执行一个任务。
     */
    private void executeOneTask() {

        Optional<HealthTaskClaim> optional;

        try {

            optional = claimService.claimNext();

        } catch (Exception exception) {

            log.error(
                    "健康任务领取失败：{}",
                    exception.getClass().getSimpleName()
            );

            return;
        }

        if (optional.isEmpty()) {

            return;
        }

        HealthTaskClaim claim = optional.get();

        try {

            // 真实提醒执行。
            taskExecutor.execute(claim);

        } catch (InterruptedException exception) {

            // 服务关闭或线程被中断。
            // 保留领取状态，交给租约恢复机制处理。
            Thread.currentThread().interrupt();

        } catch (Exception exception) {

            log.warn(
                    "健康任务执行失败：{}",
                    exception.getClass().getSimpleName()
            );

            try {

                claimService.recordFailure(claim);

            } catch (Exception persistenceException) {

                // 失败状态持久化失败时，
                // 后续由租约恢复机制接管。
                log.error(
                        "健康任务失败状态保存异常：{}",
                        persistenceException
                                .getClass()
                                .getSimpleName()
                );
            }
        }
    }
}