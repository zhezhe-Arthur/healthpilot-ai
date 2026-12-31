package com.healthpilot.server.scheduling.enums;

/**
 * 健康通知类型。
 */
public enum HealthNotificationType {

    // 普通健康任务提醒
    TASK_REMINDER,

    // 环境风险提示
    ENVIRONMENT_CAUTION,

    // 环境数据暂不可用
    ENVIRONMENT_UNAVAILABLE
}