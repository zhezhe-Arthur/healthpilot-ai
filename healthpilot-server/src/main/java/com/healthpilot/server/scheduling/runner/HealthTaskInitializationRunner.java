package com.healthpilot.server.scheduling.runner;

import com.healthpilot.server.healthplan.repository.HealthPlanRepository;
import com.healthpilot.server.scheduling.service.HealthTaskScheduleService;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Component;

import java.time.Clock;
import java.time.DayOfWeek;
import java.time.LocalDate;
import java.time.ZoneOffset;
import java.time.temporal.TemporalAdjusters;

import java.util.List;

@Component
@ConditionalOnProperty(
        prefix = "healthpilot.scheduling",
        name = "initialize-on-startup",
        havingValue = "true"
)
public class HealthTaskInitializationRunner
        implements ApplicationRunner {

    private static final Logger log =
            LoggerFactory.getLogger(
                    HealthTaskInitializationRunner.class
            );

    private static final int PAGE_SIZE = 100;

    private final HealthPlanRepository planRepository;

    private final HealthTaskScheduleService scheduleService;

    private final Clock clock;

    public HealthTaskInitializationRunner(
            HealthPlanRepository planRepository,
            HealthTaskScheduleService scheduleService,
            @Qualifier("healthSchedulingClock") Clock clock
    ) {

        this.planRepository = planRepository;

        this.scheduleService = scheduleService;

        this.clock = clock;
    }


    @Override
    public void run(ApplicationArguments args) {

        LocalDate earliestWeek =
                LocalDate.ofInstant(
                                clock.instant(),
                                ZoneOffset.UTC
                        )
                        .minusDays(1)
                        .with(
                                TemporalAdjusters.previousOrSame(
                                        DayOfWeek.MONDAY
                                )
                        );

        long afterUserId = 0L;

        long successCount = 0;

        long failureCount = 0;

        while (true) {

            List<Long> userIds =
                    planRepository.findSchedulingUserIds(
                            earliestWeek,
                            afterUserId,
                            PageRequest.of(0, PAGE_SIZE)
                    );

            if (userIds.isEmpty()) {

                break;
            }

            for (Long userId : userIds) {

                try {

                    // 每个用户独立同步、独立提交事务。
                    scheduleService.synchronizeUser(
                            userId
                    );

                    successCount++;

                } catch (Exception exception) {

                    failureCount++;

                    log.error(
                            "正式计划调度初始化失败：{}",
                            exception.getClass()
                                    .getSimpleName()
                    );
                }

                afterUserId = userId;
            }
        }

        log.info(
                "正式计划调度初始化结束：成功={}, 失败={}",
                successCount,
                failureCount
        );

        if (failureCount > 0) {

            throw new IllegalStateException(
                    "部分正式计划调度初始化失败，请检查日志后重试"
            );
        }
    }
}