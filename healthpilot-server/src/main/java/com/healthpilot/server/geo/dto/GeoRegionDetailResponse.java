
package com.healthpilot.server.geo.dto;

import com.healthpilot.server.geo.entity.GeoRegionEntity;

import java.util.List;
import java.util.stream.Collectors;

/**
 * 地理区域详细响应。
 */
public record GeoRegionDetailResponse(

        GeoRegionResponse region,

        Double latitude,

        Double longitude,

        String timezone,

        List<GeoRegionPathNode> path,

        String fullName

) {

    public GeoRegionDetailResponse {
        path = List.copyOf(path);
    }

    public static GeoRegionDetailResponse from(
            GeoRegionEntity entity,
            boolean hasChildren,
            List<GeoRegionPathNode> path
    ) {

        String fullName = path.stream()
                .map(GeoRegionPathNode::displayName)
                .collect(Collectors.joining(" / "));

        return new GeoRegionDetailResponse(
                GeoRegionResponse.from(entity, hasChildren),
                entity.getLatitude(),
                entity.getLongitude(),
                entity.getTimezone(),
                path,
                fullName
        );
    }
}
