package com.healthpilot.server.agent.entity;

import tools.jackson.databind.JsonNode;
import com.healthpilot.server.agent.enums.MessageRole;

import jakarta.persistence.*;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.time.LocalDateTime;

/**
 * Agent 聊天消息实体
 */
@Entity
@Table(name = "agent_messages")
public class AgentMessage {

    // 1. 主键
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    // 2. 所属会话
    @Column(
            name = "conversation_id",
            nullable = false,
            updatable = false
    )
    private Long conversationId;

    // 3. 消息角色
    @Enumerated(EnumType.STRING)
    @Column(
            nullable = false,
            updatable = false,
            length = 16
    )
    private MessageRole role;

    // 4. 消息正文
    @Column(
            nullable = false,
            updatable = false,
            columnDefinition = "TEXT"
    )
    private String content;

    // 5. Agent 意图识别结果
    @Column(
            length = 64,
            updatable = false
    )
    private String intent;

    // 6. Agent 响应状态
    @Column(
            name = "response_status",
            length = 32,
            updatable = false
    )
    private String responseStatus;

    // 7. 结构化响应数据
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(
            name = "response_payload",
            columnDefinition = "JSON",
            updatable = false
    )
    private JsonNode responsePayload;

    // 8. 消息创建时间
    @Column(
            name = "created_at",
            nullable = false,
            updatable = false
    )
    private LocalDateTime createdAt;


    // 9. JPA 无参构造函数
    protected AgentMessage() {
    }


    // 10. 私有业务构造函数
    private AgentMessage(
            Long conversationId,
            MessageRole role,
            String content,
            String intent,
            String responseStatus,
            JsonNode responsePayload
    ) {

        this.conversationId = conversationId;
        this.role = role;
        this.content = content;
        this.intent = intent;
        this.responseStatus = responseStatus;

        this.responsePayload = responsePayload == null
                ? null
                : responsePayload.deepCopy();
    }


    // 11. 创建用户消息
    public static AgentMessage createUserMessage(
            Long conversationId,
            String content
    ) {

        return new AgentMessage(
                conversationId,
                MessageRole.USER,
                content,
                null,
                null,
                null
        );
    }


    // 12. 创建助手消息
    public static AgentMessage createAssistantMessage(
            Long conversationId,
            String content,
            String intent,
            String responseStatus,
            JsonNode responsePayload
    ) {

        return new AgentMessage(
                conversationId,
                MessageRole.ASSISTANT,
                content,
                intent,
                responseStatus,
                responsePayload
        );
    }


    // 13. 新增记录前执行
    @PrePersist
    protected void onCreate() {

        this.createdAt = LocalDateTime.now();
    }


    // 14. Getter

    public Long getId() {
        return id;
    }

    public Long getConversationId() {
        return conversationId;
    }

    public MessageRole getRole() {
        return role;
    }

    public String getContent() {
        return content;
    }

    public String getIntent() {
        return intent;
    }

    public String getResponseStatus() {
        return responseStatus;
    }

    public JsonNode getResponsePayload() {

        return responsePayload == null
                ? null
                : responsePayload.deepCopy();
    }

    public LocalDateTime getCreatedAt() {
        return createdAt;
    }
}