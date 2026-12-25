package com.healthpilot.server.decision.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.PositiveOrZero;

/**
 * 创建健康计划人工决策申请的内部命令。
 */
public record CreatePlanDecisionCommand(

        // 来源助手消息
        @NotNull
        @Positive
        Long sourceMessageId,

        // 待调整的计划ID
        @Positive
        Long targetId,

        // 生成调整候选时的计划版本
        @PositiveOrZero
        Long targetVersion

) {
}