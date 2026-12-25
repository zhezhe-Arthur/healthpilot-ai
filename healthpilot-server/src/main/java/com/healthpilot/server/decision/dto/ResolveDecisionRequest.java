package com.healthpilot.server.decision.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.PositiveOrZero;

/**
 * 用户确认或拒绝候选决策时提交的数据。
 */
public record ResolveDecisionRequest(

        @NotNull
        @PositiveOrZero
        Long version

) {
}