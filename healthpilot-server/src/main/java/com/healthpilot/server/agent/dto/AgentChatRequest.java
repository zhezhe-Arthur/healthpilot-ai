
package com.healthpilot.server.agent.dto;

import com.fasterxml.jackson.annotation.JsonInclude;

/**
 * Java发送给Python Agent的对话请求。
 */
public record AgentChatRequest(

        // 当前用户输入
        String message,

        // 会话ID，null表示创建新会话
        String thread_id,

        @JsonInclude(JsonInclude.Include.NON_NULL)
        String initial_thread_id

) {
    public AgentChatRequest(String message, String threadId) {
        this(message, threadId, null);
    }
}
