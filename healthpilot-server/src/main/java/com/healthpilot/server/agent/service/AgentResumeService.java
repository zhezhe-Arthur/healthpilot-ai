package com.healthpilot.server.agent.service;

import com.healthpilot.server.agent.client.AgentClient;
import com.healthpilot.server.agent.dto.AgentResumeAckRequest;
import com.healthpilot.server.agent.dto.AgentResumeResponse;
import com.healthpilot.server.agent.dto.MessageResponse;
import com.healthpilot.server.agent.exception.AgentClientException;
import com.healthpilot.server.agent.repository.AgentMessageRepository;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.util.Optional;

@Service
public class AgentResumeService {

    private static final Logger logger =
            LoggerFactory.getLogger(
                    AgentResumeService.class
            );

    private final AgentClient agentClient;

    private final AgentResumeTransactionService
            transactionService;

    private final AgentMessageRepository
            messageRepository;

    public AgentResumeService(
            AgentClient agentClient,
            AgentResumeTransactionService transactionService,
            AgentMessageRepository messageRepository
    ) {

        this.agentClient = agentClient;
        this.transactionService = transactionService;
        this.messageRepository = messageRepository;
    }

    @Transactional(propagation = Propagation.NEVER)
    public Optional<MessageResponse> resumeIfPending(
            Long userId,
            String sessionId,
            Long decisionId
    ) {

        // 1. 读取已经提交的审批结果
        var prepared = transactionService.prepare(
                userId,
                decisionId
        );

        if (prepared.isEmpty()) {
            return Optional.empty();
        }

        var work = prepared.get();

        var request = work.request();

        MessageResponse finalMessage;

        // 2. 已经完成，只需要重新尝试 ACK
        if (work.finalMessageId() != null) {

            finalMessage = readFinalMessage(work.finalMessageId());

        } else {

            // 3. 调用 Python 恢复 Agent
            finalMessage = restore(userId, sessionId, decisionId, work);
        }

        // 5. 数据库事务已经提交后再发送 ACK
        var ack = new AgentResumeAckRequest(
                request.threadId(),
                request.proposalId(),
                request.decisionId(),
                request.decisionVersion()
        );

        try {

            agentClient.acknowledgeResume(
                    userId,
                    sessionId,
                    ack
            );

        } catch (RuntimeException ex) {

            // 不撤销已经完成的业务事务
            // 后续允许重新发送 ACK
            logger.warn(
                    "Agent恢复ACK暂未完成：{}",
                    ex.getClass().getSimpleName()
            );
        }

        return Optional.of(finalMessage);
    }

    private MessageResponse restore(Long userId, String sessionId, Long decisionId,
                                    AgentResumeTransactionService.ResumeWork work) {
        AgentResumeResponse response;
        try {
            response = agentClient.resume(userId, sessionId, work.request());
        } catch (AgentClientException exception) {
            // 并发恢复可能已经保存最终消息并 ACK，Python 此时已清理记录。
            var completed = transactionService.prepare(userId, decisionId)
                    .map(AgentResumeTransactionService.ResumeWork::finalMessageId);
            if (completed.isPresent()) {
                return readFinalMessage(completed.get());
            }
            throw exception;
        }
        return transactionService.complete(userId, decisionId, work, response);
    }

    private MessageResponse readFinalMessage(Long messageId) {
        return MessageResponse.from(messageRepository.findById(messageId).orElseThrow());
    }
}
