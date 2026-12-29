package com.healthpilot.server.memory.repository;

import com.healthpilot.server.memory.entity.UserMemoryEntity;
import com.healthpilot.server.memory.enums.MemoryCategory;
import com.healthpilot.server.memory.enums.MemoryStatus;

import jakarta.persistence.LockModeType;

import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Slice;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Optional;

public interface UserMemoryRepository
        extends JpaRepository<UserMemoryEntity, Long> {

    // 1. 查询当前用户的指定记忆
    Optional<UserMemoryEntity> findByIdAndUserId(
            Long id,
            Long userId
    );

    // 2. 根据业务标识查询记忆
    Optional<UserMemoryEntity> findByUserIdAndMemoryKey(
            Long userId,
            String memoryKey
    );

    // 3. 检查记忆是否已经存在
    boolean existsByUserIdAndMemoryKey(
            Long userId,
            String memoryKey
    );

    // 4. 分页查询用户全部记忆
    Slice<UserMemoryEntity>
    findByUserIdOrderByUpdatedAtDescIdDesc(
            Long userId,
            Pageable pageable
    );

    // 5. 按状态查询记忆
    Slice<UserMemoryEntity>
    findByUserIdAndStatusOrderByUpdatedAtDescIdDesc(
            Long userId,
            MemoryStatus status,
            Pageable pageable
    );

    // 6. 按分类和状态查询记忆
    Slice<UserMemoryEntity>
    findByUserIdAndCategoryAndStatusOrderByUpdatedAtDescIdDesc(
            Long userId,
            MemoryCategory category,
            MemoryStatus status,
            Pageable pageable
    );

    // 7. 修改前获取悲观写锁
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
            SELECT m
            FROM UserMemoryEntity m
            WHERE m.id = :memoryId
              AND m.userId = :userId
            """)
    Optional<UserMemoryEntity> findForUpdate(
            @Param("memoryId") Long memoryId,
            @Param("userId") Long userId
    );

    // 按分类分页查询，不限制记忆状态
    Slice<UserMemoryEntity>
    findByUserIdAndCategoryOrderByUpdatedAtDescIdDesc(
            Long userId,
            MemoryCategory category,
            Pageable pageable
    );
}