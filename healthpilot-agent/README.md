# HealthPilot Agent

HealthPilot AI 的 Python 服务，使用 FastAPI、DeepAgents、LangChain / LangGraph 和 Pydantic。当前实现状态截至2026-12-08，完整架构与验收记录见 [开发手册](../docs/development.md)。本地运行步骤见 [运行手册](../docs/run.md)（按项目约定仅本地维护）。

## 已实现

- `POST /api/v1/agent/chat`：接受 message 与可选 thread_id，经 Runtime 安全审查、L1/L2 意图识别后执行；返回 READY / REVIEW / REJECT，只有 READY 暴露业务数据。
- Health Agent 处理健康咨询并提取待确认记忆；Weekly Plan Agent 结合六个 Skills 生成七天计划草稿，支持每周反馈及同周草稿调整。没有每日手动打卡。
- Checkpointer、安全指针、组合上下文审查、澄清记录及会话锁，均为单进程内存状态。
- 非健康领域轻量问答使用普通模型，仍审查输入/输出，不使用健康历史或工具。
- Lifespan 配置同步工作线程容量。Qwen/Qwen3Guard 共享本地模型限制器；双 Agent、记忆提取与非健康问答共享 DeepSeek 限制器，同步、异步及流式模型入口均受保护。业务 API 仍使用同步 Runtime。
- `GET /health`：无阻塞异步健康检查，不调用模型，不受聊天线程池饱和影响。

## 启动与配置

在本目录使用项目虚拟环境：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# 在本地 .env 配置实际服务及密钥后启动，仅绑定本机
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

`.env.example` 包含 DEEPSEEK、GUARD、INTENT 和五项容量配置，真实 `.env` 不提交。线程池示例100（代码默认40），本地/DeepSeek模型默认容量1/10，模型排队默认10秒。参数更改后重启；排队超时不包含线程池、会话锁或模型执行时间，不是整请求上限。配置及边界详见两份手册。

## 尚待完成

Java 负责用户授权、可信画像/计划来源、最终保存和用户确认，当前服务间联调尚未完成；Chat API 不接受可信计划请求，计划意图会返回 REVIEW。查询、画像更新、周复盘业务服务、RAG、长期记忆持久化均不能视为已完成。

当前无 API 用户/会话归属鉴权、入口有界队列、总请求截止时间、请求幂等、状态过期回收或数据库 Checkpointer。客户端超时不能保证停止同步工作线程。只支持单进程单 Worker；Redis 留下一阶段，未引入消息队列或分布式部署。本项目提供非诊断的健康管理支持，离线工程测试不代表真实模型能力、医疗安全或生产容量验收。

## 测试

测试按功能放在 `tests/` 子目录，说明见 [测试说明](tests/README.md)。完整离线命令：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -m "not live" -v --tb=short
```

2026-12-08 最终回归698项收集、671通过、0失败、27项live排除，8.96秒。非live用例阻止真实HTTP传输，使用模拟模型及真实执行图/内存状态。真实模型用例默认不运行，需用户另行参与验证。
