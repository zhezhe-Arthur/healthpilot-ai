
package com.healthpilot.server.healthplan.service;

import com.healthpilot.server.healthplan.dto.*;
import com.healthpilot.server.healthplan.entity.HealthPlanEntity;
import com.healthpilot.server.healthplan.entity.HealthPlanItemEntity;
import com.healthpilot.server.healthplan.exception.HealthPlanBusinessException;
import com.healthpilot.server.healthplan.repository.HealthPlanItemRepository;
import com.healthpilot.server.healthplan.repository.HealthPlanRepository;

import jakarta.validation.ConstraintViolation;
import jakarta.validation.Validator;
import jakarta.persistence.EntityManager;
import jakarta.persistence.LockModeType;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.DayOfWeek;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Objects;
import java.util.Set;

import org.springframework.transaction.annotation.Propagation;

import java.util.Optional;

import static com.healthpilot.server.healthplan.exception
        .HealthPlanBusinessException.Reason.*;
import com.healthpilot.server.scheduling.service.HealthTaskScheduleService;

@Service
public class HealthPlanService {

    private final HealthPlanRepository planRepository;
    private final HealthPlanItemRepository itemRepository;
    private final Validator validator;
    private final EntityManager entityManager;
    private final HealthTaskScheduleService scheduleService;

    public HealthPlanService(
            HealthPlanRepository planRepository,
            HealthPlanItemRepository itemRepository,
            Validator validator,
            EntityManager entityManager,
            HealthTaskScheduleService scheduleService
    ) {
        this.planRepository = planRepository;
        this.itemRepository = itemRepository;
        this.validator = validator;
        this.entityManager = entityManager;
        this.scheduleService = scheduleService;
    }

    /**
     * 创建或重新生成七天计划草稿。
     * 重新生成时只允许替换 DRAFT 状态的计划。
     */
    @Transactional
    public HealthPlanResponse saveDraft(
            Long userId,
            SaveHealthPlanDraftRequest request
    ) {
        validateDraftRequest(request);

        // 防止创建草稿与正式计划确认并发冲突。
        scheduleService.lockUser(userId);

        LocalDate weekStartDate = request.weekStartDate();

        // 通过用户ID和周日期查询，确保数据归属正确
        HealthPlanEntity plan = planRepository
                .findByUserIdAndWeekStartDate(
                        userId,
                        weekStartDate
                )
                .orElse(null);

        boolean isNew = plan == null;

        if (isNew) {

            // 第一次生成计划，创建草稿
            plan = new HealthPlanEntity(
                    userId,
                    weekStartDate,
                    request.aiSummary()
            );

        } else {

            // 只锁定已存在的父行，并读到锁取得后的最新状态。
            // 不对尚不存在的周范围加锁，避免引入首建草稿的范围锁竞争。
            entityManager.refresh(plan, LockModeType.PESSIMISTIC_WRITE);

            // 已确认的计划不允许重新生成
            if (!"DRAFT".equals(plan.getStatus())) {
                throw new HealthPlanBusinessException(
                        PLAN_CONFIRMED,
                        "当前计划已确认，不能重新生成"
                );
            }

            // 仅条目变化也必须立即递增父版本；保持锁直到整笔事务提交。
            entityManager.lock(plan, LockModeType.PESSIMISTIC_FORCE_INCREMENT);
            plan.setAiSummary(request.aiSummary());
        }

        // 保存主计划，确保获得数据库ID
        plan = planRepository.saveAndFlush(plan);

        if (!isNew) {

            // 替换草稿时删除旧任务
            itemRepository.deleteByPlanId(plan.getId());
            itemRepository.flush();
        }

        // 构造本次计划的全部任务
        List<HealthPlanItemEntity> entities =
                new ArrayList<>();

        for (HealthPlanItemInput input : request.items()) {

            HealthPlanItemEntity item =
                    new HealthPlanItemEntity(
                            plan.getId(),
                            input.category(),
                            input.title(),
                            input.description(),
                            input.scheduledWeekdays(),
                            input.targetQuantity(),
                            input.targetUnit(),
                            input.sortOrder()
                    );

            entities.add(item);
        }

        // 保存全部任务，失败时整个事务回滚
        List<HealthPlanItemEntity> savedItems =
                itemRepository.saveAllAndFlush(entities);

        entityManager.refresh(plan);
        return HealthPlanResponse.from(plan, savedItems);
    }

    /**
     * 查询当前用户指定周的计划。
     */
    @Transactional(readOnly = true)
    public HealthPlanResponse getByWeek(
            Long userId,
            LocalDate weekStartDate
    ) {
        validateWeekStartDate(weekStartDate);

        HealthPlanEntity plan = planRepository
                .findByUserIdAndWeekStartDate(
                        userId,
                        weekStartDate
                )
                .orElseThrow(() ->
                        new HealthPlanBusinessException(
                                NOT_FOUND,
                                "该周健康计划不存在"
                        )
                );

        return buildResponse(plan);
    }

    /**
     * 查询用户历史健康计划，按周日期倒序返回。
     */
    @Transactional(readOnly = true)
    public List<HealthPlanResponse> list(Long userId) {

        List<HealthPlanEntity> plans = planRepository
                .findByUserIdOrderByWeekStartDateDesc(userId);

        return plans.stream()
                .map(this::buildResponse)
                .toList();
    }

    /**
     * 用户确认计划。
     * 确认后不允许通过 saveDraft 覆盖该计划。
     */
    @Transactional
    public HealthPlanResponse confirm(
            Long userId,
            Long planId,
            ConfirmHealthPlanRequest request
    ) {
        if (request == null
                || request.version() == null
                || request.version() < 0) {

            throw new HealthPlanBusinessException(
                    INVALID_INPUT,
                    "必须提供合法的计划版本号"
            );
        }

        scheduleService.lockUser(userId);
        HealthPlanEntity plan = planRepository
                .findForUpdateByIdAndUserId(planId, userId)
                .orElseThrow(() ->
                        new HealthPlanBusinessException(
                                NOT_FOUND,
                                "健康计划不存在"
                        )
                );

        // 检查客户端版本是否与数据库一致
        if (!Objects.equals(
                plan.getVersion(),
                request.version()
        )) {
            throw new HealthPlanBusinessException(
                    VERSION_CONFLICT,
                    "计划版本已变化，请重新获取计划"
            );
        }

        if (!"DRAFT".equals(plan.getStatus())) {
            throw new HealthPlanBusinessException(
                    PLAN_CONFIRMED,
                    "该健康计划已经确认"
            );
        }

        List<HealthPlanItemEntity> items =
                itemRepository
                        .findByPlanIdOrderBySortOrderAscIdAsc(
                                plan.getId()
                        );

        if (items.isEmpty()) {
            throw new HealthPlanBusinessException(
                    INVALID_INPUT,
                    "没有任务的计划不能确认"
            );
        }

        plan.confirm();

        planRepository.saveAndFlush(plan);

        entityManager.refresh(plan);

        // 正式计划确认后生成调度任务。
        scheduleService.synchronizeConfirmedPlan(
                plan,
                items
        );

        return HealthPlanResponse.from(plan, items);
    }

    /**
     * Entity与任务列表统一转换为响应DTO。
     */
    private HealthPlanResponse buildResponse(
            HealthPlanEntity plan
    ) {
        List<HealthPlanItemEntity> items =
                itemRepository
                        .findByPlanIdOrderBySortOrderAscIdAsc(
                                plan.getId()
                        );

        return HealthPlanResponse.from(plan, items);
    }

    /**
     * 校验周日期必须为星期一。
     */
    private void validateWeekStartDate(LocalDate date) {

        if (date == null
                || date.getDayOfWeek() != DayOfWeek.MONDAY) {

            throw new HealthPlanBusinessException(
                    INVALID_INPUT,
                    "weekStartDate 必须是星期一"
            );
        }
    }

    /**
     * 校验草稿DTO及任务日期。
     */
    public void validateDraftRequest(
            SaveHealthPlanDraftRequest request
    ) {
        if (request == null) {
            throw new HealthPlanBusinessException(
                    INVALID_INPUT,
                    "计划内容不能为空"
            );
        }

        // 即使由内部AI调用Service，也进行DTO校验
        Set<ConstraintViolation<SaveHealthPlanDraftRequest>>
                violations = validator.validate(request);

        if (!violations.isEmpty()) {

            ConstraintViolation<SaveHealthPlanDraftRequest>
                    violation = violations.iterator().next();

            throw new HealthPlanBusinessException(
                    INVALID_INPUT,
                    violation.getPropertyPath()
                            + ": "
                            + violation.getMessage()
            );
        }

        validateWeekStartDate(request.weekStartDate());

        for (HealthPlanItemInput item : request.items()) {

            // DTO的正则校验格式，这里额外检查重复星期
            String[] weekdays =
                    item.scheduledWeekdays().split(",");

            Set<String> uniqueDays =
                    new HashSet<>(Arrays.asList(weekdays));

            if (uniqueDays.size() != weekdays.length) {
                throw new HealthPlanBusinessException(
                        INVALID_INPUT,
                        "同一任务的执行星期不能重复："
                                + item.title()
                );
            }
        }
    }

    /**
     * 执行获得用户确认的 AI 健康计划。
     *
     * targetId 和 targetVersion 均为空：
     *     创建并确认新的健康计划。
     *
     * targetId 和 targetVersion 均存在：
     *     调整并确认指定版本的草稿。
     *
     * Optional.empty() 表示业务目标已经失效。
     */
    @Transactional(propagation = Propagation.MANDATORY)
    public Optional<HealthPlanResponse> applyApprovedPlan(
            Long userId,
            Long targetId,
            Long targetVersion,
            SaveHealthPlanDraftRequest request
    ) {

        // 1. 校验计划内容
        validateDraftRequest(request);


        // 2. 校验目标参数
        if ((targetId == null) != (targetVersion == null)) {

            throw new HealthPlanBusinessException(
                    INVALID_INPUT,
                    "计划目标参数不完整"
            );
        }

        if (targetId != null
                && (targetId <= 0 || targetVersion < 0)) {

            throw new HealthPlanBusinessException(
                    INVALID_INPUT,
                    "计划目标参数不合法"
            );
        }

        scheduleService.lockUser(userId);
        HealthPlanEntity plan;

        boolean creating = targetId == null;


        // 3. 创建新的健康计划
        if (creating) {

            // 创建决策不得覆盖已经存在的计划
            boolean exists =
                    planRepository
                            .findForUpdateByUserIdAndWeekStartDate(
                                    userId,
                                    request.weekStartDate()
                            )
                            .isPresent();

            if (exists) {

                return Optional.empty();
            }

            plan = new HealthPlanEntity(
                    userId,
                    request.weekStartDate(),
                    request.aiSummary()
            );

        } else {

            // 4. 获取需要修改的计划并加锁
            plan = planRepository
                    .findForUpdateByIdAndUserId(
                            targetId,
                            userId
                    )
                    .orElse(null);


            // 4.1 计划不存在或者不属于当前用户
            if (plan == null) {

                return Optional.empty();
            }


            // 4.2 刷新锁定后的数据库状态
            entityManager.refresh(
                    plan,
                    LockModeType.PESSIMISTIC_WRITE
            );


            // 4.3 校验目标计划版本
            if (!Objects.equals(
                    plan.getVersion(),
                    targetVersion
            )) {

                return Optional.empty();
            }


            // 4.4 只允许修改草稿
            if (!"DRAFT".equals(plan.getStatus())) {

                return Optional.empty();
            }


            // 4.5 禁止修改其他周的计划
            if (!Objects.equals(
                    plan.getWeekStartDate(),
                    request.weekStartDate()
            )) {

                return Optional.empty();
            }


            // 4.6 更新计划摘要
            plan.setAiSummary(request.aiSummary());
        }


        // 5. 用户已经确认，计划进入正式状态
        plan.confirm();


        // 6. 保存主计划
        plan = planRepository.saveAndFlush(plan);


        // 7. 调整计划时删除旧任务
        if (!creating) {

            itemRepository.deleteByPlanId(
                    plan.getId()
            );

            itemRepository.flush();
        }


        // 8. 构造新的计划任务
        List<HealthPlanItemEntity> entities =
                new ArrayList<>();

        for (HealthPlanItemInput input : request.items()) {

            HealthPlanItemEntity item =
                    new HealthPlanItemEntity(
                            plan.getId(),
                            input.category(),
                            input.title(),
                            input.description(),
                            input.scheduledWeekdays(),
                            input.targetQuantity(),
                            input.targetUnit(),
                            input.sortOrder()
                    );

            entities.add(item);
        }


        // 9. 批量保存计划任务
        List<HealthPlanItemEntity> savedItems =
                itemRepository.saveAllAndFlush(entities);


        // 10. 获取数据库中的最终状态
        entityManager.refresh(plan);

        // 11. 同步正式计划的调度任务
        scheduleService.synchronizeConfirmedPlan(
                plan,
                savedItems
        );

        // 12. 返回成功结果
        return Optional.of(
                HealthPlanResponse.from(
                        plan,
                        savedItems
                )
        );
    }

}
