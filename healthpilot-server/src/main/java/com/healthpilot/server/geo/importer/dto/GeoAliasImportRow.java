package com.healthpilot.server.geo.importer.dto;
import com.healthpilot.server.geo.importer.dto.GeoAliasImportRow;
/**
 * 地理区域搜索别名导入对象。
 */
public record GeoAliasImportRow(

        long regionId,

        String alias,

        String normalizedAlias


) {
}


