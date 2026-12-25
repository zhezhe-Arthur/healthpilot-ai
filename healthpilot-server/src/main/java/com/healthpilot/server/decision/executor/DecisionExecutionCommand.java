package com.healthpilot.server.decision.executor;

import com.healthpilot.server.decision.entity.DecisionRequestEntity;
import com.healthpilot.server.decision.enums.DecisionType;

import tools.jackson.databind.JsonNode;

/**
 * 已获得用户确认、等待执行业务操作的决策命令。
 */
public record DecisionExecutionCommand(

        Long decisionId,

        Long userId,

        DecisionType decisionType,

        Long targetId,

        Long targetVersion,

        JsonNode payload

) {

    /**
     * 从数据库决策记录构建执行命令。
     */
    public static DecisionExecutionCommand from(
            DecisionRequestEntity decision
    ) {

        return new DecisionExecutionCommand(

                decision.getId(),

                decision.getUserId(),

                decision.getDecisionType(),

                decision.getTargetId(),

                decision.getTargetVersion(),

                decision.getPayload().deepCopy()
        );
    }
}