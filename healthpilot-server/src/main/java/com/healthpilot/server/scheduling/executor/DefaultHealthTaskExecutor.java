package com.healthpilot.server.scheduling.executor;

import com.healthpilot.server.scheduling.client.ReminderEnvironmentClient;

import com.healthpilot.server.scheduling.dto.HealthTaskClaim;
import com.healthpilot.server.scheduling.dto.ReminderEnvironmentResponse;

import com.healthpilot.server.scheduling.service.HealthTaskExecutionService;
import com.healthpilot.server.scheduling.service.HealthNotificationComposer;

import org.springframework.stereotype.Component;

import java.util.Optional;

@Component
public class DefaultHealthTaskExecutor
        implements HealthTaskExecutor {

    private final HealthTaskExecutionService executionService;

    private final ReminderEnvironmentClient environmentClient;

    private final HealthNotificationComposer notificationComposer;

    public DefaultHealthTaskExecutor(
            HealthTaskExecutionService executionService,

            ReminderEnvironmentClient environmentClient,

            HealthNotificationComposer notificationComposer
    ) {

        this.executionService = executionService;

        this.environmentClient = environmentClient;

        this.notificationComposer = notificationComposer;
    }


    /**
     * 执行已经领取的健康任务。
     */
    @Override
    public void execute(
            HealthTaskClaim claim
    ) {

        // 1. 获取可信任务快照
        Optional<HealthTaskExecutionService.ExecutionContext>
                optional =
                executionService.prepare(claim);

        // 任务领取凭证已经失效
        if (optional.isEmpty()) {

            return;
        }

        var context = optional.get();

        // 2. 获取当前环境信息
        ReminderEnvironmentResponse environment =
                null;

        if (context.environmentRequired()

                && context.location() != null

                && context.location().location() != null) {

            environment =
                    environmentClient.collect(

                            context.userId(),

                            context.location().location()
                    );
        }

        // 3. 使用规则生成通知内容
        var notification =
                notificationComposer.compose(

                        context.title(),

                        context.description(),

                        context.environmentRequired(),

                        environment
                );

        // 4. 再次验证任务并持久化通知
        executionService.complete(

                context,

                notification
        );
    }
}