package com.healthpilot.server.decision.service;

import com.healthpilot.server.agent.entity.AgentMessage;
import com.healthpilot.server.agent.enums.ConversationStatus;
import com.healthpilot.server.agent.enums.MessageRole;
import com.healthpilot.server.agent.repository.AgentConversationRepository;
import com.healthpilot.server.agent.repository.AgentMessageRepository;

import com.healthpilot.server.decision.dto.DecisionResponse;
import com.healthpilot.server.decision.dto.MemoryChangeProposal;
import com.healthpilot.server.decision.entity.DecisionRequestEntity;
import com.healthpilot.server.decision.enums.DecisionType;
import com.healthpilot.server.decision.repository.DecisionRequestRepository;

import com.healthpilot.server.memory.dto.UserMemoryResponse;
import com.healthpilot.server.memory.enums.MemoryStatus;
import com.healthpilot.server.memory.service.MemoryService;

import jakarta.validation.Validator;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;

import java.util.Objects;
import java.util.Optional;

import com.healthpilot.server.agent.dto.AgentApprovalRequest;
import com.healthpilot.server.memory.dto.CreateUserMemoryRequest;
import com.healthpilot.server.memory.enums.MemorySource;
import org.springframework.transaction.annotation.Propagation;

/**
 * 长期记忆人工决策候选申请服务。
 *
 * 只能由可信 Java 业务层调用。
 */
@Service
public class MemoryDecisionProposalService {

    private static final int CANDIDATE_INDEX = 0;

    private static final long EXPIRATION_HOURS = 24;

    private final DecisionRequestRepository decisionRepository;

    private final AgentMessageRepository messageRepository;

    private final AgentConversationRepository conversationRepository;

    private final MemoryService memoryService;

    private final JsonMapper jsonMapper;

    private final Validator validator;

    public MemoryDecisionProposalService(

            DecisionRequestRepository decisionRepository,

            AgentMessageRepository messageRepository,

            AgentConversationRepository conversationRepository,

            MemoryService memoryService,

            JsonMapper jsonMapper,

            Validator validator

    ) {

        this.decisionRepository = decisionRepository;
        this.messageRepository = messageRepository;
        this.conversationRepository = conversationRepository;
        this.memoryService = memoryService;
        this.jsonMapper = jsonMapper;
        this.validator = validator;
    }

    /**
     * 1. 根据可信消息创建长期记忆变更申请。
     *
     * 不接受浏览器直接提供的候选内容。
     */
    @Transactional
    public DecisionResponse createMemoryDecision(

            Long userId,

            Long sourceMessageId

    ) {

        validateIdentity(userId, sourceMessageId);

        // 1.1 查询来源消息
        AgentMessage message = messageRepository
                .findById(sourceMessageId)
                .orElseThrow(() ->
                        notFound("来源消息不存在")
                );

        // 1.2 校验所属会话并加锁
        conversationRepository
                .findOwnedConversationForUpdate(

                        message.getConversationId(),

                        userId,

                        ConversationStatus.ACTIVE

                )
                .orElseThrow(() ->
                        notFound("来源消息不存在")
                );

        // 1.3 校验消息状态
        validateSourceMessage(message);

        // 1.4 从已持久化的消息读取候选申请
        MemoryChangeProposal proposal =
                parseProposal(message.getResponsePayload());

        // 1.5 检查是否已经存在相同来源的申请
        Optional<DecisionRequestEntity> existing =
                decisionRepository
                        .findByUserIdAndSourceMessageIdAndCandidateIndex(

                                userId,

                                sourceMessageId,

                                CANDIDATE_INDEX
                        );

        if (existing.isPresent()) {

            DecisionRequestEntity decision = existing.get();

            if (decision.getDecisionType()
                    != DecisionType.MEMORY_CHANGE

                    || !Objects.equals(
                    decision.getTargetId(),
                    proposal.targetId()
            )

                    || !Objects.equals(
                    decision.getTargetVersion(),
                    proposal.targetVersion()
            )) {

                throw conflict("来源消息已存在不同决策申请");
            }

            return DecisionResponse.from(decision);
        }

        // 1.6 校验当前记忆业务状态
        validateTarget(userId, proposal);

        // 1.7 构建不可修改的候选内容
        JsonNode payload =
                jsonMapper.valueToTree(
                        proposal.memory()
                );

        LocalDateTime now = LocalDateTime
                .now(ZoneOffset.UTC)
                .truncatedTo(ChronoUnit.MICROS);

        String title = proposal.targetId() == null
                ? "新增长期健康记忆"
                : "修改长期健康记忆";

        // 1.8 创建待确认决策
        DecisionRequestEntity decision =
                new DecisionRequestEntity(

                        userId,

                        sourceMessageId,

                        CANDIDATE_INDEX,

                        DecisionType.MEMORY_CHANGE,

                        proposal.targetId(),

                        proposal.targetVersion(),

                        title,

                        "用户确认后才更新长期记忆",

                        payload,

                        now,

                        now.plusHours(EXPIRATION_HOURS)
                );

        return DecisionResponse.from(

                decisionRepository.saveAndFlush(decision)
        );
    }

    /**
     * 2. 校验来源消息。
     */
    private void validateSourceMessage(
            AgentMessage message
    ) {

        if (message.getRole() != MessageRole.ASSISTANT

                || !"READY".equals(
                message.getResponseStatus()
        )

                || !"HEALTH_CHAT".equals(
                message.getIntent()
        )) {

            throw badRequest(
                    "当前消息不能创建记忆决策"
            );
        }
    }

    /**
     * 3. 解析来源消息中的记忆变更候选。
     */
    private MemoryChangeProposal parseProposal(
            JsonNode payload
    ) {

        if (payload == null || !payload.isObject()) {

            throw badRequest("记忆候选数据不存在");
        }

        JsonNode candidate = payload.get("memoryChange");

        if (candidate == null || !candidate.isObject()) {

            throw badRequest("记忆变更候选不存在");
        }

        MemoryChangeProposal proposal;

        try {

            proposal = jsonMapper.treeToValue(

                    candidate,

                    MemoryChangeProposal.class
            );

        } catch (RuntimeException exception) {

            throw badRequest("记忆候选数据格式异常");
        }

        if (proposal == null

                || !validator.validate(proposal).isEmpty()) {

            throw badRequest("记忆候选参数不合法");
        }

        if ((proposal.targetId() == null)

                != (proposal.targetVersion() == null)) {

            throw badRequest("记忆候选目标参数不完整");
        }

        return proposal;
    }

    /**
     * 4. 检查候选申请依赖的业务状态。
     */
    private void validateTarget(

            Long userId,

            MemoryChangeProposal proposal

    ) {

        Optional<UserMemoryResponse> existing =
                memoryService.findByKey(

                        userId,

                        proposal.memory().memoryKey()
                );

        // 新增记忆
        if (proposal.targetId() == null) {

            if (existing.isPresent()) {

                throw conflict("记忆已经存在");
            }

            return;
        }

        // 修改已有记忆
        UserMemoryResponse memory =
                existing.orElseThrow(() ->
                        notFound("目标记忆不存在")
                );

        if (!Objects.equals(

                memory.id(),

                proposal.targetId().toString()

        ) || !Objects.equals(

                memory.version(),

                proposal.targetVersion()

        ) || memory.status() != MemoryStatus.ACTIVE) {

            throw conflict(
                    "目标记忆已经变化，请重新生成候选"
            );
        }
    }

    /**
     * 5. 校验身份及来源消息 ID。
     */
    private void validateIdentity(

            Long userId,

            Long sourceMessageId

    ) {

        if (userId == null || userId <= 0) {

            throw new ResponseStatusException(
                    HttpStatus.UNAUTHORIZED,
                    "无效的用户身份"
            );
        }

        if (sourceMessageId == null
                || sourceMessageId <= 0) {

            throw badRequest("来源消息ID不合法");
        }
    }

    private ResponseStatusException badRequest(
            String message
    ) {

        return new ResponseStatusException(
                HttpStatus.BAD_REQUEST,
                message
        );
    }

    private ResponseStatusException notFound(
            String message
    ) {

        return new ResponseStatusException(
                HttpStatus.NOT_FOUND,
                message
        );
    }

    private ResponseStatusException conflict(
            String message
    ) {

        return new ResponseStatusException(
                HttpStatus.CONFLICT,
                message
        );
    }

    /**
     * 根据已经持久化的 Agent 暂停消息创建审批申请。
     *
     * 必须参与外部聊天持久化事务。
     */
    @Transactional(propagation = Propagation.MANDATORY)
    public DecisionResponse createAgentMemoryDecision(
            Long userId,
            Long sourceMessageId
    ) {

        // 1. 校验身份
        validateIdentity(userId, sourceMessageId);

        // 2. 获取来源消息
        AgentMessage message = messageRepository
                .findById(sourceMessageId)
                .orElseThrow(() ->
                        notFound("来源消息不存在")
                );

        // 3. 校验会话归属
        conversationRepository
                .findOwnedConversationForUpdate(
                        message.getConversationId(),
                        userId,
                        ConversationStatus.ACTIVE
                )
                .orElseThrow(() ->
                        notFound("来源消息不存在")
                );

        // 4. 验证 Agent 暂停消息
        if (message.getRole() != MessageRole.ASSISTANT

                || !"WAITING_APPROVAL".equals(
                message.getResponseStatus()
        )

                || !"HEALTH_CHAT".equals(
                message.getIntent()
        )) {

            throw badRequest("来源审批消息状态不合法");
        }

        // 5. 解析经过 Java 保存的审批申请
        AgentApprovalRequest approval;

        try {

            approval = jsonMapper.treeToValue(
                    message.getResponsePayload(),
                    AgentApprovalRequest.class
            );

        } catch (RuntimeException exception) {

            throw badRequest("Agent 审批申请数据异常");
        }

        if (approval == null
                || !validator.validate(approval).isEmpty()
                || !"MEMORY_CHANGE".equals(
                String.valueOf(approval.decisionType())
        )) {

            throw badRequest("Agent 审批申请不合法");
        }

        // 6. 转换为已有的长期记忆候选 DTO
        var change = approval.memoryChange();

        CreateUserMemoryRequest memory =
                jsonMapper.treeToValue(
                        jsonMapper.valueToTree(change.memory()),
                        CreateUserMemoryRequest.class
                );

        Long targetId = change.targetId() == null
                ? null
                : Long.valueOf(
                change.targetId().toString()
        );

        Long targetVersion = change.targetVersion() == null
                ? null
                : Long.valueOf(
                change.targetVersion().toString()
        );

        MemoryChangeProposal proposal =
                new MemoryChangeProposal(
                        memory,
                        targetId,
                        targetVersion
                );

        // 7. 验证业务候选
        if (!validator.validate(proposal).isEmpty()

                || memory.source() != MemorySource.USER_STATEMENT

                || (targetId == null) != (targetVersion == null)) {

            throw badRequest("长期记忆修改候选不合法");
        }

        // 8. 防止来源消息重复创建审批
        Optional<DecisionRequestEntity> previous =
                decisionRepository
                        .findByUserIdAndSourceMessageIdAndCandidateIndex(
                                userId,
                                sourceMessageId,
                                CANDIDATE_INDEX
                        );

        if (previous.isPresent()) {

            DecisionRequestEntity existing = previous.get();

            if (existing.getDecisionType()
                    != DecisionType.MEMORY_CHANGE

                    || !Objects.equals(
                    existing.getTargetId(),
                    targetId
            )

                    || !Objects.equals(
                    existing.getTargetVersion(),
                    targetVersion
            )) {

                throw conflict("来源消息已绑定其他审批");
            }

            return DecisionResponse.from(existing);
        }

        // 9. 检查目标记忆是否仍然有效
        boolean targetMatches = matchesAgentMemoryTarget(
                userId,
                proposal
        );

        LocalDateTime now = LocalDateTime
                .now(ZoneOffset.UTC)
                .truncatedTo(ChronoUnit.MICROS);

        // 10. 创建待确认决策
        DecisionRequestEntity decision =
                new DecisionRequestEntity(

                        userId,

                        sourceMessageId,

                        CANDIDATE_INDEX,

                        DecisionType.MEMORY_CHANGE,

                        targetId,

                        targetVersion,

                        targetId == null
                                ? "新增长期健康记忆"
                                : "修改长期健康记忆",

                        "用户确认后才更新长期记忆",

                        jsonMapper.valueToTree(memory),

                        now,

                        now.plusHours(EXPIRATION_HOURS)
                );

        // 11. 目标已经变化，直接标记失效
        if (!targetMatches) {

            decision.markStale(now);
        }

        // 12. 保存申请
        return DecisionResponse.from(
                decisionRepository.saveAndFlush(decision)
        );
    }

    /**
     * 检查 Agent 提交的长期记忆修改目标。
     */
    private boolean matchesAgentMemoryTarget(
            Long userId,
            MemoryChangeProposal proposal
    ) {

        Optional<UserMemoryResponse> existing =
                memoryService.findByKey(
                        userId,
                        proposal.memory().memoryKey()
                );

        // 新增记忆时必须不存在对应记录
        if (proposal.targetId() == null) {

            return existing.isEmpty();
        }

        if (existing.isEmpty()) {

            return false;
        }

        UserMemoryResponse memory = existing.get();

        // 验证目标身份、版本、状态、来源及分类
        return Objects.equals(
                memory.id(),
                proposal.targetId().toString()
        )

                && Objects.equals(
                memory.version(),
                proposal.targetVersion()
        )

                && memory.status() == MemoryStatus.ACTIVE

                && memory.source() == MemorySource.USER_STATEMENT

                && memory.category() == proposal.memory().category();
    }
}