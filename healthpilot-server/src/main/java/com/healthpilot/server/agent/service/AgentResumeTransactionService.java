package com.healthpilot.server.agent.service;

import com.healthpilot.server.agent.dto.*;
import com.healthpilot.server.agent.entity.AgentMessage;
import com.healthpilot.server.agent.enums.ConversationStatus;
import com.healthpilot.server.agent.enums.AgentResumptionStatus;
import com.healthpilot.server.agent.repository.*;
import com.healthpilot.server.decision.dto.DecisionResponse;
import com.healthpilot.server.decision.enums.DecisionType;
import com.healthpilot.server.decision.repository.DecisionRequestRepository;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

import tools.jackson.databind.json.JsonMapper;

import java.util.Objects;
import java.util.Optional;
import java.util.Set;

@Service
public class AgentResumeTransactionService {

    private final AgentDecisionResumptionRepository
            resumptionRepository;

    private final DecisionRequestRepository
            decisionRepository;

    private final AgentConversationRepository
            conversationRepository;

    private final AgentMessageRepository
            messageRepository;

    private final JsonMapper jsonMapper;

    public AgentResumeTransactionService(
            AgentDecisionResumptionRepository resumptionRepository,
            DecisionRequestRepository decisionRepository,
            AgentConversationRepository conversationRepository,
            AgentMessageRepository messageRepository,
            JsonMapper jsonMapper
    ) {

        this.resumptionRepository = resumptionRepository;
        this.decisionRepository = decisionRepository;
        this.conversationRepository = conversationRepository;
        this.messageRepository = messageRepository;
        this.jsonMapper = jsonMapper;
    }

    public record ResumeWork(
            AgentResumeRequest request,
            Long conversationId,
            Long finalMessageId
    ) {}

    // 1. 准备恢复请求
    @Transactional
    public Optional<ResumeWork> prepare(
            Long userId,
            Long decisionId
    ) {

        var relation = resumptionRepository
                .findByDecisionId(decisionId);

        // 普通七天计划审批不需要恢复 Agent
        if (relation.isEmpty()) {
            if (decisionRepository.findByIdAndUserId(decisionId, userId).isEmpty()) {
                throw new ResponseStatusException(HttpStatus.NOT_FOUND, "决策不存在");
            }
            return Optional.empty();
        }

        var conversation = conversationRepository
                .findOwnedConversationForUpdate(
                        relation.get().conversationId(),
                        userId,
                        ConversationStatus.ACTIVE
                )
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "审批会话不存在"));

        var decision = decisionRepository
                .findForUpdate(decisionId, userId)
                .orElseThrow();

        var resumption = resumptionRepository
                .findByDecisionIdForUpdate(decisionId)
                .orElseThrow();

        if (!Objects.equals(
                resumption.conversationId(),
                conversation.getId()
        )) {
            throw new IllegalStateException(
                    "审批会话关系不匹配"
            );
        }

        if (decision.getDecisionType()
                != DecisionType.MEMORY_CHANGE) {

            throw new IllegalStateException(
                    "不支持该审批恢复类型"
            );
        }

        if (!Set.of(
                "APPROVED",
                "REJECTED",
                "EXPIRED",
                "STALE"
        ).contains(decision.getStatus().name())
                || decision.getResolvedAt() == null) {

            throw new ResponseStatusException(HttpStatus.CONFLICT, "审批尚未完成");
        }

        if (resumption.status()
                != AgentResumptionStatus.PENDING_RESUME
                && resumption.status()
                != AgentResumptionStatus.COMPLETED) {

            throw new IllegalStateException(
                    "当前状态不允许恢复"
            );
        }

        var response = DecisionResponse.from(decision);

        var node = jsonMapper.createObjectNode();

        node.put("threadId", conversation.getThreadId());
        node.put("proposalId", resumption.proposalId());
        node.put("decisionId", response.id());
        node.put("decisionVersion", response.version());
        node.put("decisionType", response.decisionType().name());
        node.put("status", response.status().name());
        node.put("resolvedAt", response.resolvedAt());

        node.set(
                "resultReference",
                response.resultReference()
        );

        var request = jsonMapper.treeToValue(
                node,
                AgentResumeRequest.class
        );

        return Optional.of(new ResumeWork(
                request,
                conversation.getId(),
                resumption.finalMessageId()
        ));
    }

    // 2. 保存恢复后的最终消息
    @Transactional
    public MessageResponse complete(
            Long userId,
            Long decisionId,
            ResumeWork work,
            AgentResumeResponse response
    ) {

        var conversation = conversationRepository
                .findOwnedConversationForUpdate(
                        work.conversationId(),
                        userId,
                        ConversationStatus.ACTIVE
                )
                .orElseThrow();

        var decision = decisionRepository
                .findForUpdate(decisionId, userId)
                .orElseThrow();

        var resumption = resumptionRepository
                .findByDecisionIdForUpdate(decisionId)
                .orElseThrow();

        var request = work.request();

        if (!Objects.equals(
                resumption.conversationId(),
                conversation.getId()
        )
                || !Objects.equals(
                decision.getVersion(),
                request.decisionVersion()
        )
                || !Objects.equals(
                response.proposalId(),
                resumption.proposalId()
        )
                || !Objects.equals(
                response.decisionId(),
                decision.getId().toString()
        )
                || !Objects.equals(
                response.decisionVersion(),
                decision.getVersion()
        )) {

            throw new IllegalStateException(
                    "Agent恢复响应与审批不一致"
            );
        }

        // 重复恢复不会重复保存消息
        if (resumption.status()
                == AgentResumptionStatus.COMPLETED) {

            return MessageResponse.from(
                    messageRepository.findById(
                            resumption.finalMessageId()
                    ).orElseThrow()
            );
        }

        if (resumption.status()
                != AgentResumptionStatus.PENDING_RESUME) {

            throw new IllegalStateException(
                    "审批恢复状态无效"
            );
        }

        var chat = response.response();

        if (chat == null
                || !"READY".equals(chat.status())
                || !"HEALTH_CHAT".equals(chat.intent())
                || !conversation.getThreadId()
                .equals(chat.thread_id())
                || !(chat.data() instanceof String text)
                || text.isBlank()
                || chat.memory_candidates() == null
                || !chat.memory_candidates().isEmpty()
                || chat.adjustment_target() != null) {

            throw new IllegalStateException(
                    "Agent恢复结果无效"
            );
        }

        AgentMessage message =
                AgentMessage.createAssistantMessage(
                        conversation.getId(),
                        text,
                        "HEALTH_CHAT",
                        "READY",
                        null
                );

        messageRepository.saveAndFlush(message);

        conversation.updateLastMessageAt(
                message.getCreatedAt()
        );

        resumptionRepository.markCompleted(
                decisionId,
                message.getId()
        );

        return MessageResponse.from(message);
    }
}
