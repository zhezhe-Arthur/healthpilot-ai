
package com.healthpilot.server.geo.entity;

import jakarta.persistence.*;
import org.hibernate.annotations.Immutable;

import java.time.LocalDateTime;

/**
 * 地理区域搜索别名。
 */
@Entity
@Immutable
@Table(name = "geo_region_aliases")
public class GeoRegionAliasEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "region_id", nullable = false)
    private Long regionId;

    @Column(name = "alias", nullable = false, length = 512)
    private String alias;

    @Column(name = "normalized_alias", nullable = false, length = 512)
    private String normalizedAlias;

    @Column(name = "created_at", nullable = false)
    private LocalDateTime createdAt;

    protected GeoRegionAliasEntity() {
    }

    public Long getId() {
        return id;
    }

    public Long getRegionId() {
        return regionId;
    }

    public String getAlias() {
        return alias;
    }

    public String getNormalizedAlias() {
        return normalizedAlias;
    }

    public LocalDateTime getCreatedAt() {
        return createdAt;
    }
}
