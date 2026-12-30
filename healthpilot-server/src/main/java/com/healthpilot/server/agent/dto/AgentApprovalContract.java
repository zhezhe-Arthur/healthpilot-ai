package com.healthpilot.server.agent.dto;

import java.time.LocalDateTime;
import java.util.regex.Pattern;

/**
 * Agent人工审批跨服务协议校验。
 */
final class AgentApprovalContract {

    private static final Pattern UUID4_PATTERN =
            Pattern.compile(
                    "^[0-9a-f]{8}-[0-9a-f]{4}-"
                            + "4[0-9a-f]{3}-[89ab][0-9a-f]{3}-"
                            + "[0-9a-f]{12}$"
            );

    private static final Pattern ID_PATTERN =
            Pattern.compile("^[1-9][0-9]{0,18}$");

    private static final Pattern UTC_PATTERN =
            Pattern.compile(
                    "^\\d{4}-\\d{2}-\\d{2}"
                            + "T\\d{2}:\\d{2}:\\d{2}"
                            + "(?:\\.\\d{1,6})?Z$"
            );

    private AgentApprovalContract() {
    }

    // 1. UUID4校验
    static void requireUuid4(String value) {

        if (
                value == null
                        || !UUID4_PATTERN.matcher(value).matches()
        ) {

            throw new IllegalArgumentException(
                    "UUID4标识不合法"
            );
        }
    }

    // 2. 数据库ID校验
    static void requireDatabaseId(String value) {

        if (
                value == null
                        || !ID_PATTERN.matcher(value).matches()
        ) {

            throw new IllegalArgumentException(
                    "数据库ID不合法"
            );
        }

        try {

            Long.parseLong(value);

        } catch (NumberFormatException exception) {

            throw new IllegalArgumentException(
                    "数据库ID超出范围"
            );
        }
    }

    // 3. 版本校验
    static void requireVersion(Long value) {

        if (value == null || value < 0) {

            throw new IllegalArgumentException(
                    "业务版本不合法"
            );
        }
    }

    // 4. UTC时间校验
    static void requireResolvedAt(String value) {

        if (
                value == null
                        || !UTC_PATTERN.matcher(value).matches()
        ) {

            throw new IllegalArgumentException(
                    "审批完成时间不合法"
            );
        }

        LocalDateTime parsed = LocalDateTime.parse(
                value.substring(0, value.length() - 1)
        );

        if (parsed.getYear() < 1) {

            throw new IllegalArgumentException(
                    "审批完成时间不合法"
            );
        }
    }

    // 5. 恢复请求身份参数校验
    static void requireResumeIdentity(
            String threadId,
            String proposalId,
            String decisionId,
            Long decisionVersion
    ) {

        requireUuid4(threadId);

        requireUuid4(proposalId);

        requireDatabaseId(decisionId);

        requireVersion(decisionVersion);
    }
}