CREATE TABLE IF NOT EXISTS healthpilot_agent.agent_safe_checkpoints
(
    thread_id VARCHAR(128) NOT NULL,

    checkpoint_id VARCHAR(150) NOT NULL,

    checkpoint_ns VARCHAR(2000) NOT NULL DEFAULT '',

    created_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6),

    updated_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),

    PRIMARY KEY (thread_id)

)
ENGINE = InnoDB
DEFAULT CHARACTER SET = utf8mb4
COLLATE = utf8mb4_bin
COMMENT = 'Agent 最后一次通过安全审查的 Checkpoint 指针';