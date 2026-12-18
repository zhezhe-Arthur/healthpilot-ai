package com.healthpilot.server.agent.entity;

import com.healthpilot.server.agent.enums.ConversationStatus;
import jakarta.persistence.*;

import java.time.LocalDateTime;

/**
 * Agent 会话实体
 */
@Entity
@Table(name = "agent_conversations")
public class AgentConversation {

    // 1. 主键
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    // 2. 所属用户
    @Column(name = "user_id", nullable = false, updatable = false)
    private Long userId;

    // 3. Python Agent 会话标识
    @Column(
            name = "thread_id",
            nullable = false,
            unique = true,
            updatable = false,
            length = 36
    )
    private String threadId;

    // 4. 会话标题
    @Column(nullable = false, length = 128)
    private String title = "新会话";

    // 5. 会话状态
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 16)
    private ConversationStatus status = ConversationStatus.ACTIVE;

    // 6. 最后一条消息时间
    @Column(name = "last_message_at")
    private LocalDateTime lastMessageAt;

    // 7. 创建时间
    @Column(
            name = "created_at",
            nullable = false,
            updatable = false
    )
    private LocalDateTime createdAt;

    // 8. 更新时间
    @Column(name = "updated_at", nullable = false)
    private LocalDateTime updatedAt;


    // 9. JPA 无参构造函数
    protected AgentConversation() {
    }


    // 10. 业务构造函数
    public AgentConversation(
            Long userId,
            String threadId,
            String title
    ) {

        this.userId = userId;
        this.threadId = threadId;
        this.title = title;
        this.status = ConversationStatus.ACTIVE;
    }


    // 11. 新增记录前执行
    @PrePersist
    protected void onCreate() {

        LocalDateTime now = LocalDateTime.now();

        this.createdAt = now;
        this.updatedAt = now;
    }


    // 12. 更新记录前执行
    @PreUpdate
    protected void onUpdate() {

        this.updatedAt = LocalDateTime.now();
    }


    // 13. 修改会话标题
    public void rename(String title) {

        this.title = title;
    }


    // 14. 更新最后消息时间
    public void updateLastMessageAt(
            LocalDateTime lastMessageAt
    ) {

        this.lastMessageAt = lastMessageAt;
    }


    // 15. 逻辑删除会话
    public void markDeleted() {

        this.status = ConversationStatus.DELETED;
    }


    // 16. 判断是否为正常会话
    public boolean isActive() {

        return this.status == ConversationStatus.ACTIVE;
    }


    // 17. Getter

    public Long getId() {
        return id;
    }

    public Long getUserId() {
        return userId;
    }

    public String getThreadId() {
        return threadId;
    }

    public String getTitle() {
        return title;
    }

    public ConversationStatus getStatus() {
        return status;
    }

    public LocalDateTime getLastMessageAt() {
        return lastMessageAt;
    }

    public LocalDateTime getCreatedAt() {
        return createdAt;
    }

    public LocalDateTime getUpdatedAt() {
        return updatedAt;
    }
}