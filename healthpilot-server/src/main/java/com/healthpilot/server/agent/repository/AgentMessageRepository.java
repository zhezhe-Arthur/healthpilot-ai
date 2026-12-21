package com.healthpilot.server.agent.repository;

import com.healthpilot.server.agent.entity.AgentMessage;
import com.healthpilot.server.agent.enums.MessageRole;

import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Slice;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

/**
 * Agent 聊天消息数据访问层
 */
public interface AgentMessageRepository
        extends JpaRepository<AgentMessage, Long> {

    // 1. 查询会话最新一页消息
    Slice<AgentMessage> findByConversationIdOrderByIdDesc(
            Long conversationId,
            Pageable pageable
    );


    // 2. 根据消息 ID 游标查询更早的历史消息
    Slice<AgentMessage>
    findByConversationIdAndIdLessThanOrderByIdDesc(
            Long conversationId,
            Long beforeId,
            Pageable pageable
    );


    // 3. 查询会话最后一条消息
    Optional<AgentMessage> findFirstByConversationIdOrderByIdDesc(
            Long conversationId
    );


    // 4. 统计会话消息数量
    long countByConversationId(
            Long conversationId
    );

    interface FirstUserMessage {
        Long getConversationId();
        String getContent();
    }

    // 一次查询取得当前页默认标题会话的首条用户消息，不加载整个历史。
    @Query("""
            SELECT m.conversationId AS conversationId, m.content AS content
            FROM AgentMessage m
            WHERE m.conversationId IN :conversationIds
              AND m.role = :role
              AND m.id = (
                  SELECT MIN(earlier.id)
                  FROM AgentMessage earlier
                  WHERE earlier.conversationId = m.conversationId
                    AND earlier.role = :role
              )
            """)
    List<FirstUserMessage> findFirstMessages(
            @Param("conversationIds") Collection<Long> conversationIds,
            @Param("role") MessageRole role
    );
}
