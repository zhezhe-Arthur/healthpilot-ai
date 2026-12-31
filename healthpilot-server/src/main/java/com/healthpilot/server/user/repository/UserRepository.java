
package com.healthpilot.server.user.repository;

import com.healthpilot.server.user.entity.UserEntity;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Optional;

import jakarta.persistence.LockModeType;

import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface UserRepository
        // 通用数据库操作
        extends JpaRepository<UserEntity, Long> {

    // 判断邮箱是否已注册
    boolean existsByEmail(String email);

    // 根据邮箱查询用户
    Optional<UserEntity> findByEmail(String email);

    /**
     * 锁定用户主记录。
     *
     * 串行化同一个用户的计划确认、
     * 所在地更新以及提醒配置更新。
     */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
    SELECT u
    FROM UserEntity u
    WHERE u.id = :userId
    """)
    Optional<UserEntity> findForUpdate(
            @Param("userId") Long userId
    );
}
