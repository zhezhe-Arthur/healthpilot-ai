package com.healthpilot.server.agent.repository;

import com.healthpilot.server.agent.entity.AgentMessage;

import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Slice;
import org.springframework.data.jpa.repository.JpaRepository;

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
}