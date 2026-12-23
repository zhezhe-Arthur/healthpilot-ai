package com.healthpilot.server.geo.importer.dto;

/**
 * 地理区域导入结果。
 */
public record GeoRegionImportResult(

        String datasetVersion,

        boolean skipped,

        long sourceRegionCount,

        long databaseRegionCount,

        long versionRegionCount,

        long selectableRegionCount,

        long parentRelationCount,

        long sourceAliasCount,

        long databaseAliasCount,

        long disabledHistoricalRegionCount,

        long elapsedMillis

) {
}