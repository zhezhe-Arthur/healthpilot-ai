package com.healthpilot.server.agent.dto;

import java.util.List;

/**
 * Agent 历史会话列表响应
 */
public record ConversationListResponse(

        // 当前页会话列表
        List<ConversationSummaryResponse> conversations,

        // 当前页码，从 0 开始
        int page,

        // 每页数量
        int size,

        // 是否存在下一页
        boolean hasNext

) {

    public ConversationListResponse {

        conversations = List.copyOf(conversations);
    }
}