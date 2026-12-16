
package com.healthpilot.server.agent.service;

import com.healthpilot.server.agent.client.AgentClient;

import com.healthpilot.server.agent.dto.AgentChatResponse;
import com.healthpilot.server.agent.dto.ChatRequest;
import com.healthpilot.server.agent.dto.ChatResponse;

import org.springframework.stereotype.Service;

/**
 * AI Agent业务服务层。
 *
 * 负责业务编排，不直接处理HTTP通信。
 */
@Service
public class AgentService {

    private final AgentClient agentClient;

    public AgentService(
            AgentClient agentClient
    ) {

        this.agentClient = agentClient;
    }

    /**
     * 处理当前登录用户的AI对话。
     */
    public ChatResponse chat(
            Long userId,
            String sessionId,
            ChatRequest request
    ) {

        // 1. 提取业务请求参数
        String message =
                request.message().strip();

        String threadId =
                request.threadId();

        // 2. 仅清理 Agent 对话 ID 的首尾空格
        if (threadId != null) {

            threadId = threadId.strip();
        }

        // 3. 调用Python Agent
        AgentChatResponse response =
                agentClient.chat(
                        userId,
                        sessionId,
                        message,
                        threadId
                );

        // 4. 转换为前端响应DTO
        return ChatResponse.from(
                response
        );
    }
}
