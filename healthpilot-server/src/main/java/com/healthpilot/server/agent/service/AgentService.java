package com.healthpilot.server.agent.service;

import com.healthpilot.server.agent.client.AgentClient;
import com.healthpilot.server.agent.dto.AgentChatResponse;
import com.healthpilot.server.agent.dto.ChatRequest;
import com.healthpilot.server.agent.dto.ChatResponse;
import com.healthpilot.server.agent.repository.AgentFirstTurnRepository;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import tools.jackson.databind.JsonNode;

import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import com.healthpilot.server.decision.dto.DecisionResponse;

import java.util.Map;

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
    private final AgentMemoryApprovalService memoryApprovals;
    private final AgentFirstTurnRepository firstTurns;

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
            AgentHistoryMapper historyMapper,
            AgentMemoryApprovalService memoryApprovals,
            AgentFirstTurnRepository firstTurns
    ) {
        this.agentClient = agentClient;
        this.conversationService = conversationService;
        this.messageService = messageService;
        this.historyMapper = historyMapper;
        this.memoryApprovals = memoryApprovals;
        this.firstTurns = firstTurns;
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

        }

        String executionThread = existingConversation ? threadId : firstTurns.reserve(userId, message);
        if (!processingThreads.add(executionThread)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "当前会话正在处理消息，请稍后再试");
        }
        try {
            AgentChatResponse agentResponse = existingConversation
                    ? agentClient.chat(userId, sessionId, message, executionThread)
                    : agentClient.chatFirstTurn(userId, sessionId, message, executionThread);

            // 4. 转换为前端响应 DTO
            ChatResponse response =
                    ChatResponse.from(agentResponse);

            if ("WAITING_APPROVAL".equals(response.status())) {
                var decision = memoryApprovals.saveWaitingTurn(
                        userId, threadId, response.threadId(), message, agentResponse.approval_request());
                response = new ChatResponse(response.status(), response.threadId(), response.intent(), null,
                        response.messages(), response.memoryCandidates(), null, decision);
            } else {
                response = persistChatHistory(userId, threadId, message, response);
                if (!existingConversation) {
                    firstTurns.complete(userId, executionThread);
                }
            }
            return response;

        } finally {
            processingThreads.remove(executionThread);
        }
    }

    /**
     * 持久化聊天历史。
     *
     * 健康计划响应额外创建待确认决策。
     */
    private ChatResponse persistChatHistory(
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
                    historyMapper.buildAssistantContent(
                            response
                    );

            responsePayload =
                    historyMapper.buildResponsePayload(
                            response
                    );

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

            // 2.1 健康计划进入人工确认流程
            if (isPlanDecisionResponse(response)) {

                if (responsePayload == null
                        || !responsePayload.isObject()) {

                    throw new ResponseStatusException(
                            HttpStatus.BAD_GATEWAY,
                            "Agent 候选计划内容异常"
                    );
                }

                return persistPlanDecision(
                        userId,
                        requestThreadId,
                        userMessage,
                        assistantContent,
                        responsePayload,
                        response
                );
            }


            // 2.2 普通新会话
            if (requestThreadId == null) {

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

                // 2.3 普通已有会话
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


            // 3. 普通对话直接返回结果
            return response;

        } catch (ResponseStatusException exception) {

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

    /**
     * 只有通过安全审查的健康计划响应，
     * 才能够进入人工确认机制。
     */
    private boolean isPlanDecisionResponse(
            ChatResponse response
    ) {

        return "READY".equals(response.status())
                && (
                "GENERATE_PLAN".equals(response.intent())
                        || "ADJUST_PLAN".equals(response.intent())
        );
    }

    /**
     * 根据可信 Agent 响应创建候选决策。
     */
    private ChatResponse persistPlanDecision(
            Long userId,
            String requestThreadId,
            String userMessage,
            String assistantContent,
            JsonNode responsePayload,
            ChatResponse response
    ) {

        Long targetId = null;

        Long targetVersion = null;


        // 1. 处理调整计划的依据
        if ("ADJUST_PLAN".equals(response.intent())) {

            Map<String, Object> target =
                    response.adjustmentTarget();


            // 1.1 调整计划必须包含目标信息
            if (target == null) {

                throw new ResponseStatusException(
                        HttpStatus.BAD_GATEWAY,
                        "Agent 未返回计划调整依据"
                );
            }


            // 1.2 必须基于草稿进行调整
            if (!"DRAFT".equals(target.get("status"))) {

                throw new ResponseStatusException(
                        HttpStatus.BAD_GATEWAY,
                        "Agent 返回了无效的计划状态"
                );
            }


            // 1.3 提取目标计划 ID
            targetId = parseTargetLong(
                    target.get("planId")
            );


            // 1.4 提取生成方案时的目标版本
            targetVersion = parseTargetLong(
                    target.get("version")
            );


            if (targetId <= 0 || targetVersion < 0) {

                throw new ResponseStatusException(
                        HttpStatus.BAD_GATEWAY,
                        "Agent 返回了无效的计划目标参数"
                );
            }

        } else {

            // 创建计划不能包含已有计划的调整依据
            if (response.adjustmentTarget() != null
                    && !response.adjustmentTarget().isEmpty()) {

                throw new ResponseStatusException(
                        HttpStatus.BAD_GATEWAY,
                        "创建计划响应包含异常的调整依据"
                );
            }
        }


        // 2. 保存聊天与候选决策
        DecisionResponse decision =
                messageService.savePlanTurn(
                        userId,
                        requestThreadId,
                        response.threadId(),
                        userMessage,
                        assistantContent,
                        response.intent(),
                        response.status(),
                        responsePayload,
                        targetId,
                        targetVersion
                );


        // 3. 将候选决策绑定到聊天响应
        return response.withDecision(decision);
    }

    /**
     * 严格解析计划 ID 与版本。
     */
    private Long parseTargetLong(Object value) {

        try {

            if (value instanceof Long number) {

                return number;
            }

            if (value instanceof Integer number) {

                return number.longValue();
            }

            if (value instanceof String text) {

                Long number = Long.valueOf(text);

                if (!number.toString().equals(text)) {

                    throw new NumberFormatException(
                            "Invalid numeric format"
                    );
                }

                return number;
            }

            throw new NumberFormatException(
                    "Invalid numeric type"
            );

        } catch (NumberFormatException exception) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_GATEWAY,
                    "Agent 返回的计划调整参数不合法"
            );
        }
    }

}
