
package com.healthpilot.server.agent.dto;

import java.util.List;
import java.util.Map;

/**
 * 返回给前端的AI对话结果。
 */
public record ChatResponse(

        String status,

        String threadId,

        String intent,

        Object data,

        List<String> messages,

        List<Map<String, Object>> memoryCandidates,

        Map<String, Object> adjustmentTarget

) {

    /**
     * 将Python通信DTO转换为前端业务DTO。
     */
    public static ChatResponse from(
            AgentChatResponse response
    ) {

        boolean ready =
                "READY".equals(response.status());

        return new ChatResponse(

                response.status(),

                response.thread_id(),

                response.intent(),

                // 非READY状态不返回业务数据
                ready ? response.data() : null,

                response.messages() == null
                        ? List.of()
                        : response.messages(),

                // 只有READY状态才返回记忆候选
                ready && response.memory_candidates() != null
                        ? response.memory_candidates()
                        : List.of(),

                ready
                        ? response.adjustment_target()
                        : null
        );
    }
}
