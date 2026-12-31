package com.healthpilot.server.scheduling.config;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;

import java.time.Clock;

@Configuration
@EnableScheduling
public class HealthSchedulingConfig {

    public static final int WORKER_COUNT = 4;

    /**
     * 1. UTC 时间源。
     */
    @Bean("healthSchedulingClock")
    public Clock healthSchedulingClock() {

        return Clock.systemUTC();
    }


    /**
     * 2. 健康任务专用线程池。
     */
    @Bean("healthTaskWorkers")
    @ConditionalOnProperty(
            prefix = "healthpilot.scheduling",
            name = "enabled",
            havingValue = "true"
    )
    public ThreadPoolTaskExecutor healthTaskWorkers() {

        ThreadPoolTaskExecutor executor =
                new ThreadPoolTaskExecutor();

        executor.setCorePoolSize(WORKER_COUNT);

        executor.setMaxPoolSize(WORKER_COUNT);

        executor.setQueueCapacity(WORKER_COUNT);

        executor.setThreadNamePrefix(
                "health-task-worker-"
        );

        executor.setWaitForTasksToCompleteOnShutdown(
                true
        );

        executor.setAwaitTerminationSeconds(30);

        return executor;
    }
}