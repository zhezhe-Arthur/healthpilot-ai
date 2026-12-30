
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
        Map<String, Object> adjustment_target,
        AgentApprovalRequest approval_request

) {
    public AgentChatResponse {
        if ("WAITING_APPROVAL".equals(status)) {
            new AgentWaitingApprovalResponse(status, thread_id, intent, data, messages,
                    memory_candidates, adjustment_target, approval_request);
        } else if (approval_request != null) {
            throw new IllegalArgumentException("审批提案只能随等待状态返回");
        }
    }

    public AgentChatResponse(String status, String threadId, String intent, Object data, List<String> messages,
                             List<Map<String, Object>> memoryCandidates, Map<String, Object> adjustmentTarget) {
        this(status, threadId, intent, data, messages, memoryCandidates, adjustmentTarget, null);
    }
}
