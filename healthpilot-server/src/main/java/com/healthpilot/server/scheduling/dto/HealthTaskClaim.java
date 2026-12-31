package com.healthpilot.server.scheduling.dto;

import java.time.LocalDateTime;

/**
 * 调度任务领取凭证。
 *
 * 仅在 Java 内部调度模块使用，
 * 不对前端或 Python Agent 暴露。
 */
public record HealthTaskClaim(

        Long scheduleId,

        String claimToken,

        int attemptCount,

        LocalDateTime leaseExpiresAtUtc

) {
}