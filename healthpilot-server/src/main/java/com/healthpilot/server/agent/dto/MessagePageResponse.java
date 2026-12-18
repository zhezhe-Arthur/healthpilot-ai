package com.healthpilot.server.agent.dto;

import java.util.List;

/**
 * Agent 历史消息分页响应
 */
public record MessagePageResponse(

        // 当前所属会话
        String threadId,

        // 当前批次消息，按照时间顺序展示
        List<MessageResponse> messages,

        // 是否还有更早的历史消息
        boolean hasNext,

        // 下一次查询使用的消息 ID 游标
        String nextBeforeId

) {

    public MessagePageResponse {

        messages = List.copyOf(messages);
    }
}