
package com.healthpilot.server.agent.dto;

import java.util.List;
import java.util.Map;

/**
 * Python Agent返回的对话结果。
 */
public record AgentChatResponse(

        // READY / REVIEW / REJECT
        String status,

        // 当前会话ID
        String thread_id,

        // 用户意图
        String intent,

        // 普通文本或结构化业务数据
        Object data,

        // 提示、警告等信息
        List<String> messages,

        // 健康记忆候选
        List<Map<String, Object>> memory_candidates,

        // 健康计划调整依据
        Map<String, Object> adjustment_target

) {
}
