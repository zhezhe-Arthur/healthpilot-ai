package com.healthpilot.server.agent.dto;

import com.healthpilot.server.decision.dto.MemoryChangeProposal;
import com.healthpilot.server.decision.enums.DecisionType;

import com.healthpilot.server.memory.dto.CreateUserMemoryRequest;
import com.healthpilot.server.memory.enums.MemorySource;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;

/**
 * Python Agent发起的人工审批提案。
 */
public record AgentApprovalRequest(

        String proposalId,

        DecisionType decisionType,

        @NotNull
        @Valid
        MemoryChange memoryChange

) {

    // 1. 校验审批提案
    public AgentApprovalRequest {

        AgentApprovalContract.requireUuid4(
                proposalId
        );

        if (decisionType != DecisionType.MEMORY_CHANGE) {

            throw new IllegalArgumentException(
                    "不支持该Agent审批类型"
            );
        }

        if (memoryChange == null) {

            throw new IllegalArgumentException(
                    "记忆变更提案不能为空"
            );
        }
    }

    // 2. 长期记忆变更内容
    public record MemoryChange(

            @NotNull
            @Valid
            CreateUserMemoryRequest memory,

            String targetId,

            Long targetVersion

    ) {

        public MemoryChange {

            if (
                    memory == null
                            || memory.source() != MemorySource.USER_STATEMENT
            ) {

                throw new IllegalArgumentException(
                        "Agent记忆候选必须来自用户陈述"
                );
            }

            if (
                    (targetId == null)
                            != (targetVersion == null)
            ) {

                throw new IllegalArgumentException(
                        "目标ID与版本必须同时存在"
                );
            }

            if (targetId != null) {

                AgentApprovalContract.requireDatabaseId(
                        targetId
                );

                AgentApprovalContract.requireVersion(
                        targetVersion
                );
            }
        }

        // 3. 转换为已有的业务审批对象
        public MemoryChangeProposal toMemoryChangeProposal() {

            return new MemoryChangeProposal(

                    memory,

                    targetId == null
                            ? null
                            : Long.valueOf(targetId),

                    targetVersion
            );
        }
    }
}