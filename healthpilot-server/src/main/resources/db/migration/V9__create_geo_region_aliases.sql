-- V9：创建地理区域名称及搜索别名表

CREATE TABLE geo_region_aliases (

    id BIGINT NOT NULL AUTO_INCREMENT,

    -- 所属地理区域
    region_id BIGINT NOT NULL,

    -- 原始别名
    alias VARCHAR(512) NOT NULL,

    -- 经过规范化处理的搜索名称
    normalized_alias VARCHAR(512)
        COLLATE utf8mb4_bin NOT NULL,

    created_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6),

    PRIMARY KEY (id),

    -- 同一区域不得存在重复的规范化别名
    CONSTRAINT uk_geo_region_alias
        UNIQUE (
            normalized_alias,
            region_id
        ),

    -- 关联地理区域
    CONSTRAINT fk_geo_region_alias_region
        FOREIGN KEY (region_id)
        REFERENCES geo_regions(id)
        ON DELETE CASCADE,

    -- 别名不能为空
    CONSTRAINT chk_geo_region_alias_name
        CHECK (
            CHAR_LENGTH(TRIM(alias)) > 0
            AND
            CHAR_LENGTH(TRIM(normalized_alias)) > 0
        ),

    -- 查询指定区域的全部别名
    INDEX idx_geo_region_alias_region (
        region_id
    )

) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;