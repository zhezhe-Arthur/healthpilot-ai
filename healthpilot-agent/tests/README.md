# Agent 测试目录

按功能组织测试；2026-12-10新增认证/归属安全链，原有效测试和断言保留。

2026-12-16 验收收集 1104 项，离线 1040 项与真实 Redis 37 项分别通过。27 项 live 未运行，另用独立实例执行 6 次真实模型请求。详细结果及运行边界见[双向认证验收](../../docs/reports/bidirectional-service-auth-acceptance-2026-12-16.md)。

2026-12-10 历史验收，976项收集、949通过、0失败/错误/跳过、27项live排除，15.97秒；其中37项真实Redis。新增api/test_security_chain.py使用真RS256、Redis防重放/限流/归属，10/40/100并发；runtime保留真InMemorySaver验证同会话完整性及跨会话隔离。shared/api_fixtures只用于显式隔离的旧Adapter/容量测试，不可用于安全链测试。完整[跨服务验收](../../docs/reports/cross-service-acceptance-2026-12-10.md)另含Java112项和真实HTTP记录。

手工verify_cross_service_http会创建专用测试账号；--models会调用真实模型，--greeting-only仅做最小问候联调。verify_service_jwt_http只读指定私钥，不打印JWT；--epoch-test仅生成随机UUID、带TTL的合成归属并清理自身Key。不得误当普通单元测试自动运行。

| 目录 | 内容 |
|---|---|
| `api/` | Chat 请求/响应契约、Adapter、HTTP限流、线程饱和及客户端取消行为 |
| `schemas/` | 健康画像 DTO 的别名、日期时间、数值、空值及实例重新校验 |
| `infrastructure/` | 按模块分为concurrency、redis_client、lifespan、cache、singleflight、rate_limiter、service_auth、thread_ownership；包含真实内存安全恢复与Redis集成 |
| `services/` | 非健康领域轻量问答输出与异常行为 |
| `guardrails/` | 安全模型配置、响应解析、中间件、降级回复及真实安全模型用例 |
| `intent/` | 意图规则、分类器模拟测试和真实小模型用例 |
| `memory/` | 真实内存 Checkpointer、上下文过滤、安全指针、会话恢复/隔离及执行快照归属 |
| `planning/` | 周计划规则、生成及 Python / Java 保存契约 |
| `runtime/` | Runtime 编排、多轮上下文与并发、同周草稿调整契约及真实双 Agent 验收 |
| `skills/` | Skills 元数据和内部引用路径检查 |
| `shared/` | 共享计划数据、项目路径及显式启用的 Mock 状态/输入审查 fixture，不放测试用例 |
| `manual/` | 手工调用脚本，不由 pytest 自动执行。`bidirectional_acceptance.py` 使用测试库、临时 RSA、独立端口与随机 Redis 前缀。`--web` 经 Vite 预览代理，`--live` 单独运行真实模型并可能产生费用。 |

从 `healthpilot-agent` 目录使用对应虚拟环境的 Python 执行：

```powershell
# 默认离线测试，pytest.ini 排除 live 标记
python -m pytest -q

# 当前完整工程验收（包含新 API / infrastructure / services）
python -m pytest tests/ -m "not live" -v --tb=short

# 按功能运行离线测试
python -m pytest tests/guardrails -q
python -m pytest tests/intent -q
python -m pytest tests/planning tests/runtime -q

# 多轮集成完整离线回归
python -m pytest tests/intent/ tests/memory/ tests/runtime/ tests/guardrails/ tests/planning/ tests/skills/ tests/shared/ -v -s --tb=short --durations=10

# 仅检查全部用例能否被收集，不执行模型调用
python -m pytest --collect-only -q -m ''
```

真实模型服务用例使用 `@pytest.mark.live`；本地Redis用例使用独立的 `@pytest.mark.redis`，不能为测试Redis启用live。运行以下真实模型命令前，先配置实际服务并获得用户授权；调用可能产生费用：

```powershell
$env:RUN_LLM_TESTS = '1'
try {
    python -m pytest tests/runtime/test_runtime_live.py -m live -q
    # 其他功能可指定 tests/intent、tests/guardrails 或 tests/planning
} finally {
    Remove-Item Env:RUN_LLM_TESTS -ErrorAction SilentlyContinue
}
```

`-m live` 覆盖默认的 `not live` 选择；仅设置环境变量不会改变默认选择。计划生成和 Runtime 真实测试保留了原有的 `RUN_LLM_TESTS=1` 检查。

手工查看 Skills 调用：

```powershell
python -m tests.manual.inspect_skills
```

该脚本会直接调用模型，不受 pytest 标记控制。

新增测试放入对应功能目录。真实模型调用必须标记 `live`；Redis本地集成标记 `redis`；混合文件只标记相应函数，不排除同文件中的单元用例。共享数据从 `tests.shared.plan_fixtures` 导入，共享路径从 `tests.shared.paths` 导入，不从其他测试文件借用辅助函数。

2026-12-09 最新验收：**874项收集、847通过、0失败/错误/跳过、27项live排除，12.88秒**。包含18项真实Redis，其余829项为模拟/单元/本地ASGI测试；新增59项。合并前后原815项全部保留。基础设施文件从11个合并为6个，HTTP限流移到api，线程池/Lifespan集中到infrastructure/test_lifespan.py。迁移和压力指标详见 [验收报告](../../docs/reports/redis-acceptance-2026-12-09.md)。

```powershell
# 全量单元 + 本机Redis集成，仍禁止真实模型HTTP
$env:TEST_REDIS_URL = 'redis://127.0.0.1:6379/0'
try {
    python -m pytest tests/ -m "not live" -v --tb=short -ra
} finally {
    Remove-Item Env:TEST_REDIS_URL -ErrorAction SilentlyContinue
}
# 不需要Redis服务的纯隔离回归
python -m pytest tests/ -m "not live and not redis" -v --tb=short
```

当前不设置TEST_REDIS_URL时37项Redis用例明确跳过。真实测试只允许本机地址，使用随机 `healthpilot:test:<uuid>` 前缀和TTL，只删除自己的Key，禁止FLUSHALL/FLUSHDB。`redis_network_boundary` 阻止普通测试意外扣减开发环境额度；API契约测试显式引用 `shared/redis_fixtures.py`，不全局跳过限流。`cache_fixtures.py` 提供线程安全字典替身。以下为历史结果。

2026-12-08 最新完整工程验收：**698项收集、671通过、0失败、27项live排除，8.96秒**，新增65项。覆盖并发与重复释放、流式/异步/批调用、SDK重试、真实DeepAgents结构化计划、模型失败与安全状态恢复、Qwen/Guard竞争、线程池饱和及客户端超时。当前兼容性基于本机版本，详见开发手册3.12节；不是实际模型能力或生产吞吐量验证。

`conftest.py` 对非live用例阻止默认 HTTPX/urllib 真实传输，测试应使用 MockTransport、模拟 opener 或 Fake 模型；ASGITransport/TestClient 的本地调用不受影响。意外网络调用直接导致测试失败，不能通过业务降级隐藏。此 fixture 不替换安全审查、Checkpointer或会话锁；真实模型测试仍需显式选择live并获授权。

本轮初始基线605通过、1失败、27排除，发现旧跨会话测试与容量1冲突，以及6条旧非健康计划测试未隔离新增模型调用；已分别配置独立容量2及模拟模型，并保留原断言。初始基线不能作为严格离线证明，最终全量运行已启用网络拦截。日志位于 `.pytest_cache/acceptance-2026-12-08.log`，不提交。以下为历史验收记录。

短期记忆集成测试必须使用真实执行图及每例独立的 InMemorySaver / SafeCheckpointRegistry。仅 Mock Agent 业务单元测试可以显式引用 `tests.shared.checkpoint_fixtures.mock_checkpoint`；不得全局或自动启用，避免掩盖真实保存、恢复与安全提交问题。

2026-12-03 最终集成：完整回归收集 **511项，484通过、0失败、27项live排除，7.02秒**。新增 `runtime/test_context_runtime.py` 25项、`memory/test_execution_checkpoint.py` 15项，以及显式空历史1项。旧四文件65项在本次完整回归中均通过。27项排除分别为意图11、真实安全审查9、真实中间件4、真实Runtime2、真实计划1；未调用真实模型，全部使用虚构内容。

新增集成验证采用真实保存、恢复、组合审查流程和会话锁，仅替换模型及外部安全服务响应；检查历史实际进入分类HTTP请求、拒绝后恢复、安全提交失败、同会话一致性、跨会话并行，以及其他分支写入更新状态时仍只提交本次执行快照。单元测试的显式状态fixture现在还隔离 `invoke_checkpointed_agent`；包装真实Agent时应转发 `stream_mode` 并保留其执行事件。安全指针不意味着工具消息或整个Agent State已审查，历史窗口和持久化限制见两份手册。

2026-12-03 后续两项P2修复：完整七目录回归 **547项收集、520通过、0失败、27项live排除，7.01秒**。Runtime 上下文测试增加27项（累计52项），新增 memory/test_clarification.py 9项；旧四文件65项仍全部通过。覆盖直接咨询组合审查、澄清问题输出审查/独立保存、简短回答上下文、失败重试、隔离与并发、缓存范围及清理。未调用真实模型。

Mock Agent 单元测试仅通过显式 `mock_input_review` fixture 隔离新增的输入审查依赖；不用于集成测试。真实集成使用独立内存状态和安全中间件，只模拟外部服务；test_safe_session.py 的输出拒绝用例包含组合审查通过，并检查拒绝确实来自 check_output，不能靠提前输入拒绝让旧测试通过。

以下为本轮之前的分阶段验证记录，不代替上述最新完整回归：

2026-12-03：四个旧业务/安全测试文件65项通过；`python -m pytest tests/memory/ tests/runtime/ tests/guardrails/ -q --tb=short` 为236项通过、15项真实服务测试排除。未修改 memory 测试及生产逻辑，未调用真实模型或数据库；未重新运行其他目录。

2026-12-03 后续 L2 历史参数修复：`tests/intent/` 128项通过、11项真实模型测试排除；两份请求 Runtime 测试32项通过。`test_intent_history.py` 模拟 HTTP 传输，检查历史实际进入请求、否定/澄清边界和重试上下文；不证明真实模型已理解历史。本轮未改动上层业务入口，也未重新运行其他目录。

2026-12-01 意图/路由审查修复：默认离线运行324项通过、27项真实服务用例排除。新增非健康计划、否定后咨询和同周草稿调整边界回归；未调用真实模型或 Java 服务。此前分目录时235项收集、208项通过为历史结果。
