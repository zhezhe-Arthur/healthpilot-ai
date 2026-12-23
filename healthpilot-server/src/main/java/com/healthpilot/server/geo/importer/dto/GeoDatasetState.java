package com.healthpilot.server.geo.importer.dto;

/**
 * 当前数据库中的地理数据集状态。
 */
public record GeoDatasetState(

        String datasetVersion,

        String datasetSha256,

        long regionCount,

        long aliasCount

) {

    /**
     * 是否已经完成首次数据导入。
     */
    public boolean initialized() {

        return datasetVersion != null;
    }
}