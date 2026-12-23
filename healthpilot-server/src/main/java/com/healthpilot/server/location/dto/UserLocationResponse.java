package com.healthpilot.server.location.dto;

import com.healthpilot.server.location.entity.UserLocationEntity;

import java.time.LocalDateTime;

import com.healthpilot.server.geo.dto.GeoRegionDetailResponse;


/**
 * 用户所在地响应。
 */

public record UserLocationResponse(

        boolean configured,

        boolean available,

        Long regionId,

        GeoRegionDetailResponse location,

        LocalDateTime confirmedAt,

        Long version,

        LocalDateTime createdAt,

        LocalDateTime updatedAt

) {

    /**
     * 用户尚未设置所在地。
     */
    public static UserLocationResponse notConfigured() {

        return new UserLocationResponse(
                false,
                false,
                null,
                null,
                null,
                null,
                null,
                null
        );
    }

    /**
     * 用户已设置所在地。
     */
    public static UserLocationResponse from(
            UserLocationEntity entity,
            GeoRegionDetailResponse location
    ) {

        return new UserLocationResponse(
                true,
                location != null,
                entity.getRegionId(),
                location,
                entity.getConfirmedAt(),
                entity.getVersion(),
                entity.getCreatedAt(),
                entity.getUpdatedAt()
        );
    }
}
