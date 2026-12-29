package com.healthpilot.server.memory.entity;

import com.healthpilot.server.memory.enums.MemoryCategory;
import com.healthpilot.server.memory.enums.MemorySource;
import com.healthpilot.server.memory.enums.MemoryStatus;

import jakarta.persistence.*;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;

/**
 * 用户已经确认的长期记忆。
 */
@Entity
@Table(name = "user_memories")
public class UserMemoryEntity {

    // 1. 主键
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    // 2. 所属用户
    @Column(
            name = "user_id",
            nullable = false,
            updatable = false
    )
    private Long userId;

    // 3. 记忆分类
    @Enumerated(EnumType.STRING)
    @JdbcTypeCode(SqlTypes.VARCHAR)
    @Column(nullable = false, length = 32)
    private MemoryCategory category;

    // 4. 唯一业务标识
    @Column(
            name = "memory_key",
            nullable = false,
            updatable = false,
            length = 128
    )
    private String memoryKey;

    // 5. 记忆内容
    @Column(nullable = false, length = 1000)
    private String content;

    // 6. 信息来源
    @Enumerated(EnumType.STRING)
    @JdbcTypeCode(SqlTypes.VARCHAR)
    @Column(nullable = false, length = 32)
    private MemorySource source;

    // 7. 信息观察日期
    @Column(name = "observed_date")
    private LocalDate observedDate;

    // 8. 当前状态
    @Enumerated(EnumType.STRING)
    @JdbcTypeCode(SqlTypes.VARCHAR)
    @Column(nullable = false, length = 20)
    private MemoryStatus status;

    // 9. 用户确认时间
    @Column(name = "confirmed_at", nullable = false)
    private LocalDateTime confirmedAt;

    // 10. 乐观锁
    @Version
    @Column(nullable = false)
    private Long version;

    // 11. 创建时间
    @Column(
            name = "created_at",
            nullable = false,
            updatable = false
    )
    private LocalDateTime createdAt;

    // 12. 更新时间
    @Column(name = "updated_at", nullable = false)
    private LocalDateTime updatedAt;

    // 13. JPA 无参构造函数
    protected UserMemoryEntity() {
    }

    // 14. 创建已经确认的长期记忆
    public UserMemoryEntity(
            Long userId,
            MemoryCategory category,
            String memoryKey,
            String content,
            MemorySource source,
            LocalDate observedDate,
            LocalDateTime confirmedAt
    ) {

        this.userId = userId;
        this.category = category;
        this.memoryKey = memoryKey;
        this.content = content;
        this.source = source;
        this.observedDate = observedDate;
        this.confirmedAt = confirmedAt;
        this.status = MemoryStatus.ACTIVE;
    }

    // 15. 更新已经确认的记忆内容
    public void updateConfirmedMemory(
            MemoryCategory category,
            String content,
            MemorySource source,
            LocalDate observedDate,
            LocalDateTime confirmedAt
    ) {

        this.category = category;
        this.content = content;
        this.source = source;
        this.observedDate = observedDate;
        this.confirmedAt = confirmedAt;
    }

    // 16. 停用记忆
    public void deactivate() {

        this.status = MemoryStatus.INACTIVE;
    }

    // 17. 重新启用记忆
    public void reactivate(LocalDateTime confirmedAt) {

        if (isActive()) {
            return;
        }

        this.status = MemoryStatus.ACTIVE;
        this.confirmedAt = confirmedAt;
    }

    // 18. 判断记忆是否有效
    public boolean isActive() {

        return this.status == MemoryStatus.ACTIVE;
    }

    // 19. 持久化生命周期
    @PrePersist
    protected void onCreate() {

        LocalDateTime now = nowUtc();

        this.createdAt = now;
        this.updatedAt = now;
    }

    @PreUpdate
    protected void onUpdate() {

        this.updatedAt = nowUtc();
    }

    private LocalDateTime nowUtc() {

        return LocalDateTime
                .now(ZoneOffset.UTC)
                .truncatedTo(ChronoUnit.MICROS);
    }

    // 20. Getter

    public Long getId() {
        return id;
    }

    public Long getUserId() {
        return userId;
    }

    public MemoryCategory getCategory() {
        return category;
    }

    public String getMemoryKey() {
        return memoryKey;
    }

    public String getContent() {
        return content;
    }

    public MemorySource getSource() {
        return source;
    }

    public LocalDate getObservedDate() {
        return observedDate;
    }

    public MemoryStatus getStatus() {
        return status;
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