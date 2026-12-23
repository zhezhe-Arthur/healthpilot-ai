-- V8：创建全球地理基础区域表

CREATE TABLE geo_regions (

    id BIGINT NOT NULL AUTO_INCREMENT,

    -- 全局稳定区域编码
    region_key VARCHAR(128)
        COLLATE utf8mb4_bin NOT NULL,

    -- 父级行政区域
    parent_id BIGINT NULL,

    -- COUNTRY / PROVINCE / CITY / DISTRICT
    level VARCHAR(16) NOT NULL,

    -- 国家及地区编码
    country_code CHAR(2) NOT NULL,

    -- 原始数据源行政区划编码
    admin1_code VARCHAR(64) NULL,
    admin2_code VARCHAR(64) NULL,
    admin3_code VARCHAR(64) NULL,

    -- 官方行政区划代码
    administrative_code VARCHAR(64) NULL,

    -- 实际行政区域类型
    administrative_type VARCHAR(64) NULL,

    -- 数据来源及原始标识
    source VARCHAR(32) NOT NULL,
    source_id VARCHAR(128) NULL,

    -- 多语言名称
    name VARCHAR(512) NOT NULL,
    name_zh VARCHAR(512) NULL,
    name_en VARCHAR(512) NULL,

    -- WGS84 区域代表点坐标
    latitude DOUBLE NULL,
    longitude DOUBLE NULL,

    -- IANA 标准时区
    timezone VARCHAR(128) NULL,

    -- 人口参考信息
    population BIGINT NULL,

    -- GeoNames 地理要素类型
    feature_code VARCHAR(32) NULL,

    -- 是否允许作为用户所在地
    selectable BOOLEAN NOT NULL DEFAULT FALSE,

    -- 是否启用
    enabled BOOLEAN NOT NULL DEFAULT TRUE,

    -- 地理数据资源版本
    dataset_version VARCHAR(64) NOT NULL,

    created_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6),

    updated_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),

    PRIMARY KEY (id),

    -- 区域业务编码全局唯一
    CONSTRAINT uk_geo_region_key
        UNIQUE (region_key),

    -- 父级区域自关联
    CONSTRAINT fk_geo_region_parent
        FOREIGN KEY (parent_id)
        REFERENCES geo_regions(id)
        ON DELETE RESTRICT,

    -- 区域层级约束
    CONSTRAINT chk_geo_region_level
        CHECK (
            level IN (
                'COUNTRY',
                'PROVINCE',
                'CITY',
                'DISTRICT'
            )
        ),

    -- 经纬度必须同时存在或同时为空
    CONSTRAINT chk_geo_region_coordinates
        CHECK (
            (
                latitude IS NULL
                AND longitude IS NULL
            )
            OR
            (
                latitude IS NOT NULL
                AND longitude IS NOT NULL
                AND latitude BETWEEN -90 AND 90
                AND longitude BETWEEN -180 AND 180
            )
        ),

    -- 人口数据不能为负数
    CONSTRAINT chk_geo_region_population
        CHECK (
            population IS NULL
            OR population >= 0
        ),

    -- 布尔字段合法性
    CONSTRAINT chk_geo_region_flags
        CHECK (
            enabled IN (0, 1)
            AND selectable IN (0, 1)
        ),

    -- 可选择区域必须具备环境查询条件
    CONSTRAINT chk_geo_region_selectable
        CHECK (
            selectable = FALSE
            OR (
                enabled = TRUE
                AND level IN ('CITY', 'DISTRICT')
                AND latitude IS NOT NULL
                AND longitude IS NOT NULL
                AND timezone IS NOT NULL
                AND CHAR_LENGTH(TRIM(timezone)) > 0
            )
        ),

    -- 查询某个区域的下级区域
    INDEX idx_geo_region_parent (
        parent_id,
        enabled,
        level
    ),

    -- 按国家及层级检索
    INDEX idx_geo_region_country_level (
        country_code,
        level,
        enabled
    ),

    -- 官方行政区划代码查询
    INDEX idx_geo_region_admin_code (
        country_code,
        administrative_code
    ),

    -- 原始数据来源查询
    INDEX idx_geo_region_source (
        source,
        source_id
    )

) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;