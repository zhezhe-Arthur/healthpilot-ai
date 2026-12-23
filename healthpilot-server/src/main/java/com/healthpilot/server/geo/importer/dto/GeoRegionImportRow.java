package com.healthpilot.server.geo.importer.dto;

import java.util.List;

/**
 * 地理基础数据导入对象。
 * 对应 GeoNames 标准化 JSON 中的一条区域记录。
 */
public record GeoRegionImportRow(

        String regionKey,

        String parentKey,

        String level,

        String countryCode,

        String admin1Code,

        String admin2Code,

        String admin3Code,

        String administrativeCode,

        String administrativeType,

        String source,

        String sourceId,

        String name,

        String nameZh,

        String nameEn,

        List<String> aliases,

        Double latitude,

        Double longitude,

        String timezone,

        Long population,

        String featureCode,

        Boolean selectable,

        Boolean enabled

) {
}