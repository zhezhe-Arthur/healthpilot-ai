package com.healthpilot.server.decision.config;

import com.healthpilot.server.decision.enums.DecisionType;

import com.healthpilot.server.decision.executor.DecisionExecutor;
import com.healthpilot.server.decision.executor.PlanDecisionExecutor;

import com.healthpilot.server.healthplan.service.HealthPlanService;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import tools.jackson.databind.json.JsonMapper;

/**
 * 人工决策业务执行器配置。
 */
@Configuration
public class DecisionExecutorConfig {

    /**
     * 创建七天健康计划执行器。
     */
    @Bean
    public DecisionExecutor planCreateExecutor(
            HealthPlanService healthPlanService,
            JsonMapper jsonMapper
    ) {

        return new PlanDecisionExecutor(
                DecisionType.PLAN_CREATE,
                healthPlanService,
                jsonMapper
        );
    }


    /**
     * 调整七天健康计划执行器。
     */
    @Bean
    public DecisionExecutor planUpdateExecutor(
            HealthPlanService healthPlanService,
            JsonMapper jsonMapper
    ) {

        return new PlanDecisionExecutor(
                DecisionType.PLAN_UPDATE,
                healthPlanService,
                jsonMapper
        );
    }
}