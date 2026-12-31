package com.healthpilot.server.scheduling.entity;

import com.healthpilot.server.scheduling.enums.HealthTaskScheduleStatus;

import jakarta.persistence.*;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.LocalTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;

import java.util.Objects;
import java.util.UUID;

@Entity
@Table(name = "health_task_schedules")
public class HealthTaskScheduleEntity {

    // 1. 主键
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    // 2. 对应计划任务
    @Column(name = "plan_item_id", nullable = false, updatable = false)
    private Long planItemId;

    // 3. 用户当地执行日期
    @Column(name = "scheduled_date", nullable = false, updatable = false)
    private LocalDate scheduledDate;

    // 4. 用户当地提醒时间
    @Column(name = "scheduled_time", columnDefinition = "TIME")
    private LocalTime scheduledTime;

    // 5. 调度时区
    @Column(name = "timezone_id", length = 128)
    private String timezoneId;

    // 6. 实际提醒时间
    @Column(name = "scheduled_at_utc")
    private LocalDateTime scheduledAtUtc;

    // 7. 任务有效期限
    @Column(name = "expires_at_utc")
    private LocalDateTime expiresAtUtc;

    // 8. 调度状态
    @Enumerated(EnumType.STRING)
    @JdbcTypeCode(SqlTypes.VARCHAR)
    @Column(nullable = false, length = 32)
    private HealthTaskScheduleStatus status =
            HealthTaskScheduleStatus.WAITING_CONFIGURATION;

    // 9. 下次执行时间
    @Column(name = "next_attempt_at_utc")
    private LocalDateTime nextAttemptAtUtc;

    // 10. 执行次数
    @Column(name = "attempt_count", nullable = false)
    private int attemptCount;

    // 11. 当前执行租约
    @JdbcTypeCode(SqlTypes.CHAR)
    @Column(name = "claim_token", length = 36, columnDefinition = "CHAR(36)")
    private String claimToken;

    // 12. 租约过期时间
    @Column(name = "lease_expires_at_utc")
    private LocalDateTime leaseExpiresAtUtc;

    // 13. 最近失败编码
    @Column(name = "last_error_code", length = 64)
    private String lastErrorCode;

    // 14. 创建时间
    @Column(name = "created_at", nullable = false, updatable = false)
    private LocalDateTime createdAt;

    // 15. 更新时间
    @Column(name = "updated_at", nullable = false)
    private LocalDateTime updatedAt;


    protected HealthTaskScheduleEntity() {
    }


    public HealthTaskScheduleEntity(
            Long planItemId,
            LocalDate scheduledDate
    ) {

        if (planItemId == null || planItemId <= 0) {
            throw new IllegalArgumentException("计划任务ID无效");
        }

        this.planItemId = planItemId;
        this.scheduledDate = Objects.requireNonNull(scheduledDate);
    }


    /**
     * 设置实际调度时间。
     *
     * 已经执行中的任务如果被重新安排，
     * 原有租约自动失效。
     */
    public void configure(
            LocalTime scheduledTime,
            String timezoneId,
            LocalDateTime scheduledAtUtc,
            LocalDateTime expiresAtUtc,
            LocalDateTime now
    ) {

        requireNonTerminal();

        Objects.requireNonNull(scheduledTime);
        Objects.requireNonNull(timezoneId);
        Objects.requireNonNull(scheduledAtUtc);
        Objects.requireNonNull(expiresAtUtc);
        Objects.requireNonNull(now);

        if (!ZoneId.getAvailableZoneIds().contains(timezoneId)
                || timezoneId.length() > 128) {

            throw new IllegalArgumentException("调度时区不合法");
        }

        if (scheduledTime.getSecond() != 0
                || scheduledTime.getNano() != 0) {

            throw new IllegalArgumentException("调度时间必须精确到分钟");
        }

        if (!expiresAtUtc.isAfter(scheduledAtUtc)) {

            throw new IllegalArgumentException(
                    "任务有效期限不合法"
            );
        }

        // 同配置重复同步时，不重置正在等待的重试或任务租约
        if (
                (status == HealthTaskScheduleStatus.PENDING
                        || status == HealthTaskScheduleStatus.PROCESSING)
                        && Objects.equals(this.scheduledTime, scheduledTime)
                        && Objects.equals(this.timezoneId, timezoneId)
                        && Objects.equals(this.scheduledAtUtc, scheduledAtUtc)
                        && Objects.equals(this.expiresAtUtc, expiresAtUtc)
        ) {
            return;
        }

        this.scheduledTime = scheduledTime;
        this.timezoneId = timezoneId;
        this.scheduledAtUtc = scheduledAtUtc;
        this.expiresAtUtc = expiresAtUtc;

        clearLease();

        if (!expiresAtUtc.isAfter(now)) {

            finish(HealthTaskScheduleStatus.EXPIRED);
            return;
        }

        status = HealthTaskScheduleStatus.PENDING;

        nextAttemptAtUtc = scheduledAtUtc.isAfter(now)
                ? scheduledAtUtc
                : now;
    }


    /**
     * 缺少必要的调度配置。
     */
    public void markWaitingConfiguration() {

        requireNonTerminal();

        clearSchedule();

        status = HealthTaskScheduleStatus.WAITING_CONFIGURATION;
    }


    /**
     * 用户关闭提醒。
     */
    public void disable() {

        requireNonTerminal();

        clearSchedule();

        status = HealthTaskScheduleStatus.DISABLED;
    }


    /**
     * 领取待执行任务。
     *
     * 调用方必须已经锁定数据库任务行。
     */
    public String claim(
            LocalDateTime now,
            LocalDateTime leaseUntil
    ) {

        if (status != HealthTaskScheduleStatus.PENDING
                || nextAttemptAtUtc == null
                || nextAttemptAtUtc.isAfter(now)
                || scheduledAtUtc == null
                || scheduledAtUtc.isAfter(now)
                || expiresAtUtc == null
                || !expiresAtUtc.isAfter(now)
                || !leaseUntil.isAfter(now)) {

            throw new IllegalStateException(
                    "当前任务不允许领取"
            );
        }

        status = HealthTaskScheduleStatus.PROCESSING;

        claimToken = UUID.randomUUID().toString();

        leaseExpiresAtUtc = leaseUntil;

        nextAttemptAtUtc = null;

        attemptCount = Math.addExact(attemptCount, 1);

        return claimToken;
    }


    /**
     * 验证当前执行者仍然持有有效租约。
     */
    public void requireLiveClaim(
            String token,
            LocalDateTime now
    ) {

        if (status != HealthTaskScheduleStatus.PROCESSING
                || token == null
                || !Objects.equals(claimToken, token)
                || leaseExpiresAtUtc == null
                || !leaseExpiresAtUtc.isAfter(now)) {

            throw new IllegalStateException(
                    "任务执行租约已经失效"
            );
        }
    }


    /**
     * 通知生成成功。
     *
     * 必须与通知记录写入在同一个数据库事务中完成。
     */
    public void markNotified(
            String token,
            LocalDateTime now
    ) {

        requireLiveClaim(token, now);

        if (expiresAtUtc == null
                || !expiresAtUtc.isAfter(now)) {

            throw new IllegalStateException(
                    "任务已经超过有效期限"
            );
        }

        lastErrorCode = null;

        finish(HealthTaskScheduleStatus.NOTIFIED);
    }


    /**
     * 当前执行失败。
     *
     * nextRetryAt 为 null 时，表示不再继续重试。
     */
    public void recordFailure(
            String token,
            LocalDateTime now,
            LocalDateTime nextRetryAt,
            int maxAttempts,
            String errorCode
    ) {

        requireLiveClaim(token, now);

        if (maxAttempts <= 0
                || errorCode == null
                || !errorCode.matches("[A-Z0-9_]{1,64}")) {

            throw new IllegalArgumentException(
                    "任务失败参数不合法"
            );
        }

        if (nextRetryAt != null
                && !nextRetryAt.isAfter(now)) {

            throw new IllegalArgumentException(
                    "下次重试时间不合法"
            );
        }

        lastErrorCode = errorCode;

        if (!expiresAtUtc.isAfter(now)) {

            finish(HealthTaskScheduleStatus.EXPIRED);

        } else if (
                attemptCount >= maxAttempts
                        || nextRetryAt == null
                        || !nextRetryAt.isBefore(expiresAtUtc)
        ) {

            finish(HealthTaskScheduleStatus.FAILED);

        } else {

            clearLease();

            status = HealthTaskScheduleStatus.PENDING;

            nextAttemptAtUtc = nextRetryAt;
        }
    }


    /**
     * 恢复因服务重启、进程中断等原因失效的执行租约。
     */
    public void recoverExpiredLease(
            LocalDateTime now,
            int maxAttempts
    ) {

        if (maxAttempts <= 0) {
            throw new IllegalArgumentException("重试次数不合法");
        }

        if (status != HealthTaskScheduleStatus.PROCESSING
                || leaseExpiresAtUtc == null
                || leaseExpiresAtUtc.isAfter(now)) {

            throw new IllegalStateException(
                    "任务租约尚未失效"
            );
        }

        lastErrorCode = "LEASE_EXPIRED";

        if (!expiresAtUtc.isAfter(now)) {

            finish(HealthTaskScheduleStatus.EXPIRED);

        } else if (attemptCount >= maxAttempts) {

            finish(HealthTaskScheduleStatus.FAILED);

        } else {

            clearLease();

            status = HealthTaskScheduleStatus.PENDING;

            nextAttemptAtUtc = now;
        }
    }


    /**
     * 标记超过执行期限的任务。
     */
    public void expire(LocalDateTime now) {

        if (status != HealthTaskScheduleStatus.PENDING
                || expiresAtUtc == null
                || expiresAtUtc.isAfter(now)) {

            throw new IllegalStateException("当前任务不能过期");
        }

        finish(HealthTaskScheduleStatus.EXPIRED);
    }

    public boolean expireBeforeReschedule(LocalDate today, LocalDateTime now) {
        requireNonTerminal();
        if (scheduledDate.isBefore(today) || (expiresAtUtc != null && !expiresAtUtc.isAfter(now))) {
            finish(HealthTaskScheduleStatus.EXPIRED);
            return true;
        }
        return false;
    }


    public void cancel() {

        requireNonTerminal();

        finish(HealthTaskScheduleStatus.CANCELLED);
    }


    private void requireNonTerminal() {

        if (status.isTerminal()) {

            throw new IllegalStateException(
                    "已结束的任务不可修改"
            );
        }
    }


    private void finish(HealthTaskScheduleStatus target) {

        status = target;

        nextAttemptAtUtc = null;

        clearLease();
    }


    private void clearLease() {

        claimToken = null;

        leaseExpiresAtUtc = null;
    }


    private void clearSchedule() {

        scheduledTime = null;
        timezoneId = null;
        scheduledAtUtc = null;
        expiresAtUtc = null;
        nextAttemptAtUtc = null;

        clearLease();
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


    public Long getId() {
        return id;
    }

    public Long getPlanItemId() {
        return planItemId;
    }

    public LocalDate getScheduledDate() {
        return scheduledDate;
    }

    public LocalTime getScheduledTime() {
        return scheduledTime;
    }

    public String getTimezoneId() {
        return timezoneId;
    }

    public LocalDateTime getScheduledAtUtc() {
        return scheduledAtUtc;
    }

    public LocalDateTime getExpiresAtUtc() {
        return expiresAtUtc;
    }

    public HealthTaskScheduleStatus getStatus() {
        return status;
    }

    public LocalDateTime getNextAttemptAtUtc() {
        return nextAttemptAtUtc;
    }

    public int getAttemptCount() {
        return attemptCount;
    }

    public String getClaimToken() {
        return claimToken;
    }

    public LocalDateTime getLeaseExpiresAtUtc() {
        return leaseExpiresAtUtc;
    }

    public String getLastErrorCode() {
        return lastErrorCode;
    }

    public LocalDateTime getCreatedAt() {
        return createdAt;
    }

    public LocalDateTime getUpdatedAt() {
        return updatedAt;
    }

    /**
     * 已达到最大执行次数的待执行任务，
     * 不允许再次被领取。
     */
    public boolean failIfAttemptsExhausted(
            int maxAttempts
    ) {

        if (maxAttempts <= 0) {

            throw new IllegalArgumentException(
                    "最大执行次数必须大于零"
            );
        }

        if (status != HealthTaskScheduleStatus.PENDING
                || attemptCount < maxAttempts) {

            return false;
        }

        status = HealthTaskScheduleStatus.FAILED;

        nextAttemptAtUtc = null;

        lastErrorCode = "MAX_ATTEMPTS_EXCEEDED";

        clearLease();

        return true;
    }
}
