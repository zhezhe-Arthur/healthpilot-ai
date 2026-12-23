
package com.healthpilot.server.geo.importer.service;

import com.healthpilot.server.geo.importer.dto.GeoAliasImportRow;
import com.healthpilot.server.geo.importer.dto.GeoDataset;
import com.healthpilot.server.geo.importer.dto.GeoDatasetState;
import com.healthpilot.server.geo.importer.dto.GeoRegionImportResult;
import com.healthpilot.server.geo.importer.dto.GeoRegionImportRow;
import com.healthpilot.server.geo.importer.repository.GeoImportRepository;
import com.healthpilot.server.geo.importer.repository.GeoImportRepository.RegionParentUpdate;
import com.healthpilot.server.geo.importer.support.GeoAliasNormalizer;
import com.healthpilot.server.geo.importer.support.GeoDatasetVersion;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.TimeUnit;

/**
 * 全球地理基础数据导入服务。
 *
 * 负责数据版本管理、区域幂等更新、父子关系建立、
 * 搜索别名同步、历史区域停用及导入结果校验。
 */
public class GeoImportService {

    private static final Logger log =
            LoggerFactory.getLogger(GeoImportService.class);

    private static final int MAX_ALIAS_LENGTH = 512;

    private final GeoImportRepository repository;

    public GeoImportService(
            GeoImportRepository repository
    ) {
        this.repository = repository;
    }

    /**
     * 导入已经通过 GeoDatasetLoader 校验的地理数据集。
     *
     * 所有数据库写入操作均处于同一个事务中。
     * 任意阶段执行失败，整个导入事务回滚。
     */
    @Transactional(rollbackFor = Exception.class)
    public GeoRegionImportResult importDataset(
            GeoDataset dataset
    ) {

        Objects.requireNonNull(
                dataset,
                "地理数据集不能为空"
        );

        if (dataset.regions().isEmpty()) {
            throw new IllegalArgumentException(
                    "地理数据集没有区域记录"
            );
        }

        long startTime = System.nanoTime();

        String datasetVersion = dataset.datasetVersion();

        List<GeoRegionImportRow> regions = dataset.regions();

        // 验证数据集版本格式
        GeoDatasetVersion.validate(datasetVersion);

        // 计算完整数据集摘要
        String datasetSha256 =
                GeoDatasetVersion.fingerprint(dataset);

        // 获取数据库行级锁，防止并发导入
        GeoDatasetState state =
                repository.lockDatasetState();

        // 判断是否需要执行导入
        if (!shouldImport(
                state,
                datasetVersion,
                datasetSha256
        )) {
            return buildSkippedResult(
                    dataset,
                    state,
                    startTime
            );
        }

        log.info(
                "开始导入地理区域，版本：{}，记录数：{}",
                datasetVersion,
                regions.size()
        );

        // 第一阶段：批量新增或更新地理区域
        repository.upsertRegions(
                regions,
                datasetVersion
        );

        log.info("地理区域批量写入完成");

        // 第二阶段：查询区域编码与数据库 ID
        Map<String, Long> regionIdMap =
                repository.findRegionIdMap();

        validateRegionIds(
                regions,
                regionIdMap
        );

        log.info(
                "区域 ID 映射加载完成，映射数量：{}",
                regionIdMap.size()
        );

        // 第三阶段：构建父子关联更新对象
        List<RegionParentUpdate> parentUpdates =
                buildParentUpdates(
                        regions,
                        regionIdMap
                );

        // 第四阶段：批量更新父子关联
        repository.updateParents(parentUpdates);

        long parentRelationCount =
                countParentRelations(parentUpdates);

        log.info(
                "区域父子关联写入完成，关联数量：{}",
                parentRelationCount
        );

        // 第五阶段：同步区域搜索别名
        long sourceAliasCount =
                synchronizeAliases(
                        regions,
                        regionIdMap
                );

        // 第六阶段：停用历史区域
        long disabledHistoricalRegionCount =
                repository.disableHistoricalRegions(
                        datasetVersion
                );

        log.info(
                "历史地理区域停用完成，数量：{}",
                disabledHistoricalRegionCount
        );

        // 第七阶段：检查当前导入结果
        long databaseRegionCount =
                repository.countRegions();

        long versionRegionCount =
                repository.countRegionsByVersion(
                        datasetVersion
                );

        long selectableRegionCount =
                repository.countSelectableRegions();

        long databaseAliasCount =
                repository.countAliasesByVersion(
                        datasetVersion
                );

        // 检查区域数量
        validateImportResult(
                dataset,
                databaseRegionCount,
                versionRegionCount
        );

        // 检查别名数量
        validateAliasCount(
                sourceAliasCount,
                databaseAliasCount
        );

        // 回读数据库实际父级关联
        validateParentRelations(
                datasetVersion,
                parentUpdates
        );

        // 检查可选择区域及父级启用状态
        validateSelectableRegions(
                dataset,
                selectableRegionCount
        );

        // 第八阶段：更新数据集状态
        repository.updateDatasetState(
                datasetVersion,
                datasetSha256,
                versionRegionCount,
                databaseAliasCount
        );

        GeoRegionImportResult result =
                new GeoRegionImportResult(
                        datasetVersion,
                        false,
                        regions.size(),
                        databaseRegionCount,
                        versionRegionCount,
                        selectableRegionCount,
                        parentRelationCount,
                        sourceAliasCount,
                        databaseAliasCount,
                        disabledHistoricalRegionCount,
                        calculateElapsedMillis(startTime)
                );

        log.info(
                "地理区域写入及校验完成，等待事务提交：{}",
                result
        );

        return result;
    }

    // 数据集版本管理

    /**
     * 判断当前数据集是否需要导入。
     *
     * 首次导入：允许。
     * 新版本：允许。
     * 旧版本：拒绝。
     * 相同版本且摘要一致：跳过。
     * 相同版本但摘要不同：拒绝。
     */
    private boolean shouldImport(
            GeoDatasetState state,
            String datasetVersion,
            String datasetSha256
    ) {

        if (!state.initialized()) {
            return true;
        }

        int comparison = GeoDatasetVersion.compare(
                datasetVersion,
                state.datasetVersion()
        );

        if (comparison < 0) {

            throw new IllegalStateException(
                    "禁止导入旧版本地理数据，当前版本："
                            + state.datasetVersion()
                            + "，待导入版本："
                            + datasetVersion
            );
        }

        if (comparison == 0) {

            if (!Objects.equals(
                    state.datasetSha256(),
                    datasetSha256
            )) {

                throw new IllegalStateException(
                        "相同地理数据版本对应不同文件内容："
                                + datasetVersion
                );
            }

            return false;
        }

        return true;
    }

    /**
     * 相同版本、相同摘要时，
     * 检查现有数据库并返回跳过结果。
     *
     * 此方法不执行区域或别名写入。
     */
    private GeoRegionImportResult buildSkippedResult(
            GeoDataset dataset,
            GeoDatasetState state,
            long startTime
    ) {

        String datasetVersion = dataset.datasetVersion();

        long databaseRegionCount =
                repository.countRegions();

        long versionRegionCount =
                repository.countRegionsByVersion(
                        datasetVersion
                );

        long databaseAliasCount =
                repository.countAliasesByVersion(
                        datasetVersion
                );

        validateImportResult(
                dataset,
                databaseRegionCount,
                versionRegionCount
        );

        if (state.regionCount() != versionRegionCount
                || state.aliasCount() != databaseAliasCount) {

            throw new IllegalStateException(
                    "已导入地理数据与版本状态记录不一致"
            );
        }

        Map<String, Long> regionIdMap =
                repository.findRegionIdMap();

        validateRegionIds(
                dataset.regions(),
                regionIdMap
        );

        List<RegionParentUpdate> expectedParents =
                buildParentUpdates(
                        dataset.regions(),
                        regionIdMap
                );

        validateParentRelations(
                datasetVersion,
                expectedParents
        );

        long sourceAliasCount =
                buildAliases(
                        dataset.regions(),
                        regionIdMap
                ).size();

        validateAliasCount(
                sourceAliasCount,
                databaseAliasCount
        );

        long selectableRegionCount =
                repository.countSelectableRegions();

        validateSelectableRegions(
                dataset,
                selectableRegionCount
        );

        long parentRelationCount =
                countParentRelations(expectedParents);

        log.info(
                "地理数据版本及摘要一致，跳过重复写入：{}",
                datasetVersion
        );

        return new GeoRegionImportResult(
                datasetVersion,
                true,
                dataset.size(),
                databaseRegionCount,
                versionRegionCount,
                selectableRegionCount,
                parentRelationCount,
                sourceAliasCount,
                databaseAliasCount,
                0L,
                calculateElapsedMillis(startTime)
        );
    }

    // 区域 ID 与父子关系管理

    /**
     * 检查数据集中的所有区域是否获得有效数据库 ID。
     */
    private void validateRegionIds(
            List<GeoRegionImportRow> regions,
            Map<String, Long> regionIdMap
    ) {

        for (GeoRegionImportRow region : regions) {

            requireRegionId(
                    region.regionKey(),
                    regionIdMap
            );
        }
    }

    /**
     * 获取必须存在的区域数据库 ID。
     */
    private long requireRegionId(
            String regionKey,
            Map<String, Long> regionIdMap
    ) {

        Long regionId = regionIdMap.get(regionKey);

        if (regionId == null || regionId <= 0) {

            throw new IllegalStateException(
                    "无法解析地理区域数据库 ID："
                            + regionKey
            );
        }

        return regionId;
    }

    /**
     * 将 JSON 中的 parent_key 转换为数据库 parent_id。
     */
    private List<RegionParentUpdate> buildParentUpdates(
            List<GeoRegionImportRow> regions,
            Map<String, Long> regionIdMap
    ) {

        List<RegionParentUpdate> updates =
                new ArrayList<>(regions.size());

        for (GeoRegionImportRow region : regions) {

            long regionId = requireRegionId(
                    region.regionKey(),
                    regionIdMap
            );

            Long parentId = null;

            if (region.parentKey() != null) {

                parentId = requireRegionId(
                        region.parentKey(),
                        regionIdMap
                );

                if (parentId.longValue() == regionId) {

                    throw new IllegalStateException(
                            "地理区域不能关联自身："
                                    + region.regionKey()
                    );
                }
            }

            updates.add(
                    new RegionParentUpdate(
                            regionId,
                            parentId
                    )
            );
        }

        return updates;
    }

    /**
     * 统计存在父级区域的关联数量。
     *
     * 国家等根节点不计入父级关联数量。
     */
    private long countParentRelations(
            List<RegionParentUpdate> parentUpdates
    ) {

        return parentUpdates.stream()
                .filter(update -> update.parentId() != null)
                .count();
    }

    // =========================================================
    // 区域搜索别名管理
    // =========================================================

    /**
     * 构建全部区域的搜索别名。
     *
     * 同一区域内部根据规范化名称去重，
     * 不同区域允许存在相同的搜索名称。
     */
    private List<GeoAliasImportRow> buildAliases(
            List<GeoRegionImportRow> regions,
            Map<String, Long> regionIdMap
    ) {

        List<GeoAliasImportRow> result =
                new ArrayList<>();

        for (GeoRegionImportRow region : regions) {

            long regionId = requireRegionId(
                    region.regionKey(),
                    regionIdMap
            );

            Map<String, String> uniqueAliases =
                    new LinkedHashMap<>();

            // 优先保留区域正式名称
            addAlias(uniqueAliases, region.name());
            addAlias(uniqueAliases, region.nameZh());
            addAlias(uniqueAliases, region.nameEn());

            // 添加数据源提供的其他名称
            for (String alias : region.aliases()) {
                addAlias(uniqueAliases, alias);
            }

            if (uniqueAliases.isEmpty()) {

                throw new IllegalStateException(
                        "地理区域没有有效搜索名称："
                                + region.regionKey()
                );
            }

            uniqueAliases.forEach(
                    (normalizedAlias, alias) -> {

                        result.add(
                                new GeoAliasImportRow(
                                        regionId,
                                        alias,
                                        normalizedAlias
                                )
                        );
                    }
            );
        }

        return result;
    }

    /**
     * 规范化并添加一个搜索名称。
     */
    private void addAlias(
            Map<String, String> uniqueAliases,
            String alias
    ) {

        if (alias == null || alias.isBlank()) {
            return;
        }

        String originalAlias = alias.strip();

        if (originalAlias.codePointCount(
                0,
                originalAlias.length()
        ) > MAX_ALIAS_LENGTH) {

            throw new IllegalArgumentException(
                    "原始地理区域名称超出长度限制"
            );
        }

        String normalizedAlias =
                GeoAliasNormalizer.normalize(originalAlias);

        if (normalizedAlias.isEmpty()) {
            return;
        }

        // 发生重复时保留第一个原始名称
        uniqueAliases.putIfAbsent(
                normalizedAlias,
                originalAlias
        );
    }

    /**
     * 同步本次导入区域的搜索别名。
     *
     * 先构建并验证完整别名集合，
     * 再删除旧别名并写入新别名。
     *
     * 所有操作由外层 importDataset 方法统一管理事务。
     */
    private long synchronizeAliases(
            List<GeoRegionImportRow> regions,
            Map<String, Long> regionIdMap
    ) {

        List<GeoAliasImportRow> aliases =
                buildAliases(
                        regions,
                        regionIdMap
                );

        List<Long> regionIds = regions.stream()
                .map(region -> requireRegionId(
                        region.regionKey(),
                        regionIdMap
                ))
                .toList();

        repository.deleteAliasesByRegionIds(regionIds);

        repository.insertAliases(aliases);

        log.info(
                "地理区域别名同步完成，区域数量：{}，别名数量：{}",
                regionIds.size(),
                aliases.size()
        );

        return aliases.size();
    }

    // 数据库导入结果校验

    /**
     * 检查数据库区域总数及当前版本区域数量。
     *
     * 数据库允许保留已经停用的历史区域，
     * 因此数据库总数可以大于当前数据集记录数。
     */
    private void validateImportResult(
            GeoDataset dataset,
            long databaseRegionCount,
            long versionRegionCount
    ) {

        long expectedCount = dataset.size();

        if (databaseRegionCount < expectedCount) {

            throw new IllegalStateException(
                    "数据库区域总数小于数据集记录数，预期至少："
                            + expectedCount
                            + "，实际："
                            + databaseRegionCount
            );
        }

        if (versionRegionCount != expectedCount) {

            throw new IllegalStateException(
                    "当前版本区域数量不一致，预期："
                            + expectedCount
                            + "，实际："
                            + versionRegionCount
            );
        }
    }

    /**
     * 检查数据库别名数量是否符合预期。
     */
    private void validateAliasCount(
            long expectedAliasCount,
            long actualAliasCount
    ) {

        if (expectedAliasCount != actualAliasCount) {

            throw new IllegalStateException(
                    "区域别名数量不一致，预期："
                            + expectedAliasCount
                            + "，实际："
                            + actualAliasCount
            );
        }
    }

    /**
     * 检查数据库中的实际父级关系
     * 是否与本次导入的预期关系一致。
     */
    private void validateParentRelations(
            String datasetVersion,
            List<RegionParentUpdate> expectedUpdates
    ) {

        Map<Long, Long> actualParents =
                repository.findParentIdMapByVersion(
                        datasetVersion
                );

        if (actualParents.size() != expectedUpdates.size()) {

            throw new IllegalStateException(
                    "数据库父级关联记录数量不一致"
            );
        }

        for (RegionParentUpdate expected : expectedUpdates) {

            long regionId = expected.regionId();

            if (!actualParents.containsKey(regionId)) {

                throw new IllegalStateException(
                        "数据库缺少区域父级关联记录："
                                + regionId
                );
            }

            Long actualParentId =
                    actualParents.get(regionId);

            if (!Objects.equals(
                    expected.parentId(),
                    actualParentId
            )) {

                throw new IllegalStateException(
                        "区域父级关联校验失败："
                                + regionId
                );
            }
        }
    }

    /**
     * 检查可选择区域数量及启用区域的父级状态。
     */
    private void validateSelectableRegions(
            GeoDataset dataset,
            long actualSelectableCount
    ) {

        long expectedSelectableCount =
                dataset.regions().stream()
                        .filter(region ->
                                Boolean.TRUE.equals(region.enabled())
                                        && Boolean.TRUE.equals(
                                        region.selectable()
                                )
                        )
                        .count();

        if (expectedSelectableCount != actualSelectableCount) {

            throw new IllegalStateException(
                    "可选择区域数量不一致，预期："
                            + expectedSelectableCount
                            + "，实际："
                            + actualSelectableCount
            );
        }

        if (repository.countInvalidEnabledParents() != 0) {

            throw new IllegalStateException(
                    "存在启用区域关联停用父级的情况"
            );
        }
    }

    // 通用辅助方法

    /**
     * 计算当前导入方法的执行耗时。
     *
     * 不包含 Spring 事务最终提交所需的时间。
     */
    private long calculateElapsedMillis(long startTime) {

        return TimeUnit.NANOSECONDS.toMillis(
                System.nanoTime() - startTime
        );
    }
}
