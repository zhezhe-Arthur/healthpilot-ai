-- HealthPilot AI
-- V005：Agent 待审批 Interrupt 持久化

CREATE TABLE IF NOT EXISTS
    healthpilot_agent.agent_pending_interrupts
(
    -- 1. 会话标识
    thread_id VARCHAR(128) NOT NULL,

    -- 2. 审批提案唯一标识
    proposal_id CHAR(36)
        CHARACTER SET ascii
        COLLATE ascii_bin
        NOT NULL,

    -- 3. LangGraph Interrupt 标识
    interrupt_id VARCHAR(150) NOT NULL,

    -- 4. 暂停位置对应的 Checkpoint
    checkpoint_id VARCHAR(150) NOT NULL,

    checkpoint_ns VARCHAR(2000)
        NOT NULL DEFAULT '',

    -- 5. 暂停前的安全 Checkpoint
    base_checkpoint_id VARCHAR(150) NULL,

    base_checkpoint_ns VARCHAR(2000)
        NOT NULL DEFAULT '',

    -- 6. 已经通过审查的审批提案
    proposal_payload JSON NOT NULL,

    -- 7. Agent 恢复状态
    status VARCHAR(24)
        NOT NULL DEFAULT 'WAITING_DECISION',

    -- 8. Java 决策申请 ID
    decision_id BIGINT NULL,

    -- 9. Java 最终决策版本
    decision_version BIGINT NULL,

    -- 10. Java 最终决策结果
    decision_result JSON NULL,

    -- 11. 恢复完成后的 Checkpoint
    completed_checkpoint_id VARCHAR(150) NULL,

    -- 12. 恢复完成后已经过审查的响应
    resume_response JSON NULL,

    -- 13. 创建时间
    created_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6),

    -- 14. 更新时间
    updated_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),

    -- 每个会话最多存在一条当前审批记录
    PRIMARY KEY (thread_id),

    -- 提案唯一性
    CONSTRAINT uk_pending_interrupt_proposal
        UNIQUE (proposal_id),

    -- 同一个 Java 审批不能关联多个暂停任务
    CONSTRAINT uk_pending_interrupt_decision
        UNIQUE (decision_id),

    -- 会话归属关联
    CONSTRAINT fk_pending_interrupt_thread
        FOREIGN KEY (thread_id)
        REFERENCES healthpilot_agent.agent_thread_ownership(thread_id)
        ON DELETE CASCADE,

    -- 状态校验
    CONSTRAINT chk_pending_interrupt_status
        CHECK (
            status IN (
                'WAITING_DECISION',
                'RESUMING',
                'COMPLETED'
            )
        ),

    -- 决策信息必须完整
    CONSTRAINT chk_pending_interrupt_decision
        CHECK (
            (
                status = 'WAITING_DECISION'
                AND decision_id IS NULL
                AND decision_version IS NULL
                AND decision_result IS NULL
            )
            OR
            (
                status IN ('RESUMING', 'COMPLETED')
                AND decision_id IS NOT NULL
                AND decision_id > 0
                AND decision_version IS NOT NULL
                AND decision_version >= 0
                AND decision_result IS NOT NULL
            )
        ),

    -- 只有恢复完成才能保存最终响应
    CONSTRAINT chk_pending_interrupt_completion
        CHECK (
            (
                status = 'COMPLETED'
                AND completed_checkpoint_id IS NOT NULL
                AND resume_response IS NOT NULL
            )
            OR
            (
                status <> 'COMPLETED'
                AND completed_checkpoint_id IS NULL
                AND resume_response IS NULL
            )
        ),

    INDEX idx_pending_interrupt_status_time (
        status,
        updated_at
    )

)
ENGINE = InnoDB
DEFAULT CHARACTER SET = utf8mb4
COLLATE = utf8mb4_bin
COMMENT = 'Agent 人工审批暂停及恢复状态';