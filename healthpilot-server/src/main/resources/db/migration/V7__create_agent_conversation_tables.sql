-- V7：创建 Agent 会话及聊天消息表

-- 1. Agent 会话表
CREATE TABLE agent_conversations (

                                     id BIGINT NOT NULL AUTO_INCREMENT,

    -- 所属用户
                                     user_id BIGINT NOT NULL,

    -- Python Agent 会话标识
                                     thread_id VARCHAR(36)
                                            CHARACTER SET ascii
                                         COLLATE ascii_bin
                                         NOT NULL,

    -- 会话标题
                                     title VARCHAR(128) NOT NULL DEFAULT '新会话',

    -- ACTIVE：正常；DELETED：逻辑删除
                                     status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE',

    -- 最后一条消息时间
                                     last_message_at DATETIME(6) NULL,

                                     created_at DATETIME(6)
        NOT NULL DEFAULT CURRENT_TIMESTAMP(6),

                                     updated_at DATETIME(6)
        NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),

                                     PRIMARY KEY (id),

    -- 一个 Python 会话只能关联一个 Java 会话
                                     CONSTRAINT uk_agent_conversation_thread
                                         UNIQUE (thread_id),

    -- 用户归属约束
                                     CONSTRAINT fk_agent_conversation_user
                                         FOREIGN KEY (user_id)
                                             REFERENCES users(id)
                                             ON DELETE CASCADE,

    -- 会话状态约束
                                     CONSTRAINT chk_agent_conversation_status
                                         CHECK (status IN ('ACTIVE', 'DELETED')),

    -- 用户历史会话列表查询索引
                                     INDEX idx_agent_conversation_user_status_time (
        user_id,
        status,
        last_message_at,
        id
    )

) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;


-- 2. Agent 聊天消息表
CREATE TABLE agent_messages (

                                id BIGINT NOT NULL AUTO_INCREMENT,

    -- 所属会话
                                conversation_id BIGINT NOT NULL,

    -- USER：用户；ASSISTANT：助手
                                role VARCHAR(16) NOT NULL,

    -- 用户可见的消息正文
                                content TEXT NOT NULL,

    -- Agent 意图识别结果
                                intent VARCHAR(64) NULL,

    -- Agent 响应状态
                                response_status VARCHAR(32) NULL,

    -- 经过校验且允许展示的结构化响应数据
                                response_payload JSON NULL,

                                created_at DATETIME(6)
        NOT NULL DEFAULT CURRENT_TIMESTAMP(6),

                                PRIMARY KEY (id),

    -- 消息所属会话约束
                                CONSTRAINT fk_agent_message_conversation
                                    FOREIGN KEY (conversation_id)
                                        REFERENCES agent_conversations(id)
                                        ON DELETE CASCADE,

    -- 消息角色约束
                                CONSTRAINT chk_agent_message_role
                                    CHECK (role IN ('USER', 'ASSISTANT')),

    -- 会话历史消息分页查询索引
                                INDEX idx_agent_message_conversation (
        conversation_id,
        id
    )

) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;