package com.healthpilot.server.geo.importer.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

import java.util.Map;

/**
 * 地理数据版本及完整性清单。
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record GeoDatasetMetadata(

        String datasetVersion,

        String schemaVersion,

        String coordinateSystem,

        Map<String, DataFileMetadata> dataFiles

) {

    /**
     * 单个数据文件的大小及 SHA-256 摘要。
     */
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record DataFileMetadata(

            Long bytes,

            String sha256

    ) {
    }
}