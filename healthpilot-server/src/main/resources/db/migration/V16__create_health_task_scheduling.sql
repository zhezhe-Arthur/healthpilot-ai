-- V16：健康任务调度与通知管理


-- ============================================
-- 1. 用户健康提醒设置
-- ============================================

CREATE TABLE health_reminder_settings (

                                          user_id BIGINT NOT NULL,

    -- 是否启用健康提醒
                                          enabled BOOLEAN NOT NULL DEFAULT TRUE,

    -- 用户自定义 IANA 时区
    -- NULL 表示使用已确认所在地的时区
                                          timezone_id VARCHAR(128) NULL,

    -- 各类别提醒时间
    -- NULL 表示关闭对应类别提醒
                                          body_time TIME NULL DEFAULT '18:00:00',

                                          mental_time TIME NULL DEFAULT '12:30:00',

                                          diet_time TIME NULL DEFAULT '12:00:00',

                                          sleep_time TIME NULL DEFAULT '22:00:00',

                                          goal_time TIME NULL DEFAULT '09:00:00',

    -- 乐观锁
                                          version BIGINT NOT NULL DEFAULT 0,

                                          created_at DATETIME(6) NOT NULL,

                                          updated_at DATETIME(6) NOT NULL,

                                          PRIMARY KEY (user_id),

                                          CONSTRAINT fk_reminder_settings_user
                                              FOREIGN KEY (user_id)
                                                  REFERENCES users(id)
                                                  ON DELETE CASCADE,

                                          CONSTRAINT chk_reminder_settings_version
                                              CHECK (version >= 0),

                                          CONSTRAINT chk_reminder_settings_enabled
                                              CHECK (enabled IN (0, 1))

) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


-- ============================================
-- 2. 健康任务调度表
-- ============================================

CREATE TABLE health_task_schedules (

                                       id BIGINT NOT NULL AUTO_INCREMENT,

    -- 对应已经确认的计划任务
                                       plan_item_id BIGINT NOT NULL,

    -- 用户当地执行日期
                                       scheduled_date DATE NOT NULL,

    -- 用户当地提醒时间
                                       scheduled_time TIME NULL,

    -- 本次调度计算使用的时区
                                       timezone_id VARCHAR(128) NULL,

    -- 实际执行时间，统一使用 UTC
                                       scheduled_at_utc DATETIME(6) NULL,

    -- 提醒失效时间
                                       expires_at_utc DATETIME(6) NULL,

    -- 调度状态
                                       status VARCHAR(32) NOT NULL,

    -- 下一次允许执行的时间
                                       next_attempt_at_utc DATETIME(6) NULL,

    -- 已领取执行次数
                                       attempt_count INT NOT NULL DEFAULT 0,

    -- 当前执行者的任务租约标识
                                       claim_token CHAR(36) NULL,

    -- 租约过期时间
                                       lease_expires_at_utc DATETIME(6) NULL,

    -- 最近一次失败的标准错误编码
                                       last_error_code VARCHAR(64) NULL,

                                       created_at DATETIME(6) NOT NULL,

                                       updated_at DATETIME(6) NOT NULL,

                                       PRIMARY KEY (id),

    -- 同一计划任务在同一天只能生成一条调度记录
                                       CONSTRAINT uk_health_task_schedule_item_date
                                           UNIQUE (plan_item_id, scheduled_date),

                                       CONSTRAINT fk_health_task_schedule_item
                                           FOREIGN KEY (plan_item_id)
                                               REFERENCES health_plan_items(id)
                                               ON DELETE CASCADE,

                                       CONSTRAINT chk_health_task_schedule_status
                                           CHECK (
                                               status IN (
                                                          'WAITING_CONFIGURATION',
                                                          'DISABLED',
                                                          'PENDING',
                                                          'PROCESSING',
                                                          'NOTIFIED',
                                                          'EXPIRED',
                                                          'CANCELLED',
                                                          'FAILED'
                                                   )
                                               ),

                                       CONSTRAINT chk_health_task_attempt_count
                                           CHECK (attempt_count >= 0),

    -- 正常领取的任务必须有执行时间和时区
                                       CONSTRAINT chk_health_task_execution_time
                                           CHECK (
                                               status NOT IN ('PENDING', 'PROCESSING')
                                                   OR (
                                                   scheduled_at_utc IS NOT NULL
                                                       AND expires_at_utc IS NOT NULL
                                                       AND timezone_id IS NOT NULL
                                                       AND scheduled_time IS NOT NULL
                                                   )
                                               ),

                                       CONSTRAINT chk_health_task_expiration
                                           CHECK (
                                               (
                                                   scheduled_at_utc IS NULL
                                                       AND expires_at_utc IS NULL
                                                   )
                                                   OR (
                                                   scheduled_at_utc IS NOT NULL
                                                       AND expires_at_utc IS NOT NULL
                                                       AND expires_at_utc > scheduled_at_utc
                                                   )
                                               ),

    -- 只有正在执行的任务可以持有租约
                                       CONSTRAINT chk_health_task_lease
                                           CHECK (
                                               (
                                                   status = 'PROCESSING'
                                                       AND claim_token IS NOT NULL
                                                       AND lease_expires_at_utc IS NOT NULL
                                                   )
                                                   OR (
                                                   status <> 'PROCESSING'
                                                       AND claim_token IS NULL
                                                       AND lease_expires_at_utc IS NULL
                                                   )
                                               ),

    -- 调度器扫描待执行任务
                                       INDEX idx_health_task_pending (
        status,
        next_attempt_at_utc,
        id
    ),

    -- 扫描异常退出后租约过期的任务
                                       INDEX idx_health_task_lease (
        status,
        lease_expires_at_utc,
        id
    ),

                                       INDEX idx_health_task_expiration (
        status,
        expires_at_utc
    )

) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


-- ============================================
-- 3. 健康提醒通知表
-- ============================================

CREATE TABLE health_notifications (

                                      id BIGINT NOT NULL AUTO_INCREMENT,

    -- 对应调度任务
                                      schedule_id BIGINT NOT NULL,

    -- 普通提醒 / 环境风险提醒 / 环境数据不可用
                                      notification_type VARCHAR(32) NOT NULL,

                                      title VARCHAR(150) NOT NULL,

                                      content VARCHAR(1000) NOT NULL,

    -- NULL 表示未读
                                      read_at DATETIME(6) NULL,

                                      created_at DATETIME(6) NOT NULL,

                                      PRIMARY KEY (id),

    -- 一个调度任务只能生成一条通知
                                      CONSTRAINT uk_health_notification_schedule
                                          UNIQUE (schedule_id),

                                      CONSTRAINT fk_health_notification_schedule
                                          FOREIGN KEY (schedule_id)
                                              REFERENCES health_task_schedules(id)
                                              ON DELETE CASCADE,

                                      CONSTRAINT chk_health_notification_type
                                          CHECK (
                                              notification_type IN (
                                                                    'TASK_REMINDER',
                                                                    'ENVIRONMENT_CAUTION',
                                                                    'ENVIRONMENT_UNAVAILABLE'
                                                  )
                                              ),

                                      INDEX idx_health_notification_read (
        read_at,
        created_at
    )

) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;