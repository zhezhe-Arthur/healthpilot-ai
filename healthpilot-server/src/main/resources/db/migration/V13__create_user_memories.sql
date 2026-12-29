-- V13：创建用户长期记忆表

CREATE TABLE user_memories (

    -- 1. 记忆主键
                               id BIGINT NOT NULL AUTO_INCREMENT,

    -- 2. 所属用户
                               user_id BIGINT NOT NULL,

    -- 3. 记忆分类
                               category VARCHAR(32) NOT NULL,

    -- 4. 记忆唯一业务标识
                               memory_key VARCHAR(128)
                                      CHARACTER SET ascii
                                   COLLATE ascii_bin
                                   NOT NULL,

    -- 5. 用户已确认的记忆内容
                               content VARCHAR(1000) NOT NULL,

    -- 6. 信息来源
                               source VARCHAR(32) NOT NULL,

    -- 7. 信息实际发生或观察日期
                               observed_date DATE NULL,

    -- 8. 当前记忆状态
                               status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',

    -- 9. 用户确认时间
                               confirmed_at DATETIME(6) NOT NULL,

    -- 10. 乐观锁版本
                               version BIGINT NOT NULL DEFAULT 0,

    -- 11. 创建时间
                               created_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6),

    -- 12. 更新时间
                               updated_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),

                               PRIMARY KEY (id),

    -- 用户归属约束
                               CONSTRAINT fk_user_memory_user
                                   FOREIGN KEY (user_id)
                                       REFERENCES users(id)
                                       ON DELETE CASCADE,

    -- 防止同一用户产生重复记忆
                               CONSTRAINT uk_user_memory_key
                                   UNIQUE (user_id, memory_key),

    -- 记忆分类合法性
                               CONSTRAINT chk_user_memory_category
                                   CHECK (
                                       category IN (
                                                    'LIFESTYLE',
                                                    'PREFERENCE',
                                                    'HEALTH_CONSTRAINT',
                                                    'SCHEDULE',
                                                    'OTHER'
                                           )
                                       ),

    -- 信息来源合法性
                               CONSTRAINT chk_user_memory_source
                                   CHECK (
                                       source IN (
                                                  'USER_STATEMENT',
                                                  'MEDICAL_DOCUMENT',
                                                  'WEEKLY_FEEDBACK',
                                                  'AI_INFERENCE'
                                           )
                                       ),

    -- 记忆状态合法性
                               CONSTRAINT chk_user_memory_status
                                   CHECK (
                                       status IN ('ACTIVE', 'INACTIVE')
                                       ),

    -- 记忆标识不能为空
                               CONSTRAINT chk_user_memory_key
                                   CHECK (CHAR_LENGTH(TRIM(memory_key)) > 0),

    -- 记忆内容不能为空
                               CONSTRAINT chk_user_memory_content
                                   CHECK (CHAR_LENGTH(TRIM(content)) > 0),

    -- 乐观锁版本合法性
                               CONSTRAINT chk_user_memory_version
                                   CHECK (version >= 0),

    -- 按用户、状态、分类查询长期记忆
                               INDEX idx_user_memory_lookup (
        user_id,
        status,
        category,
        updated_at,
        id
    )

) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;