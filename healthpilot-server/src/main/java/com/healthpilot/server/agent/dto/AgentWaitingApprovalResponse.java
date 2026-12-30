package com.healthpilot.server.agent.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;

import java.util.List;
import java.util.Map;

/**
 * Agent进入人工审批等待状态时的响应。
 */
public record AgentWaitingApprovalResponse(

        String status,

        String thread_id,

        String intent,

        Object data,

        List<String> messages,

        List<Map<String, Object>> memory_candidates,

        Map<String, Object> adjustment_target,

        @NotNull
        @Valid
        AgentApprovalRequest approval_request

) {

    public AgentWaitingApprovalResponse {

        AgentApprovalContract.requireUuid4(
                thread_id
        );

        if (
                !"WAITING_APPROVAL".equals(status)

                        || !"HEALTH_CHAT".equals(intent)

                        || approval_request == null

                        || data != null

                        || messages == null

                        || memory_candidates == null

                        || !memory_candidates.isEmpty()

                        || adjustment_target != null
        ) {

            throw new IllegalArgumentException(
                    "Agent待审批响应结构不合法"
            );
        }
    }
}