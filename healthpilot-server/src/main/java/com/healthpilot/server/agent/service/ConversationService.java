package com.healthpilot.server.agent.service;

import com.healthpilot.server.agent.dto.ConversationDetailResponse;
import com.healthpilot.server.agent.dto.ConversationListResponse;
import com.healthpilot.server.agent.dto.ConversationSummaryResponse;
import com.healthpilot.server.agent.entity.AgentConversation;
import com.healthpilot.server.agent.enums.ConversationStatus;
import com.healthpilot.server.agent.enums.MessageRole;
import com.healthpilot.server.agent.repository.AgentConversationRepository;
import com.healthpilot.server.agent.repository.AgentDecisionResumptionRepository;
import com.healthpilot.server.agent.repository.AgentMessageRepository;

import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Slice;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Map;
import java.util.HashMap;
import java.util.UUID;

/**
 * Agent 会话管理服务
 */
@Service
public class ConversationService {

    // 1. 默认配置
    private static final String DEFAULT_TITLE = "新会话";

    private static final int MAX_TITLE_LENGTH = 128;

    private static final int MAX_PAGE_SIZE = 100;


    // 2. 注入 Repository
    private final AgentConversationRepository conversationRepository;
    private final AgentMessageRepository messageRepository;
    private final AgentDecisionResumptionRepository resumptions;


    public ConversationService(
            AgentConversationRepository conversationRepository,
            AgentMessageRepository messageRepository,
            AgentDecisionResumptionRepository resumptions
    ) {

        this.conversationRepository = conversationRepository;
        this.messageRepository = messageRepository;
        this.resumptions = resumptions;
    }


    // 3. 创建新会话
    // threadId 必须来自可信的 Python Agent 响应
    @Transactional
    public AgentConversation createConversation(
            Long userId,
            String threadId,
            String title
    ) {

        validateUserId(userId);

        validateThreadId(threadId);

        String normalizedTitle = normalizeInitialTitle(title);

        // 不允许重复关联已有的 Python 会话
        if (conversationRepository.existsByThreadId(threadId)) {

            throw new ResponseStatusException(
                    HttpStatus.CONFLICT,
                    "会话已存在"
            );
        }

        AgentConversation conversation =
                new AgentConversation(
                        userId,
                        threadId,
                        normalizedTitle
                );

        return conversationRepository.save(conversation);
    }


    // 4. 查询当前用户的正常会话
    @Transactional(readOnly = true)
    public AgentConversation requireActiveConversation(
            Long userId,
            String threadId
    ) {

        validateUserId(userId);

        validateThreadId(threadId);

        return conversationRepository
                .findByThreadIdAndUserIdAndStatus(
                        threadId,
                        userId,
                        ConversationStatus.ACTIVE
                )
                .orElseThrow(this::conversationNotFound);
    }


    // 5. 加锁查询当前用户的正常会话
    // 必须由外部业务事务调用
    @Transactional(
            propagation =
                    org.springframework.transaction.annotation
                            .Propagation.MANDATORY
    )
    public AgentConversation requireActiveConversationForUpdate(
            Long userId,
            String threadId
    ) {

        validateUserId(userId);

        validateThreadId(threadId);

        return conversationRepository
                .findForUpdate(
                        threadId,
                        userId,
                        ConversationStatus.ACTIVE
                )
                .orElseThrow(this::conversationNotFound);
    }


    // 6. 分页查询历史会话列表
    @Transactional(readOnly = true)
    public ConversationListResponse listConversations(
            Long userId,
            int page,
            int size
    ) {

        validateUserId(userId);

        validatePagination(page, size);

        Pageable pageable = PageRequest.of(page, size);

        Slice<AgentConversation> slice =
                conversationRepository
                        .findByUserIdAndStatusOrderByLastMessageAtDescIdDesc(
                                userId,
                                ConversationStatus.ACTIVE,
                                pageable
                        );

        Map<Long, String> defaultTitles = resolveDefaultTitles(slice.getContent());
        List<ConversationSummaryResponse> conversations =
                slice.getContent()
                        .stream()
                        .map(conversation -> new ConversationSummaryResponse(
                                conversation.getThreadId(),
                                defaultTitles.getOrDefault(conversation.getId(), conversation.getTitle()),
                                conversation.getLastMessageAt(),
                                conversation.getCreatedAt()
                        ))
                        .toList();

        return new ConversationListResponse(

                conversations,

                page,

                size,

                slice.hasNext()
        );
    }


    // 7. 查询会话详情
    @Transactional(readOnly = true)
    public ConversationDetailResponse getConversation(
            Long userId,
            String threadId
    ) {

        AgentConversation conversation =
                requireActiveConversation(
                        userId,
                        threadId
                );

        String title = resolveDefaultTitles(List.of(conversation))
                .getOrDefault(conversation.getId(), conversation.getTitle());
        return new ConversationDetailResponse(
                conversation.getThreadId(), title, conversation.getStatus(),
                conversation.getLastMessageAt(), conversation.getCreatedAt(),
                conversation.getUpdatedAt()
        );
    }

    private Map<Long, String> resolveDefaultTitles(List<AgentConversation> conversations) {
        // 仅使用已经按当前用户授权查出的会话 ID。
        List<Long> ids = conversations.stream()
                .filter(conversation -> DEFAULT_TITLE.equals(conversation.getTitle()))
                .map(AgentConversation::getId)
                .toList();
        if (ids.isEmpty()) {
            return Map.of();
        }

        Map<Long, String> titles = new HashMap<>();
        for (AgentMessageRepository.FirstUserMessage first :
                messageRepository.findFirstMessages(ids, MessageRole.USER)) {
            String content = first.getContent().strip().replaceAll("(?U)\\s+", " ").strip();
            if (!content.isEmpty()) {
                int end = content.offsetByCodePoints(0, Math.min(32, content.codePointCount(0, content.length())));
                titles.put(first.getConversationId(), content.substring(0, end));
            }
        }
        return titles;
    }


    // 8. 修改会话标题
    @Transactional
    public ConversationDetailResponse renameConversation(
            Long userId,
            String threadId,
            String title
    ) {

        validateUserId(userId);

        validateThreadId(threadId);

        String normalizedTitle = normalizeTitle(title);

        AgentConversation conversation =
                conversationRepository
                        .findForUpdate(
                                threadId,
                                userId,
                                ConversationStatus.ACTIVE
                        )
                        .orElseThrow(this::conversationNotFound);

        conversation.rename(normalizedTitle);

        // 同步数据库更新及 JPA 生命周期回调
        conversationRepository.flush();

        return ConversationDetailResponse.from(conversation);
    }


    // 9. 逻辑删除会话
    @Transactional
    public void deleteConversation(
            Long userId,
            String threadId
    ) {

        validateUserId(userId);

        validateThreadId(threadId);

        AgentConversation conversation =
                conversationRepository
                        .findForUpdate(
                                threadId,
                                userId,
                                ConversationStatus.ACTIVE
                        )
                        .orElseThrow(this::conversationNotFound);

        if (resumptions.existsActiveByConversationId(conversation.getId())) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "当前会话有尚未完成的审批");
        }
        conversation.markDeleted();
    }


    // 10. 校验用户 ID
    private void validateUserId(Long userId) {

        if (userId == null || userId <= 0) {

            throw new ResponseStatusException(
                    HttpStatus.UNAUTHORIZED,
                    "无效的用户身份"
            );
        }
    }


    // 11. 校验 Python Agent 会话标识
    private void validateThreadId(String threadId) {

        if (threadId == null || threadId.length() != 36) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "无效的会话标识"
            );
        }

        try {

            UUID uuid = UUID.fromString(threadId);

            // 仅允许标准格式的 UUID4
            if (
                    uuid.version() != 4
                            || uuid.variant() != 2
                            || !uuid.toString().equals(threadId)
            ) {

                throw new IllegalArgumentException(
                        "Invalid UUID4"
                );
            }

        } catch (IllegalArgumentException exception) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "无效的会话标识"
            );
        }
    }


    // 12. 校验分页参数
    private void validatePagination(
            int page,
            int size
    ) {

        if (page < 0 || size < 1 || size > MAX_PAGE_SIZE) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "无效的分页参数"
            );
        }
    }


    // 13. 初始化会话标题
    private String normalizeInitialTitle(String title) {

        if (title == null || title.isBlank()) {

            return DEFAULT_TITLE;
        }

        return normalizeTitle(title);
    }


    // 14. 校验并规范化标题
    private String normalizeTitle(String title) {

        if (title == null || title.isBlank()) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "会话标题不能为空"
            );
        }

        String normalizedTitle = title.strip();

        if (normalizedTitle.length() > MAX_TITLE_LENGTH) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "会话标题不能超过128个字符"
            );
        }

        return normalizedTitle;
    }


    // 15. 统一会话访问异常
    private ResponseStatusException conversationNotFound() {

        return new ResponseStatusException(
                HttpStatus.NOT_FOUND,
                "会话不存在或无权访问"
        );
    }
}
