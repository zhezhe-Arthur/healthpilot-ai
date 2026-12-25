-- V12：创建人工决策申请表
-- HITL（Human-in-the-Loop）

CREATE TABLE decision_requests (

    -- 1. 决策申请主键
                                   id BIGINT NOT NULL AUTO_INCREMENT,

    -- 2. 所属用户
                                   user_id BIGINT NOT NULL,

    -- 3. 来源助手消息
                                   source_message_id BIGINT NOT NULL,

    -- 同一条助手消息中的候选编号
                                   candidate_index INT NOT NULL DEFAULT 0,

    -- 4. 决策业务类型
                                   decision_type VARCHAR(32) NOT NULL,

    -- 5. 决策状态
                                   status VARCHAR(20) NOT NULL DEFAULT 'PENDING',

    -- 6. 待修改的业务记录ID
                                   target_id BIGINT NULL,

    -- 7. 生成申请时的业务记录版本
                                   target_version BIGINT NULL,

    -- 8. 决策标题
                                   title VARCHAR(200) NOT NULL,

    -- 9. 决策原因
                                   reason VARCHAR(1000) NULL,

    -- 10. 待确认的结构化业务数据
                                   payload JSON NOT NULL,

    -- 11. 业务执行结果
                                   result_reference JSON NULL,

    -- 12. 申请过期时间
                                   expires_at DATETIME(6) NOT NULL,

    -- 13. 决策结束时间
                                   resolved_at DATETIME(6) NULL,

    -- 14. 决策申请自身的乐观锁版本
                                   version BIGINT NOT NULL DEFAULT 0,

    -- 15. 创建及更新时间
                                   created_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6),

                                   updated_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),

                                   PRIMARY KEY (id),

    -- 用户归属约束
                                   CONSTRAINT fk_decision_request_user
                                       FOREIGN KEY (user_id)
                                           REFERENCES users(id)
                                           ON DELETE CASCADE,

    -- 来源消息关联
                                   CONSTRAINT fk_decision_request_message
                                       FOREIGN KEY (source_message_id)
                                           REFERENCES agent_messages(id)
                                           ON DELETE CASCADE,

    -- 防止重复创建同一候选申请
                                   CONSTRAINT uk_decision_request_source
                                       UNIQUE (
                                               user_id,
                                               source_message_id,
                                               candidate_index
                                           ),

    -- 决策类型约束
                                   CONSTRAINT chk_decision_request_type
                                       CHECK (
                                           decision_type IN (
                                                             'PLAN_CREATE',
                                                             'PLAN_UPDATE',
                                                             'MEMORY_CHANGE',
                                                             'PROFILE_UPDATE'
                                               )
                                           ),

    -- 决策状态约束
                                   CONSTRAINT chk_decision_request_status
                                       CHECK (
                                           status IN (
                                                      'PENDING',
                                                      'APPROVED',
                                                      'REJECTED',
                                                      'EXPIRED',
                                                      'STALE'
                                               )
                                           ),

    -- 业务目标ID与版本必须同时存在
                                   CONSTRAINT chk_decision_request_target
                                       CHECK (
                                           (
                                               target_id IS NULL
                                                   AND target_version IS NULL
                                               )
                                               OR
                                           (
                                               target_id IS NOT NULL
                                                   AND target_id > 0
                                                   AND target_version IS NOT NULL
                                                   AND target_version >= 0
                                               )
                                           ),

    -- 决策状态与结束时间一致
                                   CONSTRAINT chk_decision_request_resolved
                                       CHECK (
                                           (
                                               status = 'PENDING'
                                                   AND resolved_at IS NULL
                                               )
                                               OR
                                           (
                                               status <> 'PENDING'
                                                   AND resolved_at IS NOT NULL
                                               )
                                           ),

    -- 只有成功执行才能保存执行结果
                                   CONSTRAINT chk_decision_request_result
                                       CHECK (
                                           (
                                               status = 'APPROVED'
                                                   AND result_reference IS NOT NULL
                                               )
                                               OR
                                           (
                                               status <> 'APPROVED'
                                                   AND result_reference IS NULL
                                               )
                                           ),

                                   CONSTRAINT chk_decision_request_version
                                       CHECK (version >= 0),

                                   CONSTRAINT chk_decision_request_candidate
                                       CHECK (candidate_index >= 0),

                                   CONSTRAINT chk_decision_request_expiration
                                       CHECK (expires_at > created_at),

    -- 查询用户待确认申请及历史记录
                                   INDEX idx_decision_request_user_status (
        user_id,
        status,
        created_at,
        id
    ),

    -- 查找即将过期的申请
                                   INDEX idx_decision_request_expiration (
        status,
        expires_at
    ),

    -- 查询指定业务记录的关联决策
                                   INDEX idx_decision_request_target (
        user_id,
        decision_type,
        target_id
    )

) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;