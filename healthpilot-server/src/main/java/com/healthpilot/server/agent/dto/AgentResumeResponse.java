package com.healthpilot.server.agent.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;

/**
 * Python Agent恢复完成后的响应。
 */
public record AgentResumeResponse(

        String proposalId,

        String decisionId,

        Long decisionVersion,

        @NotNull
        @Valid
        AgentChatResponse response

) {

    public AgentResumeResponse {

        AgentApprovalContract.requireUuid4(
                proposalId
        );

        AgentApprovalContract.requireDatabaseId(
                decisionId
        );

        AgentApprovalContract.requireVersion(
                decisionVersion
        );

        if (
                response == null

                        || !"READY".equals(
                        response.status()
                )

                        || !"HEALTH_CHAT".equals(
                        response.intent()
                )

                        || !(response.data() instanceof String answer)

                        || answer.isBlank()

                        || response.memory_candidates() == null

                        || !response.memory_candidates().isEmpty()

                        || response.adjustment_target() != null
        ) {

            throw new IllegalArgumentException(
                    "Agent尚未产生有效恢复响应"
            );
        }

        AgentApprovalContract.requireUuid4(
                response.thread_id()
        );
    }
}