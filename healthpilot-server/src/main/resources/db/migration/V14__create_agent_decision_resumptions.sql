-- V14：创建 Agent 人工审批恢复关联表

CREATE TABLE agent_decision_resumptions (

    -- 1. 对应已有业务审批记录
                                            decision_id BIGINT NOT NULL,

    -- 2. Python 审批提案标识
                                            proposal_id CHAR(36)
                                                            CHARACTER SET ascii
                                                COLLATE ascii_bin
                                                               NOT NULL,

    -- 3. 所属 Java 会话
                                            conversation_id BIGINT NOT NULL,

    -- 4. Agent 恢复状态
                                            status VARCHAR(24) NOT NULL
                                                DEFAULT 'WAITING_DECISION',

    -- 5. 恢复完成后保存的助手消息
                                            final_message_id BIGINT NULL,

    -- 6. 创建时间
                                            created_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6),

    -- 7. 更新时间
                                            updated_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),

    -- 8. 仅对尚未完成的审批占用会话
                                            active_conversation_id BIGINT
                                                GENERATED ALWAYS AS (
                                                    CASE
                                                        WHEN status IN (
                                                                        'WAITING_DECISION',
                                                                        'PENDING_RESUME'
                                                            )
                                                            THEN conversation_id
                                                        ELSE NULL
                                                        END
                                                    ) VIRTUAL,

                                            PRIMARY KEY (decision_id),

    -- 一个 Python 提案只能关联一个业务审批
                                            CONSTRAINT uk_decision_resumption_proposal
                                                UNIQUE (proposal_id),

    -- 同一会话同时只能有一个未完成审批
                                            CONSTRAINT uk_decision_resumption_active
                                                UNIQUE (active_conversation_id),

    -- 最终回复不能被重复关联
                                            CONSTRAINT uk_decision_resumption_message
                                                UNIQUE (final_message_id),

    -- 业务审批关联
                                            CONSTRAINT fk_decision_resumption_decision
                                                FOREIGN KEY (decision_id)
                                                    REFERENCES decision_requests(id)
                                                    ON DELETE CASCADE,

    -- Java 会话关联
                                            CONSTRAINT fk_decision_resumption_conversation
                                                FOREIGN KEY (conversation_id)
                                                    REFERENCES agent_conversations(id)
                                                    ON DELETE CASCADE,

    -- 最终助手消息关联
                                            CONSTRAINT fk_decision_resumption_message
                                                FOREIGN KEY (final_message_id)
                                                    REFERENCES agent_messages(id)
                                                    ON DELETE CASCADE,

    -- 状态校验
                                            CONSTRAINT chk_decision_resumption_status
                                                CHECK (
                                                    status IN (
                                                               'WAITING_DECISION',
                                                               'PENDING_RESUME',
                                                               'COMPLETED',
                                                               'CANCELLED'
                                                        )
                                                    ),

    -- 恢复完成时必须存在最终回复
                                            CONSTRAINT chk_decision_resumption_completion
                                                CHECK (
                                                    (
                                                        status = 'COMPLETED'
                                                            AND final_message_id IS NOT NULL
                                                        )
                                                        OR
                                                    (
                                                        status <> 'COMPLETED'
                                                            AND final_message_id IS NULL
                                                        )
                                                    ),

                                            INDEX idx_decision_resumption_status_time (
        status,
        updated_at
    )

) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_0900_ai_ci
  COMMENT = '人工审批与 Agent 恢复执行关联';
