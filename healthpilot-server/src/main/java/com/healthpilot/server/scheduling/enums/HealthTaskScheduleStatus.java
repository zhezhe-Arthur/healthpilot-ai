package com.healthpilot.server.scheduling.enums;

/**
 * 健康任务调度状态。
 */
public enum HealthTaskScheduleStatus {

    // 缺少必要的提醒设置
    WAITING_CONFIGURATION,

    // 用户关闭提醒
    DISABLED,

    // 等待执行
    PENDING,

    // 正在执行
    PROCESSING,

    // 已生成通知
    NOTIFIED,

    // 超过有效时间
    EXPIRED,

    // 已取消
    CANCELLED,

    // 执行失败
    FAILED;

    /**
     * 判断任务是否已经进入终态。
     */
    public boolean isTerminal() {

        return switch (this) {
            case NOTIFIED, EXPIRED, CANCELLED, FAILED -> true;
            default -> false;
        };
    }
}