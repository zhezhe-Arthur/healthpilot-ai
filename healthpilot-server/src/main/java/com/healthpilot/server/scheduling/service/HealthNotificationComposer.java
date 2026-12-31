package com.healthpilot.server.scheduling.service;

import com.healthpilot.server.scheduling.dto.ReminderEnvironmentResponse;
import com.healthpilot.server.scheduling.enums.HealthNotificationType;

import org.springframework.stereotype.Component;

import java.util.Locale;

@Component
public class HealthNotificationComposer {

    /**
     * 尚未持久化的通知内容。
     */
    public record NotificationDraft(

            HealthNotificationType type,

            String title,

            String content

    ) {
    }


    /**
     * 根据已经确认的任务与当前环境数据生成提醒。
     */
    public NotificationDraft compose(
            String taskTitle,
            String description,
            boolean environmentRequired,
            ReminderEnvironmentResponse environment
    ) {

        HealthNotificationType type =
                HealthNotificationType.TASK_REMINDER;

        String title =
                "健康任务：" + taskTitle;

        StringBuilder task =
                new StringBuilder();

        task.append(
                "今日计划任务："
        ).append(taskTitle);

        if (description != null
                && !description.isBlank()) {

            task.append("\n")
                    .append(description);
        }

        StringBuilder content = new StringBuilder();
        if (environmentRequired) {

            if (environment == null
                    || "UNAVAILABLE".equals(
                    environment.status()
            )) {

                type =
                        HealthNotificationType
                                .ENVIRONMENT_UNAVAILABLE;

                content.append(
                        "\n当前环境信息暂不可用，"
                ).append(
                        "涉及户外活动时请先核对当地实际环境。"
                );

            } else {

                content.append(
                        "\n\n当前区域环境（和风天气查询）："
                );

                appendEnvironment(
                        content,
                        environment
                );

                if ("PARTIAL".equals(
                        environment.status()
                )) {

                    type =
                            HealthNotificationType
                                    .ENVIRONMENT_UNAVAILABLE;

                    content.append(
                            "\n部分环境信息暂不可用。"
                    );
                }
            }

            // 预警优先于普通环境缺失状态
            if (environment != null
                    && Boolean.TRUE.equals(
                    environment.alert_present()
            )) {

                type =
                        HealthNotificationType
                                .ENVIRONMENT_CAUTION;

                content.append(
                        "\n查询到气象预警，"
                ).append(
                        "请先核对当地官方预警，"
                ).append(
                        "再决定是否进行户外活动。"
                );

            } else if (environment == null
                    || environment.alert_present() == null) {

                content.append(
                        "\n气象预警状态未知。"
                );
            }
        }

        String environmentText = content.toString();
        int taskBudget = 1000 - environmentText.codePointCount(0, environmentText.length());
        return new NotificationDraft(

                type,

                limit(title, 150),

                limit(task.toString(), taskBudget) + environmentText
        );
    }


    private void appendEnvironment(
            StringBuilder content,
            ReminderEnvironmentResponse environment
    ) {

        if (environment.weather_condition() != null) {

            content.append("\n天气：")
                    .append(
                            limit(
                                    environment.weather_condition(),
                                    40
                            )
                    );
        }

        if (environment.temperature_c() != null) {

            content.append("\n温度：")
                    .append(
                            format(
                                    environment.temperature_c()
                            )
                    )
                    .append("℃");
        }

        if (environment.humidity_percent() != null) {

            content.append("\n湿度：")
                    .append(
                            format(
                                    environment.humidity_percent()
                            )
                    )
                    .append("%");
        }

        if (environment.aqi() != null) {

            content.append("\nAQI：")
                    .append(
                            format(environment.aqi())
                    )
                    .append("（")
                    .append(
                            limit(
                                    environment.aqi_standard(),
                                    64
                            )
                    )
                    .append("）");
        }

        if (environment.daylight_minutes() != null) {

            content.append("\n理论白昼时长：")
                    .append(
                            environment.daylight_minutes()
                    )
                    .append("分钟");
        }
    }


    private String format(Double value) {

        return String.format(
                Locale.ROOT,
                "%.1f",
                value
        );
    }


    private String limit(
            String value,
            int maxLength
    ) {

        if (value == null) {

            return "";
        }

        int count = value.codePointCount(
                0,
                value.length()
        );

        if (count <= maxLength) {

            return value;
        }

        return value.substring(
                0,
                value.offsetByCodePoints(
                        0,
                        maxLength
                )
        );
    }
}
