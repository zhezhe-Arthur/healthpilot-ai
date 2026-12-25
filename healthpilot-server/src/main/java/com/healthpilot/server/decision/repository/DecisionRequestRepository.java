package com.healthpilot.server.decision.repository;

import com.healthpilot.server.decision.entity.DecisionRequestEntity;
import com.healthpilot.server.decision.enums.DecisionStatus;

import jakarta.persistence.LockModeType;

import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Slice;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.LocalDateTime;
import java.util.List;

import java.util.Optional;

/**
 * 人工决策申请数据访问层。
 */
public interface DecisionRequestRepository
        extends JpaRepository<DecisionRequestEntity, Long> {

    // 1. 查询当前用户的指定申请
    Optional<DecisionRequestEntity> findByIdAndUserId(
            Long id,
            Long userId
    );

    // 2. 根据来源消息及候选编号检查重复申请
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    Optional<DecisionRequestEntity>
    findByUserIdAndSourceMessageIdAndCandidateIndex(
            Long userId,
            Long sourceMessageId,
            Integer candidateIndex
    );

    // 3. 分页查询当前用户全部决策
    Slice<DecisionRequestEntity>
    findByUserIdOrderByCreatedAtDescIdDesc(
            Long userId,
            Pageable pageable
    );

    // 4. 分页查询指定状态的决策
    Slice<DecisionRequestEntity>
    findByUserIdAndStatusOrderByCreatedAtDescIdDesc(
            Long userId,
            DecisionStatus status,
            Pageable pageable
    );

    // 5. 加锁查询待处理申请
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
            SELECT d
            FROM DecisionRequestEntity d
            WHERE d.id = :id
              AND d.userId = :userId
            """)
    Optional<DecisionRequestEntity> findForUpdate(
            @Param("id") Long id,
            @Param("userId") Long userId
    );

    Slice<DecisionRequestEntity>
    findByUserIdAndStatusAndExpiresAtAfterOrderByCreatedAtDescIdDesc(
            Long userId,
            DecisionStatus status,
            LocalDateTime now,
            Pageable pageable
    );

    /**
     * 查询已经过期的决策。
     *
     * 包括：
     * 1. 数据库已经标记为 EXPIRED 的记录。
     * 2. 尚未处理但已经超过有效期的 PENDING 记录。
     */
    @Query("""
        SELECT d
        FROM DecisionRequestEntity d
        WHERE d.userId = :userId
          AND (
                d.status = :expired
                OR (
                    d.status = :pending
                    AND d.expiresAt <= :now
                )
              )
        ORDER BY d.createdAt DESC, d.id DESC
        """)
    Slice<DecisionRequestEntity> findExpiredDecisions(

            @Param("userId")
            Long userId,

            @Param("expired")
            DecisionStatus expired,

            @Param("pending")
            DecisionStatus pending,

            @Param("now")
            LocalDateTime now,

            Pageable pageable
    );

    /**
     * 批量查询一组历史消息对应的决策。
     */
    List<DecisionRequestEntity>
    findByUserIdAndSourceMessageIdInOrderBySourceMessageIdAscCandidateIndexAsc(

            Long userId,

            List<Long> sourceMessageIds
    );
}