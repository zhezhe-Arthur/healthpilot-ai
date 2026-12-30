package com.healthpilot.server.decision.service;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import com.healthpilot.server.agent.entity.AgentMessage;
import com.healthpilot.server.agent.enums.ConversationStatus;
import com.healthpilot.server.agent.enums.MessageRole;
import com.healthpilot.server.agent.repository.AgentConversationRepository;
import com.healthpilot.server.agent.repository.AgentMessageRepository;

import com.healthpilot.server.decision.dto.CreatePlanDecisionCommand;
import com.healthpilot.server.decision.dto.DecisionResponse;
import com.healthpilot.server.decision.entity.DecisionRequestEntity;
import com.healthpilot.server.decision.enums.DecisionStatus;
import com.healthpilot.server.decision.enums.DecisionType;
import com.healthpilot.server.decision.repository.DecisionRequestRepository;

import com.healthpilot.server.healthplan.dto.SaveHealthPlanDraftRequest;
import com.healthpilot.server.healthplan.entity.HealthPlanEntity;
import com.healthpilot.server.healthplan.repository.HealthPlanRepository;
import com.healthpilot.server.healthplan.service.HealthPlanService;

import jakarta.validation.Validator;

import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Slice;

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

import com.healthpilot.server.decision.dto.ResolveDecisionRequest;

import com.healthpilot.server.decision.executor.DecisionExecutionCommand;
import com.healthpilot.server.decision.executor.DecisionExecutionResult;
import com.healthpilot.server.decision.executor.DecisionExecutorDispatcher;

import com.healthpilot.server.agent.repository.AgentDecisionResumptionRepository;
import com.healthpilot.server.agent.enums.AgentResumptionStatus;




/**
 * HITL 人工决策申请管理服务。
 */
@Service
public class DecisionService {

    // 1. 默认申请有效期：24小时
    private static final long EXPIRATION_HOURS = 24;

    // 当前一条计划消息只产生一个计划决策
    private static final int PLAN_CANDIDATE_INDEX = 0;

    private final DecisionRequestRepository decisionRepository;

    private final AgentMessageRepository messageRepository;

    private final AgentConversationRepository conversationRepository;

    private final HealthPlanRepository planRepository;

    private final HealthPlanService healthPlanService;

    private final JsonMapper jsonMapper;

    private final Validator validator;

    private final DecisionExecutorDispatcher executorDispatcher;

    private final AgentDecisionResumptionRepository resumptionRepository;

    public DecisionService(
            DecisionRequestRepository decisionRepository,
            AgentMessageRepository messageRepository,
            AgentConversationRepository conversationRepository,
            HealthPlanRepository planRepository,
            HealthPlanService healthPlanService,
            JsonMapper jsonMapper,
            Validator validator,
            DecisionExecutorDispatcher executorDispatcher,
            AgentDecisionResumptionRepository resumptionRepository
    ) {

        this.decisionRepository = decisionRepository;
        this.messageRepository = messageRepository;
        this.conversationRepository = conversationRepository;
        this.planRepository = planRepository;
        this.healthPlanService = healthPlanService;
        this.jsonMapper = jsonMapper;
        this.validator = validator;
        this.executorDispatcher = executorDispatcher;
        this.resumptionRepository = resumptionRepository;
    }

    /**
     * 2. 创建健康计划人工决策申请。
     *
     * 只能由可信 Java 业务层调用。
     * 不允许直接暴露为外部创建接口。
     */
    @Transactional
    public DecisionResponse createPlanDecision(
            Long userId,
            CreatePlanDecisionCommand command
    ) {

        validateUserId(userId);

        validateCommand(command);

        // 2.1 获取来源助手消息
        AgentMessage message = messageRepository
                .findById(command.sourceMessageId())
                .orElseThrow(() ->
                        notFound("来源消息不存在")
                );

        // 2.2 校验并锁定消息所属会话
        conversationRepository
                .findOwnedConversationForUpdate(
                        message.getConversationId(),
                        userId,
                        ConversationStatus.ACTIVE
                )
                .orElseThrow(() ->
                        notFound("来源消息不存在")
                );

        // 2.3 校验消息状态
        validateSourceMessage(message);

        // 2.4 根据可信消息确定决策类型
        DecisionType type = resolveDecisionType(
                message.getIntent()
        );

        validateTargetParameters(type, command);

        // 2.5 防止同一候选方案重复创建
        Optional<DecisionRequestEntity> existing =
                decisionRepository
                        .findByUserIdAndSourceMessageIdAndCandidateIndex(
                                userId,
                                message.getId(),
                                PLAN_CANDIDATE_INDEX
                        );

        if (existing.isPresent()) {

            DecisionRequestEntity decision = existing.get();

            // 同一个来源不能重新绑定另一业务目标
            if (decision.getDecisionType() != type
                    || !Objects.equals(
                    decision.getTargetId(),
                    command.targetId()
            )
                    || !Objects.equals(
                    decision.getTargetVersion(),
                    command.targetVersion()
            )) {

                throw conflict("来源消息已存在不同的决策申请");
            }

            return DecisionResponse.from(decision);
        }

        // 2.6 从助手消息读取已保存的候选计划
        JsonNode payload = message.getResponsePayload();

        SaveHealthPlanDraftRequest draft =
                parsePlanPayload(payload);

        // 2.7 校验候选计划与业务记录
        validatePlanTarget(
                userId,
                type,
                command,
                draft
        );

        // 2.8 构建用户可见标题
        String title = type == DecisionType.PLAN_CREATE
                ? "创建七天健康计划"
                : "调整七天健康计划";

        LocalDateTime now = nowUtc();

        // 2.9 创建不可修改的候选申请
        DecisionRequestEntity decision =
                new DecisionRequestEntity(

                        userId,

                        message.getId(),

                        PLAN_CANDIDATE_INDEX,

                        type,

                        command.targetId(),

                        command.targetVersion(),

                        title,

                        "目标计划周：" + draft.weekStartDate(),

                        payload,

                        now,

                        now.plusHours(EXPIRATION_HOURS)
                );

        // 2.10 保存申请
        DecisionRequestEntity saved =
                decisionRepository.saveAndFlush(decision);

        return DecisionResponse.from(saved);
    }

    /**
     * 3. 查询指定决策申请。
     */
    @Transactional(readOnly = true)
    public DecisionResponse getDecision(
            Long userId,
            Long decisionId
    ) {

        validateUserId(userId);

        if (decisionId == null || decisionId <= 0) {
            throw badRequest("决策申请ID无效");
        }

        return decisionRepository
                .findByIdAndUserId(
                        decisionId,
                        userId
                )
                .map(DecisionResponse::from)
                .orElseThrow(() ->
                        notFound("决策申请不存在")
                );
    }

    /**
     * 4 分页查询当前用户的人工决策。
     */
    @Transactional(readOnly = true)
    public Slice<DecisionResponse> listDecisions(
            Long userId,
            DecisionStatus status,
            int page,
            int size
    ) {

        // 1. 校验用户
        validateUserId(userId);


        // 2. 校验分页参数
        if (page < 0 || size < 1 || size > 50) {

            throw badRequest(
                    "无效的决策分页参数"
            );
        }


        // 3. 构造分页查询参数
        PageRequest pageable =
                PageRequest.of(page, size);


        // 4. 获取本次查询的统一时间
        LocalDateTime now = nowUtc();


        Slice<DecisionRequestEntity> slice;


        // 5. 查询全部决策
        if (status == null) {

            slice = decisionRepository
                    .findByUserIdOrderByCreatedAtDescIdDesc(
                            userId,
                            pageable
                    );

        } else if (status == DecisionStatus.PENDING) {

            // 6. 查询仍然有效的待确认决策
            slice = decisionRepository
                    .findByUserIdAndStatusAndExpiresAtAfterOrderByCreatedAtDescIdDesc(
                            userId,
                            DecisionStatus.PENDING,
                            now,
                            pageable
                    );

        } else if (status == DecisionStatus.EXPIRED) {

            // 7. 查询已经过期的决策
            slice = decisionRepository.findExpiredDecisions(
                    userId,
                    DecisionStatus.EXPIRED,
                    DecisionStatus.PENDING,
                    now,
                    pageable
            );

        } else {

            // 8. 查询其他终态决策
            slice = decisionRepository
                    .findByUserIdAndStatusOrderByCreatedAtDescIdDesc(
                            userId,
                            status,
                            pageable
                    );
        }


        // 9. 转换为响应 DTO
        return slice.map(
                entity -> DecisionResponse.from(
                        entity,
                        now
                )
        );
    }

    /**
     * 5. 校验来源助手消息。
     */
    private void validateSourceMessage(
            AgentMessage message
    ) {

        if (message.getRole() != MessageRole.ASSISTANT) {

            throw badRequest(
                    "只有助手消息可以创建人工决策申请"
            );
        }

        if (!"READY".equals(message.getResponseStatus())) {

            throw badRequest(
                    "未完成安全审查的响应不能创建决策申请"
            );
        }
    }

    /**
     * 6. 解析计划决策类型。
     */
    private DecisionType resolveDecisionType(
            String intent
    ) {

        if ("GENERATE_PLAN".equals(intent)) {
            return DecisionType.PLAN_CREATE;
        }

        if ("ADJUST_PLAN".equals(intent)) {
            return DecisionType.PLAN_UPDATE;
        }

        throw badRequest(
                "当前助手消息不支持创建健康计划决策"
        );
    }

    /**
     * 7. 校验内部命令。
     */
    private void validateCommand(
            CreatePlanDecisionCommand command
    ) {

        if (command == null
                || !validator.validate(command).isEmpty()) {

            throw badRequest("决策申请参数无效");
        }
    }

    /**
     * 8. 校验业务目标参数。
     */
    private void validateTargetParameters(
            DecisionType type,
            CreatePlanDecisionCommand command
    ) {

        if (type == DecisionType.PLAN_CREATE) {

            if (command.targetId() != null
                    || command.targetVersion() != null) {

                throw badRequest(
                        "创建计划申请不允许指定已有目标"
                );
            }

        } else if (type == DecisionType.PLAN_UPDATE) {

            if (command.targetId() == null
                    || command.targetVersion() == null) {

                throw badRequest(
                        "调整计划必须提供目标ID及版本"
                );
            }
        }
    }

    /**
     * 9. 将候选数据转换为计划DTO。
     */
    private SaveHealthPlanDraftRequest parsePlanPayload(
            JsonNode payload
    ) {

        if (payload == null || !payload.isObject()) {

            throw badRequest("候选计划数据不存在");
        }

        SaveHealthPlanDraftRequest draft;

        try {

            draft = jsonMapper.treeToValue(
                    payload,
                    SaveHealthPlanDraftRequest.class
            );

        } catch (RuntimeException exception) {

            throw badRequest("候选计划数据格式不合法");
        }

        // 防止空任务条目进入原有校验方法
        if (draft == null
                || draft.items() == null
                || draft.items().stream().anyMatch(Objects::isNull)) {

            throw badRequest("候选计划任务不合法");
        }

        // 复用已有计划业务规则
        healthPlanService.validateDraftRequest(draft);

        return draft;
    }

    /**
     * 10. 校验业务目标。
     */
    private void validatePlanTarget(
            Long userId,
            DecisionType type,
            CreatePlanDecisionCommand command,
            SaveHealthPlanDraftRequest draft
    ) {

        // 10.1 创建新的健康计划
        if (type == DecisionType.PLAN_CREATE) {

            boolean exists = planRepository
                    .existsByUserIdAndWeekStartDate(
                            userId,
                            draft.weekStartDate()
                    );

            if (exists) {

                throw conflict(
                        "该周已有健康计划，请使用计划调整流程"
                );
            }

            return;
        }

        // 10.2 调整已有计划
        HealthPlanEntity target = planRepository
                .findByIdAndUserId(
                        command.targetId(),
                        userId
                )
                .orElseThrow(() ->
                        notFound("目标健康计划不存在")
                );

        // 校验是否为同一周计划
        if (!Objects.equals(
                target.getWeekStartDate(),
                draft.weekStartDate()
        )) {

            throw conflict(
                    "候选计划与目标计划日期不一致"
            );
        }

        // 保留现有草稿调整规则
        if (!"DRAFT".equals(target.getStatus())) {

            throw conflict(
                    "当前只支持调整未确认的健康计划"
            );
        }

        // 校验生成候选时的目标版本
        if (!Objects.equals(
                target.getVersion(),
                command.targetVersion()
        )) {

            throw conflict(
                    "目标计划已发生变化，请重新生成候选方案"
            );
        }
    }

    /**
     * 11. 校验用户身份。
     */
    private void validateUserId(Long userId) {

        if (userId == null || userId <= 0) {

            throw new ResponseStatusException(
                    HttpStatus.UNAUTHORIZED,
                    "无效的用户身份"
            );
        }
    }

    /**
     * 12. 获取统一UTC时间。
     */
    private LocalDateTime nowUtc() {

        return LocalDateTime
                .now(ZoneOffset.UTC)
                .truncatedTo(ChronoUnit.MICROS);
    }

    // 13. 固定业务异常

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
     * 用户确认候选决策。
     */
    @Transactional
    public DecisionResponse approveDecision(
            Long userId,
            Long decisionId,
            ResolveDecisionRequest request
    ) {

        return resolveDecision(
                userId,
                decisionId,
                request,
                true
        );
    }

    /**
     * 用户拒绝候选决策。
     */
    @Transactional
    public DecisionResponse rejectDecision(
            Long userId,
            Long decisionId,
            ResolveDecisionRequest request
    ) {

        return resolveDecision(
                userId,
                decisionId,
                request,
                false
        );
    }

    /**
     * 统一处理确认和拒绝操作。
     */
    private DecisionResponse resolveDecision(
            Long userId,
            Long decisionId,
            ResolveDecisionRequest request,
            boolean approve
    ) {

        // 1. 检查请求参数
        validateResolveRequest(
                userId,
                decisionId,
                request
        );

        // 检查当前决策是否关联 Agent 人工审批
        var linkedResumption = resumptionRepository
                .findByDecisionId(decisionId);

        // HITL 申请必须校验会话归属并加锁
        if (linkedResumption.isPresent()) {

            conversationRepository
                    .findOwnedConversationForUpdate(
                            linkedResumption.get().conversationId(),
                            userId,
                            ConversationStatus.ACTIVE
                    )
                    .orElseThrow(() ->
                            notFound("审批会话不存在")
                    );
        }


        // 2. 获取决策记录并加悲观锁
        DecisionRequestEntity decision =
                decisionRepository.findForUpdate(
                        decisionId,
                        userId
                ).orElseThrow(
                        () -> notFound("决策不存在")
                );

        // 再次确认 HITL 恢复任务状态
        if (linkedResumption.isPresent()) {

            var resumption = resumptionRepository
                    .findByDecisionIdForUpdate(decisionId)
                    .orElseThrow(() ->
                            conflict("审批恢复任务不存在")
                    );

            if (decision.getDecisionType()
                    != DecisionType.MEMORY_CHANGE) {

                throw conflict("审批恢复任务类型不一致");
            }

            if (decision.isPending()

                    && resumption.status()
                    != AgentResumptionStatus.WAITING_DECISION) {

                throw conflict("当前恢复任务不允许执行业务审批");
            }
        }

        DecisionStatus status = decision.getStatus();


        // 3. 已确认决策的幂等处理
        if (status == DecisionStatus.APPROVED) {

            if (!approve) {

                throw conflict("决策已经确认，不能拒绝");
            }

            return DecisionResponse.from(decision);
        }


        // 4. 已拒绝决策的幂等处理
        if (status == DecisionStatus.REJECTED) {

            if (approve) {

                throw conflict("决策已经拒绝，不能确认");
            }

            return DecisionResponse.from(decision);
        }


        // 5. 已过期或失效的决策
        if (status == DecisionStatus.EXPIRED
                || status == DecisionStatus.STALE) {

            return DecisionResponse.from(decision);
        }


        // 6. 防止未知状态进入执行逻辑
        if (!decision.isPending()) {

            throw conflict("当前决策状态不允许执行");
        }


        // 7. 获取加锁后的当前时间
        LocalDateTime now = nowUtc();


        // 8. 检查有效期
        if (decision.isExpired(now)) {

            decision.markExpired(now);

            return saveResolvedDecision(decision);
        }


        // 9. 验证客户端提交的决策版本
        if (!Objects.equals(
                decision.getVersion(),
                request.version()
        )) {

            throw conflict(
                    "决策版本已变化，请刷新后重试"
            );
        }


        // 10. 用户拒绝，不调用业务执行器
        if (!approve) {

            decision.markRejected(now);

            return saveResolvedDecision(decision);
        }


        // 11. 构建可信业务执行命令
        DecisionExecutionCommand command =
                DecisionExecutionCommand.from(decision);


        // 12. 调用对应的业务执行器
        DecisionExecutionResult result =
                executorDispatcher.execute(command);


        // 13. 业务目标已发生变化
        if (result.isStale()) {

            decision.markStale(nowUtc());

            return saveResolvedDecision(decision);
        }


        // 14. 业务执行成功后，确认决策
        decision.markApproved(
                result.resultReference(),
                nowUtc()
        );


        // 15. 持久化最终决策状态
        return saveResolvedDecision(decision);
    }

    /**
     * 检查确认或拒绝请求。
     */
    private void validateResolveRequest(
            Long userId,
            Long decisionId,
            ResolveDecisionRequest request
    ) {

        validateUserId(userId);

        if (decisionId == null || decisionId <= 0) {

            throw badRequest("决策 ID 不合法");
        }

        if (request == null
                || request.version() == null
                || request.version() < 0) {

            throw badRequest("决策版本不合法");
        }
    }

    /**
     * 保存最终决策，并登记 Agent 恢复任务。
     */
    private DecisionResponse saveResolvedDecision(
            DecisionRequestEntity decision
    ) {

        // 1. 持久化业务审批终态
        DecisionRequestEntity saved =
                decisionRepository.saveAndFlush(decision);

        // 2. 仅长期记忆审批可能关联 Agent 恢复任务
        if (saved.getDecisionType()
                == DecisionType.MEMORY_CHANGE) {

            var resumption = resumptionRepository
                    .findByDecisionId(saved.getId());

            // 兼容第19阶段没有暂停 Agent 的普通记忆审批
            if (resumption.isPresent()) {

                resumptionRepository.markPendingResume(
                        saved.getId()
                );
            }
        }

        // 3. 返回业务审批结果
        return DecisionResponse.from(saved);
    }


    /**
     * 批量查询历史消息关联的人工决策。
     *
     * 仅供可信的 Java 业务服务内部调用。
     */
    @Transactional(readOnly = true)
    public Map<Long, List<DecisionResponse>>
    findDecisionsByMessageIds(
            Long userId,
            List<Long> messageIds
    ) {

        // 1. 校验用户
        validateUserId(userId);


        // 2. 没有消息时，不查询数据库
        if (messageIds == null || messageIds.isEmpty()) {

            return Map.of();
        }


        // 3. 限制批量查询规模
        if (messageIds.size() > 100) {

            throw badRequest(
                    "批量查询消息数量超过限制"
            );
        }


        // 4. 批量加载决策
        List<DecisionRequestEntity> entities =
                decisionRepository
                        .findByUserIdAndSourceMessageIdInOrderBySourceMessageIdAscCandidateIndexAsc(
                                userId,
                                messageIds
                        );


        LocalDateTime now = nowUtc();


        // 5. 按消息 ID 对决策进行分组
        Map<Long, List<DecisionResponse>> result =
                new HashMap<>();

        for (DecisionRequestEntity entity : entities) {

            result.computeIfAbsent(
                    entity.getSourceMessageId(),
                    key -> new ArrayList<>()
            ).add(
                    DecisionResponse.from(entity, now)
            );
        }


        return result;
    }
}