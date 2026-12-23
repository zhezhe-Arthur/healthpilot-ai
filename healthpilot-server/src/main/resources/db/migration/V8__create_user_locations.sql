CREATE TABLE user_locations (

                                user_id BIGINT NOT NULL,

                                country_code VARCHAR(2) NOT NULL,

                                province VARCHAR(100) NULL,

                                city VARCHAR(100) NOT NULL,

                                district VARCHAR(100) NULL,

                                confirmed_at DATETIME(6) NOT NULL,

                                version BIGINT NOT NULL DEFAULT 0,

                                created_at DATETIME(6)
        NOT NULL DEFAULT CURRENT_TIMESTAMP(6),

                                updated_at DATETIME(6)
        NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),

                                PRIMARY KEY (user_id),

                                CONSTRAINT fk_user_location_user
                                    FOREIGN KEY (user_id)
                                        REFERENCES users(id)
                                        ON DELETE CASCADE,

                                CONSTRAINT chk_user_location_version
                                    CHECK (version >= 0)

) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;