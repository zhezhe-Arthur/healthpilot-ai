package com.healthpilot.server.agent.repository;

import com.healthpilot.server.agent.entity.AgentConversation;
import com.healthpilot.server.agent.enums.ConversationStatus;

import jakarta.persistence.LockModeType;

import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Slice;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Optional;

/**
 * Agent 会话数据访问层
 */
public interface AgentConversationRepository
        extends JpaRepository<AgentConversation, Long> {

    // 1. 根据 threadId 查询会话
    Optional<AgentConversation> findByThreadId(
            String threadId
    );


    // 2. 根据 threadId 和用户查询会话
    Optional<AgentConversation> findByThreadIdAndUserId(
            String threadId,
            Long userId
    );


    // 3. 查询指定用户的指定状态会话
    Optional<AgentConversation> findByThreadIdAndUserIdAndStatus(
            String threadId,
            Long userId,
            ConversationStatus status
    );


    // 4. 分页查询用户历史会话列表
    Slice<AgentConversation>
    findByUserIdAndStatusOrderByLastMessageAtDescIdDesc(
            Long userId,
            ConversationStatus status,
            Pageable pageable
    );


    // 5. 判断会话是否存在
    boolean existsByThreadId(
            String threadId
    );


    // 6. 加锁查询会话
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
            SELECT c
            FROM AgentConversation c
            WHERE c.threadId = :threadId
              AND c.userId = :userId
              AND c.status = :status
            """)
    Optional<AgentConversation> findForUpdate(
            @Param("threadId") String threadId,
            @Param("userId") Long userId,
            @Param("status") ConversationStatus status
    );

    // 根据会话ID、用户及状态加锁查询
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
        SELECT c
        FROM AgentConversation c
        WHERE c.id = :conversationId
          AND c.userId = :userId
          AND c.status = :status
        """)
    Optional<AgentConversation> findOwnedConversationForUpdate(

            @Param("conversationId") Long conversationId,

            @Param("userId") Long userId,

            @Param("status") ConversationStatus status
    );
}