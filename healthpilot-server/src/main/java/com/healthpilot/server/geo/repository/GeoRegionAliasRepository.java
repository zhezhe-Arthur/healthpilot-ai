
package com.healthpilot.server.geo.repository;

import com.healthpilot.server.geo.entity.GeoRegionAliasEntity;
import com.healthpilot.server.geo.entity.GeoRegionEntity;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.Repository;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

/**
 * 地理区域别名只读查询仓库。
 */
@Transactional(readOnly = true)
public interface GeoRegionAliasRepository
        extends Repository<GeoRegionAliasEntity, Long> {

    /**
     * 查询指定区域的所有别名。
     */
    List<GeoRegionAliasEntity>
    findByRegionIdOrderByIdAsc(Long regionId);

    /**
     * 精确匹配区域别名。
     *
     * 只按 enabled 过滤，国家、省级等区域仍可被搜索；
     * 是否可作为最终所在地由 UserLocationService 在保存时校验 selectable。
     */
    @Query("""
            SELECT r
            FROM GeoRegionEntity r
            WHERE r.enabled = true
              AND EXISTS (
                  SELECT a.id
                  FROM GeoRegionAliasEntity a
                  WHERE a.regionId = r.id
                    AND a.normalizedAlias = :keyword
              )
            ORDER BY
                CASE WHEN r.population IS NULL THEN 1 ELSE 0 END,
                r.population DESC,
                r.id ASC
            """)
    List<GeoRegionEntity> searchExact(
            @Param("keyword") String keyword,
            Pageable pageable
    );

    /**
     * 前缀匹配区域别名。
     *
     * pattern 由 Service 层负责标准化、
     * 转义 LIKE 特殊字符并追加百分号。
     */
    @Query("""
            SELECT r
            FROM GeoRegionEntity r
            WHERE r.enabled = true
              AND EXISTS (
                  SELECT a.id
                  FROM GeoRegionAliasEntity a
                  WHERE a.regionId = r.id
                    AND a.normalizedAlias LIKE :pattern ESCAPE '!'
              )
            ORDER BY
                CASE WHEN r.population IS NULL THEN 1 ELSE 0 END,
                r.population DESC,
                r.id ASC
            """)
    List<GeoRegionEntity> searchPrefix(
            @Param("pattern") String pattern,
            Pageable pageable
    );
}
