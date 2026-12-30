package com.healthpilot.server.agent.dto;

/**
 * Java确认Agent恢复结果已经持久化。
 */
public record AgentResumeAckRequest(

        String threadId,

        String proposalId,

        String decisionId,

        Long decisionVersion

) {

    public AgentResumeAckRequest {

        AgentApprovalContract.requireResumeIdentity(

                threadId,

                proposalId,

                decisionId,

                decisionVersion
        );
    }
}