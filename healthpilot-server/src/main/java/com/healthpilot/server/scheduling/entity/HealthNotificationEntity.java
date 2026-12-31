package com.healthpilot.server.scheduling.entity;

import com.healthpilot.server.scheduling.enums.HealthNotificationType;

import jakarta.persistence.*;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.time.LocalDateTime;
import java.util.Objects;

/**
 * 健康提醒通知。
 */
@Entity
@Table(name = "health_notifications")
public class HealthNotificationEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "schedule_id", nullable = false, updatable = false)
    private Long scheduleId;

    @Enumerated(EnumType.STRING)
    @JdbcTypeCode(SqlTypes.VARCHAR)
    @Column(name = "notification_type",
            nullable = false,
            updatable = false,
            length = 32)
    private HealthNotificationType notificationType;

    @Column(nullable = false, length = 150, updatable = false)
    private String title;

    @Column(nullable = false, length = 1000, updatable = false)
    private String content;

    @Column(name = "read_at")
    private LocalDateTime readAt;

    @Column(name = "created_at", nullable = false, updatable = false)
    private LocalDateTime createdAt;


    protected HealthNotificationEntity() {
    }


    public HealthNotificationEntity(
            Long scheduleId,
            HealthNotificationType notificationType,
            String title,
            String content,
            LocalDateTime createdAt
    ) {

        if (scheduleId == null || scheduleId <= 0) {
            throw new IllegalArgumentException("调度任务ID无效");
        }

        if (title == null || title.isBlank()
                || title.length() > 150) {

            throw new IllegalArgumentException("通知标题不合法");
        }

        if (content == null || content.isBlank()
                || content.length() > 1000) {

            throw new IllegalArgumentException("通知内容不合法");
        }

        this.scheduleId = scheduleId;

        this.notificationType =
                Objects.requireNonNull(notificationType);

        this.title = title;

        this.content = content;

        this.createdAt =
                Objects.requireNonNull(createdAt);
    }


    /**
     * 标记已读，重复操作不会修改首次阅读时间。
     */
    public void markRead(LocalDateTime now) {

        Objects.requireNonNull(now);

        if (readAt == null) {
            readAt = now;
        }
    }


    public boolean isRead() {
        return readAt != null;
    }


    public Long getId() {
        return id;
    }

    public Long getScheduleId() {
        return scheduleId;
    }

    public HealthNotificationType getNotificationType() {
        return notificationType;
    }

    public String getTitle() {
        return title;
    }

    public String getContent() {
        return content;
    }

    public LocalDateTime getReadAt() {
        return readAt;
    }

    public LocalDateTime getCreatedAt() {
        return createdAt;
    }
}