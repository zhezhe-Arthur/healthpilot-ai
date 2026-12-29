package com.healthpilot.server.memory.enums;

/**
 * 长期记忆状态。
 */
public enum MemoryStatus {

    // 当前有效，可供 Agent 使用
    ACTIVE,

    // 已停用，不再参与 Agent 推理
    INACTIVE
}