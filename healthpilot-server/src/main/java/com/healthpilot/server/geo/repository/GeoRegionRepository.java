
package com.healthpilot.server.geo.repository;

import com.healthpilot.server.geo.entity.GeoRegionEntity;
import com.healthpilot.server.geo.enums.GeoRegionLevel;
import org.springframework.data.repository.Repository;
import org.springframework.transaction.annotation.Transactional;

import java.util.Collection;
import java.util.List;
import java.util.Optional;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/**
 * 地理区域只读查询仓库。
 */
@Transactional(readOnly = true)
public interface GeoRegionRepository
        extends Repository<GeoRegionEntity, Long> {

    /**
     * 根据主键查询，包括已停用区域。
     */
    Optional<GeoRegionEntity> findById(Long id);

    /**
     * 根据稳定区域标识查询。
     */
    Optional<GeoRegionEntity> findByRegionKey(String regionKey);

    /**
     * 查询已启用的区域。
     */
    Optional<GeoRegionEntity> findByIdAndEnabledTrue(Long id);

    /**
     * 查询允许用户选择的有效区域。
     */
    Optional<GeoRegionEntity>
    findByIdAndEnabledTrueAndSelectableTrue(Long id);

    /**
     * 查询指定级别的有效区域。
     */
    List<GeoRegionEntity>
    findByLevelAndEnabledTrueOrderByNameAscIdAsc(
            GeoRegionLevel level
    );

    /**
     * 查询指定父区域下的有效子区域。
     */
    List<GeoRegionEntity>
    findByParentIdAndEnabledTrueOrderByNameAscIdAsc(
            Long parentId
    );

    /**
     * 批量查询区域，用于构建行政路径。
     */
    List<GeoRegionEntity> findByIdIn(Collection<Long> ids);

    /**
     * 判断是否存在有效子区域。
     */
    boolean existsByParentIdAndEnabledTrue(Long parentId);

    /**
     * 批量查询哪些区域拥有有效子区域。
     */
    @Query("""
        SELECT DISTINCT r.parentId
        FROM GeoRegionEntity r
        WHERE r.enabled = true
          AND r.parentId IN :parentIds
        """)
    List<Long> findParentIdsWithEnabledChildren(
            @Param("parentIds") Collection<Long> parentIds
    );
}
