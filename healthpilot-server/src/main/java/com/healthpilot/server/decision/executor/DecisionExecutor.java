package com.healthpilot.server.decision.executor;

import com.healthpilot.server.decision.enums.DecisionType;

/**
 * 人工确认后的业务执行器。
 */
public interface DecisionExecutor {

    /**
     * 当前执行器支持的决策类型。
     */
    DecisionType supportedType();


    /**
     * 执行已获得用户确认的决策。
     *
     * 执行要求：
     *
     * 1. 必须验证业务对象归属。
     * 2. 必须重新检查目标版本及业务状态。
     * 3. 业务状态失效时，不得写入业务数据。
     * 4. 业务执行异常必须向上抛出。
     * 5. 必须参与调用方数据库事务。
     * 6. 不负责修改决策审批状态。
     */
    DecisionExecutionResult execute(
            DecisionExecutionCommand command
    );
}