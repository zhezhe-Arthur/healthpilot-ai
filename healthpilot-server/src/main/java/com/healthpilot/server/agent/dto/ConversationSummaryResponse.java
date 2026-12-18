package com.healthpilot.server.agent.dto;

import com.healthpilot.server.agent.entity.AgentConversation;

import java.time.LocalDateTime;

/**
 * Agent 会话摘要响应
 */
public record ConversationSummaryResponse(

        String threadId,

        String title,

        LocalDateTime lastMessageAt,

        LocalDateTime createdAt

) {

    // 将会话实体转换为摘要响应
    public static ConversationSummaryResponse from(
            AgentConversation conversation
    ) {

        return new ConversationSummaryResponse(

                conversation.getThreadId(),

                conversation.getTitle(),

                conversation.getLastMessageAt(),

                conversation.getCreatedAt()
        );
    }
}