package com.healthpilot.server.agent.dto;

import tools.jackson.databind.JsonNode;

import com.healthpilot.server.agent.entity.AgentMessage;
import com.healthpilot.server.agent.enums.MessageRole;

import com.healthpilot.server.decision.dto.DecisionResponse;

import java.time.LocalDateTime;
import java.util.List;

/**
 * Agent 历史聊天消息响应。
 */
public record MessageResponse(

        String id,

        MessageRole role,

        String content,

        String intent,

        String responseStatus,

        JsonNode responsePayload,

        LocalDateTime createdAt,

        List<DecisionResponse> decisions

) {

    public MessageResponse {

        decisions = List.copyOf(decisions);
    }


    /**
     * 兼容原有七参数构造函数。
     */
    public MessageResponse(
            String id,
            MessageRole role,
            String content,
            String intent,
            String responseStatus,
            JsonNode responsePayload,
            LocalDateTime createdAt
    ) {

        this(
                id,
                role,
                content,
                intent,
                responseStatus,
                responsePayload,
                createdAt,
                List.of()
        );
    }


    /**
     * 兼容原有消息转换方式。
     */
    public static MessageResponse from(
            AgentMessage message
    ) {

        return from(
                message,
                List.of()
        );
    }


    /**
     * 转换历史消息及其关联的人工决策。
     */
    public static MessageResponse from(
            AgentMessage message,
            List<DecisionResponse> decisions
    ) {

        JsonNode payload = null;

        List<DecisionResponse> visibleDecisions =
                List.of();


        // 只有 READY 状态的助手消息，
        // 才能展示业务数据与候选决策。
        if (
                message.getRole() == MessageRole.ASSISTANT
                        && "READY".equals(
                        message.getResponseStatus()
                )
        ) {

            payload = message.getResponsePayload();

            visibleDecisions = decisions;
        }
        if (message.getRole() == MessageRole.ASSISTANT
                && "WAITING_APPROVAL".equals(message.getResponseStatus())) {
            visibleDecisions = decisions;
        }


        return new MessageResponse(

                message.getId().toString(),

                message.getRole(),

                message.getContent(),

                message.getIntent(),

                message.getResponseStatus(),

                payload,

                message.getCreatedAt(),

                visibleDecisions
        );
    }
}
