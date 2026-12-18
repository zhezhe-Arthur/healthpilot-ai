package com.healthpilot.server.agent.dto;

import com.healthpilot.server.agent.entity.AgentConversation;
import com.healthpilot.server.agent.enums.ConversationStatus;

import java.time.LocalDateTime;

/**
 * Agent 会话详情响应
 */
public record ConversationDetailResponse(

        String threadId,

        String title,

        ConversationStatus status,

        LocalDateTime lastMessageAt,

        LocalDateTime createdAt,

        LocalDateTime updatedAt

) {

    // 将会话实体转换为详情响应
    public static ConversationDetailResponse from(
            AgentConversation conversation
    ) {

        return new ConversationDetailResponse(

                conversation.getThreadId(),

                conversation.getTitle(),

                conversation.getStatus(),

                conversation.getLastMessageAt(),

                conversation.getCreatedAt(),

                conversation.getUpdatedAt()
        );
    }
}