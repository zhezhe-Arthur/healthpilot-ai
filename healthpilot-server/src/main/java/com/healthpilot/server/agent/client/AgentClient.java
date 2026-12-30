
package com.healthpilot.server.agent.client;

import com.healthpilot.server.agent.dto.AgentChatRequest;
import com.healthpilot.server.agent.dto.AgentChatResponse;
import com.healthpilot.server.agent.exception.AgentClientException;

import com.healthpilot.server.auth.security.service.ServiceJwtIssuer;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;

import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;
import org.springframework.web.client.ResourceAccessException;

import com.healthpilot.server.auth.security.service.DelegationJwtService;

import java.util.Set;
import com.healthpilot.server.agent.dto.AgentResumeRequest;
import com.healthpilot.server.agent.dto.AgentResumeResponse;
import com.healthpilot.server.agent.dto.AgentResumeAckRequest;


/**
 * Java调用Python Agent的统一客户端。
 */
@Component
public class AgentClient {

    private static final Set<String> VALID_STATUS =
            Set.of("READY", "REVIEW", "REJECT", "WAITING_APPROVAL");

    private final RestClient restClient;

    private final ServiceJwtIssuer serviceJwtIssuer;

    private final DelegationJwtService delegationJwtService;


    public AgentClient(

            @Qualifier("agentRestClient")
            RestClient restClient,

            ServiceJwtIssuer serviceJwtIssuer,

            DelegationJwtService delegationJwtService
    ) {

        this.restClient = restClient;

        this.serviceJwtIssuer = serviceJwtIssuer;

        this.delegationJwtService = delegationJwtService;
    }

    /**
     * 调用Python Agent对话接口。
     */
    public AgentChatResponse chat(
            Long userId,
            String sessionId,
            String message,
            String threadId
    ) {
        return sendChat(userId, sessionId, message, threadId, null);
    }

    public AgentChatResponse chatFirstTurn(Long userId, String sessionId, String message, String reservedThreadId) {
        return sendChat(userId, sessionId, message, null, reservedThreadId);
    }

    private AgentChatResponse sendChat(Long userId, String sessionId, String message,
                                      String threadId, String reservedThreadId) {
        // 1. 基础参数校验
        if (userId == null || userId <= 0) {

            throw new IllegalArgumentException(
                    "用户ID不合法"
            );
        }

        if (sessionId == null
                || !sessionId.matches(
                        "[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-"
                        + "[89ab][0-9a-f]{3}-[0-9a-f]{12}"
                )) {

            throw new IllegalArgumentException(
                    "用户登录会话ID不合法"
            );
        }

        if (message == null
                || message.isBlank()
                || message.length() > 12000) {

            throw new IllegalArgumentException(
                    "消息内容不合法"
            );
        }

        if (threadId != null
                && (threadId.isBlank()
                || threadId.length() > 128)) {

            throw new IllegalArgumentException(
                    "会话ID不合法"
            );
        }

        // 2. 构造请求DTO

        AgentChatRequest request =
                new AgentChatRequest(
                        message,
                        threadId,
                        reservedThreadId
                );

        // 3. 每次请求独立签发绑定登录会话的委托凭证和外层服务JWT
        String delegationToken =
                delegationJwtService.issueForChat(userId, sessionId);

        String token =
                serviceJwtIssuer.issue(userId, delegationToken);

        try {
            // 4. 执行HTTP请求
            AgentChatResponse response =
                    restClient

                            // POST请求
                            .post()

                            // Python接口地址
                            .uri("/api/v1/agent/chat")

                            // Content-Type
                            .contentType(
                                    MediaType.APPLICATION_JSON
                            )

                            // Accept
                            .accept(
                                    MediaType.APPLICATION_JSON
                            )

                            // 设置认证请求头
                            .headers(headers ->
                                    headers.setBearerAuth(
                                            token
                                    )
                            )

                            // 请求体
                            .body(request)

                            // 执行请求并处理响应
                            .retrieve()

                            // 将JSON转换成Java DTO
                            .body(
                                    AgentChatResponse.class
                            );

            // 5. 验证响应基础结构
            if (response == null
                    || response.status() == null
                    || !VALID_STATUS.contains(
                    response.status()
            )
                    || response.thread_id() == null
                    || !response.thread_id().matches(
                    "[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")) {

                throw new AgentClientException(
                        null,
                        "AGENT_INVALID_RESPONSE",
                        "Agent返回了无效响应",
                        null,
                        null
                );
            }

            // 已有会话不允许被远程服务意外替换
            String expectedThreadId = threadId != null ? threadId : reservedThreadId;
            if (expectedThreadId != null
                    && !expectedThreadId.equals(
                    response.thread_id()
            )) {

                throw new AgentClientException(
                        null,
                        "AGENT_THREAD_MISMATCH",
                        "Agent返回了非预期会话",
                        null,
                        null
                );
            }

            return response;
            // 6. Python返回HTTP错误响应

        } catch (RestClientResponseException ex) {

            throw translateHttpException(ex);

            // 7. 网络连接失败或读取超时
        } catch (ResourceAccessException ex) {

            throw new AgentClientException(
                    null,
                    "AGENT_NETWORK_ERROR",
                    "Agent网络通信失败",
                    null,
                    ex
            );

            // 8. 其他HTTP客户端异常

        } catch (RestClientException ex) {

            throw new AgentClientException(
                    null,
                    "AGENT_CLIENT_ERROR",
                    "Agent响应处理失败",
                    null,
                    ex
            );
        }
    }

    /**
     * 将Python HTTP异常转换为Java业务异常。
     */
    private AgentClientException translateHttpException(
            RestClientResponseException ex
    ) {

        int status = ex.getStatusCode().value();

        HttpHeaders headers =
                ex.getResponseHeaders();

        String retryAfter = headers == null
                ? null
                : headers.getFirst(
                HttpHeaders.RETRY_AFTER
        );

        String code = switch (status) {

            case 401 -> "AGENT_AUTH_FAILED";

            case 403 -> "AGENT_ACCESS_DENIED";
            case 409 -> "AGENT_APPROVAL_CONFLICT";

            case 422 -> "AGENT_INVALID_REQUEST";

            case 429 -> "AGENT_RATE_LIMITED";

            case 503 -> "AGENT_UNAVAILABLE";

            default -> "AGENT_HTTP_ERROR";
        };

        return new AgentClientException(
                status,
                code,
                "Agent服务请求失败",
                retryAfter,
                ex
        );
    }

    public AgentResumeResponse resume(
            Long userId,
            String sessionId,
            AgentResumeRequest request
    ) {

        String delegationToken =
                delegationJwtService.issueForChat(
                        userId,
                        sessionId
                );

        String token = serviceJwtIssuer.issue(
                userId,
                delegationToken
        );

        try {

            AgentResumeResponse response = restClient
                    .post()
                    .uri("/api/v1/agent/resume")
                    .contentType(MediaType.APPLICATION_JSON)
                    .accept(MediaType.APPLICATION_JSON)
                    .headers(headers ->
                            headers.setBearerAuth(token))
                    .body(request)
                    .retrieve()
                    .body(AgentResumeResponse.class);

            if (response == null) {
                throw new AgentClientException(
                        null,
                        "AGENT_INVALID_RESPONSE",
                        "Agent恢复响应为空",
                        null,
                        null
                );
            }

            return response;

        } catch (RestClientResponseException ex) {

            throw translateHttpException(ex);

        } catch (ResourceAccessException ex) {

            throw new AgentClientException(
                    null, "AGENT_NETWORK_ERROR", "Agent网络通信失败", null, ex
            );

        } catch (RestClientException ex) {

            throw new AgentClientException(
                    null,
                    "AGENT_RESUME_ERROR",
                    "Agent审批恢复失败",
                    null,
                    ex
            );
        }
    }

    public void acknowledgeResume(
            Long userId,
            String sessionId,
            AgentResumeAckRequest request
    ) {

        String delegationToken =
                delegationJwtService.issueForChat(
                        userId,
                        sessionId
                );

        String token = serviceJwtIssuer.issue(
                userId,
                delegationToken
        );

        try {

            restClient
                    .post()
                    .uri("/api/v1/agent/resume/ack")
                    .contentType(MediaType.APPLICATION_JSON)
                    .headers(headers ->
                            headers.setBearerAuth(token))
                    .body(request)
                    .retrieve()
                    .toBodilessEntity();

        } catch (RestClientResponseException ex) {

            throw translateHttpException(ex);

        } catch (RestClientException ex) {

            throw new AgentClientException(
                    null,
                    "AGENT_RESUME_ACK_ERROR",
                    "Agent恢复确认失败",
                    null,
                    ex
            );
        }
    }
}
