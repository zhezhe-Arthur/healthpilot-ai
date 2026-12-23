
package com.healthpilot.server.geo.dto;

import com.healthpilot.server.geo.entity.GeoRegionEntity;
import com.healthpilot.server.geo.enums.GeoRegionLevel;

/**
 * 地理区域简要响应。
 */
public record GeoRegionResponse(

        Long id,

        Long parentId,

        String regionKey,

        GeoRegionLevel level,

        String countryCode,

        String name,

        String nameZh,

        String nameEn,

        String displayName,

        boolean selectable,

        boolean hasChildren

) {

    public static GeoRegionResponse from(
            GeoRegionEntity entity,
            boolean hasChildren
    ) {

        return new GeoRegionResponse(
                entity.getId(),
                entity.getParentId(),
                entity.getRegionKey(),
                entity.getLevel(),
                entity.getCountryCode(),
                entity.getName(),
                entity.getNameZh(),
                entity.getNameEn(),
                resolveDisplayName(entity),
                entity.isSelectable(),
                hasChildren
        );
    }

    /**
     * 当前系统优先使用中文名称。
     * 缺少中文名称时使用原始名称。
     */
    public static String resolveDisplayName(
            GeoRegionEntity entity
    ) {

        String nameZh = entity.getNameZh();

        if (nameZh != null && !nameZh.isBlank()) {
            return nameZh;
        }

        return entity.getName();
    }
}
