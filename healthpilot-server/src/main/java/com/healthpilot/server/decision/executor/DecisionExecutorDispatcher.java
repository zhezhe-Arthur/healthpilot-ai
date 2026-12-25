package com.healthpilot.server.decision.executor;

import com.healthpilot.server.decision.enums.DecisionType;

import org.springframework.beans.factory.ObjectProvider;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.EnumMap;
import java.util.Map;

/**
 * 根据决策类型分发业务执行器。
 */
@Component
public class DecisionExecutorDispatcher {

    private final Map<DecisionType, DecisionExecutor> executors;


    public DecisionExecutorDispatcher(
            ObjectProvider<DecisionExecutor> executorProvider
    ) {

        Map<DecisionType, DecisionExecutor> registry =
                new EnumMap<>(DecisionType.class);

        executorProvider.orderedStream().forEach(executor -> {

            DecisionType type = executor.supportedType();

            if (type == null) {

                throw new IllegalStateException(
                        "决策执行器未声明支持的类型"
                );
            }

            DecisionExecutor previous =
                    registry.putIfAbsent(type, executor);

            if (previous != null) {

                throw new IllegalStateException(
                        "存在重复的决策执行器：" + type
                );
            }
        });

        this.executors = Map.copyOf(registry);
    }


    /**
     * 检查是否存在对应的业务执行器。
     */
    public boolean supports(DecisionType type) {

        return executors.containsKey(type);
    }


    /**
     * 根据决策类型执行具体业务操作。
     */
    @Transactional(propagation = Propagation.MANDATORY)
    public DecisionExecutionResult execute(
            DecisionExecutionCommand command
    ) {

        DecisionExecutor executor =
                executors.get(command.decisionType());

        if (executor == null) {

            throw new ResponseStatusException(
                    HttpStatus.NOT_IMPLEMENTED,
                    "当前决策类型尚未提供执行器"
            );
        }

        DecisionExecutionResult result =
                executor.execute(command);

        if (result == null) {

            throw new IllegalStateException(
                    "决策执行器未返回执行结果"
            );
        }

        return result;
    }
}