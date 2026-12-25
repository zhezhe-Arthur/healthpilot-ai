package com.healthpilot.server.decision.enums;

/**
 * 人工决策申请状态。
 */
public enum DecisionStatus {

    // 等待用户确认
    PENDING,

    // 用户确认且业务执行成功
    APPROVED,

    // 用户拒绝
    REJECTED,

    // 申请已经过期
    EXPIRED,

    // 目标业务数据已发生变化
    STALE
}