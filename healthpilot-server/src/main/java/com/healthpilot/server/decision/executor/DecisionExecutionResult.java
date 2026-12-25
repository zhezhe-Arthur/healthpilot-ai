package com.healthpilot.server.decision.executor;

import tools.jackson.databind.JsonNode;

/**
 * 决策执行业务结果。
 */
public record DecisionExecutionResult(

        Outcome outcome,

        JsonNode resultReference

) {

    public enum Outcome {

        SUCCESS,

        STALE
    }


    /**
     * 验证结果结构。
     */
    public DecisionExecutionResult {

        if (outcome == null) {

            throw new IllegalArgumentException(
                    "决策执行状态不能为空"
            );
        }

        if (outcome == Outcome.SUCCESS) {

            if (resultReference == null
                    || !resultReference.isObject()
                    || resultReference.isEmpty()) {

                throw new IllegalArgumentException(
                        "成功的决策必须提供业务结果"
                );
            }

            resultReference = resultReference.deepCopy();

        } else if (resultReference != null) {

            throw new IllegalArgumentException(
                    "失效决策不能包含业务执行结果"
            );
        }
    }


    /**
     * 构建成功结果。
     */
    public static DecisionExecutionResult success(
            JsonNode resultReference
    ) {

        return new DecisionExecutionResult(
                Outcome.SUCCESS,
                resultReference
        );
    }


    /**
     * 构建已失效结果。
     */
    public static DecisionExecutionResult stale() {

        return new DecisionExecutionResult(
                Outcome.STALE,
                null
        );
    }


    public boolean isStale() {

        return outcome == Outcome.STALE;
    }
}