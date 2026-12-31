package com.healthpilot.server.scheduling.entity;

import com.healthpilot.server.scheduling.enums.HealthReminderCategory;

import jakarta.persistence.*;

import java.time.LocalDateTime;
import java.time.LocalTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;

/**
 * 用户健康提醒设置。
 */
@Entity
@Table(name = "health_reminder_settings")
public class HealthReminderSettingsEntity {

    // 默认分类提醒时间
    public static final LocalTime DEFAULT_BODY_TIME =
            LocalTime.of(18, 0);

    public static final LocalTime DEFAULT_MENTAL_TIME =
            LocalTime.of(12, 30);

    public static final LocalTime DEFAULT_DIET_TIME =
            LocalTime.of(12, 0);

    public static final LocalTime DEFAULT_SLEEP_TIME =
            LocalTime.of(22, 0);

    public static final LocalTime DEFAULT_GOAL_TIME =
            LocalTime.of(9, 0);


    // 1. 用户ID
    @Id
    @Column(name = "user_id", nullable = false, updatable = false)
    private Long userId;

    // 2. 是否启用提醒
    @Column(nullable = false)
    private boolean enabled = true;

    // 3. 自定义时区
    @Column(name = "timezone_id", length = 128)
    private String timezoneId;

    // 4. 分类提醒时间
    @Column(name = "body_time", columnDefinition = "TIME")
    private LocalTime bodyTime = DEFAULT_BODY_TIME;

    @Column(name = "mental_time", columnDefinition = "TIME")
    private LocalTime mentalTime = DEFAULT_MENTAL_TIME;

    @Column(name = "diet_time", columnDefinition = "TIME")
    private LocalTime dietTime = DEFAULT_DIET_TIME;

    @Column(name = "sleep_time", columnDefinition = "TIME")
    private LocalTime sleepTime = DEFAULT_SLEEP_TIME;

    @Column(name = "goal_time", columnDefinition = "TIME")
    private LocalTime goalTime = DEFAULT_GOAL_TIME;

    // 5. 乐观锁
    @Version
    @Column(nullable = false)
    private Long version;

    // 6. 创建时间
    @Column(name = "created_at", nullable = false, updatable = false)
    private LocalDateTime createdAt;

    // 7. 更新时间
    @Column(name = "updated_at", nullable = false)
    private LocalDateTime updatedAt;


    protected HealthReminderSettingsEntity() {
    }


    public HealthReminderSettingsEntity(Long userId) {

        if (userId == null || userId <= 0) {
            throw new IllegalArgumentException("用户ID无效");
        }

        this.userId = userId;
    }


    /**
     * 更新健康提醒设置。
     */
    public void updateSettings(
            boolean enabled,
            String timezoneId,
            LocalTime bodyTime,
            LocalTime mentalTime,
            LocalTime dietTime,
            LocalTime sleepTime,
            LocalTime goalTime
    ) {

        validateTimezone(timezoneId);

        validateTime(bodyTime);
        validateTime(mentalTime);
        validateTime(dietTime);
        validateTime(sleepTime);
        validateTime(goalTime);

        this.enabled = enabled;
        this.timezoneId = timezoneId;
        this.bodyTime = bodyTime;
        this.mentalTime = mentalTime;
        this.dietTime = dietTime;
        this.sleepTime = sleepTime;
        this.goalTime = goalTime;
    }


    /**
     * 根据类别获取实际提醒时间。
     *
     * 返回 null 表示该类别不执行提醒。
     */
    public LocalTime getReminderTime(
            HealthReminderCategory category
    ) {

        if (!enabled) {
            return null;
        }

        return switch (category) {
            case BODY -> bodyTime;
            case MENTAL -> mentalTime;
            case DIET -> dietTime;
            case SLEEP -> sleepTime;
            case GOAL -> goalTime;
        };
    }


    private static void validateTimezone(String timezoneId) {

        if (timezoneId == null) {
            return;
        }

        if (timezoneId.length() > 128
                || !ZoneId.getAvailableZoneIds()
                .contains(timezoneId)) {

            throw new IllegalArgumentException(
                    "提醒时区不合法"
            );
        }
    }


    private static void validateTime(LocalTime time) {

        // null 表示关闭类别提醒
        if (time == null) {
            return;
        }

        // 第一版提醒精确到分钟
        if (time.getSecond() != 0 || time.getNano() != 0) {

            throw new IllegalArgumentException(
                    "提醒时间必须精确到分钟"
            );
        }
    }


    @PrePersist
    protected void onCreate() {

        LocalDateTime now = LocalDateTime
                .now(ZoneOffset.UTC)
                .truncatedTo(ChronoUnit.MICROS);

        createdAt = now;
        updatedAt = now;
    }


    @PreUpdate
    protected void onUpdate() {

        updatedAt = LocalDateTime
                .now(ZoneOffset.UTC)
                .truncatedTo(ChronoUnit.MICROS);
    }


    public Long getUserId() {
        return userId;
    }

    public boolean isEnabled() {
        return enabled;
    }

    public String getTimezoneId() {
        return timezoneId;
    }

    public LocalTime getBodyTime() {
        return bodyTime;
    }

    public LocalTime getMentalTime() {
        return mentalTime;
    }

    public LocalTime getDietTime() {
        return dietTime;
    }

    public LocalTime getSleepTime() {
        return sleepTime;
    }

    public LocalTime getGoalTime() {
        return goalTime;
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