package com.healthpilot.server.agent.repository;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.annotation.Propagation;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.UUID;

/** Maps an unfinished first turn to the service-owned thread before sending any HTTP request. */
@Repository
public class AgentFirstTurnRepository {
    private final JdbcTemplate jdbc;

    public AgentFirstTurnRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public String reserve(long userId, String message) {
        byte[] digest = digest(message);
        jdbc.update("""
                INSERT INTO agent_first_turn_reservations (user_id, message_digest, thread_id)
                VALUES (?, ?, ?)
                ON DUPLICATE KEY UPDATE thread_id = agent_first_turn_reservations.thread_id
                """, userId, digest, UUID.randomUUID().toString());
        return jdbc.queryForObject("""
                SELECT thread_id FROM agent_first_turn_reservations WHERE user_id = ? AND message_digest = ?
                """, String.class, userId, digest);
    }

    public void complete(long userId, String threadId) {
        jdbc.update("DELETE FROM agent_first_turn_reservations WHERE user_id = ? AND thread_id = ?",
                userId, threadId);
    }

    private static byte[] digest(String message) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(message.getBytes(StandardCharsets.UTF_8));
        } catch (NoSuchAlgorithmException exception) {
            throw new IllegalStateException("SHA-256 unavailable", exception);
        }
    }
}
