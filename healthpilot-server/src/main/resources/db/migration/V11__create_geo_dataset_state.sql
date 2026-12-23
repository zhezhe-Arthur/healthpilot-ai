CREATE TABLE geo_dataset_state (

                                   id TINYINT NOT NULL,

                                   dataset_version VARCHAR(64) NULL,

                                   dataset_sha256 CHAR(64)
                                          CHARACTER SET ascii
                                       COLLATE ascii_bin NULL,

                                   region_count BIGINT NOT NULL DEFAULT 0,

                                   alias_count BIGINT NOT NULL DEFAULT 0,

                                   imported_at DATETIME(6) NULL,

                                   PRIMARY KEY (id),

                                   CONSTRAINT chk_geo_dataset_state_id
                                       CHECK (id = 1),

                                   CONSTRAINT chk_geo_dataset_state_counts
                                       CHECK (
                                           region_count >= 0
                                               AND alias_count >= 0
                                           ),

                                   CONSTRAINT chk_geo_dataset_state_version
                                       CHECK (
                                           (
                                               dataset_version IS NULL
                                                   AND dataset_sha256 IS NULL
                                                   AND imported_at IS NULL
                                               )
                                               OR
                                           (
                                               dataset_version IS NOT NULL
                                                   AND dataset_sha256 IS NOT NULL
                                                   AND imported_at IS NOT NULL
                                               )
                                           )

) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_0900_ai_ci;


INSERT INTO geo_dataset_state (
    id,
    region_count,
    alias_count
)
VALUES (1, 0, 0);