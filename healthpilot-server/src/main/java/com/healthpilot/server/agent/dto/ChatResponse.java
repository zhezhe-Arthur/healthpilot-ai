package com.healthpilot.server.agent.dto;

import com.healthpilot.server.decision.dto.DecisionResponse;

import java.util.List;
import java.util.Map;

/**
 * 返回给前端的 AI 对话结果。
 */
public record ChatResponse(

        String status,

        String threadId,

        String intent,

        Object data,

        List<String> messages,

        List<Map<String, Object>> memoryCandidates,

        Map<String, Object> adjustmentTarget,

        DecisionResponse decision

) {

    /**
     * 兼容原有七参数构造方法。
     */
    public ChatResponse(
            String status,
            String threadId,
            String intent,
            Object data,
            List<String> messages,
            List<Map<String, Object>> memoryCandidates,
            Map<String, Object> adjustmentTarget
    ) {

        this(
                status,
                threadId,
                intent,
                data,
                messages,
                memoryCandidates,
                adjustmentTarget,
                null
        );
    }


    /**
     * 将 Python 通信 DTO 转换为前端业务 DTO。
     */
    public static ChatResponse from(
            AgentChatResponse response
    ) {

        boolean ready =
                "READY".equals(response.status());

        return new ChatResponse(

                response.status(),

                response.thread_id(),

                ready
                        ? response.intent()
                        : response.intent(),

                ready
                        ? response.data()
                        : null,

                response.messages() == null
                        ? List.of()
                        : response.messages(),

                ready && response.memory_candidates() != null
                        ? response.memory_candidates()
                        : List.of(),

                ready
                        ? response.adjustment_target()
                        : null,

                null
        );
    }


    /**
     * 绑定已持久化的候选决策。
     */
    public ChatResponse withDecision(
            DecisionResponse decision
    ) {

        if (!"READY".equals(status)
                || decision == null) {

            throw new IllegalStateException(
                    "当前响应不能绑定候选决策"
            );
        }

        return new ChatResponse(

                status,

                threadId,

                intent,

                decision.payload(),

                messages,

                memoryCandidates,

                adjustmentTarget,

                decision
        );
    }
}