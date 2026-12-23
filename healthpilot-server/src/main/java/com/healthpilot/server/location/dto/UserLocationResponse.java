package com.healthpilot.server.location.dto;

import com.healthpilot.server.location.entity.UserLocationEntity;

import java.time.LocalDateTime;

/**
 * 用户已确认的所在地响应。
 */
public record UserLocationResponse(

        String countryCode,

        String province,

        String city,

        String district,

        LocalDateTime confirmedAt,

        Long version,

        LocalDateTime createdAt,

        LocalDateTime updatedAt

) {

    public static UserLocationResponse from(
            UserLocationEntity entity
    ) {

        return new UserLocationResponse(

                entity.getCountryCode(),

                entity.getProvince(),

                entity.getCity(),

                entity.getDistrict(),

                entity.getConfirmedAt(),

                entity.getVersion(),

                entity.getCreatedAt(),

                entity.getUpdatedAt()
        );
    }
}