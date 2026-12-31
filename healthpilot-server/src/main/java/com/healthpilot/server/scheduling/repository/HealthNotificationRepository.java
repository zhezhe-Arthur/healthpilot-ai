package com.healthpilot.server.scheduling.repository;

import com.healthpilot.server.scheduling.entity.HealthNotificationEntity;

import jakarta.persistence.LockModeType;

import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

public interface HealthNotificationRepository
        extends JpaRepository<HealthNotificationEntity, Long> {

    /**
     * 1. 根据调度任务 ID 查询通知。
     */
    Optional<HealthNotificationEntity> findByScheduleId(
            Long scheduleId
    );


    /**
     * 2. 游标分页查询当前用户通知。
     */
    @Query("""
        SELECT n
        FROM HealthNotificationEntity n
        WHERE EXISTS (
            SELECT 1
            FROM HealthTaskScheduleEntity s,
                 HealthPlanItemEntity i,
                 HealthPlanEntity p
            WHERE s.id = n.scheduleId
              AND i.id = s.planItemId
              AND p.id = i.planId
              AND p.userId = :userId
        )
        AND (:beforeId IS NULL OR n.id < :beforeId)
        AND (:unreadOnly = false OR n.readAt IS NULL)
        ORDER BY n.id DESC
        """)
    List<HealthNotificationEntity> findOwnedNotifications(

            @Param("userId") Long userId,

            @Param("beforeId") Long beforeId,

            @Param("unreadOnly") boolean unreadOnly,

            Pageable pageable
    );


    /**
     * 3. 查询用户全部未读通知数量。
     */
    @Query("""
        SELECT COUNT(n)
        FROM HealthNotificationEntity n
        WHERE n.readAt IS NULL
        AND EXISTS (
            SELECT 1
            FROM HealthTaskScheduleEntity s,
                 HealthPlanItemEntity i,
                 HealthPlanEntity p
            WHERE s.id = n.scheduleId
              AND i.id = s.planItemId
              AND p.id = i.planId
              AND p.userId = :userId
        )
        """)
    long countUnreadByUserId(
            @Param("userId") Long userId
    );


    /**
     * 4. 查询并锁定属于当前用户的通知。
     */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
        SELECT n
        FROM HealthNotificationEntity n
        WHERE n.id = :notificationId
        AND EXISTS (
            SELECT 1
            FROM HealthTaskScheduleEntity s,
                 HealthPlanItemEntity i,
                 HealthPlanEntity p
            WHERE s.id = n.scheduleId
              AND i.id = s.planItemId
              AND p.id = i.planId
              AND p.userId = :userId
        )
        """)
    Optional<HealthNotificationEntity> findOwnedForUpdate(

            @Param("userId")
            Long userId,

            @Param("notificationId")
            Long notificationId
    );


    /**
     * 5. 批量标记指定截止 ID 之前的通知为已读。
     */
    @Modifying(
            clearAutomatically = true,
            flushAutomatically = true
    )
    @Query(value = """
        UPDATE health_notifications n
        JOIN health_task_schedules s
            ON s.id = n.schedule_id
        JOIN health_plan_items i
            ON i.id = s.plan_item_id
        JOIN health_plans p
            ON p.id = i.plan_id
        SET n.read_at = :now
        WHERE p.user_id = :userId
          AND n.read_at IS NULL
          AND n.id <= :throughId
        """, nativeQuery = true)
    int markAllRead(

            @Param("userId")
            Long userId,

            @Param("throughId")
            Long throughId,

            @Param("now")
            LocalDateTime now
    );
}