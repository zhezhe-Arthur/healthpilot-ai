package com.healthpilot.server.agent.repository;

import com.healthpilot.server.agent.enums.AgentResumptionStatus;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.util.Optional;

/**
 * Agent 人工审批恢复任务数据访问层。
 */
@Repository
public class AgentDecisionResumptionRepository {

    private final JdbcTemplate jdbcTemplate;

    public AgentDecisionResumptionRepository(
            JdbcTemplate jdbcTemplate
    ) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /**
     * 1. 恢复任务记录。
     */
    public record ResumptionRecord(

            Long decisionId,

            String proposalId,

            Long conversationId,

            AgentResumptionStatus status,

            Long finalMessageId

    ) {
    }

    /**
     * 2. 创建恢复任务关联。
     */
    public void insert(
            Long decisionId,
            String proposalId,
            Long conversationId,
            AgentResumptionStatus status
    ) {

        jdbcTemplate.update(
                """
                INSERT INTO agent_decision_resumptions (
                    decision_id,
                    proposal_id,
                    conversation_id,
                    status,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))
                """,

                decisionId,
                proposalId,
                conversationId,
                status.name()
        );
    }

    /**
     * 3. 根据 Python 审批申请 ID 查询。
     */
    public Optional<ResumptionRecord> findByProposalId(
            String proposalId
    ) {

        return jdbcTemplate.query(
                """
                SELECT decision_id,
                       proposal_id,
                       conversation_id,
                       status,
                       final_message_id
                FROM agent_decision_resumptions
                WHERE proposal_id = ?
                """,
                this::mapRow,
                proposalId
        ).stream().findFirst();
    }

    /**
     * 4. 根据 Java 决策 ID 查询。
     */
    public Optional<ResumptionRecord> findByDecisionId(
            Long decisionId
    ) {

        return jdbcTemplate.query(
                """
                SELECT decision_id,
                       proposal_id,
                       conversation_id,
                       status,
                       final_message_id
                FROM agent_decision_resumptions
                WHERE decision_id = ?
                """,
                this::mapRow,
                decisionId
        ).stream().findFirst();
    }

    /**
     * 5. 加锁查询恢复任务。
     */
    public Optional<ResumptionRecord> findByDecisionIdForUpdate(
            Long decisionId
    ) {

        return jdbcTemplate.query(
                """
                SELECT decision_id,
                       proposal_id,
                       conversation_id,
                       status,
                       final_message_id
                FROM agent_decision_resumptions
                WHERE decision_id = ?
                FOR UPDATE
                """,
                this::mapRow,
                decisionId
        ).stream().findFirst();
    }

    /**
     * 6. 检查会话是否存在未完成审批。
     */
    public boolean existsActiveByConversationId(
            Long conversationId
    ) {

        Integer count = jdbcTemplate.queryForObject(
                """
                SELECT COUNT(*)
                FROM agent_decision_resumptions
                WHERE conversation_id = ?
                  AND status IN (
                      'WAITING_DECISION',
                      'PENDING_RESUME'
                  )
                """,
                Integer.class,
                conversationId
        );

        return count != null && count > 0;
    }

    /**
     * 7. 将审批任务转换为待恢复状态。
     */
    public void markPendingResume(
            Long decisionId
    ) {

        int affected = jdbcTemplate.update(
                """
                UPDATE agent_decision_resumptions
                SET status = 'PENDING_RESUME',
                    updated_at = UTC_TIMESTAMP(6)
                WHERE decision_id = ?
                  AND status = 'WAITING_DECISION'
                """,
                decisionId
        );

        if (affected != 1) {
            throw new IllegalStateException(
                    "审批恢复任务状态不一致"
            );
        }
    }

    /**
     * 8. 数据库记录映射。
     */
    private ResumptionRecord mapRow(
            java.sql.ResultSet rs,
            int rowNum
    ) throws java.sql.SQLException {

        return new ResumptionRecord(

                rs.getLong("decision_id"),

                rs.getString("proposal_id"),

                rs.getLong("conversation_id"),

                AgentResumptionStatus.valueOf(
                        rs.getString("status")
                ),

                rs.getObject(
                        "final_message_id",
                        Long.class
                )
        );
    }

    public void markCompleted(
            Long decisionId,
            Long finalMessageId
    ) {

        int affected = jdbcTemplate.update(
                """
                UPDATE agent_decision_resumptions
                SET status = 'COMPLETED',
                    final_message_id = ?,
                    updated_at = UTC_TIMESTAMP(6)
                WHERE decision_id = ?
                  AND status = 'PENDING_RESUME'
                """,
                finalMessageId,
                decisionId
        );

        if (affected != 1) {
            throw new IllegalStateException(
                    "审批恢复完成状态更新失败"
            );
        }
    }
}