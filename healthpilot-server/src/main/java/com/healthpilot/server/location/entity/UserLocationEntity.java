package com.healthpilot.server.location.entity;

import jakarta.persistence.*;

import java.time.LocalDateTime;
import java.time.ZoneOffset;

/**
 * 用户已确认的所在地。
 */
@Entity
@Table(name = "user_locations")
public class UserLocationEntity {

    // 1. 用户主键
    @Id
    @Column(name = "user_id", nullable = false, updatable = false)
    private Long userId;

    // 2. 国家编码
    @Column(name = "country_code", nullable = false, length = 2)
    private String countryCode;

    // 3. 省份
    @Column(length = 100)
    private String province;

    // 4. 城市
    @Column(nullable = false, length = 100)
    private String city;

    // 5. 区县
    @Column(length = 100)
    private String district;

    // 6. 用户确认时间
    @Column(name = "confirmed_at", nullable = false)
    private LocalDateTime confirmedAt;

    // 7. 乐观锁
    @Version
    @Column(nullable = false)
    private Long version;

    // 8. 创建时间
    @Column(
            name = "created_at",
            nullable = false,
            updatable = false
    )
    private LocalDateTime createdAt;

    // 9. 更新时间
    @Column(name = "updated_at", nullable = false)
    private LocalDateTime updatedAt;

    // 10. JPA 无参构造函数
    protected UserLocationEntity() {
    }

    // 11. 创建用户所在地
    public UserLocationEntity(
            Long userId,
            String countryCode,
            String province,
            String city,
            String district
    ) {

        this.userId = userId;

        confirmLocation(
                countryCode,
                province,
                city,
                district
        );
    }

    // 12. 更新并确认所在地
    public void confirmLocation(
            String countryCode,
            String province,
            String city,
            String district
    ) {

        this.countryCode = countryCode;
        this.province = province;
        this.city = city;
        this.district = district;

        this.confirmedAt = LocalDateTime.now(
                ZoneOffset.UTC
        );
    }

    // 13. 持久化生命周期
    @PrePersist
    protected void onCreate() {

        LocalDateTime now = LocalDateTime.now(
                ZoneOffset.UTC
        );

        this.createdAt = now;
        this.updatedAt = now;
    }

    @PreUpdate
    protected void onUpdate() {

        this.updatedAt = LocalDateTime.now(
                ZoneOffset.UTC
        );
    }

    // 14. Getter
    public Long getUserId() {
        return userId;
    }

    public String getCountryCode() {
        return countryCode;
    }

    public String getProvince() {
        return province;
    }

    public String getCity() {
        return city;
    }

    public String getDistrict() {
        return district;
    }

    public LocalDateTime getConfirmedAt() {
        return confirmedAt;
    }

    public Long getVersion() {
        return version;
    }

    public LocalDateTime getCreatedAt() {
        return createdAt;
    }

    public LocalDateTime getUpdatedAt() {
        return updatedAt;
    }
}