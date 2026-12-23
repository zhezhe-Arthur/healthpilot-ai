
package com.healthpilot.server.geo.entity;

import com.healthpilot.server.geo.enums.GeoRegionLevel;
import jakarta.persistence.*;
import org.hibernate.annotations.Immutable;

import java.time.LocalDateTime;

/**
 * 地理区域基础数据。
 *
 * 业务模块只负责读取，
 * 数据导入和更新由 GeoImportService 负责。
 */
@Entity
@Immutable
@Table(name = "geo_regions")
public class GeoRegionEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "region_key", nullable = false, length = 128)
    private String regionKey;

    @Column(name = "parent_id")
    private Long parentId;

    @Enumerated(EnumType.STRING)
    @Column(name = "level", nullable = false, length = 16)
    private GeoRegionLevel level;

    @Column(name = "country_code", nullable = false, length = 2)
    private String countryCode;

    @Column(name = "admin1_code", length = 64)
    private String admin1Code;

    @Column(name = "admin2_code", length = 64)
    private String admin2Code;

    @Column(name = "admin3_code", length = 64)
    private String admin3Code;

    @Column(name = "administrative_code", length = 64)
    private String administrativeCode;

    @Column(name = "administrative_type", length = 64)
    private String administrativeType;

    @Column(name = "source", nullable = false, length = 32)
    private String source;

    @Column(name = "source_id", length = 128)
    private String sourceId;

    @Column(name = "name", nullable = false, length = 512)
    private String name;

    @Column(name = "name_zh", length = 512)
    private String nameZh;

    @Column(name = "name_en", length = 512)
    private String nameEn;

    @Column(name = "latitude")
    private Double latitude;

    @Column(name = "longitude")
    private Double longitude;

    @Column(name = "timezone", length = 128)
    private String timezone;

    @Column(name = "population")
    private Long population;

    @Column(name = "feature_code", length = 32)
    private String featureCode;

    @Column(name = "selectable", nullable = false)
    private boolean selectable;

    @Column(name = "enabled", nullable = false)
    private boolean enabled;

    @Column(name = "dataset_version", nullable = false, length = 64)
    private String datasetVersion;

    @Column(name = "created_at", nullable = false)
    private LocalDateTime createdAt;

    @Column(name = "updated_at", nullable = false)
    private LocalDateTime updatedAt;

    protected GeoRegionEntity() {
    }

    public Long getId() {
        return id;
    }

    public String getRegionKey() {
        return regionKey;
    }

    public Long getParentId() {
        return parentId;
    }

    public GeoRegionLevel getLevel() {
        return level;
    }

    public String getCountryCode() {
        return countryCode;
    }

    public String getAdmin1Code() {
        return admin1Code;
    }

    public String getAdmin2Code() {
        return admin2Code;
    }

    public String getAdmin3Code() {
        return admin3Code;
    }

    public String getAdministrativeCode() {
        return administrativeCode;
    }

    public String getAdministrativeType() {
        return administrativeType;
    }

    public String getSource() {
        return source;
    }

    public String getSourceId() {
        return sourceId;
    }

    public String getName() {
        return name;
    }

    public String getNameZh() {
        return nameZh;
    }

    public String getNameEn() {
        return nameEn;
    }

    public Double getLatitude() {
        return latitude;
    }

    public Double getLongitude() {
        return longitude;
    }

    public String getTimezone() {
        return timezone;
    }

    public Long getPopulation() {
        return population;
    }

    public String getFeatureCode() {
        return featureCode;
    }

    public boolean isSelectable() {
        return selectable;
    }

    public boolean isEnabled() {
        return enabled;
    }

    public String getDatasetVersion() {
        return datasetVersion;
    }

    public LocalDateTime getCreatedAt() {
        return createdAt;
    }

    public LocalDateTime getUpdatedAt() {
        return updatedAt;
    }
}
