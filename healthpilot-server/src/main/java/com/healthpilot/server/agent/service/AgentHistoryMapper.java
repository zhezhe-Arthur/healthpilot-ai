package com.healthpilot.server.agent.service;

import com.healthpilot.server.agent.dto.ChatResponse;
import com.healthpilot.server.healthplan.dto.SaveHealthPlanDraftRequest;

import jakarta.validation.Validator;

import org.springframework.stereotype.Component;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.time.DayOfWeek;
import java.util.LinkedHashSet;
import java.util.Set;

/**
 * Agent 历史消息及结构化响应转换器。
 */
@Component
public class AgentHistoryMapper {

    // 1. 注入依赖
    private final JsonMapper jsonMapper;

    private final Validator validator;

    public AgentHistoryMapper(
            JsonMapper jsonMapper,
            Validator validator
    ) {

        this.jsonMapper = jsonMapper;
        this.validator = validator;
    }


    // 2. 构造用户可见的助手消息正文
    public String buildAssistantContent(
            ChatResponse response
    ) {

        Set<String> parts = new LinkedHashSet<>();

        // 2.1 普通文本响应
        if ("READY".equals(response.status())) {

            if (response.data() instanceof String text
                    && !text.isBlank()) {

                parts.add(text.strip());

            } else if (isPlanResponse(response)
                    && response.data() != null) {

                parts.add(
                        "已生成候选健康计划，请查看计划详情。"
                );
            }
        }

        // 2.2 保存用户可见的提示及警告
        if (response.messages() != null) {

            for (String message : response.messages()) {

                if (message != null
                        && !message.isBlank()) {

                    parts.add(message.strip());
                }
            }
        }

        // 2.3 存在有效正文时直接返回
        if (!parts.isEmpty()) {

            return String.join("\n\n", parts);
        }

        // 2.4 默认提示
        return switch (response.status()) {

            case "REVIEW" ->
                    "本次请求需要进一步确认。";

            case "REJECT" ->
                    "本次请求暂时无法提供帮助。";

            default ->
                    "已收到响应。";
        };
    }


    // 3. 构造允许持久化的结构化响应
    public JsonNode buildResponsePayload(
            ChatResponse response
    ) {

        // 非 READY 一律不保存业务数据
        if (!"READY".equals(response.status())) {

            return null;
        }

        Object data = response.data();

        // 普通文本已经由 content 保存
        if (data == null || data instanceof String) {

            return null;
        }

        // 目前只接入健康计划结构化响应
        if (!isPlanResponse(response)) {

            throw new IllegalArgumentException(
                    "不支持的 Agent 结构化响应类型"
            );
        }

        return buildPlanPayload(data);
    }


    // 4. 判断是否为健康计划响应
    private boolean isPlanResponse(
            ChatResponse response
    ) {

        return "GENERATE_PLAN".equals(response.intent())
                || "ADJUST_PLAN".equals(response.intent());
    }


    // 5. 提取健康计划允许展示的字段
    private JsonNode buildPlanPayload(Object data) {

        JsonNode source = jsonMapper.valueToTree(data);

        if (!source.isObject()) {

            throw new IllegalArgumentException(
                    "健康计划响应格式不正确"
            );
        }

        ObjectNode payload =
                jsonMapper.createObjectNode();

        // 5.1 提取计划基础字段
        copyTextFields(
                source,
                payload,
                "weekStartDate",
                "aiSummary"
        );

        // 5.2 提取计划任务
        JsonNode items = source.get("items");

        if (items == null
                || !items.isArray()
                || items.isEmpty()
                || items.size() > 40) {

            throw new IllegalArgumentException(
                    "健康计划任务格式不正确"
            );
        }

        ArrayNode safeItems =
                jsonMapper.createArrayNode();

        for (JsonNode item : items) {

            if (!item.isObject()) {

                throw new IllegalArgumentException(
                        "健康计划任务必须为JSON对象"
                );
            }

            ObjectNode safeItem =
                    jsonMapper.createObjectNode();

            copyTextFields(
                    item,
                    safeItem,
                    "category",
                    "title",
                    "description",
                    "scheduledWeekdays",
                    "targetUnit"
            );

            copyNumberField(
                    item,
                    safeItem,
                    "targetQuantity",
                    false
            );

            copyNumberField(
                    item,
                    safeItem,
                    "sortOrder",
                    true
            );

            safeItems.add(safeItem);
        }

        payload.set("items", safeItems);

        // 5.3 复用已有健康计划 DTO 的参数校验
        SaveHealthPlanDraftRequest draft =
                jsonMapper.treeToValue(
                        payload,
                        SaveHealthPlanDraftRequest.class
                );

        if (!validator.validate(draft).isEmpty()
                || draft.weekStartDate().getDayOfWeek()
                != DayOfWeek.MONDAY) {

            throw new IllegalArgumentException(
                    "健康计划响应未通过结构校验"
            );
        }

        return payload;
    }


    // 6. 复制允许保存的文本字段
    private void copyTextFields(
            JsonNode source,
            ObjectNode target,
            String... fields
    ) {

        for (String field : fields) {

            JsonNode value = source.get(field);

            if (value == null || value.isNull()) {

                continue;
            }

            if (!value.isString()) {

                throw new IllegalArgumentException(
                        "健康计划文本字段格式不正确"
                );
            }

            target.set(field, value);
        }
    }


    // 7. 复制允许保存的数值字段
    private void copyNumberField(
            JsonNode source,
            ObjectNode target,
            String field,
            boolean integerOnly
    ) {

        JsonNode value = source.get(field);

        if (value == null
                || !value.isNumber()
                || (integerOnly && !value.isIntegralNumber())) {

            throw new IllegalArgumentException(
                    "健康计划数值字段格式不正确"
            );
        }

        target.set(field, value);
    }
}