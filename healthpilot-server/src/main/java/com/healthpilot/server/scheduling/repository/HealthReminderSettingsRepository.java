package com.healthpilot.server.scheduling.repository;

import com.healthpilot.server.scheduling.entity.HealthReminderSettingsEntity;

import jakarta.persistence.LockModeType;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Optional;

public interface HealthReminderSettingsRepository
        extends JpaRepository<HealthReminderSettingsEntity, Long> {

    /**
     * 加锁读取用户提醒设置。
     */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
            SELECT s
            FROM HealthReminderSettingsEntity s
            WHERE s.userId = :userId
            """)
    Optional<HealthReminderSettingsEntity> findForUpdate(
            @Param("userId") Long userId
    );
}