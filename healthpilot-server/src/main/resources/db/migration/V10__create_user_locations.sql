-- V10：创建用户常住区域表

CREATE TABLE user_locations (

    -- 一个用户只保存一个当前常住区域
    user_id BIGINT NOT NULL,

    -- 用户选择的城市或区县
    region_id BIGINT NOT NULL,

    -- 用户确认所在地的时间
    confirmed_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6),

    -- 乐观锁版本号
    version BIGINT NOT NULL DEFAULT 0,

    created_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6),

    updated_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),

    PRIMARY KEY (user_id),

    -- 用户归属约束
    CONSTRAINT fk_user_location_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE CASCADE,

    -- 地理区域关联
    CONSTRAINT fk_user_location_region
        FOREIGN KEY (region_id)
        REFERENCES geo_regions(id)
        ON DELETE RESTRICT,

    -- 乐观锁版本合法性
    CONSTRAINT chk_user_location_version
        CHECK (version >= 0),

    -- 根据区域查询用户
    INDEX idx_user_location_region (
        region_id
    )

) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;