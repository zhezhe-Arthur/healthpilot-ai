package com.healthpilot.server.geo.importer.repository;

import com.healthpilot.server.geo.importer.dto.GeoRegionImportRow;

import org.springframework.jdbc.core.JdbcTemplate;

import java.sql.PreparedStatement;
import java.sql.SQLException;
import java.sql.Types;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import com.healthpilot.server.geo.importer.dto.GeoAliasImportRow;

import com.healthpilot.server.geo.importer.dto.GeoDatasetState;

public class GeoImportRepository {

    /**
     * 删除指定区域的已有搜索别名。
     */
    private static final String DELETE_REGION_ALIASES_SQL = """
        DELETE FROM geo_region_aliases
        WHERE region_id = ?
        """;

    /**
     * 批量新增区域搜索别名。
     */
    private static final String INSERT_ALIAS_SQL = """
        INSERT INTO geo_region_aliases (
            region_id,
            alias,
            normalized_alias
        )
        VALUES (?, ?, ?)
        """;

    /**
     * 每批写入的记录数量。
     */
    private static final int BATCH_SIZE = 500;

    /**
     * 新增或更新地理区域。
     *
     * 父级关联在所有区域写入完成后统一处理。
     */
    private static final String UPSERT_REGION_SQL = """
            INSERT INTO geo_regions (
                region_key,
                level,
                country_code,
                admin1_code,
                admin2_code,
                admin3_code,
                administrative_code,
                administrative_type,
                source,
                source_id,
                name,
                name_zh,
                name_en,
                latitude,
                longitude,
                timezone,
                population,
                feature_code,
                selectable,
                enabled,
                dataset_version
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?
            ) AS incoming
            ON DUPLICATE KEY UPDATE
                level = incoming.level,
                country_code = incoming.country_code,
                admin1_code = incoming.admin1_code,
                admin2_code = incoming.admin2_code,
                admin3_code = incoming.admin3_code,
                administrative_code = incoming.administrative_code,
                administrative_type = incoming.administrative_type,
                source = incoming.source,
                source_id = incoming.source_id,
                name = incoming.name,
                name_zh = incoming.name_zh,
                name_en = incoming.name_en,
                latitude = incoming.latitude,
                longitude = incoming.longitude,
                timezone = incoming.timezone,
                population = incoming.population,
                feature_code = incoming.feature_code,
                selectable = incoming.selectable,
                enabled = incoming.enabled,
                dataset_version = incoming.dataset_version
            """;

    /**
     * 更新区域父级关联。
     */
    private static final String UPDATE_PARENT_SQL = """
            UPDATE geo_regions
            SET parent_id = ?
            WHERE id = ?
            """;

    /**
     * 获取区域编码与数据库主键的映射。
     */
    private static final String SELECT_REGION_IDS_SQL = """
            SELECT id, region_key
            FROM geo_regions
            """;

    private final JdbcTemplate jdbcTemplate;

    public GeoImportRepository(
            JdbcTemplate jdbcTemplate
    ) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /**
     * 批量新增或更新地理区域。
     */
    public void upsertRegions(
            List<GeoRegionImportRow> regions,
            String datasetVersion
    ) {

        if (regions.isEmpty()) {
            return;
        }

        jdbcTemplate.batchUpdate(

                UPSERT_REGION_SQL,

                regions,

                BATCH_SIZE,

                (statement, row) -> {

                    statement.setString(
                            1, row.regionKey()
                    );

                    statement.setString(
                            2, row.level()
                    );

                    statement.setString(
                            3, row.countryCode()
                    );

                    statement.setString(
                            4, row.admin1Code()
                    );

                    statement.setString(
                            5, row.admin2Code()
                    );

                    statement.setString(
                            6, row.admin3Code()
                    );

                    statement.setString(
                            7, row.administrativeCode()
                    );

                    statement.setString(
                            8, row.administrativeType()
                    );

                    statement.setString(
                            9, row.source()
                    );

                    statement.setString(
                            10, row.sourceId()
                    );

                    statement.setString(
                            11, row.name()
                    );

                    statement.setString(
                            12, row.nameZh()
                    );

                    statement.setString(
                            13, row.nameEn()
                    );

                    setNullableDouble(
                            statement,
                            14,
                            row.latitude()
                    );

                    setNullableDouble(
                            statement,
                            15,
                            row.longitude()
                    );

                    statement.setString(
                            16, row.timezone()
                    );

                    setNullableLong(
                            statement,
                            17,
                            row.population()
                    );

                    statement.setString(
                            18, row.featureCode()
                    );

                    statement.setBoolean(
                            19, row.selectable()
                    );

                    statement.setBoolean(
                            20, row.enabled()
                    );

                    statement.setString(
                            21, datasetVersion
                    );
                }
        );
    }

    /**
     * 查询所有地理区域的业务编码与数据库 ID。
     */
    public Map<String, Long> findRegionIdMap() {

        return jdbcTemplate.query(

                SELECT_REGION_IDS_SQL,

                resultSet -> {

                    Map<String, Long> regionIdMap =
                            new HashMap<>();

                    while (resultSet.next()) {

                        String regionKey =
                                resultSet.getString(
                                        "region_key"
                                );

                        Long id =
                                resultSet.getLong("id");

                        regionIdMap.put(
                                regionKey,
                                id
                        );
                    }

                    return regionIdMap;
                }
        );
    }

    /**
     * 批量更新父级关联。
     */
    public void updateParents(
            List<RegionParentUpdate> updates
    ) {

        if (updates.isEmpty()) {
            return;
        }

        jdbcTemplate.batchUpdate(

                UPDATE_PARENT_SQL,

                updates,

                BATCH_SIZE,

                (statement, update) -> {

                    setNullableLong(
                            statement,
                            1,
                            update.parentId()
                    );

                    statement.setLong(
                            2,
                            update.regionId()
                    );
                }
        );
    }

    /**
     * 查询数据库中的区域总数。
     */
    public long countRegions() {

        Long count = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM geo_regions",
                Long.class
        );

        return count == null ? 0L : count;
    }

    /**
     * 查询指定数据版本的区域数量。
     */
    public long countRegionsByVersion(
            String datasetVersion
    ) {

        Long count = jdbcTemplate.queryForObject(
                """
                SELECT COUNT(*)
                FROM geo_regions
                WHERE dataset_version = ?
                """,
                Long.class,
                datasetVersion
        );

        return count == null ? 0L : count;
    }

    /**
     * 查询当前启用且允许选择的区域数量。
     */
    public long countSelectableRegions() {

        Long count = jdbcTemplate.queryForObject(
                """
                SELECT COUNT(*)
                FROM geo_regions
                WHERE enabled = TRUE
                  AND selectable = TRUE
                """,
                Long.class
        );

        return count == null ? 0L : count;
    }

    /**
     * 处理允许为空的 DOUBLE 字段。
     */
    private static void setNullableDouble(
            PreparedStatement statement,
            int index,
            Double value
    ) throws SQLException {

        if (value == null) {

            statement.setNull(
                    index,
                    Types.DOUBLE
            );

        } else {

            statement.setDouble(
                    index,
                    value
            );
        }
    }

    /**
     * 处理允许为空的 BIGINT 字段。
     */
    private static void setNullableLong(
            PreparedStatement statement,
            int index,
            Long value
    ) throws SQLException {

        if (value == null) {

            statement.setNull(
                    index,
                    Types.BIGINT
            );

        } else {

            statement.setLong(
                    index,
                    value
            );
        }
    }

    /**
     * 删除本次导入涉及区域的已有别名。
     *
     * 不删除其他区域的别名。
     */
    public void deleteAliasesByRegionIds(
            List<Long> regionIds
    ) {

        if (regionIds.isEmpty()) {
            return;
        }

        jdbcTemplate.batchUpdate(

                DELETE_REGION_ALIASES_SQL,

                regionIds,

                BATCH_SIZE,

                (statement, regionId) -> {

                    statement.setLong(
                            1,
                            regionId
                    );
                }
        );
    }

    /**
     * 区域父级关联更新对象。
     */
    public record RegionParentUpdate(

            long regionId,

            Long parentId

    ) {
    }

    /**
     * 批量写入已经完成规范化和去重的区域别名。
     */
    public void insertAliases(
            List<GeoAliasImportRow> aliases
    ) {

        if (aliases.isEmpty()) {
            return;
        }

        jdbcTemplate.batchUpdate(

                INSERT_ALIAS_SQL,

                aliases,

                BATCH_SIZE,

                (statement, row) -> {

                    statement.setLong(
                            1,
                            row.regionId()
                    );

                    statement.setString(
                            2,
                            row.alias()
                    );

                    statement.setString(
                            3,
                            row.normalizedAlias()
                    );
                }
        );
    }

    /**
     * 查询指定数据版本对应的区域别名数量。
     */
    public long countAliasesByVersion(
            String datasetVersion
    ) {

        Long count = jdbcTemplate.queryForObject(

                """
                SELECT COUNT(*)
                FROM geo_region_aliases a
                INNER JOIN geo_regions r
                    ON a.region_id = r.id
                WHERE r.dataset_version = ?
                """,

                Long.class,

                datasetVersion
        );

        return count == null ? 0L : count;
    }

    /**
     * 获取地理数据集状态并锁定记录。
     *
     * 必须在数据库事务中调用。
     */
    public GeoDatasetState lockDatasetState() {

        GeoDatasetState state =
                jdbcTemplate.queryForObject(

                        """
                        SELECT
                            dataset_version,
                            dataset_sha256,
                            region_count,
                            alias_count
                        FROM geo_dataset_state
                        WHERE id = 1
                        FOR UPDATE
                        """,

                        (resultSet, rowNum) ->
                                new GeoDatasetState(

                                        resultSet.getString(
                                                "dataset_version"
                                        ),

                                        resultSet.getString(
                                                "dataset_sha256"
                                        ),

                                        resultSet.getLong(
                                                "region_count"
                                        ),

                                        resultSet.getLong(
                                                "alias_count"
                                        )
                                )
                );

        if (state == null) {

            throw new IllegalStateException(
                    "地理数据集状态记录不存在"
            );
        }

        return state;
    }

    /**
     * 保存成功导入的数据集状态。
     */
    public void updateDatasetState(

            String datasetVersion,

            String datasetSha256,

            long regionCount,

            long aliasCount

    ) {

        int affectedRows = jdbcTemplate.update(

                """
                UPDATE geo_dataset_state
                SET dataset_version = ?,
                    dataset_sha256 = ?,
                    region_count = ?,
                    alias_count = ?,
                    imported_at = CURRENT_TIMESTAMP(6)
                WHERE id = 1
                """,

                datasetVersion,

                datasetSha256,

                regionCount,

                aliasCount
        );

        if (affectedRows != 1) {

            throw new IllegalStateException(
                    "地理数据集状态更新失败"
            );
        }
    }

    /**
     * 停用已经不属于当前数据集的历史区域。
     *
     * 保留原有区域 ID 及用户关联。
     */
    public int disableHistoricalRegions(
            String datasetVersion
    ) {

        return jdbcTemplate.update(

                """
                UPDATE geo_regions
                SET enabled = FALSE,
                    selectable = FALSE
                WHERE dataset_version <> ?
                  AND (
                      enabled = TRUE
                      OR selectable = TRUE
                  )
                """,

                datasetVersion
        );
    }

    /**
     * 查询指定版本的实际父级关联。
     *
     * Key：区域数据库 ID
     * Value：父级数据库 ID，国家节点允许为空。
     */
    public Map<Long, Long> findParentIdMapByVersion(
            String datasetVersion
    ) {

        return jdbcTemplate.query(

                """
                SELECT id, parent_id
                FROM geo_regions
                WHERE dataset_version = ?
                """,

                resultSet -> {

                    Map<Long, Long> result =
                            new HashMap<>();

                    while (resultSet.next()) {

                        long regionId =
                                resultSet.getLong("id");

                        Long parentId =
                                resultSet.getObject(
                                        "parent_id",
                                        Long.class
                                );

                        result.put(
                                regionId,
                                parentId
                        );
                    }

                    return result;
                },

                datasetVersion
        );
    }

    /**
     * 检查是否存在启用区域关联停用父级的情况。
     */
    public long countInvalidEnabledParents() {

        Long count = jdbcTemplate.queryForObject(

                """
                SELECT COUNT(*)
                FROM geo_regions child
                INNER JOIN geo_regions parent
                    ON child.parent_id = parent.id
                WHERE child.enabled = TRUE
                  AND parent.enabled = FALSE
                """,

                Long.class
        );

        return count == null ? 0L : count;
    }
}
