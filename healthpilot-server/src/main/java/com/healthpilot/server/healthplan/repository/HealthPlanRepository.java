
package com.healthpilot.server.healthplan.repository;

import com.healthpilot.server.healthplan.entity.HealthPlanEntity;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import jakarta.persistence.LockModeType;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.data.domain.Pageable;

public interface HealthPlanRepository
        extends JpaRepository<HealthPlanEntity, Long> {

    // 确认锁住已有父行，与草稿替换的实体刷新锁保持一致。
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    Optional<HealthPlanEntity> findForUpdateByIdAndUserId(Long id, Long userId);

    // 查询用户指定周的健康计划
    Optional<HealthPlanEntity> findByUserIdAndWeekStartDate(
            Long userId,
            LocalDate weekStartDate
    );

    // 查询用户所有计划，按周开始日期倒序排列
    List<HealthPlanEntity> findByUserIdOrderByWeekStartDateDesc(
            Long userId
    );

    // 根据计划ID和用户ID查询，避免跨用户访问
    Optional<HealthPlanEntity> findByIdAndUserId(
            Long id,
            Long userId
    );

    // 判断用户指定周是否已有健康计划
    boolean existsByUserIdAndWeekStartDate(
            Long userId,
            LocalDate weekStartDate
    );

    /**
     * 查询指定用户当前及未来需要同步的正式计划。
     */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
    SELECT p
    FROM HealthPlanEntity p
    WHERE p.userId = :userId
      AND p.status = 'CONFIRMED'
      AND p.weekStartDate >= :earliestWeek
    ORDER BY p.id ASC
    """)
    List<HealthPlanEntity> findConfirmedForScheduling(
            @Param("userId") Long userId,
            @Param("earliestWeek") LocalDate earliestWeek
    );

    /**
     * 查询指定周的计划最新状态。
     */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    Optional<HealthPlanEntity>
    findForUpdateByUserIdAndWeekStartDate(
            Long userId,
            LocalDate weekStartDate
    );

    /**
     * 分批查询需要初始化调度的用户。
     */
    @Query("""
    SELECT DISTINCT p.userId
    FROM HealthPlanEntity p
    WHERE p.status = 'CONFIRMED'
      AND p.weekStartDate >= :earliestWeek
      AND p.userId > :afterUserId
    ORDER BY p.userId ASC
    """)
    List<Long> findSchedulingUserIds(
            @Param("earliestWeek") LocalDate earliestWeek,
            @Param("afterUserId") Long afterUserId,
            Pageable pageable
    );
}
