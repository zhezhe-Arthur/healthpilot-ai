package com.healthpilot.server.agent.service;

import com.healthpilot.server.agent.client.AgentClient;
import com.healthpilot.server.agent.dto.AgentChatResponse;
import com.healthpilot.server.agent.dto.ChatRequest;
import com.healthpilot.server.agent.dto.ChatResponse;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import tools.jackson.databind.JsonNode;

import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

/**
 * AI Agent 业务服务层。
 *
 * 负责：
 * 1. 会话归属校验
 * 2. 会话并发控制
 * 3. 调用 Python Agent
 * 4. 转换 Agent 响应
 * 5. 持久化聊天记录
 */
@Service
public class AgentService {

    private static final Logger logger =
            LoggerFactory.getLogger(AgentService.class);

    // Python Agent 客户端
    private final AgentClient agentClient;

    // 会话管理服务
    private final ConversationService conversationService;

    // 消息持久化服务
    private final MessageService messageService;

    // 历史消息转换器
    private final AgentHistoryMapper historyMapper;

    // 当前正在处理请求的会话
    private final Set<String> processingThreads =
            ConcurrentHashMap.newKeySet();

    /**
     * 构造方法依赖注入。
     */
    public AgentService(
            AgentClient agentClient,
            ConversationService conversationService,
            MessageService messageService,
            AgentHistoryMapper historyMapper
    ) {
        this.agentClient = agentClient;
        this.conversationService = conversationService;
        this.messageService = messageService;
        this.historyMapper = historyMapper;
    }

    /**
     * 处理当前登录用户的 AI 对话。
     */
    public ChatResponse chat(
            Long userId,
            String sessionId,
            ChatRequest request
    ) {

        // 1. 提取请求参数
        String message = request.message().strip();

        String threadId = request.threadId();

        if (threadId != null) {
            threadId = threadId.strip();
        }

        // 2. 判断是否为已有会话
        boolean existingConversation = threadId != null;

        if (existingConversation) {

            // 校验会话归属及状态
            conversationService.requireActiveConversation(
                    userId,
                    threadId
            );

            // 防止同一会话同时执行多个请求
            if (!processingThreads.add(threadId)) {

                throw new ResponseStatusException(
                        HttpStatus.CONFLICT,
                        "当前会话正在处理消息，请稍后再试"
                );
            }
        }

        try {

            // 3. 调用 Python Agent 服务
            AgentChatResponse agentResponse =
                    agentClient.chat(
                            userId,
                            sessionId,
                            message,
                            threadId
                    );

            // 4. 转换为前端响应 DTO
            ChatResponse response =
                    ChatResponse.from(agentResponse);

            // 5. 持久化聊天记录
            persistChatHistory(
                    userId,
                    threadId,
                    message,
                    response
            );

            // 6. 返回聊天响应
            return response;

        } finally {

            // 7. 无论执行成功还是失败，都释放会话占用状态
            if (existingConversation) {
                processingThreads.remove(threadId);
            }
        }
    }

    /**
     * 持久化一轮完整的聊天记录。
     *
     * 一轮聊天包含：
     * - 用户消息
     * - Assistant 消息
     * - 可保存的结构化响应数据
     */
    private void persistChatHistory(
            Long userId,
            String requestThreadId,
            String userMessage,
            ChatResponse response
    ) {

        String assistantContent;
        JsonNode responsePayload;

        // 1. 提取允许持久化的响应内容
        try {

            assistantContent =
                    historyMapper.buildAssistantContent(response);

            responsePayload =
                    historyMapper.buildResponsePayload(response);

        } catch (RuntimeException exception) {

            logger.error(
                    "Agent 历史消息转换失败：{}",
                    exception.getClass().getSimpleName()
            );

            throw new ResponseStatusException(
                    HttpStatus.BAD_GATEWAY,
                    "Agent 响应格式异常"
            );
        }

        // 2. 保存会话及消息
        try {

            if (requestThreadId == null) {

                // 新会话：创建会话并保存首轮消息
                messageService.saveFirstTurn(
                        userId,
                        response.threadId(),
                        "新会话",
                        userMessage,
                        assistantContent,
                        response.intent(),
                        response.status(),
                        responsePayload
                );

            } else {

                // 已有会话：追加一轮消息
                messageService.saveTurn(
                        userId,
                        requestThreadId,
                        userMessage,
                        assistantContent,
                        response.intent(),
                        response.status(),
                        responsePayload
                );
            }

        } catch (ResponseStatusException exception) {

            // 保留原有业务异常
            throw exception;

        } catch (RuntimeException exception) {

            logger.error(
                    "Agent 聊天记录持久化失败：{}",
                    exception.getClass().getSimpleName()
            );

            throw new ResponseStatusException(
                    HttpStatus.INTERNAL_SERVER_ERROR,
                    "聊天记录保存失败，请刷新会话确认状态，避免重复发送"
            );
        }
    }
}