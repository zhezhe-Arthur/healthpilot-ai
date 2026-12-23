package com.healthpilot.server.geo.importer.dto;

import java.util.List;

/**
 * 已读取并通过基础校验的地理数据集。
 */
public record GeoDataset(

        GeoDatasetMetadata metadata,

        List<GeoRegionImportRow> regions

) {

    public GeoDataset {
        regions = List.copyOf(regions);
    }

    public String datasetVersion() {
        return metadata.datasetVersion();
    }

    public int size() {
        return regions.size();
    }
}