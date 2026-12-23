package com.healthpilot.server.location.entity;

import jakarta.persistence.*;

import java.time.LocalDateTime;
import java.time.ZoneOffset;

/**
 * 用户已确认的所在地。
 *
 * 通过 regionId 关联全球地理区域基础数据。
 */
@Entity
@Table(name = "user_locations")
public class UserLocationEntity {

    // 1. 用户主键
    @Id
    @Column(
            name = "user_id",
            nullable = false,
            updatable = false
    )
    private Long userId;

    // 2. 地理区域 ID
    @Column(name = "region_id", nullable = false)
    private Long regionId;

    // 3. 用户确认时间
    @Column(name = "confirmed_at", nullable = false)
    private LocalDateTime confirmedAt;

    // 4. 乐观锁
    @Version
    @Column(nullable = false)
    private Long version;

    // 5. 创建时间
    @Column(
            name = "created_at",
            nullable = false,
            updatable = false
    )
    private LocalDateTime createdAt;

    // 6. 更新时间
    @Column(name = "updated_at", nullable = false)
    private LocalDateTime updatedAt;

    // 7. JPA 无参构造函数
    protected UserLocationEntity() {
    }

    // 8. 创建用户所在地
    public UserLocationEntity(
            Long userId,
            Long regionId
    ) {

        if (userId == null || userId <= 0) {
            throw new IllegalArgumentException(
                    "用户 ID 不合法"
            );
        }

        this.userId = userId;

        confirmLocation(regionId);
    }

    // 9. 更新并确认所在地
    public void confirmLocation(Long regionId) {

        if (regionId == null || regionId <= 0) {
            throw new IllegalArgumentException(
                    "地理区域 ID 不合法"
            );
        }

        this.regionId = regionId;

        this.confirmedAt =
                LocalDateTime.now(ZoneOffset.UTC);
    }

    // 10. 持久化生命周期
    @PrePersist
    protected void onCreate() {

        LocalDateTime now =
                LocalDateTime.now(ZoneOffset.UTC);

        this.createdAt = now;
        this.updatedAt = now;
    }

    @PreUpdate
    protected void onUpdate() {

        this.updatedAt =
                LocalDateTime.now(ZoneOffset.UTC);
    }

    // 11. Getter
    public Long getUserId() {
        return userId;
    }

    public Long getRegionId() {
        return regionId;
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