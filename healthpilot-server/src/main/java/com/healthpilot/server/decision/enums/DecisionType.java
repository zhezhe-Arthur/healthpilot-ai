package com.healthpilot.server.decision.enums;

/**
 * 人工决策业务类型。
 */
public enum DecisionType {

    // 创建健康计划
    PLAN_CREATE,

    // 调整健康计划
    PLAN_UPDATE,

    // 长期健康记忆变更
    MEMORY_CHANGE,

    // 健康画像更新
    PROFILE_UPDATE
}