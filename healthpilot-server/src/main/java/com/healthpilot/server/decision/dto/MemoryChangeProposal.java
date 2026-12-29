package com.healthpilot.server.decision.dto;

import com.healthpilot.server.memory.dto.CreateUserMemoryRequest;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.PositiveOrZero;

/**
 * 已通过安全审查的长期记忆候选变更。
 */
public record MemoryChangeProposal(

        @NotNull
        @Valid
        CreateUserMemoryRequest memory,

        @Positive
        Long targetId,

        @PositiveOrZero
        Long targetVersion

) {
}