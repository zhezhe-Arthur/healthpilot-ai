package com.healthpilot.server.scheduling.executor;

import com.healthpilot.server.scheduling.dto.HealthTaskClaim;

/**
 * 健康任务实际执行器。
 */
public interface HealthTaskExecutor {

    /**
     * 执行已领取的健康任务。
     *
     * 约定：
     *
     * 1. 外部服务查询不能持有任务数据库锁。
     *
     * 2. 保存通知前必须重新校验领取凭证。
     *
     * 3. 通知保存与任务成功状态必须同事务提交。
     *
     * 4. 执行失败时抛出异常，由调度服务处理重试。
     *
     * 5. 领取凭证失效时不得写入通知。
     */
    void execute(
            HealthTaskClaim claim
    ) throws Exception;
}