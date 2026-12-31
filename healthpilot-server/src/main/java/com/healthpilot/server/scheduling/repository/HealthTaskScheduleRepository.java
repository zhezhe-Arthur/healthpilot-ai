package com.healthpilot.server.scheduling.repository;

import com.healthpilot.server.scheduling.entity.HealthTaskScheduleEntity;

import jakarta.persistence.LockModeType;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.LocalDate;
import java.time.LocalDateTime;

import java.util.List;
import java.util.Optional;

public interface HealthTaskScheduleRepository
        extends JpaRepository<HealthTaskScheduleEntity, Long> {

    /**
     * 1. 根据计划任务与日期查询调度记录。
     */
    Optional<HealthTaskScheduleEntity>
    findByPlanItemIdAndScheduledDate(
            Long planItemId,
            LocalDate scheduledDate
    );


    /**
     * 2. 批量查询计划任务对应的调度记录。
     */
    List<HealthTaskScheduleEntity> findByPlanItemIdIn(
            List<Long> planItemIds
    );


    /**
     * 3. 加锁查询单个调度任务。
     */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
            SELECT s
            FROM HealthTaskScheduleEntity s
            WHERE s.id = :id
            """)
    Optional<HealthTaskScheduleEntity> findForUpdate(
            @Param("id") Long id
    );


    /**
     * 4. 获取整个健康计划的调度任务。
     *
     * 用于计划确认后的同步与提醒配置变更。
     */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
            SELECT s
            FROM HealthTaskScheduleEntity s
            WHERE s.planItemId IN (
                SELECT i.id
                FROM HealthPlanItemEntity i
                WHERE i.planId = :planId
            )
            ORDER BY s.id ASC
            """)
    List<HealthTaskScheduleEntity> findForUpdateByPlanId(
            @Param("planId") Long planId
    );


    /**
     * 5. 扫描可以立即领取的调度任务。
     *
     * 必须在事务中调用。
     * SKIP LOCKED 跳过其他调度器已经锁定的任务。
     */
    @Query(value = """
            SELECT *
            FROM health_task_schedules
            WHERE status = 'PENDING'
              AND next_attempt_at_utc <= :now
              AND scheduled_at_utc <= :now
              AND expires_at_utc > :now
            ORDER BY next_attempt_at_utc ASC, id ASC
            LIMIT :batchSize
            FOR UPDATE SKIP LOCKED
            """, nativeQuery = true)
    List<HealthTaskScheduleEntity> findDueTasksForUpdate(
            @Param("now") LocalDateTime now,
            @Param("batchSize") int batchSize
    );


    /**
     * 6. 扫描租约已经过期的任务。
     */
    @Query(value = """
            SELECT *
            FROM health_task_schedules
            WHERE status = 'PROCESSING'
              AND lease_expires_at_utc <= :now
            ORDER BY lease_expires_at_utc ASC, id ASC
            LIMIT :batchSize
            FOR UPDATE SKIP LOCKED
            """, nativeQuery = true)
    List<HealthTaskScheduleEntity> findExpiredLeasesForUpdate(
            @Param("now") LocalDateTime now,
            @Param("batchSize") int batchSize
    );


    /**
     * 7. 扫描超过有效期限且仍然等待执行的任务。
     */
    @Query(value = """
            SELECT *
            FROM health_task_schedules
            WHERE status = 'PENDING'
              AND expires_at_utc <= :now
            ORDER BY expires_at_utc ASC, id ASC
            LIMIT :batchSize
            FOR UPDATE SKIP LOCKED
            """, nativeQuery = true)
    List<HealthTaskScheduleEntity> findExpiredTasksForUpdate(
            @Param("now") LocalDateTime now,
            @Param("batchSize") int batchSize
    );


    /**
     * 8. 查询当前用户指定日期范围内的调度任务。
     *
     * 通过计划任务和健康计划验证归属关系。
     */
    @Query("""
            SELECT s
            FROM HealthTaskScheduleEntity s
            WHERE s.scheduledDate BETWEEN :startDate AND :endDate
              AND EXISTS (
                  SELECT 1
                  FROM HealthPlanItemEntity i, HealthPlanEntity p
                  WHERE i.id = s.planItemId
                    AND i.planId = p.id
                    AND p.userId = :userId
                    AND p.status = 'CONFIRMED'
              )
            ORDER BY
                s.scheduledDate ASC,
                s.scheduledTime ASC,
                s.id ASC
            """)




    List<HealthTaskScheduleEntity> findOwnedSchedules(
            @Param("userId") Long userId,
            @Param("startDate") LocalDate startDate,
            @Param("endDate") LocalDate endDate
    );



}