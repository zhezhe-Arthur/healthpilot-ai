package com.healthpilot.server.agent.enums;

/**
 * Agent 人工审批恢复状态。
 */
public enum AgentResumptionStatus {

    // 等待用户审批
    WAITING_DECISION,

    // 用户审批已经结束，等待恢复 Agent
    PENDING_RESUME,

    // Agent 已经恢复并完成执行
    COMPLETED,

    // 恢复任务已经取消
    CANCELLED
}