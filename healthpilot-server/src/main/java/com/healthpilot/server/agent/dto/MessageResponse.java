package com.healthpilot.server.agent.dto;

import tools.jackson.databind.JsonNode;
import com.healthpilot.server.agent.entity.AgentMessage;
import com.healthpilot.server.agent.enums.MessageRole;

import java.time.LocalDateTime;

/**
 * Agent 历史聊天消息响应
 */
public record MessageResponse(

        // 消息 ID，使用字符串避免 JavaScript 精度丢失
        String id,

        // 消息角色
        MessageRole role,

        // 用户可见消息正文
        String content,

        // Agent 意图
        String intent,

        // Agent 响应状态
        String responseStatus,

        // 允许展示的结构化响应
        JsonNode responsePayload,

        // 消息创建时间
        LocalDateTime createdAt

) {

    // 将消息实体转换为响应对象
    public static MessageResponse from(
            AgentMessage message
    ) {

        // 默认不返回结构化响应
        JsonNode payload = null;

        // 只有助手消息且状态为 READY 时才允许返回
        if (
                message.getRole() == MessageRole.ASSISTANT
                        && "READY".equals(message.getResponseStatus())
        ) {

            payload = message.getResponsePayload();
        }

        return new MessageResponse(

                message.getId().toString(),

                message.getRole(),

                message.getContent(),

                message.getIntent(),

                message.getResponseStatus(),

                payload,

                message.getCreatedAt()
        );
    }
}