package com.healthpilot.server.decision.executor;

import com.healthpilot.server.decision.enums.DecisionType;

import com.healthpilot.server.memory.dto.CreateUserMemoryRequest;
import com.healthpilot.server.memory.dto.UserMemoryResponse;
import com.healthpilot.server.memory.service.MemoryService;

import org.springframework.stereotype.Component;

import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

import java.util.Optional;

/**
 * 长期记忆人工决策执行器。
 */
@Component
public class MemoryDecisionExecutor
        implements DecisionExecutor {

    private final MemoryService memoryService;

    private final JsonMapper jsonMapper;

    public MemoryDecisionExecutor(
            MemoryService memoryService,
            JsonMapper jsonMapper
    ) {

        this.memoryService = memoryService;
        this.jsonMapper = jsonMapper;
    }

    /**
     * 1. 声明支持的决策类型。
     */
    @Override
    public DecisionType supportedType() {

        return DecisionType.MEMORY_CHANGE;
    }

    /**
     * 2. 执行已经获得用户确认的记忆变更。
     */
    @Override
    public DecisionExecutionResult execute(
            DecisionExecutionCommand command
    ) {

        // 2.1 校验决策类型
        if (command.decisionType()
                != DecisionType.MEMORY_CHANGE) {

            throw new IllegalArgumentException(
                    "决策类型与记忆执行器不匹配"
            );
        }

        // 2.2 从已持久化的候选数据构造记忆请求
        CreateUserMemoryRequest request =
                jsonMapper.treeToValue(

                        command.payload(),

                        CreateUserMemoryRequest.class
                );

        // 2.3 调用记忆业务服务
        Optional<UserMemoryResponse> result =
                memoryService.applyApprovedMemory(

                        command.userId(),

                        command.targetId(),

                        command.targetVersion(),

                        request
                );

        // 2.4 目标数据已经发生变化
        if (result.isEmpty()) {

            return DecisionExecutionResult.stale();
        }

        UserMemoryResponse memory = result.get();

        // 2.5 构造执行结果引用
        ObjectNode reference =
                jsonMapper.createObjectNode();

        reference.put(
                "resourceType",
                "USER_MEMORY"
        );

        reference.put(
                "memoryId",
                memory.id()
        );

        reference.put(
                "status",
                memory.status().name()
        );

        // 避免第18阶段出现的 JSON 整数节点脏检查问题
        long version = memory.version();

        if (version >= Integer.MIN_VALUE
                && version <= Integer.MAX_VALUE) {

            reference.put("version", (int) version);

        } else {

            reference.put("version", version);
        }

        // 2.6 返回业务执行成功
        return DecisionExecutionResult.success(
                reference
        );
    }
}