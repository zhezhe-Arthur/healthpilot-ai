CREATE TABLE agent_first_turn_reservations (
    user_id BIGINT NOT NULL,
    message_digest BINARY(32) NOT NULL,
    thread_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (user_id, message_digest),
    UNIQUE KEY uk_agent_first_turn_thread (thread_id),
    CONSTRAINT fk_agent_first_turn_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
