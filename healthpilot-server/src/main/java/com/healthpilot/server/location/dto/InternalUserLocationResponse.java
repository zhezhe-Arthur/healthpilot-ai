package com.healthpilot.server.location.dto;

import com.healthpilot.server.geo.dto.GeoRegionDetailResponse;
import com.healthpilot.server.geo.dto.GeoRegionPathNode;
import com.healthpilot.server.geo.enums.GeoRegionLevel;

/**
 * 提供给 Python Agent 的所在地只读响应。
 */
public record InternalUserLocationResponse(

        boolean configured,

        boolean available,

        Location location

) {

    /**
     * 环境查询所需的最小地理信息。
     */
    public record Location(

            String regionKey,

            String name,

            String country,

            String countryCode,

            String province,

            String administrativeArea,

            Double latitude,

            Double longitude,

            String timezone

    ) {
    }

    /**
     * 从用户所在地业务响应转换。
     */
    public static InternalUserLocationResponse from(
            UserLocationResponse response
    ) {

        // 尚未设置或历史区域已经失效。
        if (!response.available()) {

            return new InternalUserLocationResponse(
                    response.configured(),
                    false,
                    null
            );
        }

        GeoRegionDetailResponse detail =
                response.location();

        String country = findLevelName(
                detail,
                GeoRegionLevel.COUNTRY
        );

        String province = findLevelName(
                detail,
                GeoRegionLevel.PROVINCE
        );

        // 对于区县，提取其所属城市。
        String administrativeArea =
                detail.region().level()
                        == GeoRegionLevel.DISTRICT
                        ? findLevelName(
                        detail,
                        GeoRegionLevel.CITY
                )
                        : null;

        Location location = new Location(

                detail.region().regionKey(),

                detail.region().displayName(),

                country,

                detail.region().countryCode(),

                province,

                administrativeArea,

                detail.latitude(),

                detail.longitude(),

                detail.timezone()
        );

        return new InternalUserLocationResponse(
                true,
                true,
                location
        );
    }

    /**
     * 从完整行政路径中提取指定级别名称。
     */
    private static String findLevelName(
            GeoRegionDetailResponse detail,
            GeoRegionLevel level
    ) {

        return detail.path()
                .stream()
                .filter(node -> node.level() == level)
                .map(GeoRegionPathNode::displayName)
                .findFirst()
                .orElse(null);
    }
}