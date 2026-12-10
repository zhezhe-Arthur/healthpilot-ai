
package com.healthpilot.server.agent.exception;

/**
 * Python Agent远程调用异常。
 */
public class AgentClientException
        extends RuntimeException {

    // Python服务返回的HTTP状态码
    // 没有收到HTTP响应时为null
    private final Integer upstreamStatus;

    // 本地统一错误编码
    private final String code;

    // 上游建议的重试等待时间
    private final String retryAfter;

    public AgentClientException(
            Integer upstreamStatus,
            String code,
            String message,
            String retryAfter,
            Throwable cause
    ) {

        super(message, cause);

        this.upstreamStatus = upstreamStatus;

        this.code = code;

        this.retryAfter = retryAfter;
    }

    public Integer getUpstreamStatus() {

        return upstreamStatus;
    }

    public String getCode() {

        return code;
    }

    public String getRetryAfter() {

        return retryAfter;
    }
}
