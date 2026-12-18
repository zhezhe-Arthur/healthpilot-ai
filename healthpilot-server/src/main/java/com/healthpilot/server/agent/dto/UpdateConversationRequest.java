package com.healthpilot.server.agent.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/**
 * 修改 Agent 会话标题请求
 */
public record UpdateConversationRequest(

        @NotBlank(message = "会话标题不能为空")

        @Size(
                max = 128,
                message = "会话标题不能超过128个字符"
        )

        String title

) {

    public UpdateConversationRequest {

        if (title != null) {

            title = title.strip();
        }
    }
}