# HealthPilot AI Redis 基础设施工程验收

日期：2026-12-09。基线：本地 `e91c6f6`，未查询远程、未暂存、提交或推送。工作目录为 `healthpilot-agent`。

结论：修复后满足当前**本机单进程开发与联调**的基础设施需求；尚不能直接认定生产容量、跨进程缓存一致性、身份鉴权或真实模型能力验收完成。本轮没有新增 Agent、微服务、消息队列或全面异步重构，没有操作真实健康数据或调用付费模型。

## 1. 代码审查与修复

| 项目 | 发现与处理 | 验证 |
|---|---|---|
| Redis 依赖与配置 | requirements 未声明 redis；模板漏掉全局限流两项配置。补入已安装并实际验证的 redis==8.2.0 及 RATE_LIMIT_GLOBAL_* | 全量导入、运行与环境模板核对；未宣称重新创建全新虚拟环境通过 |
| 缓存旧数据回填 | 读取旧快照后，另一个线程更新并删除缓存，原线程仍回填旧值。增加进程内按 Key 的失效版本检查，写入与失效短临界区互斥；弱引用保存状态，完成后可回收 | 修复前回归失败；修复后阻止旧值回填，并验证不同 Key 隔离、完成状态回收 |
| JSON 特殊值 | 写入拒绝 NaN/Infinity，读取却接受对应非标准 JSON 常量 | 读取按损坏缓存处理并回源，4条反例通过 |
| SingleFlight 参数 | bool、NaN、Infinity、字符串等待时间未正确校验 | 拒绝无效 Key/loader/等待时间；保持原 Leader 异常与 Follower 超时语义 |
| 限流结果解析 | bool("0")、bool(2) 可将异常 Lua 响应当作放行；长度错误抛通用异常 | 完整校验三项整数、放行值、remaining 和 retry_after，异常统一 RateLimiterUnavailableError，API 返回503 |
| Lua 阈值降低 | 当前代码已采用零起始下标 count-limit，方向正确，未重写算法 | 真实 Redis 五条记录、阈值5降2，须等待第4条过期；实际 retry_after=7秒，不能取第1条的1秒 |
| 重复扣减 | 当前路由只有一处全局限流依赖；main 另有未使用的同名函数，移除重复入口和导入。明确 Redis 命令不自动重试 | 真实 API 两次放行后 ZCARD=2，第三次429不增加计数、不执行 Runtime；连接对象 retry budget=0 |
| Lifespan | Redis 关闭已有 finally，但 AnyIO 取消域可能中止关闭动作 | 关闭过程增加 shield；验证正常、Redis不可用、关闭异常、取消、线程容量恢复、真实连接断开及重新启动 |
| 旧 API 测试 | 没有隔离新增 Redis ping/限流依赖，可能访问开发服务和共享限流 Key | 显式公共 fixture 隔离生命周期/限流；普通测试禁止真实 Redis 命令；不 Mock 安全策略或安全 Checkpoint |

`app/config.py` 的 Redis/缓存/限流字段已存在；`concurrency.py` 和 `chat_model.py` 本轮未改生产逻辑，原模型并发/取消/流式/安全恢复用例全部保留并重跑。全量收集、模块导入和应用生命周期没有出现循环导入问题。

Redis 客户端和 BlockingConnectionPool 为进程共享、导入时不建网络连接；连接获取、建连、读写超时分别配置。连接池关闭由 Lifespan 调用，客户端 close 即使异常也执行 disconnect。Redis 不可用时应用仍可启动以提供 `/health`，但 Chat 限流严格 Fail-Closed；缓存读写则允许回源，两种策略不能混用。

当前 Chat API **只启用全局限流**。用户限流辅助函数要求可信认证结果，未把请求体或请求头的 user_id 当作正式身份。客户端传 user_id 被 Schema 拒绝，不执行 Runtime。限流依赖先于 Runtime；HTTP429带整数 Retry-After，限流基础设施异常HTTP503，健康检查不扣 Chat 额度。字段校验不通过的请求可能已经经过限流依赖，因此“额度”目前表示入口尝试，不等于成功业务次数。

Cache Aside / SingleFlight 是已经实现并验证的通用基础设施；当前尚未接入 Java 健康数据读取，不能描述为真实健康数据缓存链路已完成。

## 2. 测试整理

```text
原 infrastructure/（11个测试文件）          当前 infrastructure/（6个测试文件）
test_concurrency.py                    ┐
test_model_concurrency_integration.py  │
test_concurrency_config.py             ├→ test_concurrency.py
test_chat_model_paths.py               │
test_resource_contention.py            ┘
test_redis_client.py                    → test_redis_client.py
test_redis_lifespan.py                  ┐
原 api/test_thread_pool.py             ┴→ test_lifespan.py
test_cache.py                          ┐
test_cache_aside.py                    ┴→ test_cache.py
test_singleflight.py                    → test_singleflight.py
test_rate_limiter.py                    → test_rate_limiter.py（基础设施）
                                       → api/test_rate_limiter.py（HTTP契约）
```

合并前后均收集815项，788项非live，证明整理本身没有减少用例。4个 Cache 同名测试按职责加 aside 前缀防止覆盖；删除完全相同的导入，合并生命周期 fixture。Redis 原始JSON、Cache Aside和HTTP层的相似用例验证不同边界，保留断言，不按名称相似删除。

公共替身位于 `tests/shared/redis_fixtures.py`、`cache_fixtures.py`；实际状态/安全审查测试继续沿用原有真实内存执行图。`tests/conftest.py` 保留非live HTTP拦截，并阻止普通测试发送真实 Redis 命令。真实 Redis 用例标记 `redis`，仍然禁止真实模型HTTP。没有设置 TEST_REDIS_URL 时，这18项明确跳过；本次设置该变量，18项实际执行且通过。

## 3. 全量回归与复现

本次环境：Windows、Python3.12.9、pytest9.2.0、redis-py8.2.0、本机Redis7.4.12（127.0.0.1:6379）。框架版本沿用开发手册3.12节，不据此承诺其他版本兼容。

| 阶段 | 收集/执行结果 |
|---|---|
| 初始基线（已拦截意外模型/Redis调用） | 815项；757通过、17失败、14 setup错误、27排除；14.34秒。失败集中在旧API测试缺少Redis替身 |
| 独立缺陷复现 | 20失败、110通过、14排除；0.52秒。覆盖缓存旧值回填、非标准JSON、无效SingleFlight等待和异常Lua响应 |
| 最终全量 | **874项收集；847通过、0失败、0错误、0跳过、27取消选择；12.88秒** |
| 用例增量 | 新增59项；未删除原有有效测试，未降低断言 |
| 真实Redis | 18项通过；其余829项为模拟/单元/本地ASGI执行；没有取消执行的测试 |

27项排除均为live：意图模型11、安全模型9、安全中间件4、Runtime2、真实计划1。本次没有运行这些用例，也没有运行 Java/数据库或真实模型验收。

| 当前目录 | 本次通过数量 |
|---|---:|
| api | 50 |
| infrastructure | 254（cache91、concurrency74、lifespan18、rate_limiter34、redis_client11、singleflight26） |
| guardrails | 88 |
| intent | 161 |
| memory | 97 |
| planning | 35 |
| runtime | 140 |
| services | 13 |
| skills | 9 |

在 healthpilot-agent 目录复现：

```powershell
$env:TEST_REDIS_URL = 'redis://127.0.0.1:6379/0'
try {
    .\.venv\Scripts\python.exe -m pytest tests/ -m "not live" -v --tb=short -ra --junitxml=.pytest_cache/redis-acceptance.xml
} finally {
    Remove-Item Env:TEST_REDIS_URL -ErrorAction SilentlyContinue
}
# 只运行不需要Redis的用例：-m "not live and not redis"
# 只运行本机Redis用例：设置同一变量后使用 -m redis
```

本次日志位于 `healthpilot-agent/.pytest_cache/redis-acceptance-2026-12-09.log`，JUnit报告为同目录 `redis-acceptance.xml`；缓存目录不提交。真实测试/压测使用随机 `healthpilot:test:<uuid>` 前缀，写入具有 TTL，结束时仅删除本次前缀的 Key。没有执行 FLUSHALL、FLUSHDB 或修改 Redis 服务配置。

真实验证包括100线程同Key竞争（阈值17、准确放行17次）、多用户隔离、全局计数、同毫秒唯一成员、滑动窗口 cutoff、Key自动过期、降低阈值、Retry-After向上取整、错误类型/连接拒绝Fail-Closed、连接池耗尽恢复、API拒绝阻止Runtime和资源关闭。边界/同毫秒用例在真实Redis执行原Lua正文，用测试局部TIME函数固定时钟；其他原子性/HTTP/过期测试使用真实服务器时间，不能把固定时钟用例描述成实际毫秒调度测量。

## 4. 并发压力测试

以下为本机单次运行的**基础设施模拟吞吐量**，不是真实模型推理吞吐量或HTTP网络服务器压测。线程由 Barrier 同步起跑，计时不含预热；P50/P95/P99按样本线性插值。数据源人为等待30ms后返回虚构数据，模型为Mock。API经过真实TestClient/路由/Redis限流，仅替换Runtime业务执行。

四类场景：冷缓存、热缓存、API限流（阈值为并发数一半）、连接池耗尽。正常场景连接池20，耗尽场景容量1且唯一连接由测试全程持有，50ms获取超时为预期故障注入，调度会使实际时间超过50ms。

| 场景 | 并发 | 总秒数 | 请求/秒 | 平均ms | P50ms | P95ms | P99ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| 冷缓存 | 10 | 0.035166 | 284.37 | 34.593 | 34.562 | 34.94 | 34.965 |
| 热缓存 | 10 | 0.005609 | 1782.82 | 4.19 | 4.291 | 4.844 | 4.941 |
| API限流 | 10 | 0.056333 | 177.52 | 37.958 | 38.822 | 55.914 | 56.213 |
| 池耗尽（预期） | 10 | 0.057748 | 173.16 | 57.544 | 57.553 | 57.642 | 57.655 |
| 冷缓存 | 40 | 0.046603 | 858.31 | 43.94 | 43.829 | 45.977 | 46.129 |
| 热缓存 | 40 | 0.029604 | 1351.18 | 10.423 | 10.54 | 12.544 | 21.998 |
| API限流 | 40 | 0.111496 | 358.76 | 76.765 | 79.033 | 110.093 | 110.598 |
| 池耗尽（预期） | 40 | 0.055047 | 726.65 | 54.315 | 54.375 | 54.63 | 54.67 |
| 冷缓存 | 100 | 0.096523 | 1036.02 | 42.415 | 37.297 | 94.94 | 95.242 |
| 热缓存 | 100 | 0.021603 | 4628.92 | 14.183 | 14.343 | 18.772 | 18.999 |
| API限流 | 100 | 0.160867 | 621.63 | 123.144 | 129.732 | 158.699 | 160.272 |
| 池耗尽（预期） | 100 | 0.07454 | 1341.57 | 73.171 | 73.21 | 73.866 | 74.033 |

| 场景 | 并发 | 回源 | GET命中率 | 放行/拒绝/异常 | 池获取次数 | 池等待总ms | 池等待P95ms | 池等待最大ms | 池超时 |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| 冷缓存 | 10 | 1 | 0.0% | 10/0/0 | 12 | 0.043 | 0.007 | 0.009 | 0 |
| 热缓存 | 10 | 0 | 100.0% | 10/0/0 | 10 | 0.038 | 0.005 | 0.005 | 0 |
| API限流 | 10 | 1 | 0.0% | 5/5/0 | 17 | 0.098 | 0.01 | 0.02 | 0 |
| 池耗尽（预期） | 10 | 0 | — | 0/0/10 | 10 | 575.311 | 57.632 | 57.646 | 10 |
| 冷缓存 | 40 | 1 | 0.0% | 40/0/0 | 42 | 175.961 | 9.326 | 11.318 | 0 |
| 热缓存 | 40 | 0 | 100.0% | 40/0/0 | 40 | 164.788 | 9.656 | 9.962 | 0 |
| API限流 | 40 | 1 | 0.0% | 20/20/0 | 62 | 0.235 | 0.006 | 0.011 | 0 |
| 池耗尽（预期） | 40 | 0 | — | 0/0/40 | 40 | 2172.267 | 54.624 | 54.664 | 40 |
| 冷缓存 | 100 | 1 | 0.0% | 100/0/0 | 102 | 898.674 | 13.383 | 16.749 | 0 |
| 热缓存 | 100 | 0 | 100.0% | 100/0/0 | 100 | 1056.945 | 16.877 | 17.629 | 0 |
| API限流 | 100 | 1 | 0.0% | 50/50/0 | 152 | 419.384 | 14.393 | 17.079 | 0 |
| 池耗尽（预期） | 100 | 0 | — | 0/0/100 | 100 | 7316.453 | 73.86 | 74.262 | 100 |

本次API线程池容量100。池等待总量是各线程队列等待时间之和，不是墙钟耗时。

命中率定义为“返回非空包装JSON的Redis GET次数 / Redis GET总数”，包含Double Check；**SingleFlight共享结果不是缓存命中**。冷缓存命中率0%仍只回源一次，不能把合并率伪称为缓存命中率。池等待统计直接测量 BlockingConnectionPool 队列get耗时，包含即时取得的微小开销，不包含TCP建连。吞吐量按全部尝试计算，包括快速拒绝，不能等同于成功业务吞吐量。

原始数据：[redis-benchmark-2026-12-09.json](redis-benchmark-2026-12-09.json)。复现：

```powershell
.\.venv\Scripts\python.exe -m tests.manual.benchmark_redis --output ../docs/reports/redis-benchmark-rerun.json
```

脚本显式阻止HTTPX/urllib真实HTTP访问，只连接本机Redis。结果为一次测量，未统计长期稳定性、CPU/GPU、跨主机网络、故障切换或付费模型表现。

## 5. 已知风险与生产前建议

1. 缓存不是严格强一致：旧的进行中读取及其Follower仍可能返回旧快照；本轮只阻止同进程旧回填。其他进程、外部写入及删除失败仍有陈旧值风险。删除失败记录日志，不伪装权威数据更新失败，旧值可能保留到TTL到期；尚无可靠失效补偿。
2. SingleFlight仅进程内合并，Follower超时不会中止Leader。Leader永久阻塞会保留任务；不同Key没有统一在途上限。同一Key应代表同一数据源和授权语义，不能跨用户共享错误的Key。后续接业务源前明确超时、Key归属及失效协议。
3. 目前API只有全局限流，不能替代认证和个人配额。生产前由Java可信认证结果接入用户限流；不得接纳任意客户端user_id。辅助的用户后全局两次检查不是一个原子事务，全局拒绝时用户额度可能已消耗，当前API未使用该组合函数，后续接入需先明确计费语义。
4. EVAL响应丢失时可能已经扣减，但客户端得到503；禁用自动重试降低重复扣减风险，不提供请求幂等。Redis重启、丢数据或限流Key被驱逐会重置窗口。上线前需要容量监控及适合限流数据的保留策略；Redis官方明确内存策略可自动驱逐Key，[驱逐策略说明](https://redis.io/docs/latest/develop/reference/eviction/)。本次未更改服务器策略。
5. 同一Lua脚本原子执行不代表两个独立Lua调用组成事务。脚本执行期间也会占用服务器执行资源，应监控脚本耗时和窗口基数，[Lua执行说明](https://redis.io/docs/latest/develop/programmability/eval-intro/)。本轮只验证单机原子限流，不宣称集群或高可用已验收。
6. RateLimit允许配置关闭用于开发；生产部署应强制检查启用状态、可信网络、Redis ACL/TLS/凭据管理，并监控429、503、Redis连接等待、超时、缓存删除失败和源调用量。不要仅扩线程数来解决资源不足。
7. 模型信号量、SingleFlight、Checkpointer与安全指针仍为进程内状态。Redis限流的加入不使整个Agent具备多Worker一致性；本阶段保持单Worker。没有总请求截止时间、有界入口等待队列、会话归属鉴权或请求幂等；客户端超时不保证终止同步业务。
8. redis-py已固定本次验证版本，其他依赖仍未完整锁定；生产前建立可复现依赖约束、实际环境负载与故障演练。此次未做Java真实健康资料联调、Redis高可用/持久化恢复、真实网络HTTP压测或模型能力验收。

## 6. 修改文件清单

| 状态 | 文件（项目根目录相对路径） |
|---|---|
| M | [AGENTS.md](../../AGENTS.md) |
| M | [docs/development.md](../../docs/development.md) |
| A | [docs/reports/redis-acceptance-2026-12-09.md](../../docs/reports/redis-acceptance-2026-12-09.md) |
| A | [docs/reports/redis-benchmark-2026-12-09.json](../../docs/reports/redis-benchmark-2026-12-09.json) |
| 本地忽略 | [docs/run.md](../../docs/run.md) |
| M | [healthpilot-agent/.env.example](../../healthpilot-agent/.env.example) |
| M | [healthpilot-agent/README.md](../../healthpilot-agent/README.md) |
| M | [healthpilot-agent/app/api/chat.py](../../healthpilot-agent/app/api/chat.py) |
| M | [healthpilot-agent/app/infrastructure/cache.py](../../healthpilot-agent/app/infrastructure/cache.py) |
| M | [healthpilot-agent/app/infrastructure/rate_limiter.py](../../healthpilot-agent/app/infrastructure/rate_limiter.py) |
| M | [healthpilot-agent/app/infrastructure/redis_client.py](../../healthpilot-agent/app/infrastructure/redis_client.py) |
| M | [healthpilot-agent/app/infrastructure/singleflight.py](../../healthpilot-agent/app/infrastructure/singleflight.py) |
| M | [healthpilot-agent/app/main.py](../../healthpilot-agent/app/main.py) |
| M | [healthpilot-agent/pytest.ini](../../healthpilot-agent/pytest.ini) |
| M | [healthpilot-agent/requirements.txt](../../healthpilot-agent/requirements.txt) |
| M | [healthpilot-agent/tests/README.md](../../healthpilot-agent/tests/README.md) |
| M | [healthpilot-agent/tests/api/test_capacity_behavior.py](../../healthpilot-agent/tests/api/test_capacity_behavior.py) |
| M | [healthpilot-agent/tests/api/test_chat_api.py](../../healthpilot-agent/tests/api/test_chat_api.py) |
| A | [healthpilot-agent/tests/api/test_rate_limiter.py](../../healthpilot-agent/tests/api/test_rate_limiter.py) |
| D | `healthpilot-agent/tests/api/test_thread_pool.py`（已合并迁移，原用例保留） |
| M | [healthpilot-agent/tests/conftest.py](../../healthpilot-agent/tests/conftest.py) |
| M | [healthpilot-agent/tests/infrastructure/test_cache.py](../../healthpilot-agent/tests/infrastructure/test_cache.py) |
| D | `healthpilot-agent/tests/infrastructure/test_cache_aside.py`（已合并迁移，原用例保留） |
| D | `healthpilot-agent/tests/infrastructure/test_chat_model_paths.py`（已合并迁移，原用例保留） |
| M | [healthpilot-agent/tests/infrastructure/test_concurrency.py](../../healthpilot-agent/tests/infrastructure/test_concurrency.py) |
| D | `healthpilot-agent/tests/infrastructure/test_concurrency_config.py`（已合并迁移，原用例保留） |
| A | [healthpilot-agent/tests/infrastructure/test_lifespan.py](../../healthpilot-agent/tests/infrastructure/test_lifespan.py) |
| D | `healthpilot-agent/tests/infrastructure/test_model_concurrency_integration.py`（已合并迁移，原用例保留） |
| M | [healthpilot-agent/tests/infrastructure/test_rate_limiter.py](../../healthpilot-agent/tests/infrastructure/test_rate_limiter.py) |
| M | [healthpilot-agent/tests/infrastructure/test_redis_client.py](../../healthpilot-agent/tests/infrastructure/test_redis_client.py) |
| D | `healthpilot-agent/tests/infrastructure/test_redis_lifespan.py`（已合并迁移，原用例保留） |
| D | `healthpilot-agent/tests/infrastructure/test_resource_contention.py`（已合并迁移，原用例保留） |
| M | [healthpilot-agent/tests/infrastructure/test_singleflight.py](../../healthpilot-agent/tests/infrastructure/test_singleflight.py) |
| A | [healthpilot-agent/tests/manual/benchmark_redis.py](../../healthpilot-agent/tests/manual/benchmark_redis.py) |
| A | [healthpilot-agent/tests/shared/cache_fixtures.py](../../healthpilot-agent/tests/shared/cache_fixtures.py) |
| A | [healthpilot-agent/tests/shared/redis_fixtures.py](../../healthpilot-agent/tests/shared/redis_fixtures.py) |

开始时已有 AGENTS.md、development.md 和4个 Maven target 文件改动；文档在原内容上续写，Maven产物保持原状。run.md继续本地忽略，真实.env保持忽略，暂存区未改变。
