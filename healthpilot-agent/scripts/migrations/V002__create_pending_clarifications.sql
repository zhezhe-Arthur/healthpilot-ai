-- HealthPilot AI
-- 创建 Agent 待澄清状态表

CREATE TABLE IF NOT EXISTS
    healthpilot_agent.agent_pending_clarifications
(
    -- 会话唯一标识
    thread_id VARCHAR(128) NOT NULL,

    -- 待澄清上下文消息
    messages JSON NOT NULL,

    -- 关联的安全 Checkpoint ID
    checkpoint_id VARCHAR(150) NULL,

    -- Checkpoint 命名空间
    checkpoint_ns VARCHAR(2000) NOT NULL DEFAULT '',

    -- 创建时间
    created_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6),

    -- 更新时间
    updated_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),

    -- 每个会话仅保留一条当前待澄清状态
    PRIMARY KEY (thread_id)

)
ENGINE = InnoDB
DEFAULT CHARACTER SET = utf8mb4
COLLATE = utf8mb4_bin
COMMENT = 'Agent 待澄清多轮对话状态';