package com.healthpilot.server.decision.executor;

import com.healthpilot.server.decision.enums.DecisionType;

import com.healthpilot.server.healthplan.dto.HealthPlanResponse;
import com.healthpilot.server.healthplan.dto.SaveHealthPlanDraftRequest;
import com.healthpilot.server.healthplan.service.HealthPlanService;

import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

import java.util.Optional;

/**
 * 七天健康计划人工决策执行器。
 */
public class PlanDecisionExecutor
        implements DecisionExecutor {

    private final DecisionType decisionType;

    private final HealthPlanService healthPlanService;

    private final JsonMapper jsonMapper;


    public PlanDecisionExecutor(
            DecisionType decisionType,
            HealthPlanService healthPlanService,
            JsonMapper jsonMapper
    ) {

        // 只允许健康计划相关决策
        if (decisionType != DecisionType.PLAN_CREATE
                && decisionType != DecisionType.PLAN_UPDATE) {

            throw new IllegalArgumentException(
                    "不支持的健康计划决策类型"
            );
        }

        this.decisionType = decisionType;
        this.healthPlanService = healthPlanService;
        this.jsonMapper = jsonMapper;
    }


    @Override
    public DecisionType supportedType() {

        return decisionType;
    }


    @Override
    public DecisionExecutionResult execute(
            DecisionExecutionCommand command
    ) {

        // 1. 校验决策类型
        if (command.decisionType() != decisionType) {

            throw new IllegalArgumentException(
                    "决策类型与执行器不匹配"
            );
        }


        // 2. 验证创建和调整的目标参数
        validateTarget(command);


        // 3. 将已经持久化的 JSON 转换为业务 DTO
        SaveHealthPlanDraftRequest request =
                jsonMapper.treeToValue(
                        command.payload(),
                        SaveHealthPlanDraftRequest.class
                );


        // 4. 执行计划业务
        Optional<HealthPlanResponse> result =
                healthPlanService.applyApprovedPlan(
                        command.userId(),
                        command.targetId(),
                        command.targetVersion(),
                        request
                );


        // 5. 目标业务状态已经失效
        if (result.isEmpty()) {

            return DecisionExecutionResult.stale();
        }


        // 6. 获取执行结果
        HealthPlanResponse plan = result.get();


        // 7. 构建业务结果引用
        ObjectNode reference =
                jsonMapper.createObjectNode();

        reference.put(
                "resourceType",
                "HEALTH_PLAN"
        );

        reference.put(
                "planId",
                plan.id().toString()
        );

        long version = plan.version();
        // 与 Hibernate JSON 快照重读后的整数节点类型一致，避免提交时误判为脏。
        if (version >= Integer.MIN_VALUE && version <= Integer.MAX_VALUE) {
            reference.put("version", (int) version);
        } else {
            reference.put("version", version);
        }

        reference.put(
                "weekStartDate",
                plan.weekStartDate().toString()
        );

        reference.put(
                "status",
                plan.status()
        );


        // 8. 返回成功结果
        return DecisionExecutionResult.success(
                reference
        );
    }


    /**
     * 校验目标参数。
     */
    private void validateTarget(
            DecisionExecutionCommand command
    ) {

        if (decisionType == DecisionType.PLAN_CREATE) {

            if (command.targetId() != null
                    || command.targetVersion() != null) {

                throw new IllegalArgumentException(
                        "创建计划不能指定已有计划"
                );
            }

        } else {

            if (command.targetId() == null
                    || command.targetVersion() == null
                    || command.targetId() <= 0
                    || command.targetVersion() < 0) {

                throw new IllegalArgumentException(
                        "调整计划缺少合法的目标参数"
                );
            }
        }
    }
}
