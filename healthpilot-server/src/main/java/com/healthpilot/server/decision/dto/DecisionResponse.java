package com.healthpilot.server.decision.dto;

import com.healthpilot.server.decision.entity.DecisionRequestEntity;
import com.healthpilot.server.decision.enums.DecisionStatus;
import com.healthpilot.server.decision.enums.DecisionType;

import tools.jackson.databind.JsonNode;

import java.time.LocalDateTime;
import java.time.ZoneOffset;

/**
 * 人工决策响应对象。
 */
public record DecisionResponse(

        String id,

        String sourceMessageId,

        Integer candidateIndex,

        DecisionType decisionType,

        DecisionStatus status,

        String targetId,

        Long targetVersion,

        String title,

        String reason,

        JsonNode payload,

        JsonNode resultReference,

        String expiresAt,

        String resolvedAt,

        Long version,

        String createdAt,

        String updatedAt

) {

    /**
     * 将决策实体转换为响应。
     */
    public static DecisionResponse from(
            DecisionRequestEntity entity
    ) {

        return from(
                entity,
                LocalDateTime.now(ZoneOffset.UTC)
        );
    }


    /**
     * 根据统一查询时间转换决策状态。
     */
    public static DecisionResponse from(
            DecisionRequestEntity entity,
            LocalDateTime now
    ) {

        DecisionStatus status = entity.getStatus();


        // 待确认决策超过有效期时，
        // 查询接口直接将其呈现为已过期。
        if (entity.isPending()
                && entity.isExpired(now)) {

            status = DecisionStatus.EXPIRED;
        }


        return new DecisionResponse(

                stringify(entity.getId()),

                stringify(entity.getSourceMessageId()),

                entity.getCandidateIndex(),

                entity.getDecisionType(),

                status,

                stringify(entity.getTargetId()),

                entity.getTargetVersion(),

                entity.getTitle(),

                entity.getReason(),

                entity.getPayload(),

                entity.getResultReference(),

                utc(entity.getExpiresAt()),

                utc(entity.getResolvedAt()),

                entity.getVersion(),

                utc(entity.getCreatedAt()),

                utc(entity.getUpdatedAt())
        );
    }


    /**
     * 将数据库 ID 转换为字符串。
     */
    private static String stringify(Long value) {

        return value == null
                ? null
                : value.toString();
    }


    /**
     * 将数据库 UTC 时间转换为 ISO 时间字符串。
     */
    private static String utc(LocalDateTime value) {

        return value == null
                ? null
                : value.toInstant(
                ZoneOffset.UTC
        ).toString();
    }
}