package com.healthpilot.server.agent.service;

import com.healthpilot.server.agent.dto.AgentApprovalRequest;
import com.healthpilot.server.agent.entity.AgentConversation;
import com.healthpilot.server.agent.entity.AgentMessage;
import com.healthpilot.server.agent.enums.AgentResumptionStatus;
import com.healthpilot.server.agent.repository.AgentConversationRepository;
import com.healthpilot.server.agent.repository.AgentDecisionResumptionRepository;
import com.healthpilot.server.agent.repository.AgentFirstTurnRepository;
import com.healthpilot.server.agent.repository.AgentMessageRepository;

import com.healthpilot.server.decision.dto.DecisionResponse;
import com.healthpilot.server.decision.enums.DecisionStatus;
import com.healthpilot.server.decision.enums.DecisionType;
import com.healthpilot.server.decision.repository.DecisionRequestRepository;
import com.healthpilot.server.decision.service.MemoryDecisionProposalService;

import jakarta.validation.Validator;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import tools.jackson.databind.json.JsonMapper;

import java.util.Objects;
import java.util.UUID;

/**
 * 接收 Python Agent 提交的人工审批申请。
 */
@Service
public class AgentMemoryApprovalService {

    private final ConversationService conversationService;

    private final AgentConversationRepository conversationRepository;

    private final AgentMessageRepository messageRepository;

    private final DecisionRequestRepository decisionRepository;

    private final AgentDecisionResumptionRepository resumptionRepository;

    private final MemoryDecisionProposalService proposalService;

    private final JsonMapper jsonMapper;

    private final Validator validator;
    private final AgentFirstTurnRepository firstTurns;

    public AgentMemoryApprovalService(

            ConversationService conversationService,

            AgentConversationRepository conversationRepository,

            AgentMessageRepository messageRepository,

            DecisionRequestRepository decisionRepository,

            AgentDecisionResumptionRepository resumptionRepository,

            MemoryDecisionProposalService proposalService,

            JsonMapper jsonMapper,

            Validator validator,
            AgentFirstTurnRepository firstTurns
    ) {

        this.conversationService = conversationService;
        this.conversationRepository = conversationRepository;
        this.messageRepository = messageRepository;
        this.decisionRepository = decisionRepository;
        this.resumptionRepository = resumptionRepository;
        this.proposalService = proposalService;
        this.jsonMapper = jsonMapper;
        this.validator = validator;
        this.firstTurns = firstTurns;
    }

    /**
     * 1. 保存 Agent 待审批消息和审批关联。
     *
     * 只允许可信 Java 业务层调用。
     */
    @Transactional(isolation = Isolation.READ_COMMITTED)
    public DecisionResponse saveWaitingTurn(

            Long userId,

            String requestThreadId,

            String responseThreadId,

            String originalUserContent,

            AgentApprovalRequest approval

    ) {

        // 1.1 校验审批参数
        String proposalId = validateApproval(approval);

        // 1.2 校验请求与响应会话一致
        if (requestThreadId != null
                && !Objects.equals(
                requestThreadId,
                responseThreadId
        )) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_GATEWAY,
                    "Agent 返回了非预期会话"
            );
        }

        // 1.3 创建会话或获取已有会话行锁
        AgentConversation conversation;

        boolean existingConversation =
                conversationRepository
                        .existsByThreadId(responseThreadId);

        if (requestThreadId == null
                && !existingConversation) {

            conversation =
                    conversationService.createConversation(
                            userId,
                            responseThreadId,
                            "新会话"
                    );

            // 确保主键和数据库记录已经生成
            conversationRepository.flush();

        } else {

            conversation =
                    conversationService
                            .requireActiveConversationForUpdate(
                                    userId,
                                    responseThreadId
                            );
        }

        // 1.4 根据 proposalId 检查重复申请
        var previous = resumptionRepository
                .findByProposalId(proposalId);

        if (previous.isPresent()) {

            var record = previous.get();

            if (!Objects.equals(
                    record.conversationId(),
                    conversation.getId()
            )) {

                throw conflict("审批申请与会话不一致");
            }

            var decision = decisionRepository
                    .findByIdAndUserId(
                            record.decisionId(),
                            userId
                    )
                    .orElseThrow(() ->
                            conflict("审批关联记录不存在")
                    );

            // 获取原始的暂停消息
            AgentMessage source = messageRepository
                    .findById(
                            decision.getSourceMessageId()
                    )
                    .orElseThrow(() ->
                            conflict("审批来源消息不存在")
                    );

            AgentApprovalRequest original =
                    jsonMapper.treeToValue(
                            source.getResponsePayload(),
                            AgentApprovalRequest.class
                    );

            if (decision.getDecisionType()
                    != DecisionType.MEMORY_CHANGE

                    || !Objects.equals(
                    source.getConversationId(),
                    conversation.getId()
            )

                    || !Objects.equals(original, approval)) {

                throw conflict("重复审批申请内容不一致");
            }

            // 直接返回原决策，不重复写入消息
            if (requestThreadId == null) {
                firstTurns.complete(userId, responseThreadId);
            }
            return DecisionResponse.from(decision);
        }

        // 1.5 新会话不能绑定其他已存在会话
        if (requestThreadId == null
                && existingConversation) {

            throw conflict("Agent 会话已存在");
        }

        // 1.6 每个会话只能存在一个活动恢复任务
        if (resumptionRepository
                .existsActiveByConversationId(
                        conversation.getId()
                )) {

            throw conflict("当前会话已有待处理审批");
        }

        // 1.7 校验原始用户消息
        if (originalUserContent == null
                || originalUserContent.isBlank()) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "缺少原始审批用户消息"
            );
        }

        // 1.8 保存用户消息
        messageRepository.save(
                AgentMessage.createUserMessage(
                        conversation.getId(),
                        originalUserContent
                )
        );

        // 1.9 保存待审批助手消息
        AgentMessage assistantMessage =
                messageRepository.saveAndFlush(
                        AgentMessage.createAssistantMessage(

                                conversation.getId(),

                                "请确认是否保存本次长期记忆修改。",

                                "HEALTH_CHAT",

                                "WAITING_APPROVAL",

                                jsonMapper.valueToTree(approval)
                        )
                );

        // 1.10 更新会话消息时间
        conversation.updateLastMessageAt(
                assistantMessage.getCreatedAt()
        );

        // 1.11 创建业务审批申请
        DecisionResponse decision =
                proposalService.createAgentMemoryDecision(
                        userId,
                        assistantMessage.getId()
                );

        // 1.12 计算 Agent 恢复状态
        AgentResumptionStatus resumeStatus;

        if (decision.status() == DecisionStatus.PENDING) {

            resumeStatus =
                    AgentResumptionStatus.WAITING_DECISION;

        } else if (
                decision.status() == DecisionStatus.STALE
        ) {

            resumeStatus =
                    AgentResumptionStatus.PENDING_RESUME;

        } else {

            throw new IllegalStateException(
                    "新建审批状态不合法"
            );
        }

        // 1.13 保存审批恢复关联
        resumptionRepository.insert(

                Long.valueOf(decision.id()),

                proposalId,

                conversation.getId(),

                resumeStatus
        );

        if (requestThreadId == null) {
            firstTurns.complete(userId, responseThreadId);
        }
        return decision;
    }

    /**
     * 2. 验证 Agent 审批参数。
     */
    private String validateApproval(
            AgentApprovalRequest approval
    ) {

        if (approval == null

                || !validator.validate(approval).isEmpty()

                || approval.proposalId() == null

                || !"MEMORY_CHANGE".equals(
                String.valueOf(approval.decisionType())
        )) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_GATEWAY,
                    "Agent 审批参数不合法"
            );
        }

        String proposalId =
                approval.proposalId().toString();

        try {

            UUID uuid = UUID.fromString(proposalId);

            if (uuid.version() != 4
                    || uuid.variant() != 2
                    || !uuid.toString().equals(proposalId)) {

                throw new IllegalArgumentException();
            }

        } catch (IllegalArgumentException exception) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_GATEWAY,
                    "Agent 审批申请ID不合法"
            );
        }

        return proposalId;
    }

    private ResponseStatusException conflict(
            String message
    ) {

        return new ResponseStatusException(
                HttpStatus.CONFLICT,
                message
        );
    }
}
