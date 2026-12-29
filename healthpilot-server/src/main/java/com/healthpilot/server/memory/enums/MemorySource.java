package com.healthpilot.server.memory.enums;

/**
 * 长期记忆的信息来源。
 */
public enum MemorySource {

    // 用户主动陈述
    USER_STATEMENT,

    // 医疗文档
    MEDICAL_DOCUMENT,

    // 每周健康反馈
    WEEKLY_FEEDBACK,

    // AI 推断
    AI_INFERENCE
}