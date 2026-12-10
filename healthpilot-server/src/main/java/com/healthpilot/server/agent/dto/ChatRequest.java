
package com.healthpilot.server.agent.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

import jakarta.validation.constraints.Pattern;

/**
 * 前端提交的AI对话请求。
 */
public record ChatRequest(

        @NotBlank(message = "消息内容不能为空")
        @Size(
                max = 12000,
                message = "消息长度不能超过12000字符"
        )
        String message,



        @Size(
                min = 1,
                max = 128,
                message = "会话ID长度不合法"
        )
        @Pattern(
                regexp = "^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
                message = "会话ID格式不合法"
        )
        String threadId
) {
}
