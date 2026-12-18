package com.healthpilot.server.agent.service;

import tools.jackson.databind.JsonNode;

import com.healthpilot.server.agent.dto.MessagePageResponse;
import com.healthpilot.server.agent.dto.MessageResponse;
import com.healthpilot.server.agent.entity.AgentConversation;
import com.healthpilot.server.agent.entity.AgentMessage;
import com.healthpilot.server.agent.repository.AgentMessageRepository;

import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Slice;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Agent 聊天消息管理服务
 */
@Service
public class MessageService {

    // 1. 基础配置
    private static final int MAX_PAGE_SIZE = 100;

    private static final String READY_STATUS = "READY";


    // 2. 注入依赖
    private final AgentMessageRepository messageRepository;

    private final ConversationService conversationService;


    public MessageService(
            AgentMessageRepository messageRepository,
            ConversationService conversationService
    ) {

        this.messageRepository = messageRepository;
        this.conversationService = conversationService;
    }


    // 3. 保存新会话的第一轮聊天记录
    @Transactional
    public void saveFirstTurn(
            Long userId,
            String threadId,
            String title,
            String userContent,
            String assistantContent,
            String intent,
            String responseStatus,
            JsonNode responsePayload
    ) {

        validateMessageContent(userContent, assistantContent);

        AgentConversation conversation =
                conversationService.createConversation(
                        userId,
                        threadId,
                        title
                );

        persistTurn(
                conversation,
                userContent,
                assistantContent,
                intent,
                responseStatus,
                responsePayload
        );
    }


    // 4. 保存已有会话的一轮聊天记录
    @Transactional
    public void saveTurn(
            Long userId,
            String threadId,
            String userContent,
            String assistantContent,
            String intent,
            String responseStatus,
            JsonNode responsePayload
    ) {

        validateMessageContent(userContent, assistantContent);

        // 获取会话行锁，并再次校验用户归属及会话状态
        AgentConversation conversation =
                conversationService.requireActiveConversationForUpdate(
                        userId,
                        threadId
                );

        persistTurn(
                conversation,
                userContent,
                assistantContent,
                intent,
                responseStatus,
                responsePayload
        );
    }


    // 5. 执行一轮聊天记录的实际保存
    // 必须在外部事务中调用
    private void persistTurn(
            AgentConversation conversation,
            String userContent,
            String assistantContent,
            String intent,
            String responseStatus,
            JsonNode responsePayload
    ) {

        // 5.1 创建用户消息
        AgentMessage userMessage =
                AgentMessage.createUserMessage(
                        conversation.getId(),
                        userContent
                );

        // 5.2 过滤结构化响应
        JsonNode safePayload =
                filterResponsePayload(
                        responseStatus,
                        responsePayload
                );

        // 5.3 创建助手消息
        AgentMessage assistantMessage =
                AgentMessage.createAssistantMessage(
                        conversation.getId(),
                        assistantContent,
                        intent,
                        responseStatus,
                        safePayload
                );

        // 5.4 按照消息顺序保存
        messageRepository.save(userMessage);

        AgentMessage savedAssistantMessage =
                messageRepository.save(assistantMessage);

        // 5.5 更新会话最后消息时间
        conversation.updateLastMessageAt(
                savedAssistantMessage.getCreatedAt()
        );
    }


    // 6. 分页查询历史聊天消息
    @Transactional(readOnly = true)
    public MessagePageResponse listMessages(
            Long userId,
            String threadId,
            String beforeId,
            int size
    ) {

        validatePageSize(size);

        Long cursor = parseBeforeId(beforeId);

        // 6.1 校验用户归属及会话状态
        AgentConversation conversation =
                conversationService.requireActiveConversation(
                        userId,
                        threadId
                );

        // 6.2 游标分页始终从第0页开始
        Pageable pageable = PageRequest.of(0, size);

        Slice<AgentMessage> slice;

        // 6.3 查询最新一页消息
        if (cursor == null) {

            slice = messageRepository
                    .findByConversationIdOrderByIdDesc(
                            conversation.getId(),
                            pageable
                    );

        } else {

            // 6.4 查询更早的历史消息
            slice = messageRepository
                    .findByConversationIdAndIdLessThanOrderByIdDesc(
                            conversation.getId(),
                            cursor,
                            pageable
                    );
        }

        List<AgentMessage> entities = slice.getContent();

        // 6.5 计算下一页游标
        String nextBeforeId = null;

        if (slice.hasNext() && !entities.isEmpty()) {

            AgentMessage oldestMessage =
                    entities.get(entities.size() - 1);

            nextBeforeId = oldestMessage.getId().toString();
        }

        // 6.6 转换为 DTO
        List<MessageResponse> messages =
                new ArrayList<>(
                        entities.stream()
                                .map(MessageResponse::from)
                                .toList()
                );

        // 6.7 将倒序结果转换为正序
        Collections.reverse(messages);

        // 6.8 返回分页结果
        return new MessagePageResponse(
                threadId,
                messages,
                slice.hasNext(),
                nextBeforeId
        );
    }


    // 7. 过滤结构化响应
    private JsonNode filterResponsePayload(
            String responseStatus,
            JsonNode responsePayload
    ) {

        // 非 READY 状态不允许保存结构化响应
        if (!READY_STATUS.equals(responseStatus)) {

            return null;
        }

        // 不存在结构化响应
        if (
                responsePayload == null
                        || responsePayload.isNull()
        ) {

            return null;
        }

        // 当前阶段仅允许 JSON 对象
        if (!responsePayload.isObject()) {

            throw new IllegalArgumentException(
                    "Agent 结构化响应必须为 JSON 对象"
            );
        }

        // 此处只进行状态和结构类型检查。
        // 具体业务字段必须在 AgentService 中完成白名单过滤。
        return responsePayload.deepCopy();
    }


    // 8. 校验聊天消息
    private void validateMessageContent(
            String userContent,
            String assistantContent
    ) {

        if (userContent == null || userContent.isBlank()) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "用户消息不能为空"
            );
        }

        if (assistantContent == null) {

            throw new IllegalArgumentException(
                    "助手消息不能为空引用"
            );
        }
    }


    // 9. 校验分页数量
    private void validatePageSize(int size) {

        if (size < 1 || size > MAX_PAGE_SIZE) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "无效的消息分页数量"
            );
        }
    }


    // 10. 解析消息分页游标
    private Long parseBeforeId(String beforeId) {

        // 没有游标，表示查询最新消息
        if (beforeId == null) {

            return null;
        }

        try {

            Long cursor = Long.valueOf(beforeId);

            if (
                    cursor <= 0
                            || !cursor.toString().equals(beforeId)
            ) {

                throw new NumberFormatException(
                        "Invalid message cursor"
                );
            }

            return cursor;

        } catch (NumberFormatException exception) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "无效的消息分页游标"
            );
        }
    }
}