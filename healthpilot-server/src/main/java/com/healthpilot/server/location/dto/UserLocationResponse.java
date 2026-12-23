package com.healthpilot.server.location.dto;

import com.healthpilot.server.location.entity.UserLocationEntity;

import java.time.LocalDateTime;

/**
 * 用户所在地响应。
 */
public record UserLocationResponse(

        Long regionId,

        LocalDateTime confirmedAt,

        Long version,

        LocalDateTime createdAt,

        LocalDateTime updatedAt

) {

    public static UserLocationResponse from(
            UserLocationEntity entity
    ) {

        return new UserLocationResponse(

                entity.getRegionId(),

                entity.getConfirmedAt(),

                entity.getVersion(),

                entity.getCreatedAt(),

                entity.getUpdatedAt()
        );
    }
}