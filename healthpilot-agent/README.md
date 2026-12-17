# HealthPilot Agent

HealthPilot AI 的 Python 服务，使用 FastAPI、DeepAgents、LangChain / LangGraph 和 Pydantic。当前实现状态截至2026-12-10，完整架构与验收记录见 [开发手册](../docs/development.md)。本地运行步骤见 [运行手册](../docs/run.md)（按项目约定仅本地维护）。

## 已实现

- `POST /api/v1/agent/chat`：接受 message 与可选 thread_id，经 Runtime 安全审查、L1/L2 意图识别后执行；返回 READY / REVIEW / REJECT，只有 READY 暴露业务数据。
- Health Agent 处理健康咨询并提取待确认记忆；Weekly Plan Agent 结合六个 Skills 生成七天计划草稿，支持每周反馈及同周草稿调整。没有每日手动打卡。
- Checkpointer、安全指针、组合上下文审查、澄清记录及会话锁，均为单进程内存状态。
- 非健康领域轻量问答使用普通模型，仍审查输入/输出，不使用健康历史或工具。
- Lifespan 配置同步工作线程容量。Qwen/Qwen3Guard 共享本地模型限制器；双 Agent、记忆提取与非健康问答共享 DeepSeek 限制器，同步、异步及流式模型入口均受保护。业务 API 仍使用同步 Runtime。
- `GET /health`：无阻塞异步健康检查，不调用模型，不受聊天线程池饱和影响。
- Redis共享连接池、JSON/Cache Aside、空值缓存、TTL抖动、SingleFlight和同进程旧回填保护。健康业务数据源尚未接入，缓存不保证严格强一致。
- Java RS256服务JWT验签、防重放、可信sub用户级/全局Redis限流及UUID4会话归属均先于Runtime。超额429、基础设施失败503、未知/跨用户/旧进程会话403；不接受客户端user_id。

## 启动与配置

在本目录使用项目虚拟环境：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# 在本地 .env 配置实际服务及密钥后启动，仅绑定本机
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`.env.example` 包含 DEEPSEEK、GUARD、INTENT 和五项容量配置，真实 `.env` 不提交。线程池示例100（代码默认40），本地/DeepSeek模型默认容量1/10，模型排队默认10秒。参数更改后重启；排队超时不包含线程池、会话锁或模型执行时间，不是整请求上限。配置及边界详见两份手册。

Redis配置也在模板中，默认本机6379、池容量20、池等待2秒、建连/读写3秒；默认用户10请求/60秒、Chat全局60请求/60秒。依赖包含本次实际验证的redis==8.2.0。Redis不可用时健康端点仍可用，但Chat限流返回503；不要把健康响应当作依赖全部就绪。

## 尚待完成

Java 负责授权、资料读取和计划持久化。聊天支持查询本人的健康画像。发送“规划健康计划”会按画像时区为下个自然周生成候选计划，需要已有画像和至少一个进行中的健康目标。聊天请求只接收文本及可选会话 ID，Runtime 使用只读委托向 Java 查询最新资料。Windows 环境安装 requirements.txt 中的 tzdata 后重启服务。聊天不会保存、确认或自动调整计划。详见[人工验收流程](../docs/testing/健康计划生成验收-2026-12-17.md)。

当前已接入API身份及归属；仍无入口有界队列、总请求截止时间、请求幂等、状态过期回收或数据库 Checkpointer。客户端超时不能保证停止同步工作线程。只支持单进程单 Worker；Redis限流不使内存会话、模型信号量或SingleFlight自动具备跨进程一致性。未引入消息队列或分布式部署。本项目提供非诊断的健康管理支持，工程测试不代表真实模型能力、医疗安全或生产容量验收。

## 测试

测试按功能放在 `tests/` 子目录，说明见 [测试说明](tests/README.md)。完整离线命令：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -m "not live" -v --tb=short
```

2026-12-09 设置本机TEST_REDIS_URL后全量874项收集、847通过、0失败/跳过、27项live排除，12.88秒；包含18项真实Redis测试。未设置该变量时这18项跳过；无需Redis可选择 `-m "not live and not redis"`。测试禁止真实模型HTTP，真实模型用例默认不运行，需用户另行参与验证。完整 [Redis验收报告](../docs/reports/redis-acceptance-2026-12-09.md) 包含复现命令、文件清单及10/40/100并发指标。

2026-12-10跨服务验收：Python976收集/949通过/27项live排除（37项真实Redis），Java112项通过。用户重启后最小HTTP复测通过；真实记忆提取首轮失败、Skills实际读取尚未取证，见[完整报告](../docs/reports/cross-service-acceptance-2026-12-10.md)。重启后旧会话失效，新建会话继续；依赖新增PyJWT[crypto]==2.15.1。
