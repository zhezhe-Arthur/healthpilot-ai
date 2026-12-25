package com.healthpilot.server.decision.entity;

import com.healthpilot.server.decision.enums.DecisionStatus;
import com.healthpilot.server.decision.enums.DecisionType;

import jakarta.persistence.*;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import tools.jackson.databind.JsonNode;

import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;

/**
 * 人工决策申请实体。
 */
@Entity
@Table(name = "decision_requests")
public class DecisionRequestEntity {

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

    // 3. 来源助手消息
    @Column(
            name = "source_message_id",
            nullable = false,
            updatable = false
    )
    private Long sourceMessageId;

    // 4. 消息中的候选编号
    @Column(
            name = "candidate_index",
            nullable = false,
            updatable = false
    )
    private Integer candidateIndex;

    // 5. 决策业务类型
    @Enumerated(EnumType.STRING)
    @JdbcTypeCode(SqlTypes.VARCHAR)
    @Column(
            name = "decision_type",
            nullable = false,
            updatable = false,
            length = 32
    )
    private DecisionType decisionType;

    // 6. 决策状态
    @Enumerated(EnumType.STRING)
    @JdbcTypeCode(SqlTypes.VARCHAR)
    @Column(nullable = false, length = 20)
    private DecisionStatus status;

    // 7. 目标业务记录
    @Column(name = "target_id", updatable = false)
    private Long targetId;

    // 8. 目标业务版本
    @Column(name = "target_version", updatable = false)
    private Long targetVersion;

    // 9. 决策标题
    @Column(
            nullable = false,
            updatable = false,
            length = 200
    )
    private String title;

    // 10. 决策原因
    @Column(length = 1000, updatable = false)
    private String reason;

    // 11. 不可修改的候选数据
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(
            nullable = false,
            updatable = false,
            columnDefinition = "JSON"
    )
    private JsonNode payload;

    // 12. 业务执行结果
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(
            name = "result_reference",
            columnDefinition = "JSON"
    )
    private JsonNode resultReference;

    // 13. 申请过期时间
    @Column(
            name = "expires_at",
            nullable = false,
            updatable = false
    )
    private LocalDateTime expiresAt;

    // 14. 决策结束时间
    @Column(name = "resolved_at")
    private LocalDateTime resolvedAt;

    // 15. 决策自身版本
    @Version
    @Column(nullable = false)
    private Long version;

    // 16. 创建时间
    @Column(
            name = "created_at",
            nullable = false,
            updatable = false
    )
    private LocalDateTime createdAt;

    // 17. 更新时间
    @Column(name = "updated_at", nullable = false)
    private LocalDateTime updatedAt;

    // 18. JPA 无参构造
    protected DecisionRequestEntity() {
    }

    // 19. 业务构造方法
    public DecisionRequestEntity(
            Long userId,
            Long sourceMessageId,
            Integer candidateIndex,
            DecisionType decisionType,
            Long targetId,
            Long targetVersion,
            String title,
            String reason,
            JsonNode payload,
            LocalDateTime createdAt,
            LocalDateTime expiresAt
    ) {

        this.userId = userId;
        this.sourceMessageId = sourceMessageId;
        this.candidateIndex = candidateIndex;
        this.decisionType = decisionType;

        this.status = DecisionStatus.PENDING;

        this.targetId = targetId;
        this.targetVersion = targetVersion;

        this.title = title;
        this.reason = reason;

        this.payload = payload.deepCopy();

        this.createdAt = createdAt;
        this.updatedAt = createdAt;
        this.expiresAt = expiresAt;
    }

    // 20. 更新持久化时间
    @PreUpdate
    protected void onUpdate() {

        this.updatedAt = LocalDateTime
                .now(ZoneOffset.UTC)
                .truncatedTo(ChronoUnit.MICROS);
    }

    // 21. 判断是否等待确认
    public boolean isPending() {
        return status == DecisionStatus.PENDING;
    }

    // 22. 判断是否已经到期
    public boolean isExpired(LocalDateTime now) {
        return !now.isBefore(expiresAt);
    }

    // 23. Getter

    public Long getId() {
        return id;
    }

    public Long getUserId() {
        return userId;
    }

    public Long getSourceMessageId() {
        return sourceMessageId;
    }

    public Integer getCandidateIndex() {
        return candidateIndex;
    }

    public DecisionType getDecisionType() {
        return decisionType;
    }

    public DecisionStatus getStatus() {
        return status;
    }

    public Long getTargetId() {
        return targetId;
    }

    public Long getTargetVersion() {
        return targetVersion;
    }

    public String getTitle() {
        return title;
    }

    public String getReason() {
        return reason;
    }

    public JsonNode getPayload() {
        return payload.deepCopy();
    }

    public JsonNode getResultReference() {
        return resultReference == null
                ? null
                : resultReference.deepCopy();
    }

    public LocalDateTime getExpiresAt() {
        return expiresAt;
    }

    public LocalDateTime getResolvedAt() {
        return resolvedAt;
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
    /**
     * 业务操作成功后，确认决策。
     */
    public void markApproved(
            JsonNode resultReference,
            LocalDateTime now
    ) {
        requirePending();

        if (resultReference == null
                || !resultReference.isObject()
                || resultReference.isEmpty()) {
            throw new IllegalArgumentException(
                    "决策执行结果不能为空"
            );
        }

        this.resultReference = resultReference.deepCopy();

        this.status = DecisionStatus.APPROVED;
        this.resolvedAt = now;
    }


    /**
     * 用户拒绝决策。
     */
    public void markRejected(LocalDateTime now) {

        requirePending();

        this.status = DecisionStatus.REJECTED;
        this.resultReference = null;
        this.resolvedAt = now;
    }


    /**
     * 决策超过有效期。
     */
    public void markExpired(LocalDateTime now) {

        requirePending();

        if (!isExpired(now)) {
            throw new IllegalStateException(
                    "决策尚未过期"
            );
        }

        this.status = DecisionStatus.EXPIRED;
        this.resultReference = null;
        this.resolvedAt = now;
    }


    /**
     * 决策所依赖的业务状态发生改变。
     */
    public void markStale(LocalDateTime now) {

        requirePending();

        this.status = DecisionStatus.STALE;
        this.resultReference = null;
        this.resolvedAt = now;
    }


    /**
     * 只有待确认状态允许进行状态流转。
     */
    private void requirePending() {

        if (!isPending()) {
            throw new IllegalStateException(
                    "当前决策已经结束，不能再次修改"
            );
        }
    }
}
