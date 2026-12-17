-- HealthPilot AI
-- 创建 Agent 会话归属表

CREATE TABLE IF NOT EXISTS
    healthpilot_agent.agent_thread_ownership
(
    -- Agent 会话唯一标识
    thread_id VARCHAR(128) NOT NULL,

    -- 所属用户 ID
    user_id BIGINT NOT NULL,

    -- 会话是否有效
    active TINYINT(1) NOT NULL DEFAULT 1,

    -- 创建时间
    created_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6),

    -- 最后更新时间
    updated_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),

    -- 会话唯一约束
    PRIMARY KEY (thread_id),

    -- 用户会话查询索引
    INDEX idx_thread_owner_user_active (
        user_id,
        active
    ),

    -- 用户 ID 必须为正整数
    CONSTRAINT chk_thread_owner_user_id
        CHECK (user_id > 0),

    -- 会话状态约束
    CONSTRAINT chk_thread_owner_active
        CHECK (active IN (0, 1))

)
ENGINE = InnoDB
DEFAULT CHARACTER SET = utf8mb4
COLLATE = utf8mb4_bin
COMMENT = 'Agent 会话归属及访问控制';