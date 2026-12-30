package com.healthpilot.server.agent.dto;

import com.healthpilot.server.decision.enums.DecisionStatus;
import com.healthpilot.server.decision.enums.DecisionType;
import com.healthpilot.server.memory.enums.MemoryStatus;

import jakarta.validation.Valid;

/**
 * Java向Python发送的正式审批恢复请求。
 */
public record AgentResumeRequest(

        String threadId,

        String proposalId,

        String decisionId,

        Long decisionVersion,

        DecisionType decisionType,

        DecisionStatus status,

        @Valid
        MemoryResultReference resultReference,

        String resolvedAt

) {

    // 1. 校验恢复请求
    public AgentResumeRequest {

        AgentApprovalContract.requireResumeIdentity(

                threadId,

                proposalId,

                decisionId,

                decisionVersion
        );

        AgentApprovalContract.requireResolvedAt(
                resolvedAt
        );

        if (decisionType != DecisionType.MEMORY_CHANGE) {

            throw new IllegalArgumentException(
                    "不支持该Agent审批类型"
            );
        }

        if (
                status == null
                        || status == DecisionStatus.PENDING
        ) {

            throw new IllegalArgumentException(
                    "审批尚未完成"
            );
        }

        if (
                status == DecisionStatus.APPROVED
                        && resultReference == null
        ) {

            throw new IllegalArgumentException(
                    "审批通过但缺少执行结果"
            );
        }

        if (
                status != DecisionStatus.APPROVED
                        && resultReference != null
        ) {

            throw new IllegalArgumentException(
                    "未通过审批不能包含执行结果"
            );
        }
    }

    // 2. 长期记忆业务执行结果
    public record MemoryResultReference(

            String resourceType,

            String memoryId,

            MemoryStatus status,

            Long version

    ) {

        public MemoryResultReference {

            AgentApprovalContract.requireDatabaseId(
                    memoryId
            );

            AgentApprovalContract.requireVersion(
                    version
            );

            if (
                    !"USER_MEMORY".equals(resourceType)
                            || status != MemoryStatus.ACTIVE
            ) {

                throw new IllegalArgumentException(
                        "记忆执行结果不合法"
                );
            }
        }
    }
}