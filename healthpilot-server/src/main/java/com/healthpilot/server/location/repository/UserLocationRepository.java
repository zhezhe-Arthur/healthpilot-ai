package com.healthpilot.server.location.repository;

import com.healthpilot.server.location.entity.UserLocationEntity;

import jakarta.persistence.LockModeType;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Optional;

public interface UserLocationRepository
        extends JpaRepository<UserLocationEntity, Long> {

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
        SELECT l
        FROM UserLocationEntity l
        WHERE l.userId = :userId
        """)
    Optional<UserLocationEntity> findForUpdate(
            @Param("userId") Long userId
    );
}