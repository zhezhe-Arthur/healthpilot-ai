
package com.healthpilot.server.geo.dto;

import com.healthpilot.server.geo.entity.GeoRegionEntity;
import com.healthpilot.server.geo.enums.GeoRegionLevel;

/**
 * 行政区域路径节点。
 */
public record GeoRegionPathNode(

        Long id,

        String regionKey,

        GeoRegionLevel level,

        String displayName

) {

    public static GeoRegionPathNode from(
            GeoRegionEntity entity
    ) {

        return new GeoRegionPathNode(
                entity.getId(),
                entity.getRegionKey(),
                entity.getLevel(),
                GeoRegionResponse.resolveDisplayName(entity)
        );
    }
}
