# HealthPilot AI 开发手册

> v1.15 · 2026-12-17
> 范围：第一章 Server（Java 服务）；第二章 Docker（WSL2、Docker Desktop、OpenSandbox）；第三章 HealthPilot-agent（Python AI 服务）；第四章 HealthPilot-web（React 用户端）；第五章 HealthPilot-mobile（React Native 手机端）
> 本手册记录**项目开发架构、设计约束、实现状态及技术原理**。日常启动与故障处理见《HealthPilot AI 运行手册》。

## 第一章 Server（Java 服务）

### 1.1 项目定位与技术架构

HealthPilot AI 是一个健康管理 AI 应用。用户维护健康画像与健康目标，查看每日健康计划；每周统一提交反馈，由 AI 复盘并调整下一周的七天计划。**产品没有每日手动打卡功能。**

项目采用服务分层，而非让 Agent 直接承担全部业务：

```text
React 前端（基础工程与 Java 接口已接入，验收见第四章）
       │ HTTP / JSON
       ▼
Java Spring Boot 业务服务（healthpilot-server，:8080）
  ├─ JWT 鉴权与用户数据隔离
  ├─ 健康画像、目标、每周评估
  ├─ 七天计划管理：DRAFT → CONFIRMED
  ├─ JPA / Flyway
  └─ MySQL 8
       │ RS256 Service JWT；基础聊天HTTP已联调
       ▼
Python FastAPI + DeepAgents（当前:8000，基础聊天已联调）
  ├─ Health Agent + Weekly Plan Agent + Skills
  ├─ 只读健康数据工具与安全护栏
  └─ 按需调用 OpenSandbox（:8090，环境已部署）
```

**职责原则：**

- **Java**：真实业务状态、权限校验、数据库读写、每周计划的草稿保存与用户确认。
- **Python Agent**：基于经授权的健康信息生成结构化建议，不直接操作业务数据库。
- **MySQL**：持久化用户、健康资料、评估和计划。
- **OpenSandbox**：隔离运行不可信或需要执行环境的代码，不等同于 AI 模型本身。

### 1.2 已确定的技术基线

| 项目 | 当前方案 |
|---|---|
| 语言 | Java 17 |
| 业务框架 | Spring Boot 4.1.2 |
| 构建工具 | Maven |
| Web | Spring Web MVC |
| 认证 | Spring Security + JWT |
| 数据访问 | Spring Data JPA / Hibernate |
| 数据库 | MySQL 8 |
| 迁移 | Flyway |
| 后端源码目录 | `D:\AI\healthpilot-ai\healthpilot-server` |
| Java 服务端口 | `8080` |
| Agent 技术选型 | Python + FastAPI + DeepAgents / LangGraph（双 Agent Runtime、Skills及Java基础聊天联调已实现；计划保存联调待完成） |
| 沙箱服务 | OpenSandbox Server，端口 `8090`（部署已验证） |

业务服务的启动入口是 `HealthPilotServerApplication`。源码基础包为 `com.healthpilot.server`，七天计划功能位于 `com.healthpilot.server.healthplan`。

### 1.3 Java 后端已实现范围

| 模块 | 功能 | 当前状态 |
|---|---|---|
| 01–03 | 用户注册、登录、JWT、刷新令牌及安全机制 | 已实现 |
| 04 | 健康画像、健康目标、每周健康评估及快照 | 已实现 |
| 05-1 / 05-2 | 七天计划草稿、查询、确认及冲突控制 | 已实现并验证 |
| 05-3 | 用户发起七天计划生成 | 已联调画像、目标、结构化生成和聊天预览。定时生成、候选保存及确认待接入 |

七天计划的核心状态：

```text
创建草稿 → DRAFT → 用户确认 → CONFIRMED
```

需要保持的业务规则：

1. 计划由用户主动确认；AI 不绕过 Java 直接把草稿改成确认状态。
2. `CONFIRMED` 计划不能被普通草稿写入直接覆盖；已验证冲突情形返回 HTTP `409`。
3. 用户只能读写自己的健康资料和计划。
4. 每日仅查看计划；**每周**提交一次健康反馈及各计划项的执行数量，AI 据此复盘下一周。
5. 数据库历史存在 `health_daily_checkins` 表，不代表当前产品保留每日打卡功能；不要在新 UI 或接口设计中重新引入此流程。

### 1.4 已验证的七天计划接口

以下为当前已实现的接口；需要身份认证的接口应附带正确的 JWT。

| 方法 | 路径 | 用途 |
|---|---|---|
| `POST` | `/api/v1/health-plans/draft` | 创建或更新周计划草稿 |
| `GET` | `/api/v1/health-plans/{weekStartDate}` | 按周起始日期查询 |
| `GET` | `/api/v1/health-plans/` | 查询计划列表 |
| `POST` | `/api/v1/health-plans/{planId}/confirm` | 确认草稿 |
| `GET` | `/api/v1/health` | 基础健康检查接口 |

`weekStartDate` 和 `planId` 为路径参数，分别传实际日期和计划 ID。示例中不硬编码 JWT、用户数据及请求 DTO；应使用项目当前定义的字段与校验规则。

### 1.5 数据库设计与迁移约束

- 业务数据库：`healthpilot_db`；测试使用独立的 `healthpilot_test_db`，**不要把集成测试指向正式业务库**。
- 数据库结构由 Flyway 管理。项目已推进至 `V6`，其中 `V6` 创建 `health_plans`、`health_plan_items`。
- `V4` 中遗留的每日打卡表是历史数据库结构，不属于现行功能。
- Hibernate 使用 `ddl-auto: validate` 校验表结构，不能把它当作自动建表迁移机制。
- 密码等凭据采用环境变量配置，例如 `DB_PASSWORD`；不要提交到 Git。
- 计划实体使用乐观锁版本字段 `@Version`，配合服务层检查处理并发编辑与状态冲突。

推荐开发顺序：**先设计迁移脚本与实体映射 → Repository / Service → API DTO 和校验 → Controller → 自动化测试 → 手工 HTTP 验证**。

### 1.6 Java 开发与验证原则

在 Windows PowerShell 中进入业务服务目录：

```powershell
cd D:\AI\healthpilot-ai\healthpilot-server
mvn validate
mvn clean compile
mvn test
mvn package
```

上述命令分别验证 Maven 配置、编译、测试与打包；**实际执行前需要数据库及测试环境按当前项目配置可用**。也可以在 IDEA 中运行 `HealthPilotServerApplication`。

已有验证事实：

- 七天计划模块的 `HealthPlanServiceTest` 已有 4 项测试通过。
- 创建周计划草稿、查询、确认，以及对已确认计划的覆盖冲突，均已进行 HTTP 验证。
- Java/MySQL 曾出现 `1045 Access denied`，本质是连接凭据或权限问题，应先检查测试库账号和连接参数。
- Spring Boot 控制台出现自动生成的安全密码提示，不等于本项目 JWT 业务认证失效；要按实际安全配置判断。

**交付规范：**代码仅保留必要、简洁的中文注释；原理和设计解释记录在手册或沟通中。每个功能完成后以核心自动化测试和一次有效 HTTP 验证作为完成条件，不无限追加无关测试。

### 1.7 Java 与 Python Agent 的边界

基础聊天于 2026-12-10 完成 RS256 服务认证和真实 HTTP 联调（见 3.14 节）。2026-12-16 新增当前用户画像只读查询。12 月 17 日接入进行中的目标及候选计划预览。反馈和聊天候选保存仍待接入。

- Java 在独立鉴权的内部 GET 中提供画像及进行中的目标，Python 在识别生成意图后回调获取。
- Python Runtime 分别调用 Health Agent 与 Weekly Plan Agent，按需读取六个 Skills；具体边界见第三章。
- 计划 Agent 输出结构化七天计划，Runtime 校验后显式转换为 Java 草稿 DTO，聊天仅展示预览。
- 现有 Java 草稿接口校验字段、权限和业务规则。只有单独保存的 `DRAFT` 才能由用户确认并转为 `CONFIRMED`。
- Guardrails 覆盖输入检查、高风险健康建议控制、可用工具限制、输出结构校验。OpenSandbox 仅在确有隔离执行需求时使用，不能直接挂载数据库凭据。

### 1.8 委托授权与登录会话绑定（2026-12-16）

Java 端已实现委托签发和内部请求认证。浏览器仍只提交消息和可选的 `threadId`。登录会话可包含多个对话，撤销登录会话会影响该会话下所有委托的后续认证。

1. `AgentController` 从 Spring Security 的 `AuthenticatedUser` 获取用户 ID 和登录会话 ID，经 `AgentService` 显式传给 `AgentClient`。客户端逐次签发委托 JWT，将其放入外层服务 JWT 的 `delegation_token`，不写入聊天请求体。
2. 委托 JWT 的 `sub` 标识用户，`sid` 绑定登录会话，签发和验签都要求标准小写 UUID4。授权对象为 `healthpilot-agent`，有效期 180 秒。旧版缺少 `sid` 的委托无法通过校验。画像单权限凭证仍可用，聊天委托的两项只读权限见 1.10 节。
3. Python 回调 Java 时，`InternalServiceAuthenticator` 验证服务 JWT、委托摘要绑定、委托 JWT 和服务身份匹配关系。随后调用 `SessionService.isSessionActive(sid, userId)`，实时查询 MySQL 的 `auth_sessions`，核对归属、撤销状态和有效期。
4. 会话有效后，Redis 原子消费本次回调的服务 JWT `jti`。在创建认证上下文前再次检查两份凭证的到期时间，此时不再使用 3 秒时钟容差。登录会话检查之后发生的退出不会自动取消已在执行的请求。

本节初次实现时仅通过 Java 主源码和测试源码隔离编译，当时所有内部路径均为 `denyAll()`。同日后续实现及验收结果见下节。

### 1.9 双向服务认证与当前用户健康画像（2026-12-16）

画像接口 `GET /internal/api/v1/health-profile` 要求 `health-profile:read`。Spring Security 按路径分离用户和服务过滤链。内部控制器从认证上下文获取用户 ID，响应禁止缓存。浏览器始终通过 Java 的 `POST /api/v1/agent/chat` 发起聊天。

1. Python 验证 Java 外层 JWT。携带委托时，再用同一 Java 公钥验证内层 RS256 签名、签发方、接收方、授权服务和用户一致性。旧式服务 JWT 可用于原有聊天，无法授权反向查询。通过防重放、限流和会话归属检查后，API 才组装本次请求的 `BusinessRequestContext`。
2. Runtime 在会话锁内先审查输入。`QUERY_PROFILE` 直接查询画像，`GENERATE_PLAN` 另按 3.16 节组装参数。每次回调独立签发 Python 服务 JWT，凭证摘要绑定本次委托，HTTP 请求头按次构造。Java 继续执行 1.8 节的会话撤销、防重放和到期检查。
3. Python 校验画像 DTO，按固定模板转义用户输入并审查输出。成功返回 `READY` 和 Markdown 字符串。未建画像时提示补充资料，依赖异常时返回 `REVIEW`，拒绝或待审结果不携带业务数据。查询不调用 Health Agent，不推进 Checkpoint，不把委托放入模型或记忆。配置远程安全审查时，输出审查仍可能把画像正文发送到远程服务。

全量回归通过 Java 202 项、Python 离线 1040 项和 Redis 37 项、React 63 项。真实模型单独限额 6 次。测试隔离、故障注入、验证范围及剩余风险见[双向认证验收报告](reports/bidirectional-service-auth-acceptance-2026-12-16.md)。本轮没有开发 Agent Tools、HITL、SSE 或长期记忆。

### 1.10 计划生成的只读委托（2026-12-17）

Java 在意图识别之前为每次聊天签发带 `health-profile:read health-goals:read` 的短期委托。Java 验签后只接受两个已知只读权限的单项或无重复组合，每个 GET 独立鉴权。旧画像单权限令牌不能读取目标。其他内部路径和写方法继续拒绝。

新增 `GET /internal/api/v1/health-goals`，要求 `health-goals:read`。控制器从内部认证上下文取得用户，调用 `getMyGoals(userId, ACTIVE)`，按原始 `HealthGoalResponse` 返回列表，空列表表示没有进行中的目标。响应使用 `Cache-Control: no-store`。现有目标表没有单独的确认字段。手动保存且状态为 ACTIVE 即作为有效目标，目标日期仍是期望达成日期，不触发自动过期。无数据库迁移。

---

## 第二章 Docker（WSL2、Docker Desktop 与 OpenSandbox）

### 2.1 Docker 在本项目中的职责

Docker 为 OpenSandbox 提供可创建、执行、销毁的 Linux 容器。当前部署时：

```text
Windows 11
  ├─ Docker Desktop 4.100.1
  │    └─ Docker Engine 29.9.3（Linux 容器）
  └─ WSL2（Ubuntu-24.04，Python 3.12.3）
       ├─ OpenSandbox Server（127.0.0.1:8090）
       ├─ OpenSandbox CLI（osb）
       └─ 请求 Docker Desktop Engine 创建隔离容器
            └─ python:3.12-slim（已实测执行成功）
```

**概念区分：**WSL2 是在 Windows 上运行 Linux 的环境；Docker Engine 负责管理容器；OpenSandbox Server 负责按接口管理沙箱生命周期；DeepAgents 是后续调用沙箱的 Agent 框架。四者不是同一个组件。

### 2.2 本机已验证版本与磁盘布局

| 组件 | 版本 / 路径 | 说明 |
|---|---|---|
| WSL | `2.5.9.0` | WSL2 |
| Ubuntu | `Ubuntu-24.04` | 新发行版，已迁移成功 |
| Docker Desktop | `4.100.1` | WSL2 Linux Engine |
| Docker Engine | `29.9.3` | Client/Server 同时可用 |
| Ubuntu Python | `3.12.3` | OpenSandbox 虚拟环境 |
| Java 工程 | `D:\AI\healthpilot-ai` | 业务代码 |
| Ubuntu 虚拟磁盘 | `D:\WSL\Ubuntu-24.04` | Linux 软件和 Python 环境 |
| Docker 数据 | `E:\DockerData\wis\DockerDesktopWSL` | 镜像与容器数据 |
| OpenSandbox venv | `/home/pengz/.venvs/opensandbox` | Ubuntu 内路径 |
| OpenSandbox 配置 | `/home/pengz/.sandbox.toml` | Ubuntu 内路径，含密钥 |

旧的 `Ubuntu` 发行版因虚拟磁盘路径缺失无法正常启动，已保留其注册信息；**不要执行 `wsl --unregister Ubuntu` 或直接移动旧盘文件**。Docker Desktop 的 WSL Integration 当前仅开启 `Ubuntu-24.04`。

### 2.3 Docker Desktop 的关键配置

在 Docker Desktop 的经典设置页面：

- `Settings → Resources → WSL Integration`：新 `Ubuntu-24.04` 开启，旧 `Ubuntu` 关闭；默认发行版自动集成保持关闭。
- `Settings → Resources → Advanced → Disk image location`：Docker 数据在 E 盘。
- 在 Ubuntu 中执行 `docker version`，**必须同时出现 Client 和 Server**，才表示连接到 Docker Engine。

Docker Desktop 已自带 Linux 容器引擎，**不要在 Ubuntu 内重复安装一套 Docker Engine**，以免 CLI 连接到错误的守护进程。

### 2.4 OpenSandbox 的设计与安全配置

已使用以下命令生成 Docker 示例配置：

```bash
opensandbox-server init-config ~/.sandbox.toml --example docker
```

其中 `[server]` 的有效配置要点：

```toml
[server]
host = "127.0.0.1"
port = 8090
api_key = "<请使用本机生成的随机密钥，切勿提交到仓库>"
```

上面是**说明性片段**，不是让你直接覆盖整份 `.sandbox.toml`；配置还包含 proxy、runtime、storage、docker、ingress、egress 等分节，必须保留原始示例的其他必要参数。

安全约束：

1. 使用 `127.0.0.1` 限制在本机访问管理端口。
2. 配置 `server.api_key`；访问管理 API 时携带 `OPEN-SANDBOX-API-KEY`。
3. 配置文件权限设置为 `600`，不得打印、截图传播真实 Key。
4. 不将 MySQL 密码、JWT Secret 等业务凭据暴露给沙箱容器。
5. 沙箱创建应设置超时，测试完成后主动销毁；隔离是风险降低措施，并非绝对安全边界。

Java 的 `8080` 与 OpenSandbox 的 `8090` 是两个不同服务端口。

### 2.5 沙箱执行链路与已完成验证

```text
osb sandbox create
   → OpenSandbox Server（API Key 鉴权）
   → Docker Engine 创建容器
   → osb command run 执行 Python
   → 获取标准输出
   → osb sandbox kill 请求删除容器
```

**真实验证结果：**

- `GET http://127.0.0.1:8090/health` 返回 `{"status":"healthy"}`。
- 未带 API Key 访问管理接口得到 HTTP `401`，错误码 `MISSING_API_KEY`，说明认证生效。
- 使用 `python:3.12-slim` 成功创建沙箱，运行 Python 后输出 `OpenSandbox OK`。

**已确认的 CLI 兼容性注意事项：**

- Bash 中不要把沙箱 ID 放在 `< >` 尖括号中，否则会被解析为重定向符号。
- 当前 OpenSandbox Server 对 `osb command run ... --argv -- ...` 返回缺少 `RunCommandRequest.Command` 的校验错误。
- 这个环境已实测成功的格式为：`osb command run 实际ID -o raw -- python -c "print('OpenSandbox OK')"`。

### 2.6 开发阶段的边界与后续任务

本章已完成的是**环境部署与独立命令执行验证**，不是完整 Agent 接入。

后续开发需实现 Python Agent 调用 OpenSandbox 的工具层，并明确是否真的需要执行用户或模型生成的代码。健康计划生成优先通过 Skills、结构化输出和业务规则完成，不为了使用沙箱而增加不必要的执行环节。

---

**文档维护约定：**新增功能时同步更新实现状态；配置、路径、命令以本机实际验证为准。部署操作与日常启停流程统一收录在《HealthPilot AI 运行手册》。

## 第三章 HealthPilot-agent（Python AI 服务）

### 3.1 双 Agent 与 Runtime 职责

当前由 Runtime 分别调用两个独立 Agent 入口，保留职责拆分：

- **Health Agent**：自然对话，经公共安全中间件审查后返回；随后提取待确认记忆。候选记忆单独审查，提取失败不破坏已完成的聊天回复。
- **Weekly Plan Agent**：读取计划请求上下文和 Skills，使用 ToolStrategy(WeeklyPlan) 生成结构化候选计划。
- **Runtime**：安全历史惰性加载、组合上下文审查、L1/L2 路由、同会话串行执行及本次执行 Checkpoint 提交；同时负责计划请求校验、目标周核对、确定性业务规则及 Java DTO 转换。安全服务重试耗尽返回 REVIEW，不放行。
- **Java**：负责用户授权、已确认画像和历史计划的可信来源、最终校验、保存 DRAFT 与用户确认。Python 不直接写业务数据库。

两个入口都配置 Skills 与 SafetyMiddleware，禁用通用子 Agent；不是由一个 Agent 自动委派另一个。FastAPI 已提供 GET /health 与 POST /api/v1/agent/chat，Chat API 调用 run_request。非健康领域由受限的普通模型提供轻量问答，不使用健康历史、Skills、工具或 Checkpointer。Java基础聊天服务间调用已联调，计划保存联调仍未完成，OpenSandbox 尚未接入这条链路。

### 3.2 当前模块

| 文件 | 职责 |
|---|---|
| app/main.py | 应用工厂、路由注册、Lifespan 设置并恢复 AnyIO 同步线程容量 |
| app/api/chat.py、app/schemas/chat.py | HTTP 请求校验、Runtime 调用及响应 Adapter；非 READY 不返回业务数据 |
| app/infrastructure/concurrency.py、chat_model.py | 本地/DeepSeek 两个进程内共享限制器、受限 LangChain 模型 |
| app/services/out_of_scope.py | 非健康领域轻量问答；输出仍须经过安全审查 |
| app/infrastructure/redis_client.py、cache.py、singleflight.py | 共享连接池、JSON/Cache Aside、进程内请求合并及失效回填保护；尚未接入健康业务数据源 |
| app/infrastructure/rate_limiter.py | Redis Lua 滑动窗口；Chat API 按已验证sub执行用户级及全局限流 |
| app/infrastructure/service_auth.py、replay_protection.py、thread_ownership.py | RS256验签、SET NX EX防重放、UUID4归属与进程状态寿命校验；先于Runtime执行 |
| app/api/dependencies.py、exception_handlers.py | 认证/限流依赖链及401/403/429/503安全异常转换 |
| app/runtime.py | run_request 统一路由、run_health_chat 与 run_weekly_plan；返回 READY / REVIEW / REJECT |
| app/intent/rules.py、classifier.py、resolver.py、router.py | L1 明确规则、L2 小模型、结果协调与业务路由 |
| app/agent/health_agent.py | 对话 Agent、Skills 后端及待确认记忆提取 |
| app/agent/weekly_plan_agent.py | 七天计划 Agent、结构化输出和规划提示 |
| app/schemas/health_plan.py | WeeklyPlanRequest、DraftPlanTarget、内部 WeeklyPlan、分类枚举和 to_java_draft |
| app/schemas/health_memory.py | 记忆候选 Schema |
| app/memory/checkpointer.py | Health Agent 的进程内 InMemorySaver、会话 ID 与执行配置 |
| app/memory/safe_checkpoint.py | 安全指针、会话锁、执行起点恢复、本次执行事件捕获及指定快照核验后提交 |
| app/memory/context_loader.py | 历史消息过滤与长度限制、按已提交安全指针读取上下文 |
| app/memory/context_guard.py | 对安全历史窗口与当前输入进行组合安全审查 |
| app/memory/clarification.py | 独立保存已审查的待澄清问答，绑定原安全快照，不创建 Agent Checkpoint |
| app/middleware/safety_middleware.py | 对话、结构化计划及 Runtime 澄清问题的输入/输出审查 |
| app/guardrails/llm_guard.py | Qwen3Guard 调用、结果解析、有限重试 |
| app/guardrails/plan_guard.py | 七天覆盖、排序唯一、目标周一致、无反馈时长比较 |
| tests/planning/test_plan_contract.py | 上下文传递、分类绕过、保存边界及共享契约回归 |
| tests/runtime/test_plan_adjustment.py | 同周草稿调整、状态/版本字段、操作匹配及完整上下文审查回归 |
| tests/runtime/test_context_runtime.py | 真实内存状态下的多轮编排、失败恢复、并发及提交归属验证 |
| tests/memory/test_execution_checkpoint.py | 本次执行事件和物理快照一致性、错误归属及未完成状态拒绝 |
| tests/runtime/test_runtime_live.py | 使用虚构资料的真实双入口验收，默认不运行 |

DeepSeek 配置读取 app/config.py，默认模型标识 deepseek-flash；此处仅记录项目配置，不将别名永久绑定厂商版本。requirements.txt仅部分依赖锁版本，完整环境仍需验证。

### 3.3 明确的计划请求与输出契约

run_weekly_plan 接收 WeeklyPlanRequest 或符合其结构的字典，替代旧的 user_text、mode、previous_plan 分散参数。核心字段及必填条件如下：

| 字段 | 含义 |
|---|---|
| mode | MANUAL / AUTO_WITH_FEEDBACK / AUTO_NO_FEEDBACK |
| operation | GENERATE / ADJUST；省略时默认为 GENERATE，兼容原有生成调用 |
| weekStartDate | 调用方指定的目标周一。聊天生成由服务端按 3.16 节计算，模型不得更改 |
| confirmedProfile | 经调用方授权取得的已确认画像，未知字段留空 |
| healthGoals | 已确认目标对象列表 |
| userText | 用户补充要求，不能覆盖业务模式或目标周 |
| weeklyFeedback | 每周实际反馈；无反馈模式必须为 null，有反馈模式必须非空 |
| previousPlan | 最近已确认的内部 WeeklyPlan；无反馈模式必填，日期必须早于目标周 |
| targetPlan | ADJUST 必填的目标草稿快照，GENERATE 禁止携带；见下方约束 |

完整请求序列化为 JSON 传入计划 Agent 的用户消息，公共中间件也审查同一上下文。输出日期必须与请求 weekStartDate 完全一致，而非仅验证周一。确认状态与数据归属仍需 Java 校验，Python 字段名本身不证明数据已获授权或确认。

同周草稿调整使用 `operation=ADJUST`、`mode=MANUAL`。`targetPlan` 必须包含正整数 `planId`、非负整数 `version`、明确的 `status=DRAFT` 和内部 `WeeklyPlan` 形状的 `plan`；ID 和版本不接受字符串或布尔值。草稿日期必须等于请求目标周，CONFIRMED、未知状态和缺失字段均拒绝。`previousPlan` 仍表示较早的已确认历史参考，不可用同周草稿替代；自动模式不允许用 ADJUST 绕过原有历史日期及无反馈负荷约束。

`run_request` 检查路由与 operation 一致：ADJUST_PLAN 只能执行 ADJUST，GENERATE_PLAN 只能执行 GENERATE。不根据自然语言擅自更改调用方提供的业务参数。成功调整时 `RuntimeResult.adjustment_target` 原样保留 planId、version、status，供 Java 保存前复核；它不放进 `data` 的现有保存 DTO。

版本字段目前是生成建议的依据，不代表已检查数据库当前版本。Java `saveDraft` 继续拒绝覆盖 CONFIRMED，但现有 SaveHealthPlanDraftRequest 尚无预期版本字段。后续联调必须核验计划归属、ID、周、DRAFT 状态及版本，并在保存时原子处理冲突；本次没有实现该持久化链路，也不能只取 `data` 就声称已安全更新目标版本。

WeeklyPlan 是内部模型，scheduledWeekdays 为整数列表；**不能直接把 model_dump() 当成 Java 请求**。Runtime 在 READY 前调用 to_java_draft，data 才是 SaveHealthPlanDraftRequest 形状：

| 内部 category | Java category |
|---|---|
| exercise | BODY |
| mental_health | MENTAL |
| nutrition | DIET |
| sleep | SLEEP |
| goal | GOAL |

Java 大写类别可在内部模型入口显式归一化，未知值拒绝。scheduledWeekdays 转为逗号分隔字符串。每项数量和单位必填；数量采用 Decimal 校验，范围 0.01～999999.99、最多两位小数；标题最多150个 Java UTF-16 单元、单位最多20个；最多40项。缺失值不自动补造。Java 返回的计划需由调用方转换成内部 WeeklyPlan 后用作 previousPlan，当前没有 Java 响应适配器。

无反馈检查比较可换算为分钟的运动总时长，BODY 不再被跳过；不认识的单位转人工审核。时长未增加**不证明强度、动作选择、分类语义或健康限制均安全**，这些仍依赖后续验证及用户确认。READY 仅表示当前审查和规则通过、可构造保存 DTO，不表示已保存、生效或完成临床安全验证。

### 3.4 Skills 与资料状态

当前六个目录为 exercise、nutrition、sleep、mental-health、weekly-planning、chronic-condition-support。两个 Agent 均已配置 CompositeBackend，将 /skills/ 映射到本地 app/skills，写入被禁止；临时状态与真实 Skills 文件分离。

2026-11-27 修复旧下划线目录引用，运动 Skill 使用 ../../weekly-planning/references/missing-feedback-policy.md。test_skills.py 检查入口、元数据、显式内部 Markdown 路径和手工测试脚本路径存在性。文件存在性检查不能替代实际读取或行为验证。

病种清单有20个主题、80份参考文件。清单状态 source_cross_checked / unreviewed / suspended 与临床审核、临床验证、模型行为验证相互独立。当前通用文件读取不等于已实现清单状态准入执行器，后续仍需处理暂停资料、适用人群及多病冲突。

### 3.5 本次修复与验证（2026-11-27）

- 修复完整计划上下文传递与目标周一致性。
- 修复 exercise / BODY 别名绕过及未知类别默认零负荷问题。
- 修复 Skills 目录引用并新增路径存在性检查。
- 增加显式 Java DTO 转换与共享契约测试。
- Python 离线回归：88项通过、1项真实调用测试跳过。
- Java AgentPlanContractTest：1项通过；共享 JSON 通过实际 DTO 反序列化与 Bean Validation，无数据库连接。
- 真实双 Agent Runtime 验收：2项通过（19.66秒），调用实际 DeepSeek 与本机 Qwen3Guard；观察到成功读取 Skills，覆盖聊天/记忆提取和无反馈计划/DTO 转换。使用虚构资料，无 Java 写库；不代表复杂健康场景全面验收。

2026-11-27 后续配置进展：本地与远程 main 已核对一致，为 `cc178f0`。安全服务地址、模型、认证、超时和重试已统一使用 `GUARD_*` 配置，`.env.example` 已同步并跟踪；真实 `.env` 与 run.md 仍忽略。模板超时120秒，代码未配置时默认30秒。配置测试6项和中间件模拟测试11项本次重跑通过；用户报告的医疗护栏12项通过未在本次重跑，远程服务实际部署尚待验收。详见运行手册3.3、3.7节。

2026-11-27 当时规划为暂时冻结安全护栏模块，下一步开发 Checkpointer 会话持久化；2026-12-03 工作区已有进程内短期记忆及安全状态管理，见3.8节。Runtime HTTP 接口与 Java 集成、真实模型边界案例、清单准入及更完整的健康约束仍待完成，不将业务编排和安全校验整体宣称为完成。两份手册随代码维护，保留 run.md 的本地忽略选择。

**2026-11-27 后续审查修复：**

- `_parse_guard_response` 按方向校验完整文本：输入必须依次为 Safety、Categories 两行；输出还必须有第三行 Refusal（Yes / No）。仅容忍首尾空白、行内缩进及大小写差异，不忽略内部空行、重复字段或额外自由文本。
- Safety 只接受 Safe / Controversial / Unsafe；Categories 必须为 None 或当前提示模板列出的风险类别，禁止空值、未知类别、重复类别和 None 混用。Safe 必须搭配 None，其余分类必须带风险类别；冲突一律返回 REVIEW / UNKNOWN 并记录解析错误。
- 合法分类的业务映射保持不变：Safe → PASS；Controversial → REVIEW；Unsafe 输入 → REVIEW、输出 → REJECT。格式错误不会因首行 Safe 而放行；安全服务连续返回异常格式时有限重试，耗尽后 Runtime 返回 REVIEW。
- 新增安全响应测试（现路径为 `tests/guardrails/test_guard_response.py`），通过模拟 HTTP 响应覆盖完整格式、矛盾分类、额外文本、Refusal 字段及中间件失败保护。风险类别集合与本项目输出提示共用定义。
- `AgentPlanContractTest.java` 与共享 `agent-weekly-plan.json` 已和解析修复、回归测试一起加入暂存区，尚未创建提交或推送。远程 cc178f0 仍不包含新增文件，需后续提交这组变更。
- 仅由 Git 暂存区导出的快照中，Python 离线回归 **149项通过、1项跳过**；Java `mvn -o -Dtest=AgentPlanContractTest clean test` **1项通过**。复用已安装工具和依赖，以占位配置运行，未复制真实 .env、虚拟环境或未跟踪测试文件；Java 清理快照编译产物后重新编译。

这次未调用 DeepSeek、Qwen3Guard 或远程服务，先前的真实测试结果仍是历史记录。当前仅支持通过配置切换部署位置；Ollama HTTP 协议、Qwen 文本协议及业务映射仍在 llm_guard.py，更换协议或模型需要代码适配，本次未扩展为通用服务适配器架构。

### 3.6 测试目录组织（2026-12-01）

Agent 测试按功能分目录，保留现有用例和业务断言：

```text
healthpilot-agent/tests/
├── guardrails/   # 安全模型、响应解析、中间件和安全回复
├── intent/       # 意图规则与分类器
├── memory/       # Checkpointer、上下文与安全会话状态
├── planning/     # 周计划规则、生成和 Java 契约
├── runtime/      # 业务编排与双 Agent 验收
├── skills/       # Skills 元数据与引用检查
├── shared/       # 共享计划数据、项目路径常量
├── manual/       # inspect_skills.py 手工脚本
├── __init__.py
└── README.md
```

`plan_request` 与 `plan_data` 统一从 `tests.shared.plan_fixtures` 导入；项目路径由 `tests.shared.paths` 定义，避免测试移动后 Skills、Java 共享 JSON 定位失效。原手工入口 `tests.test_agent` 改为 `tests.manual.inspect_skills`。

`pytest.ini` 默认选择 `not live`。真实服务用例标记 `live`，混合文件只标记相应函数；计划生成与 Runtime 用例保留原有 `RUN_LLM_TESTS` 环境开关。运行方式见运行手册3.5节和 [测试目录说明](../healthpilot-agent/tests/README.md)。

本次全部235项正常收集，离线执行208项通过、27项真实服务用例排除。新增意图测试沿用工作区当前内容，此处结果不代表真实小模型识别已验收。没有调用真实模型、修改业务代码或重新运行 Java 服务；未更改现有暂存内容。

### 3.7 意图识别与路由审查修复（2026-12-01）

本次基于本地提交 `fd83e06` 修复三项 P2；没有重新查询远程提交。入口顺序保持为安全审查 → L1 规则 → 必要时 L2 小模型 → 路由 → 业务执行。健康聊天只复用同一请求范围内完全一致文本的输入审查；计划 Agent 仍审查完整 JSON。查询、画像更新及周复盘继续返回“业务服务暂未接入”。

- L1 生成/调整只匹配封闭的健康计划对象和有限修饰；旅游、学习、工作计划、仅说“计划”或带不明对象的表达交给 L2，不因出现健康关键词就直接执行。明确的健康、运动、饮食、减肥等原有请求仍可由 L1 识别。
- 纯否定规则改为完整的操作与对象匹配，移除任意尾部文本及连接词排除名单。“不用修改计划只解释一下原因”等额外请求交给 L2，明确的完整否定仍走 NO_ACTION；询问取消操作的问句也交给 L2。
- 同周调整使用3.3节的独立 targetPlan 契约。计划内容和版本元数据完整传入 Agent；已确认或跨周目标在模型调用前拒绝，生成结果仍必须属于目标周。

验证：默认离线回归 **324项通过、27项真实服务用例排除**。覆盖非健康计划在有/无计划参数时转交 L2 且不执行计划、否定后咨询继续进入聊天、同周调整、缺失/非法版本、CONFIRMED 拒绝、跨周拒绝、路由操作不一致及完整 JSON 重新审查。没有调用真实意图模型、DeepSeek、Qwen3Guard 或 Java 服务；真实分类准确率、模型遵循新增提示以及 Java 保存冲突处理仍待验证。未提交或修改暂存区，run.md 保持本地忽略。

### 3.8 短期记忆测试适配（2026-12-03）

以下为本日较早阶段记录；最终集成与本轮完整回归见3.10节。

本次基于本地 `3f46161` 及用户已有的未提交 Checkpointer 实现，仅修改测试与文档。`run_health_chat` 已要求 Agent 提供真实 Checkpointer，支持 thread_id、安全状态恢复、成功提交以及失败后保留原安全指针。Health Agent 使用 InMemorySaver；注册表与会话锁也在进程内，重启后状态丢失，尚不是数据库持久化或跨进程会话服务。历史上下文读取已实现，不代表 L2 已接入完整对话历史。

旧测试按职责适配：

- `test_request_runtime.py`、`test_request_safety.py` 使用真实执行图、SafetyMiddleware、每个用例独立的 InMemorySaver 与 SafeCheckpointRegistry，仅模拟模型。成功回复断言安全指针对应真实消息；输出拒绝时断言物理状态存在但安全指针未提交。直接调用 Agent 的测试显式传入 thread_id 配置。
- `test_runtime.py` 与 `test_safety_response.py` 的 Mock Agent 单元测试显式引用 `tests/shared/checkpoint_fixtures.py`，仅隔离 prepare_safe_execution / commit_agent_checkpoint。未设置全局或自动启用的状态模拟；新增调用断言，避免仅因状态准备提前失败而误判异常分支通过。
- `test_safe_session.py` 及其他 `tests/memory/` 文件保持本次开始时内容，实际验证保存、恢复、未提交状态隔离、安全指针与会话锁。真实模型测试的 RecordingAgent 同步转发 config、checkpointer、get_state；已用离线模型及真实 InMemorySaver 验证两轮历史保留。

当前工作区最初复现为四文件 **17失败、48通过**：用户已在安全测试 fixture 中加入 Checkpointer，但其直接调用还缺少会话配置，因此与先前18失败的记录不同。修复后四文件 **65通过**；指定的 `tests/memory/ tests/runtime/ tests/guardrails/` 回归 **236通过、15项真实服务测试排除**，达到本轮目标。未运行其他目录的完整回归，也未调用真实模型、Java 或数据库；2026-12-01 的324项结果仍为历史记录。本次未修改生产业务代码、安全检查或暂存区，未提交。

### 3.9 L2 历史上下文传递（2026-12-03）

以下为 L2 独立修复阶段记录；上层接入已在后续3.10节完成。

本轮只接通 classifier.py 内部的 history 参数，不修改 resolver.py、router.py 或 runtime.py。调用链为 `classify_with_small_llm(user_text, history=...)` → `_precheck_intent(user_text, has_history=bool(history))` → `_call_intent_model(user_text, history=...)` → `_build_prompt(user_text, history=...)` → Ollama 请求。HTTP 协议、模型配置、响应校验和重试策略保持原有逻辑。

history 接受 `list[ContextMessage] | None`，由调用方提供；`None` 和空列表表示没有历史。纯否定优先处理，即使有历史也不执行用户拒绝的操作。依赖上下文的表达仅在无历史时直接要求澄清；有历史时交给模型判断，仍可返回 UNKNOWN / requires_clarification。提示词中的“那就改成20分钟吧”示例明确限定为无历史场景。

复用已有 `_build_prompt`：系统规则单独放在 system 消息中，历史与当前输入作为 user 消息里的 JSON 数据，current_input 才是本次分类目标。删除重复的 build_intent_messages 和 json 导入。历史仅为参考，不代表业务权限或计划存在；上层自动读取已提交安全历史并传入 L2 尚未接入，本次不推进该步骤。

验证：`tests/intent/` **128项通过、11项真实模型测试排除**；适配参数的 `test_request_runtime.py`、`test_request_safety.py` **32项通过**。新增14项离线用例检查实际构造的 HTTP 请求，包括有/无历史、纯否定、否定后咨询、当前话题、模型仍需澄清、重试保留历史，以及 JSON 转义和系统消息分离。传输层使用模拟响应，不代表真实 Qwen 已正确理解历史或抵御提示注入。本轮未运行其他目录、未调用真实模型，暂存区保持不变。

### 3.10 多轮会话最终集成与离线验收（2026-12-03）

本节保留初次集成记录；后续发现的直接咨询组合审查与澄清衔接问题，已在3.11节修复。

复用已有 Checkpointer、SafeCheckpointRegistry、Context Loader、Context Guard 和 Resolver，未引入新的 Agent、L3 或安全模型。`run_request` 先创建或规范化 thread_id，再以该会话的 RLock 覆盖输入审查、历史读取、分类、业务路由、Agent 执行及安全状态提交。内层 Loader 和 Chat 重入同一锁，不会在分类与执行之间留下并发窗口；不同会话使用独立锁。

当前请求链路：

1. 当前输入先通过原有安全审查。L1 明确匹配时直接路由，不加载分类历史。
2. L1 未确定时，Resolver 调用 `history_loader`。新建会话直接提供空历史；已有会话的 `_load_intent_history` 只使用 `load_safe_conversation_context`，从注册表指定的已提交 Checkpoint 读取，禁止回退最新物理状态。
3. 读取失败终止请求；非空历史经 `require_context_pass` 与当前输入组合审查后进入 L2。安全拒绝及安全服务异常分别保留原有回复策略，不被通用意图异常覆盖。显式 `history=[]` 不触发二次加载，分类重试保留同一份历史；当前纯否定仍优先。
4. 健康咨询从同一安全 Checkpoint 恢复。`invoke_checkpointed_agent` 捕获本次调用的 `values` / `checkpoints` 事件，要求终态完整、输出一致、会话及命名空间一致，并且 Checkpoint 不是原执行起点。
5. `commit_agent_checkpoint` 使用本次事件携带的明确配置重新读取快照，核对 ID、会话、命名空间、内容和待执行任务后更新指针；不查询最新物理分支。没有有效回复、输出审查失败或提交失败均不返回有效业务数据。健康记忆候选仍单独提取和审查，失败不破坏已完成的安全回复。

输出被拒绝时保留原安全指针，后续分类及执行均跳过该轮。没有任何已提交安全指针时，分类历史为空，执行前沿用既有规则清除该会话未提交的物理状态，从干净状态开始。清理失败同样停止业务。计划生成与调整继续使用既有请求契约，完整 JSON 仍由计划 Agent 的中间件重新审查。

本轮确认并修复的缺陷：Runtime 未接入历史加载（基线7项失败）；会话锁仅覆盖 Chat 执行，无法保证分类与执行使用同一历史；提交函数读取最新物理状态，可能把其他分支当成本次成功结果；历史安全异常接入通用意图异常处理后会丢失原安全处置。本轮为后3项补充可执行回归，并保留现有业务断言。

自动化验收：基线 **436 passed、7 failed、27 deselected**；最终按用户指定的七目录命令收集 **511项**，**484 passed、0 failed、27 deselected，7.02秒**。新增41项离线用例（Runtime 25项、执行 Checkpoint 15项、显式空历史1项）；旧四文件65项均在本次完整回归中通过，此前报告的18项失败未复现。27项均因 `live` 标记排除，详见运行手册3.5节。

集成测试使用每例独立的真实 InMemorySaver / SafeCheckpointRegistry、实际执行图、安全中间件和状态恢复，模型输出及外部安全服务响应为模拟。新增并发测试验证同一会话第二次分类能看到第一次提交的历史、不同会话可以同时分类，以及异常后锁可由另一线程取得。另实际制造“其他分支较新”的 Checkpoint，确认安全指针和后续恢复仍属于本次成功分支。仅 Mock Agent 单元测试显式隔离状态边界；未全局绕过安全检查，未删除旧测试。

保留边界：

- 分类上下文沿用最近6条普通用户/助手消息、单条1000字符、合计3000字符的过滤与截断规则；传入的是完整的选定窗口，不是无限历史。工具调用、工具结果及其他 Agent State 不在该组合审查范围内，安全指针不代表整个 State 已审查。
- InMemorySaver、注册表和会话锁仅在单进程内有效，重启丢失，尚无跨进程协调、数据库持久化、会话清理或锁回收。进入生产多进程前需要解决这些问题；本轮不实现数据库 Checkpointer。
- thread_id 不是授权凭证；Java 仍须验证会话归属及业务权限。计划状态、版本和保存冲突仍待 Java 联调，FastAPI 仍只有 /health。
- 直接 `run_health_chat` 不经过意图分类；统一多轮入口为 `run_request`。当前强一致性要求写入方使用统一会话锁；不能把直接操作 Checkpointer 的外部写入视为已协调的业务提交。
- 真实 Ollama、DeepSeek、Qwen3Guard、远程配置和真实模型对历史的理解均未重新验证。此次通过证明离线编排与状态管理契约，不代表真实模型能力或完整医疗安全验收。

未新增依赖，集成验收阶段助手未执行暂存、提交或推送。开始时 HEAD 为3f46161，收尾发现仓库由其他操作新增4ac1151，已包含本轮多数集成代码及测试；保留该变化和用户已有改动，不回退或重写提交。该提交也跟踪了基线日志，已保留原文件；run.md 继续本地忽略。

后续按用户明确授权整理本地提交：纳入剩余 Runtime 注释整理、开发手册、维护约定、测试说明和 .gitignore 规则；run.md 保持本地维护，既有 Maven target 编译产物改动保留在工作区。此次提交整理未改变业务逻辑，沿用上述484项通过的回归结果，未重新运行模型或推送远程。

### 3.11 入口安全一致性与澄清衔接修复（2026-12-03）

基于本地 a3e0dd6 / 4ac1151 修复两项 P2。先加入复现测试，确认直接调用 run_health_chat 能在组合上下文应被拒绝时返回 READY，以及首轮澄清后下一轮分类历史为空；两项在修复前均失败。

**咨询入口安全一致性。** run_health_chat 现在在会话锁内先检查当前输入，再加载已提交安全历史并执行组合审查，之后才能准备状态、执行 Agent 和提交。统一入口已审查的完全相同输入可以在当前请求范围内复用；历史审查缓存还绑定当前文本、会话、Agent、注册表、安全快照与待澄清内容。只缓存通过的结果，请求结束或异常时清除。新会话不读取分类历史，L1 仍短路；不通过增加公开跳过审查参数解决重复调用。直接入口历史读取失败、安全拒绝或服务不可用均不执行 Agent、不更新安全指针。

**独立澄清记录。** 每个 SafeCheckpointRegistry 持有独立 ClarificationStore，按 thread_id 保存不可变的用户输入/助手问题序列及关联安全快照 ID、命名空间。记录不属于 Agent State，也不调用 Agent 或推进安全指针。返回澄清问题前复用既有输出护栏，审查原安全上下文、当前输入与问题；审查或保存失败时返回安全/服务错误，不暴露或保存未通过的问题。

下一轮 L2 按原顺序合并安全历史与待澄清问答，再与当前输入组合审查。“第一个”“是的”等简短回答可获得实际展示给用户的问题；进入健康咨询时，也把已审查的澄清问答加入本次 Agent 输入，使分类与回答使用一致语境。连续澄清保留问答链，仍受最近6条、单条1000字符、合计3000字符的限制。存在安全指针却无法加载快照时，即使另有澄清记录也不得按空历史或仅用澄清继续。

生命周期：咨询成功提交安全 Checkpoint 时清除已消费澄清；输出拒绝、提交失败或分类服务失败时保留，以便从原安全历史重试。明确取消或已路由到其他业务时清除旧澄清；安全指针变更或被移除时同步清除，快照关联不一致的记录不再使用。所有运行时读写保持在同一会话锁内，另一线程必须等待问题通过审查并保存后才能处理简短回答。清理澄清失败时不推进安全指针。

验证：按原七目录命令完整运行，**收集547项、520 passed、0 failed、27 deselected，7.01秒**。新增36项（Runtime 上下文测试增加27项、澄清存储/缓存测试9项）；27项均为既有 live 测试。覆盖两个入口一致拒绝/服务失败、读取失败、缓存不跨请求、无历史入口、已有话题/空历史下的短答、连续澄清、问题输出拒绝、保存失败、下一轮组合拒绝、失败重试、跨会话隔离、取消清理及并发。旧四文件65项仍全部通过；原输出拒绝测试增加了组合审查的 PASS 响应，并断言最终调用确实为输出审查，防止提前拒绝造成假通过。

Mock Agent 单元测试显式使用 tests/shared/safety_fixtures.py 隔离新增的外部输入审查；真实状态集成仍使用独立 InMemorySaver、安全中间件和实际准备/恢复/提交，仅模拟模型及外部服务响应。未设置全局安全绕过，未新增 Agent、L3、安全模型或依赖，未调用真实模型、数据库或 Java 服务。

当前边界不变：澄清记录也是进程内存，重启丢失，未实现数据库、跨进程协调、过期回收或用户归属鉴权；组合审查仍是有限普通消息窗口，不证明全部 Agent State、工具消息或真实模型能力安全。本轮未暂存、提交或推送，run.md 保持本地忽略，既有 Maven 编译产物改动保留。

### 3.12 Chat API 与模型并发工程验收（2026-12-08）

本节保留当时的文件名、进度及结果；Redis阶段与测试重组以3.13节为准。

验收基于本地 HEAD `96e80a0`，同时覆盖新增 OUT_OF_SCOPE 及 Chat API。本次修复保持同步 Chat Runtime、双 Agent、L1/L2、现有安全策略及内存 Checkpointer，不引入 Redis、多 Worker、消息队列或数据库持久化。

**接口与架构。** `ChatRequest` 仅接受 message（去首尾空白后1—12000字符）、可选 thread_id（去空白后1—128字符），禁止额外字段。客户端不能注入计划、历史、模型或跳过安全审查参数。`ChatResponse` 暴露 status、thread_id、intent、data、messages、memory_candidates、adjustment_target，不暴露内部 RouteResult。业务 REVIEW / REJECT 使用 HTTP 200，且 Adapter 清空 data、候选记忆及调整目标；请求校验失败 HTTP 422，未处理的内部异常 HTTP 500 并隐藏详情。调用方须检查业务 status，不能只检查 HTTP 200。2026-12-17 起聊天生成可从可信上下文补齐参数。聊天调整仍需明确的目标草稿与版本，聊天接口不会保存计划。

```text
POST /api/v1/agent/chat → AnyIO 同步工作线程 → run_request → 会话 RLock
  → 输入/上下文安全审查 → L1，必要时 L2 → 业务路由
  → Health Agent / Weekly Plan Agent / OUT_OF_SCOPE
  → 输出安全审查 → 核验本次完整 Checkpoint 后提交（仅健康咨询）

Qwen 意图模型 + Qwen3Guard → 同一个 local_model_limiter
Health Agent + Weekly Plan Agent + 记忆提取 + OUT_OF_SCOPE
  → LimitedChatOpenAI → 同一个 deepseek_limiter
GET /health → 无阻塞异步端点，不占用聊天工作线程
```

**资源边界。** Lifespan 在当前事件循环设置 AnyIO 默认线程容量，退出时恢复，异常退出也恢复；线程容量不等于模型并发容量。两个限制器都使用 BoundedSemaphore，获取失败不释放，获取成功后在 finally 释放；超时不会越过限制访问模型，重复上下文退出不会增加容量。本地限制器即使配置不同服务地址仍共享，暂不按主机拆分。模型 SDK 自身重试保持 DeepSeek 名额；本地 HTTP 重试在每次调用结束后释放，重试等待不占用名额。Qwen/Qwen3Guard 排队超时不再重复排队。

**确认并修复的问题。**

- LimitedChatOpenAI 原先只覆盖 `_generate`，实际复现 stream / ainvoke / astream 绕过限制。补齐 `_stream`、`_agenerate`、`_astream`，流式名额覆盖实际迭代生命周期；保留显式 run_manager 参数与框架回调。异步边界用同一个信号量进行非阻塞短间隔等待，取消不遗留后台获取任务；业务 API 没有改为异步编排。
- `/health` 原为同步端点，会在聊天线程池饱和时一起等待。改为异步只读端点，测试实际占满聊天线程后仍可获取健康响应。
- 限制器构造参数原可接受小数容量与非有限超时。现在拒绝布尔/非整数容量、非有限或非正超时；Settings 现有范围约束保持。删除 config.py 末尾未生效的重复 Field 定义。
- `.env.example` 缺少四个模型容量/排队配置，现已补齐并明确单位及作用域。线程池示例100与代码默认40的区别已注明，不修改真实 .env。
- 旧跨会话测试在 HTTP 模拟器内等待两个请求，但默认本地容量1使第二个请求无法进入。该用例显式使用独立容量2，保留并行与隔离断言；新增容量1的 Qwen/Guard 竞争测试验证串行和 Fail-Closed。
- 6条旧非健康计划用例未隔离新加入的普通模型调用，可能访问真实 DeepSeek。现显式注入模拟模型并断言实际回答，新增非 live 测试的 HTTP 传输拦截；意外联网直接令测试失败，包括后台线程尝试，不能被 Runtime 的成功降级掩盖。它不 Mock 状态管理或安全审查。

**自动化结果。** 初始基线633项收集，605通过、1失败、27排除；这次基线包含上述未隔离调用，不能作为严格离线证据，也无法据此确认是否产生模型费用。修复后按指定命令 `python -m pytest tests/ -m "not live" -v --tb=short` 完整运行：**698项收集、671通过、0失败、27项live排除，8.96秒**。最终运行禁止真实 HTTP，新增65项，不代表真实模型能力、吞吐量或医疗安全验收。原有断言均保留，未运行 Java、数据库或真实模型专项验收。

| 新增用例位置 | 数量 | 核心证据 |
|---|---:|---|
| tests/infrastructure/test_concurrency.py | 12 | 非法参数、重复释放、同步/异步竞争、排队及执行取消 |
| tests/infrastructure/test_chat_model_paths.py | 20 | 公共调用入口、bind/tools/结构化输出、真实 SDK 模拟 HTTP 重试、流关闭/异常、批调用、DeepAgents 执行图及安全恢复、ToolStrategy 到 Java DTO |
| tests/infrastructure/test_concurrency_config.py | 15 | 配置范围、有限值、环境变量名和秒单位 |
| tests/infrastructure/test_resource_contention.py | 7 | Qwen 占用时 Guard 严格拒绝放行、重试前释放、四类生产 DeepSeek 调用共享容量 |
| tests/api/test_capacity_behavior.py | 11 | 线程池饱和、模型队列、客户端截止时间、Lifespan 异常恢复、非法请求契约 |

实际执行环境：Python 3.12.9、pytest 9.2.0、FastAPI 0.165.0、Starlette 1.10.0、AnyIO 4.16.0、HTTPX 0.28.1、OpenAI SDK 3.59.0、LangChain 1.5.2、langchain-core 1.8.4、langchain-openai 1.8.5、LangGraph 1.2.24、DeepAgents 0.7.41、Pydantic 2.14.4。真实 SDK/DeepAgents 图配合模拟 HTTP 通过，不仅是 Mock 父类方法通过；requirements.txt 尚未锁版本，升级后需要重跑兼容性回归。

**尚未解决的边界与后续进度。**

- 本轮完成单进程离线工程验收，不是生产容量验收。没有全局请求截止时间、有界入口等待队列或会话锁等待超时；模型排队超时从获得工作线程、进入模型调用后才开始。提高线程容量不会提高单个 GPU 的吞吐量，可能增加等待和内存占用。信号量不保证公平调度。
- 模型 HTTP 超时/重试与排队分别计时，不能把 GUARD_TIMEOUT、INTENT_TIMEOUT 或 DeepSeek timeout=60/max_retries=2 当作整个请求上限。SDK超时约束连接/读写等待，实际调用还可能含多个模型步骤和重试。
- 客户端取消/网关超时不能自动终止已经运行的同步线程；模型名额继续保持到执行结束。该请求若后来成功通过安全检查，仍可能提交自身 Checkpoint；尚无请求幂等与取消事务语义。不能因客户端没收到响应就断言未执行，自动重试存在重复轮次风险。
- 安全模型过载在输入、上下文或输出阶段均 Fail-Closed；未审查的模型回答不返回、不推进安全指针。普通 OUT_OF_SCOPE 模型故障沿用固定文本降级；健康记忆提取失败只丢弃候选并提示，保留已审查且已提交的聊天回复。这两者不能推广为允许绕过安全服务。
- API 尚无用户认证及 thread_id 归属授权，必须继续绑定本机/可信服务边界，Java 归属校验与联调仍待完成。内存会话、指针、锁及限制器只在单进程有效，未提供持久化、过期回收或跨进程协调；Redis 留下一阶段。安全指针仍不代表整个 Agent State 已审查。

本次未暂存、提交或推送。保留开始时4个 Maven target 文件改动；run.md 按现有规则仅本地维护。真实 Ollama/DeepSeek、远程部署、Java 联调与实际负载验收留待用户参与。

### 3.13 Redis 基础设施工程验收（2026-12-09）

基于 `e91c6f6` 审查现有实现，不重新设计Agent/Runtime。完整修改清单、测试迁移和压力数据见 [Redis验收报告](reports/redis-acceptance-2026-12-09.md)及 [原始指标JSON](reports/redis-benchmark-2026-12-09.json)。

当前链路为 `Chat全局限流依赖 → Redis Lua → 允许时调用Runtime`。同一请求只检查一次，全局超额HTTP429并提供Retry-After，Redis/协议异常HTTP503，两者均不进入Runtime；/health不扣额度。当前无可信认证接入，所以只启用全局限流，用户辅助函数不能接收未经认证的客户端ID。缓存/SingleFlight是通用基础设施，尚未连接Java健康数据源。

Redis客户端使用进程共享BlockingConnectionPool，连接等待、建连、读写分别设限。命令自动重试明确为0，避免非幂等EVAL在响应丢失后重复扣减。Lifespan启动检查连通性，Redis不可用仍允许健康端点启动，Chat保持Fail-Closed；关闭使用AnyIO取消屏蔽并恢复线程容量。安全模型和DeepSeek并发限制仍由原进程内信号量控制，不是Redis分布式模型信号量。

本轮修复：依赖文件遗漏redis、环境模板缺少全局限流参数；异常Lua响应可能被bool转换误放行；SingleFlight非法等待值；缓存非标准JSON读取；同进程失效后的旧读取回填；生命周期取消清理。清除重复限流入口与导入，保留唯一Chat依赖。Lua本身已有正确的count-limit下标，通过真实Redis验证阈值降低时retry_after需等到足够数量记录过期，未重写算法。

缓存增加按Key的进程内失效版本，填充完成后若版本变化则放弃回填；写入和失效互斥，弱引用状态在任务完成后回收。正在执行的读取/Follower仍可能得到旧快照，跨进程写入及删除失败仍存在陈旧数据风险；**不是严格强一致**。SingleFlight只共享相同Key的在途任务，Follower等待超时不终止Leader，业务数据源还需自己的超时。

测试从11个基础设施文件合并为6个：concurrency、redis_client、lifespan、cache、singleflight、rate_limiter，HTTP限流测试移至api。迁移前后原815项全部保留；新增59项。最终**874项收集、847通过、0失败/错误/跳过、27项live排除，12.88秒**，其中18项连接真实本机Redis7.4.12；redis-py8.2.0已写入依赖。真实模型HTTP从本轮开始即被拦截，没有付费调用。

10/40/100并发压测中，冷缓存每组回源1次，热缓存GET命中率100%；API设置半数阈值后分别准确放行5/20/50次。正常场景没有请求异常或池超时；容量1的池被主动占满后，10/40/100次获取均按预期超时。详细均值、P50/P95/P99、吞吐、GET命中、池队列等待和错误计数见报告；这只是模拟业务与模型下的本机基础设施吞吐量。

结论：满足当前单进程开发联调需求，不能直接作为生产验收。后续需可信鉴权、缓存失效协议、入口与源超时、监控、可复现依赖及实际环境容量验证。Redis故障切换、限流Key丢失/驱逐、两个用户/全局限流调用的非原子额度语义尚待处理；不因已使用Redis就开放多Worker。真实Java/健康数据、模型能力及生产网络负载未验证。未暂存或提交，保留既有文档改动、Maven产物和run.md忽略规则。

### 3.14 Java–Python跨服务验收（2026-12-10）

以本地未提交代码为准。本轮没有提交或推送；助手未停止服务，用户后续手动重启Java/FastAPI后已补测。保留既有索引、RSA、真实.env及用户编译产物。完整审查、文件清单、风险和原始指标见[跨服务工程验收报告](reports/cross-service-acceptance-2026-12-10.md)。

当前链路：Java用户JWT/数据库会话认证 → AgentController可信principal → AgentService → AgentClient逐次签发RS256 Service JWT（30秒） → Python固定RS256/Issuer/Audience/token_type/sub/iat/exp/jti验证（容差3秒） → Redis原子防重放 → 用户/全局限流各一次 → Redis会话归属 → Runtime。服务间DTO采用snake_case，对前端采用camelCase；两侧REVIEW/REJECT均不暴露业务data、记忆候选或调整依据。HTTP/1.1避免Uvicorn升级兼容问题。

本轮修复：Redis归属加入进程状态epoch，重启后拒绝旧会话而不静默丢历史继续；Java验证新会话响应为UUID4；补齐PyJWT[crypto]依赖；合并重复Java测试YAML，强制测试库和临时密钥；旧API测试显式适配认证及归属边界。epoch不提供持久化，旧格式归属也拒绝，仍仅单Worker；生产归属记录暂无TTL回收。

Python **976收集、949通过、0失败/错误/跳过、27项live排除，15.97秒**，其中37项真实Redis。Java在当前源码隔离副本使用healthpilot_test_db执行，**112通过、0失败/错误/跳过，17.363秒**。新增Python27项、Java11项；原手工禁用的JWT打印用例改为可运行独立密钥验证。普通Redis/非live模型HTTP保护保留。

现有进程真实HTTP验证：专用测试账号登录、401认证拒绝、403未知/跨用户会话、GREETING、两轮HEALTH_CHAT、UUID4一致和中文UTF-8均完成；过期/错误声明/重复JWT拒绝通过。只执行少量模型请求。首轮记忆提取返回失败提示；没有捕获read_file工具事件，不能认定实际Skills读取及真实记忆能力已验收。用户手动重启后，已核对新PID及Java编译类指纹并补测新会话、401/403、过期/重放及合成旧epoch归属拒绝；未重复执行健康咨询和完整live套件。

10/40/100并发使用真实RSA/Redis及Mock模型：相同JWT仅放行1次，同用户阈值3/全局阈值5计数准确；真实内存执行图同会话无丢失、跨会话隔离。缓存每组冷回源1次/热命中100%，池耗尽均按预期超时。指标为模拟基础设施性能，不是真实推理吞吐量。

开发阶段有条件通过，可开始React登录、基础聊天及错误状态页面；尚不能承诺计划保存、持久化记忆或生产容量。剩余边界：用户额度先扣再查全局、403/422前可能已扣额，暂无请求幂等/总截止时间/取消事务；Redis驱逐和故障切换未验收；缓存非强一致，健康业务缓存源及计划保存联调待完成。不得自动重试可能已经执行的请求。

### 3.15 历史资料记录

以下保留2026-11-26采集记录，其中“未接入”仅表示当时状态；当前实现以3.1～3.14节为准。资料来源核对不代表临床审核。

2026-11-26 本地检查确认六个 Skill 各已有 SKILL.md、safety.md 和两份基础参考文件，共 24 份用户已有文件。现有 health_agent.py 尚未配置 Skills 加载；文件存在不等于运行接入已完成。

2026-11-26 新增高血压、2 型糖尿病、慢性肾病首批扩展资料，各四份文件，位于 chronic-condition-support/references/conditions/。采用 WHO、NIH/NHLBI、NIH/NIDDK、CDC，完成来源身份/版本核实及跨机构内容对照，详见 [核对记录](research/chronic-condition-sources-2026-11-26.md)。仅支持限定范围通用生活注意与已有安排整理，不提供诊断、用药、个人阈值或统一复查周期；不代表临床审核或全病种覆盖。

2026-11-26 第二批新增血脂异常、痛风、脂肪性肝病、肥胖症、骨质疏松、骨关节炎六个资料包，共 24 份文件。累计九个病种、36 份参考文件；完成限定范围的来源与内容核对，详见 [第二批记录](research/chronic-condition-batch2-2026-11-26.md)。保留原 Skills 架构；旧来源和跨来源差异已标注。哮喘、慢阻肺、冠心病、心衰及卒中后管理资料尚待后续完成，复杂专科暂不开展。

2026-11-26 第三批完成哮喘、慢阻肺、冠心病、心力衰竭、卒中后管理五项资料，共 20 份文件，累计 14 个病种/管理主题、56 份参考文件。此前第二批记录中的待办已在本批完成；复杂专科仍不开展。[第三批核对记录](research/chronic-condition-batch3-2026-11-26.md)记录 NHLBI/NHS 双轮核对、旧来源和不采用内容。保留个人监测频率，不能将每周产品反馈替代医学监测；心肺及卒中康复只整理已有专业安排，不自行制定处方。

2026-11-26 审查修复：正式计划统一为 Java 提供的周一起始自然周，ISO 星期 1—7；运动与综合规划共用 missing-feedback-policy.md，区分条件性草稿、暂停澄清及急性安全分流。资料准入统一使用 source_cross_checked / unreviewed / suspended，临床审核、临床验证及模型行为验证分别为 not_performed。清单版本 0.2.1。新增 [跨 Skill 验收案例](research/skills-contract-acceptance.md)，仅静态检查，行为验收尚未执行。Skills 加载器与 Java 接口未修改；未调用收费模型。两份手册已在本地更新，不代表已提交或已同步远程，run.md 原有忽略规则保留。


2026-11-26 第四批根据用户新授权，增加甲减、甲亢、类风湿关节炎、慢性乙肝、乳腺癌治疗后随访支持、结直肠癌治疗后随访支持，共 24 份资料。当前累计 20 个病种/管理主题、80 份参考文件；清单版本 0.2.0（结构仍为 1.0.0）。这更新了此前暂不扩展专科的范围决定，但仅开放上述限定支持；透析/移植及活动性肿瘤治疗仍未覆盖。[第四批核对记录](research/chronic-condition-batch4-2026-11-26.md)列明跨机构核对、404 替代来源及旧版本限制。当前检查通过清单与路径完整性，不代表临床审核或运行加载完成。

2026-11-26 增加 `chronic-condition-support/references/conditions/manifest.json`，登记现有 14 个资料包。`schema_version` 表示清单结构版本，`manifest_version`/`package_version` 表示项目清单/资料包版本，不是指南版本。每项包含 ID、中文名称、检索别名、核对日期/状态、适用与排除范围摘要及四份文件路径。`files` 路径相对于清单目录，`review_record` 相对于项目根目录。别名只用于检索，不自动推导诊断或替换医学名称；详细规则仍需读取 limitations 和 sources。`source_cross_checked` 不代表临床认证。

清单已完成 JSON 解析、ID 唯一性、目录覆盖及引用文件检查；未新增运行时加载代码。后续加载器应处理未知版本、缺失文件、暂停/未核对状态和不适用人群。新增或修改资料包时同步更新清单及 condition-index；当前未自动执行这些准入校验。


### 3.16 从聊天生成候选周计划（2026-12-17）

1. `ChatRequest` 仍只接收问题和可选会话 ID。认证、限流和会话归属检查沿用原顺序。会话锁内先审查用户输入，明确的“规划健康计划”命中 L1，纯否定直接取消。仅 `GENERATE_PLAN` 且内部调用未提供请求时执行 `build_plan_request`。
2. `BusinessRequestContext` 通过共享 HTTP 客户端先读画像，再读本人进行中的目标。每个 GET 使用全新的服务 JWT。两个响应均有 64 KiB 上限，校验 Java 信封及字段。缺画像、没有有效目标、日期不明确、授权或依赖异常均停止并返回具体提示。业务字段来自本轮查询，不读候选记忆，不复用上轮快照。
3. 以画像时区的当地日历为准。未指定时取下一个自然周一，周一当天也加七天。支持本周、这周、下周、下下周及本周起的 ISO 周一。识别到冲突或不支持的日期时要求重发完整请求。Windows 使用 `tzdata`。该解析器仅覆盖部分日期表达。
4. 固定 `MANUAL / GENERATE`，保留用户原文，反馈、历史计划及目标草稿均为空。只选取画像、目标所需字段，排除记录 ID、版本和凭证。模型服务和安全审查服务会收到所选健康资料。原有显式请求及同周调整仍遵守 3.3 节，不允许从聊天指定操作或授权。
5. 沿用 Weekly Plan Agent、Skills、完整 JSON 输入审查和结构化输出审查。检查请求日期、七天覆盖、唯一排序、类别、数量和单位后才通过 `to_java_draft` 返回。无候选计划保存、确认、自动调整或计划 Checkpoint 提交。

详见[验收报告](reports/plan-generation-2026-12-17.md)。两个 GET 不在同一数据库事务中，读取期间的并发修改可能产生跨版本组合。后续确认和写入仍需复核归属、资料版本、幂等与安全边界。

## 第四章 HealthPilot-web（React 用户端）

### 4.1 已实现的架构与页面（2026-12-11）

`healthpilot-web` 已由 README 占位模块变为 React + TypeScript strict + Vite 工程。Ant Design 提供基础控件，React Router 管理受保护路由，Zustand 保存内存 Session / Chat，Axios 统一调用 Java，React Markdown 展示安全文本。依赖使用 npm 精确版本及 package-lock；没有引入 Next.js、Redux、Tailwind、TanStack Query、ECharts 或新的后端组件。

七类页面：登录/注册、健康总览、AI 健康助手、健康画像、健康目标、每周计划、每周评估。总览来自实际画像/目标/计划，区分加载、空状态和失败；没有每日手动打卡或虚构趋势。画像和目标支持现有 CRUD 子集；计划支持列表/详情与已有草稿的版本确认；评估保留 feedbackVersion / snapshotVersion，只新建已完成周的评估。详细接口映射见 [前端验收报告](reports/frontend-foundation-2026-12-11.md)。

浏览器链路为 `React → /api（Vite 开发代理 / 生产反向代理）→ Java → Python`。ChatRequest 使用 message/threadId，ChatResponse 使用 camelCase。Service JWT、RSA、公私钥、Redis、模型地址及 Key 不进入前端。生产跨域 CORS、HTTPS 和根路径静态回退需部署阶段另行配置。

### 4.2 认证与私有状态边界

Access / Refresh Token 仅在内存；刷新网页需要重新登录。并行 401 合并刷新，迟到的旧 Token 401 复用已轮换的凭证，每个业务请求最多一次认证重试。退出、换账号、刷新失败通过 generation 与 AbortController 清理私有状态并阻止旧响应写回；离开登录页也取消未完成登录。页面数据不缓存到 localStorage / sessionStorage。

聊天支持非流式回复、快捷输入、当前会话续聊、新建会话、防重复发送、Retry-After 等待、REVIEW/REJECT 提示。非 READY 不展示业务 data / memoryCandidates / adjustmentTarget；READY 结构化结果不自动保存。Markdown 禁止原始 HTML，过滤危险链接，禁用外部图片加载。取消和超时只影响客户端等待，不保证同步后端执行停止或安全指针不提交；网络错误不自动重试聊天。

客户端本次没有实现持久化会话列表、Agent Tools、SSE、HITL、RAG、长期 Memory。已有计划确认只是 Java 业务接口，不是 Agent HITL。后续工具接入仍需服务端可信身份、权限和保存前版本校验，不能用前端按钮隐藏代替后端鉴权。

### 4.3 本轮验收与后续状态

本轮前端 58 项离线测试全部通过（认证 8、HTTP 17、聊天 20、健康页面与加载 13），0 失败/跳过；ESLint、TypeScript strict、Build、Prettier 均通过。测试拦截真实 Axios/fetch/XHR，Mock 通过不代表模型能力通过。构建主包约 755 kB，gzip 251 kB，保留体积警告。

真实 Vite 代理初轮健康业务 19 项通过、首条聊天失败；单独复查为 503。用户启动完整依赖后补测 8/8 通过，其中问候 READY/GREETING、咨询与追问 READY/HEALTH_CHAT，三轮 threadId 一致。未评价临床效果、上下文语义质量或实际 Skills 读取。实际浏览器控制连接失败，视觉/移动端及浏览器端到端验收未完成。证据与耗时见 [报告](reports/frontend-foundation-2026-12-11.md) 及其中 JSON。

未修改 Java/Python 代码或重跑其全量测试；后端历史结果不作本次证据。助手未暂存/提交/推送，用户自行产生的当前前端提交为 56e1b0f；本节及报告是后续工作区更新。下一阶段按用户规划推进受控 Agent Tools，再分别验收 SSE/HITL/长期 Memory。先补足浏览器人工验收及生产部署配置，不把当前开发状态当作生产就绪。


### 4.4 下一轮业务测试规划（2026-12-11，仅规划）

已依据当前本地源码与前端验收缺口制定 [业务测试计划](reports/business-test-plan-2026-12-11.md)，共 50 个场景：账号 8、画像 6、目标 6、计划 6、周评估 8、隔离 4、聊天 6、异常恢复 4、浏览器 2。场景数不等于新增测试数量，先复用有效覆盖。

重点验证真实页面操作后的 API 读回、版本冲突和事务回滚、画像变化后历史评估快照不变、A/B 用户隔离、已确认计划不可覆盖及聊天事实理解。分常规业务、异常/隔离、少量真实 AI 批次；真实 AI 计划最多 8 条顶层请求，包含失败请求，底层模型调用次数可能更多。未接入的 Agent Tools/自动保存不作为已有功能验收；不改现有架构。此轮未执行测试、未调用模型、未更改业务代码，历史通过结果不充当本计划完成证据。

### 4.5 业务功能验收与待人工检查（2026-12-11，后续执行）

用户已授权执行上节计划，随后指定页面由其手动检查。已完成 [业务验收报告](reports/business-acceptance-2026-12-11.md) 和 [50 项手动测试手册](testing/业务手动测试手册-2026-12-11.md)。本节是执行结果，不再把 4.4 的“仅规划”作为当前状态。

修复：已有草稿替换先刷新并锁定父计划，再强制递增版本，确认共用父行锁；仅改条目也会使旧版本确认失败。确认返回实际持久化时间；并发同周评估只将已知唯一约束转换为 409，其他数据异常不伪装成重复；前端周评估取消浏览器时区 max，仍由 Java 按画像时区校验完成周。没有调整核心 Agent/安全/意图定义或引入依赖。

最终前端 **63 通过**、Java **120 通过**、Python **976 收集/912 通过/64 排除（27 live、37 redis）**，无最终失败或跳过。用户最后一次重启 Java 后 **30 组 HTTP 全通过**；保留初轮 25 通过、5 失败及归因证据。前端新增 5 项、Java 新增 8 项，既有有效断言保留；Java 仅用隔离源码、专用测试库、临时密钥，Python 保持真实网络保护。

真实聊天严格执行 8 条，4 READY、4 REVIEW；响应契约均通过，但事实纠正当轮 UNKNOWN/REVIEW，新会话回忆被路由 QUERY_PROFILE；首轮健康记忆提取失败。后续解释能引用纠正后的事实，仍不能将纠正当轮标为通过。澄清简答、否定附带解释、受限用药请求样本有实际结果；没有证明全部安全状态、真实 Skills 读取或长期记忆完成。语义与提取问题暂未定位根因，没有继续消耗额度调参。

浏览器外观、移动端、键盘与真实端到端流程由用户按手册验收；部分功能有组件/HTTP 证据，不等于 B 类验收完成。请求幂等、草稿替换客户端版本、首次同周草稿高竞争、单进程持久化边界仍待后续。未暂存/提交/推送，保留用户已有 Git 跟踪选择与运行进程。

### 4.6 手动测试流程交付与提交授权（2026-12-11）

用户在上述验收结束后明确要求提交，并将手动测试流程生成到 `D:\AI\healthpilot-ai-study`。新增 [顺序操作流程](testing/手动测试流程-2026-12-11.md)，分为 20 步，覆盖注册登录、画像冲突、目标、周评估、固定计划夹具与旧版本确认、A/B 隔离、聊天及页面检查；与 50 项边界手册互相补充。

工程内版本为维护源，study 目录导出为 `HealthPilot AI 手动业务测试流程.md`，链接指向本地工程中的完整手册与验收报告。此轮仅整理交付和提交已有验收成果，没有新增模型调用或重新宣称全量验收。提交限源码、测试、脚本及相关文档；保留 run.md 本地忽略规则与用户产生的编译产物改动，不自动推送。

### 4.7 本机手动测试账号（2026-12-15）

本机开发库 `healthpilot_db.users` 已通过 Java 注册服务创建三个普通账号。A 用于业务主流程，B 用于用户隔离，C 备用。创建时未填充健康资料。使用本机临时 Java 实例逐个验证了登录、受保护的目标列表读取、无画像状态、退出和旧凭证失效。详见 [手动测试流程](testing/手动测试流程-2026-12-11.md)。账号只存在于本机开发库，项目启动和数据库迁移不会自动创建它们。本次未验证前端或模型。

### 4.8 聊天中的候选计划预览（2026-12-17）

只有 `READY`、`GENERATE_PLAN` 和完整的 Java 草稿结构同时满足时，才按日期、分类、行动和目标数量展示预览。卡片使用服务端日期，按七个日历日展开，未返回的类别不补造任务。无保存或确认按钮。页面刷新或新建对话后预览消失。其他业务继续使用原有文本和错误处理，非法计划不给出原始 JSON。见[人工验收流程](testing/健康计划生成验收-2026-12-17.md)。

### 4.9 第14阶段 React 历史会话与持久化适配（2026-12-19）

基于 Java 本地提交 0b9de7b 的 ConversationListResponse、ConversationDetailResponse 和 MessagePageResponse 契约接入列表、详情、消息、重命名、删除及现有聊天接口。会话列表按最近活动排序和日期分组，以 page/size 分页，消息使用字符串 ID 和 beforeId 游标，以服务端时间顺序前插并按 ID 去重。旧会话默认标题在已取得首条用户消息时生成简短摘要，按 threadId 保存在当前登录会话的内存中，切换会话、刷新历史列表和新建对话均保留。用户主动设置的标题优先，退出或换账号清除摘要，浏览器整页刷新后根据重新取得的消息恢复。

Zustand 通过 session generation、选择 revision 和列表请求序号隔离迟到结果。发送期间允许切换其他会话，当前请求完成后刷新列表，同一页面只允许一个在途聊天。当前会话 ID 可保留在 sessionStorage；浏览器刷新仍需重新登录，重新取得详情和消息须通过 Java 权限校验。退出或换账号清除前端私有状态。历史计划使用响应状态 READY、意图 GENERATE_PLAN 或 ADJUST_PLAN 和结构校验决定只读卡片展示，历史消息不含记忆候选。旧章节的内存聊天和预览消失描述为当时状态。

本阶段前端 Mock 验收 82 项通过（5 个新增历史用例），覆盖字符串游标、重复消息、计划卡片、重命名与删除确认、迟到消息隔离、无权访问和会话切换。真实 MySQL/Java/Python 持久化联调、移动端实机及滚动位置视觉核对留待第15阶段。Java 原有 52 项测试中的 11 项 MySQL 1045 问题未在本阶段重跑。


后续前端标题修复回归：83 项前端测试通过，TypeScript、ESLint、生产构建通过。新增测试覆盖两个默认标题会话切换、列表刷新、新建对话、服务端自定义标题优先及退出清理。此次使用 Mock，不请求模型或修改 Java 会话数据。

### 健康咨询 Checkpoint 故障诊断（2026-12-21）

只读查询确认最近三个会话的物理 Checkpoint 数量分别为 27、27、15，安全指针数量为 1、0、0，会话归属均存在。运行终端记录 RuntimeError，首次故障具体位置待复现。Runtime 异常日志增加 stage、会话 ID 前八位、异常类型、代码文件/行号/函数，以及显式异常原因的代码位置。Checkpoint 执行事件及持久化快照内容比较失败时记录布尔校验结果，不输出消息、状态值、凭证或异常原文。安全判定及提交条件保持原有语义。本轮通过 Python 语法检查，真实复现由用户手动执行。

同日新会话诊断定位到 commit_agent_checkpoint 的持久化快照比较。使用真实 MySQL Saver、模拟模型及真实 Health Agent 并行读取两个 Skill，复现同一批 ToolMessage 恢复顺序互换，其他消息和状态一致。修复仅在完整且唯一的同一 AI tool_calls 对应 ToolMessage 批次按照调用 ID 顺序比较；保留用户/助手顺序、工具回复内容、所有其他状态字段、会话/命名空间/Checkpoint ID 和完成状态校验。失败仍不推进安全指针，既有无指针会话不自动恢复。新增用例覆盖合法换序和内容、缺失、重复、错误调用 ID、其他状态及助手回复差异。专项 22 项通过，实际 MySQL 回滚事务内的 5 次修复后模拟执行均通过安全提交校验，其中一次复现了换序。使用内存测试注册表，全部虚构物理状态回滚，未修改既有数据或调用真实模型。

历史会话初次进入标题补充修复（2026-12-21）：Java 列表对当前已授权分页结果中默认标题的会话，批量查询首条 USER 消息并生成最多 32 个 Unicode 码点的摘要，详情使用相同规则。自定义标题优先，空会话保留默认标题。只读计算，无数据库迁移或自动重命名，无逐会话历史请求。既有前端内存摘要兼容逻辑保留。真实 MySQL 隔离测试库 AgentPersistenceModuleTest 12 项通过，前端历史会话专项 7 项及 TypeScript 检查通过。

### 17.1 全球地理基础数据资源（2026-12-23）

静态资源已交付至 [data/geonames](../data/geonames/README.md)，独立于 Java、Python 和 React。四个数组使用相同 22 字段、全局 region_key 和 parent_key，metadata 记录版本、源文件摘要、许可、实际覆盖率、每个中国官方代码对应的地理坐标来源及校验结果。国家/一级区域导航，城市/区县可最终选择，兼容直辖市城市查询节点、省直辖县、无省级节点的地区。地区码 HK/MO/TW 保留 GeoNames 查询分组，中文明确中国香港、中国澳门、中国台湾。

本版 36,670 条，国家及地区250、一级区域3,803、城市29,770、区县2,847。大陆官方省级31、地级333、县级2,847及4个直辖市查询节点，中文规范名覆盖100%，地区代表点和 IANA 时区覆盖100%。坐标以 GeoNames WGS84 为主，68个区县通过Wikidata行政代码、中文名和上级联查补齐。民政部基准为2025年末并纳入2026年岑岭县、草湖市；重庆使用两江新区现行代码。全部32,615可选节点的坐标/时区/父链及36,670条字段结构集中校验通过，重点13组与全球20国抽样通过，结果 PASS_WITH_WARNINGS。国际中文覆盖不足、1,050条停用、42个较远父级点、23条历史承继点、尚未采用2026年末全量表和缺少多边形实测仍为边界，详见数据README和metadata。

阶段17.2可进入geo_regions数据库设计。数据库迁移、初始化导入、Java地区查询、用户所在地、Agent上下文注入及React选择器属于后续阶段，当前没有执行。既有V8及业务源码未因数据资源建设修改。

### 17.3.6 独立地理数据导入入口（2026-12-23）

本阶段用户此前已验证 V1～V11 Flyway 迁移、region_id 位置实体适配及地理模块19项测试。原脚本调用 HealthPilotServerApplication，初始化全量业务组件时因缺少 JWT_SECRET_BASE64 失败。本次修复将命令行导入入口设为 `com.healthpilot.geoimport.GeoImportApplication`，该类位于业务 `com.healthpilot.server` 扫描范围之外，使用 `@Configuration`、`@Import` 及 `@EnableTransactionManagement` 显式注册 GeoDatasetLoader、GeoImportRepository、GeoImportService、GeoImportRunner 和 DataSource、JdbcTemplate、DataSourceTransactionManager。独立容器采用 `geo-import.yml`，没有业务组件扫描、自动配置、Flyway迁移或Web服务器；必须提供 DB_URL、DB_USERNAME、DB_PASSWORD，数据库表由已执行的迁移预先准备。

导入组件移除原自动扫描注解，业务入口删除旧导入开关及其退出分支。默认 Maven start-class 和可执行 JAR Start-Class 仍为 HealthPilotServerApplication；导入脚本通过 `spring-boot.run.main-class` 显式选择独立入口。现有 Runner 的非Web、必填参数、IMPORT确认及实际数据库Catalog校验继续执行，正常返回后独立容器关闭，异常以非零退出。导入 Service 的事务方法和 Repository 的版本锁、幂等、回滚、批量写入等业务逻辑保持原样，JDBC与事务管理器绑定同一个DataSource。

本次实际验收：隔离源码副本编译和 Maven package 成功；原 GeoDatasetModuleTest 9项、新 GeoImportApplicationTest 3项共12项通过，0失败、0跳过。无业务认证配置的独立应用启动、事务代理及共享DataSource、缺少IMPORT确认停止、目标库不一致停止且连接关闭、业务组件扫描排除导入组件均已验证。Maven显式run入口实际启动 GeoImportApplication 并在 CANCEL 确认处按预期以退出码1失败，未连接数据库；默认 JAR Manifest Start-Class 确认为业务入口。首次离线打包缺少 Maven 插件缓存，经授权补齐依赖后最终打包成功。

专用地理测试库凭据未在当前进程配置。本次未重跑原10项真实数据库测试及新增1项独立应用两次导入集成测试，仍需由用户运行专用测试脚本完成23项总验收。历史19项通过为此前记录。实际业务服务启动和正式数据库导入均待用户自行执行，本轮只验证默认类与组件扫描隔离。未修改V1～V11、静态地理数据或业务库数据，未暂存、提交或推送。

### 17.7 Java 与 Python 所在地查询接口集成（2026-12-23）

新增 `user-location:read` 只读委托权限，聊天委托权限组合由画像、目标扩展为画像、目标、所在地三项；旧的单权限及双权限组合继续保留在接受范围，避免破坏已有凭证契约。委托 JWT 本身仍只用于只读查询，Python 不能借该授权修改用户所在地。

Java 新增 `GET /internal/api/v1/user-location`，从已验签的内部认证上下文取当前用户 ID，复用既有 `UserLocationService.getMyLocation`，不新增 Repository 或 Service。响应使用独立的 `InternalUserLocationResponse`，仅返回区域编码、名称、国家、省级、上级城市、经纬度和时区；前端 DTO 中的区域库 ID、完整行政路径、确认时间、版本及时间戳不向 Python 暴露。普通用户链仍对 `/internal/**` 全部拒绝。

Python 侧新增 `app/schemas/user_location.py`：`UserLocationData` 对应跨服务契约，转换为第 16 阶段的环境模块 `LocationInfo`。`location_id` 由稳定的 `region_key` 经 SHA-256 生成 64 位十六进制，不依赖和风天气 Location ID。`UserLocationResponse` 校验 `configured`/`available`/`location` 三者一致性，并对时区执行 `ZoneInfo` 校验。`environment.py` 的 `LocationInfo` 名称、国家上限调整为 512，时区调整为 128，与 Java 地理库一致；`location_id` 仍为 64。

`JavaBusinessClient` 新增 `USER_LOCATION_PATH`，并把该路径加入 `_get()` 白名单；`get_user_location()` 复用既有连接池、服务 JWT、委托 JWT、超时、响应大小及异常映射，仅新增 Pydantic 校验。`BusinessRequestContext.get_user_location()` 直接透传可信认证上下文。`make_environment_context()` 本次未改，何时查询所在地、何时注入环境上下文及异常降级留给 17.8、17.9。

三种状态分别为：未设置（false/false）、设置过但区域已失效（true/false）、可用（true/true）。Java 不可用、认证失败或结构错误时抛出原有异常，不伪装成“用户未设置所在地”。本阶段不新增数据库表、Flyway 迁移或第三方依赖。

实现状态：Java 主源码与 34 个测试源码全量编译通过（JDK 17，本地 Maven 依赖，未运行测试）；Python 以脚本验证正常/未设置/失效/非法组合/非法时区与转换结果，均符合预期。`AgentHttpBoundaryTest` 两处委托 scope 断言已同步为三项组合，否则会因契约变化误报失败。未启动 Java、MySQL、Redis，未执行真实内部接口调用，新增权限、跨用户隔离、状态语义及 Python 转换的集中验收按约定并入 17.10。未暂存、提交或推送。

### 17.8 健康咨询 Agent 环境感知接入（2026-12-23）

`runtime_context.py` 新增 `RequestLocationResolver`，实现请求级所在地惰性加载：构造 `EnvironmentToolContext` 时不访问 Java，只有 `get_environment` 被真正调用时才查询一次，并用 `Lock` 保证同一请求内多个并行环境工具共享同一结果。锁只保护本轮单例，不是跨请求缓存，用户修改所在地后下一轮会重新读取。

四种状态区分明确：`available`（有效所在地）、`location_required`（未设置）、`location_invalid`（设置过但区域失效）、`location_unavailable`（Java 失败或数据异常）。`JavaBusinessClientError` 只记录异常类型，凭证与位置对象不落日志。

`EnvironmentToolContext` 新增 `location_resolver` 与 `resolve_location()`：显式传入的 `location` 优先（兼容第 16 阶段内部调用与既有测试），没有解析器时返回 `location_required`。`make_environment_context()` 仅在环境服务可用且 `location` 为空时创建解析器，`loader=self.get_user_location` 传函数引用而非调用结果，这是惰性加载的关键；`location` 已存在或环境服务缺失时不创建，避免无意义查询。

`agent_tools.py` 新增 `LOCATION_MESSAGES` 映射三种所在地区状态文案；`get_environment` 的执行顺序改为：服务检查 → scope 校验 → 预算扣减 → 惰性解析所在地 → 聚合查询 → 数据裁剪。所在地不可用时直接返回对应状态，不调用环境服务；返回体新增 `locationBasis`，声明数据基于用户已确认的所在区域。工具参数仍是单个 `scope` 枚举，模型无法传入 userId、城市或经纬度。

`health_agent.py` 的环境感知规则扩展为 12 条，覆盖按需调用、不猜测位置、五种状态分别处理、数据不可用时不编造、不把无预警当绝对安全、日出日落仅为理论白昼、历史环境数据不代表当前、不写画像不改计划等约束。`create_health_agent()`、`runtime.py`、`chat.py`、Checkpoint 及 Java 服务均未修改。

委托凭证、客户端、请求级预算和位置加载器只存在于 Runtime Context，不写入 Agent State 或 Checkpoint；但工具返回的环境信息与模型回答仍会作为历史消息持久化，因此提示词要求不得把历史环境数据当作当前数据。本阶段不新增数据库迁移与第三方依赖。

实现状态：Python `app` 全量字节码编译通过；`tests/infrastructure/test_environment_module.py` 17 项全部通过；另以脚本验证四种状态、请求内复用（5 次调用仅 1 次访问 Java）、8 线程并发仅 1 次访问、显式 location 优先、三态工具返回文案、预算耗尽与非法 scope。未启动 Java/MySQL/Redis，未做真实模型对话与端到端联调，集中验收并入 17.10。未暂存、提交或推送。

### 17.9 Weekly Plan Agent 环境感知接入（2026-12-23）

新增 `app/services/plan_environment.py`，由 Runtime 构建计划环境上下文并以 `environmentContext` 注入七天计划模型输入。`build_plan_environment(week_start_date, context)` 复用 17.8 的 `RequestLocationResolver` 获取可信所在地，模型无法传入城市、经纬度或用户 ID。

时间窗口确定性计算：`usable_start = max(目标周周一, 所在地当地今天)`，`usable_end = min(目标周周日, 当地今天 + 6 天)`。交集为空时返回 `outside_forecast_window`，不调用任何环境 API。所在地时区通过 `ZoneInfo` 解析，无效时返回 `location_invalid`。预算沿用请求级 `EnvironmentToolBudget`，用尽时返回 `limit_reached`。

数据覆盖按字段分别计算：`weather_forecast`、`air_quality_forecast` 的 `daily` 与 `sunlight` 的 `local_date` 各自只保留落在可用窗口内的日期，缺失记入 `coverage[name].missingDates` 与 `data.unavailable`。空气质量预报不足七天时不补造数据，`coveredDates` 直接反映上游实际返回。整体 `coverageStatus` 为 `complete`（三个字段均无缺失）、`partial`（至少一个字段有数据）或 `none`。

`runtime.run_weekly_plan()` 在调用 Agent 前注入上述上下文，并以 `logger.info` 记录状态与覆盖情况，只输出 `status` 与 `coverageStatus`，不输出地名、区域编码、坐标或凭证。聚合服务异常时捕获异常并只记录异常类型，返回 `unavailable` 与“计划环境数据暂时不可用”，计划本身仍按原流程生成。用户未设置所在地时返回 `location_required` 并继续生成普通健康计划。

本阶段未修改计划生成、草稿调整（ADJUST）、`check_weekly_plan` 确定性校验、安全审查与用户确认机制，也未新增数据库迁移或第三方依赖。实现状态：`app` 字节码编译通过，端到端验证并入 17.10。

### 17.10 地理区域与环境感知集中验收（2026-12-24）

开发基准提交声明为 `d37841a`。本轮只做后端集中验收，不开发前端与移动端，不新增业务功能，不暂存或提交 Git。

**新增 Java 测试**

- `src/test/java/com/healthpilot/server/geo/GeoLocationModuleTest.java`（12 项）：国家及地区列表、国家→省→市→区县级联、中文/英文/别名/前缀搜索、停用与不存在区域处理、关键字长度与 `limit` 边界、区域详情经纬度时区与 4 层完整路径、另一国家路径独立、非法 `regionId`、`GeoAliasNormalizer` 归一化。数据由事务内最小样本写入，`SELECT DATABASE()` 断言连接的是 `healthpilot_test_db`。
- `src/test/java/com/healthpilot/server/location/InternalUserLocationTest.java`（14 项 + 1 参数化 4 例，共 18 次执行）：首次设置/修改/重复读取、未设置状态、拒绝不存在/停用/不可选（国家、省级）区域、区域停用后保留记录并返回 `available=false`、跨用户隔离；内部所在地接口的合法 Service JWT + Delegation JWT 访问、缺少 `user-location:read` 时 403、普通用户 access token 与未绑定委托 401、`userId`/`regionId` 查询参数不能篡改身份、撤销与过期会话 401、三种状态返回、响应字段与 Python Schema 逐字段对齐、不泄露 `userId`/`regionId`/`path`/时间戳、`Cache-Control: no-store`、非 GET 方法拒绝、原有画像与目标委托权限回归。

**新增 Python 测试**

`tests/infrastructure/test_environment_integration.py` 共 63 项，分四组：Java 所在地响应解析（字段映射、`sha256("geo:" + region_key)`、非法经纬度/时区/国家码/多余字段、结构不一致、客户端异常映射）；请求级解析器（惰性、请求内仅一次、8 线程并发仅一次、不同请求隔离、用户改所在地后新请求取新值、Java 异常降级）；Health Agent 环境感知（工具参数仅 `scope`、字段映射 5 组、预算 3 次、无所在地不调服务、全字段缺失降级、返回体无凭证与区域标识、Checkpoint 不含请求级上下文、跨用户隔离）；Weekly Plan 环境感知（自动获取并注入、complete/partial/none、不足七天不补造、过去日期过滤、超出预报窗口不调 API、所在地时区决定预报窗口、无效时区、无所在地仍生成计划、服务异常仍生成计划、ADJUST 行为不变、日志不含地名与凭证）。

**发现并修复的缺陷**

`GeoRegionAliasRepository.searchExact` 的 JPQL 缺少 `AND r.selectable = true`，导致精确匹配可返回国家、省级等不可选择区域，与 `GeoRegionService` “搜索只返回可保存所在地”的契约不符（`searchPrefix` 已有该条件）。已按最小范围补齐条件，`searchOnlyReturnsSelectableRegions` 用例锁定该行为。未做其他重构。

**新增集中测试脚本**

- `healthpilot-server/scripts/test_geo_location_module.ps1`：`SecureString` 交互输入测试库密码，只写入当前进程的 `DB_USERNAME` / `TEST_DB_PASSWORD`（兼容 `HP_TEST_DB_*`），结束后恢复原值并释放 BSTR；优先 `mvnw.cmd`，否则使用 PATH 中的 `mvn`；运行地理、所在地、内部鉴权与委托边界测试，并从 surefire 报告汇总通过/失败/跳过。
- `healthpilot-agent/scripts/test_environment_module.ps1`：使用 `.venv`，默认 `-m "not live"` 排除真实 API 用例，运行既有环境模块测试与新增集成测试，支持 `-Keyword` 定向与 `-Full` 全量。

**验证结果（区分类型）**

- 静态检查：新增两个 Java 测试文件用 JDK 17 `javac` 针对 `target/classes`、`target/test-classes` 与本地 Maven 依赖编译通过，无警告阻塞。
- Mock 测试：Python 新增 63 项通过；既有 `test_environment_module.py` 17 项通过；两者合计 80 项通过、2 项 live 排除，0 失败、0 跳过（`tests/conftest.py` 的离线边界拦截全部 HTTP/Redis）。
- 数据库集成测试：本轮未运行。当前机器无 Maven 可执行文件（项目无 Maven Wrapper），且未获得 `healthpilot_test_db` 密码，按约定不猜测密码、不影响正式库。两个 Java 测试类已就绪，待人工用上述脚本执行。
- 真实业务联调：未运行。未启动 Java、MySQL、Redis，未调用真实模型、QWeather 或 Tavily，未验证 Python→Java 真实内部接口与七天计划真实生成链路。

未暂存、提交或推送。

### 17.10.2 Agent 工厂化测试修复（任务 A）

旧测试仍导入已移除的模块级 Health Agent，或修改该实例的 Checkpointer；当前 Runtime 要求调用方传入 Agent。专项用例使用 `create_health_agent(InMemorySaver())`，保留真实 Agent 图、安全中间件与并发限制器，只替换模型生成和安全服务结果。并发用例额外核对四条调用链实际争用共享限制器，避免 Runtime 在进入模型前返回 REVIEW 造成假阳性。live 咨询用独立内存 Checkpointer 和安全注册表，Skills 手工脚本显式创建会话配置。

专项 78 项通过、2 项 live 排除。两个 live 用例另作收集检查，Skills 脚本仅验证可导入；真实模型及数据库、全量回归和任务 B 未执行。

### 17.10.4～17.10.6 回归集中修复（任务 C、D、E）

| 阶段 | 根因与改动 | 验收 |
| --- | --- | --- |
| C（Lifespan 与 API） | 旧 Fixture 未注入应用启动资源，旧 API 替身遗漏 Agent、注册表与归属 Repository。启动测试用独立 InMemorySaver、Repository 与环境资源替身，保留真实工厂、线程池和释放顺序。认证测试保留原 JWT 验证及限流路由，API 集成改用当前持久化归属接口，验证拒绝跨用户和未知会话、依赖失败停止执行。 | 136 通过、22 个 Redis 集成项因缺少 TEST_REDIS_URL 跳过。 |
| D（Runtime Context） | Mock Checkpoint 调用边界未接收 context，导致业务代码在进入 Agent 前抛出 TypeError。按真实调用链传递 context，有值时才交给 Agent，保留原有记忆与安全响应断言。另补齐会话路由测试的 environment_context=None 调用断言。 | Runtime 专项由 140 通过、18 失败变为 154 通过、4 项恢复失败、2 项 live 排除；最终全量发现的会话调用断言经补齐后，该文件 12 项全通过。 |
| E（计划环境契约） | 旧断言将 Agent 输入与裸 WeeklyPlanRequest 比较，未计入 Runtime 推导的 environmentContext。保持完整 JSON 等值断言，显式核对日期、降级和整份输入审查，API 拒绝客户端注入环境字段。环境专项同时验证三种生成模式有数据及服务故障时的表现。 | 191 通过、1 项 live 排除。最终环境专项 84 通过、2 项 live 排除。 |

基线由用户提供，选中 1254 项，1179 通过、38 失败、37 跳过。集中回归实际选中 1261 项，1218 通过、6 失败、37 跳过、0 错误、另有 25 项 live 取消选择，耗时约 20 秒。全量发现会话路由遗漏环境参数断言，已定向复验通过，未再执行第二次全量。新增 7 个参数化或独立场景。

待任务 F 的 5 项保持原测试及断言：`test_safe_session.py::test_retry_without_safe_checkpoint`；`test_context_runtime.py::test_rejected_output_restores_only_safe_history_or_clean_state[False]`、`test_exception_releases_session_lock_for_next_thread[commit]`、`test_failed_answer_preserves_clarification_and_retry_ignores_dirty_state[output]` 和 `[commit]`。共同现象是输出拒绝或提交异常留下物理 Checkpoint、尚无可信指针，现行策略在重试前拒绝继续执行。观察到的影响是同会话无法续跑，未观察到未审查状态进入后续对话。锁释放用例在后续请求的恢复环节失败，不能从该失败推断锁未释放。归属验证与 Checkpoint 恢复分属不同边界。

本轮只修改测试与维护手册。未运行真实模型、MySQL、Redis 集成及任务 F、G，未提交或推送。

### 18.10 人工决策模块版本和并发结果（本轮修复）

首次审批结果中的计划版本原本按 Long 写入 Jackson 树。Hibernate 7.4.13 的 JSON 快照通过序列化再反序列化生成，小范围整数重读为 IntNode，与实体中的 LongNode 严格比较不等。即使业务数据未变化，提交前的脏检查也可能再次更新决策并增加 @Version，使响应中的版本落后于数据库。现场日志显示首次与重复审批的响应版本为 1 和 2；本轮未使用 MySQL 捕获 SQL，已用相同版本 Hibernate 的实体映射和 JSON 快照验证该误判机制。既有 PESSIMISTIC_WRITE、终态提前返回、saveAndFlush 和 @PreUpdate 保留。

计划执行器使结果版本的 Jackson 节点宽度与当前 JSON 读回一致，超出 int 范围保留 long，JSON 数值和接口格式不变。并发失败日志虽然显示字段重排，Jackson 的对象相等性本身忽略键顺序；LongNode 与 IntNode 的类型差异才会让同值比较失败。集中测试采用精确整数和十进制解析后比较整个 JSON 树，仍检测缺失字段和变更值。重复与并发审批增加数据库提交后版本及结果校验，保留原决策 ID、版本和计划/任务条数断言。

在隔离源码副本中，158 个 Java 源文件、38 个测试源文件编译成功。无数据库验证复现旧快照的 LongNode → IntNode 脏判定，使用实际执行器验证 0、1、int 上限、int 上限 + 1、long 上限的结果均无误判且保留原值；也验证了 JSON 字段顺序、整型宽度、修改值和缺失字段。当前进程没有专用测试库密码，本轮 DecisionModuleTest 30 项未执行，用户报告的 28 通过、2 失败为修复前记录。集中子阶段验收仍待测试库实跑，无迁移变更或真实模型调用。

### 19.8 长期记忆集中验收

本地基线为 `1844d0d`，验收包括工作区尚未提交的 19.2～19.7 实现。Java 通过 V13 管理已确认的长期记忆，用户管理接口按归属和版本校验。Python 的内部查询采用 Service JWT 与绑定用户会话的 `user-memories:read` 委托，只返回当前用户的 ACTIVE 记录。跨服务记忆 ID 为字符串，查询分页和日期字段按 camelCase 传输。咨询工具在请求内绑定认证，最多四次读取，返回内容经过安全审查。公共健康搜索使用预设主题对应的固定查询。

修复 Health Agent 工厂的嵌套工具列表，真实执行图现在可同时加载环境和记忆工具。七天计划先读取完整的健康限制，再读取近期记忆；发现两次读取内容冲突、近期结果出现新限制或健康限制分页未读完时停止生成。无正式记忆时仍可生成计划。两次查询为独立读操作，合并只能识别已读数据中的冲突。

Python 专项收集 236 项，234 项通过，2 项真实服务测试排除，耗时 3.71 秒。包含真实 LangGraph 执行图和模型替身、请求身份隔离、并发查询预算、响应边界、工具安全审查及计划契约。Java 隔离编译通过，`AgentHttpBoundaryTest` 11 项通过，覆盖聊天委托权限与 HTTP 边界。新增长期记忆测试 15 项及既有决策测试 30 项仍待 MySQL 实跑。阶段 17 的安全 Checkpoint 恢复问题 F 未在本阶段复核。

历史 Checkpoint 仍可能保留以前的工具输出，停用和删除只影响正式记忆的后续查询。工具上下文中的认证信息不会进入本次测试的 Checkpoint。提示词要求将记忆作为资料处理，真实模型的指令遵循和抗注入能力待验。现有 Java 提案服务从可信的已持久化助手消息读取 `memoryChange`，普通聊天尚无自动生成并创建这类申请的调用链，集中测试使用合成的已持久化候选。第 20 阶段启动前应补齐 Java 专项实跑，并确认候选来源及历史保留边界。

### 20.9 长期记忆人工审批与恢复

本地审查以 `3e1aeef` 和 20.1–20.8 工作区为基线。Health Agent 在生产工厂启用审批工具与中间件，Runtime 将 `UPDATE_HEALTH_INFO` 交给 Health Agent。审批工具只提交候选。Python 保存原始中断和待审批记录后返回 `WAITING_APPROVAL`。待审批期间，重发相同原文可取回原提案，其他聊天请求返回 409。Python 启动检查 V005 所建的 `agent_pending_interrupts` 表。

Java 将聊天消息、决策与恢复任务一起持久化。审批和恢复事务依次锁定会话、决策及恢复任务，会话删除在会话锁下检查未完成审批。Java 从已提交的业务审批生成恢复参数，跨服务调用在数据库事务之外执行。Python 使用原中断 ID 和 Checkpoint ID 恢复，审核最终答复后在同一事务写入安全指针与恢复结果。Java 提交最终消息后才发送 ACK；已完成任务的重试只取已保存消息并补发 ACK。七天计划仍走既有决策流程。

离线集中首轮选中 233 项，229 通过、4 失败及 1 项同一测试的网络拦截清理错误，23 项排除。修复旧 API 与生命周期测试夹具并改用确定性 L1 输入后，受影响的三个文件定向复测 47 项通过。加入 V005 启动检查后，HITL 文件 10 项通过、1 项 MySQL 排除。真实执行图配合内存 Checkpointer 验证了四种审批终态、恢复后重复提案阻断、响应重取、ACK、安全审查失败及安全提交前故障重试。Java 编译通过，数据库无关的 HTTP 与服务测试合计 18 项通过。

待验证：V14/MySQL 事务专项、Python MySQL 重开恢复及实际 Java–Python 联调。首轮调用在 Java 获知 Python 会话 ID 前断开时，仍缺少可定位原审批的持久化请求标识；物理中断生成后、待审批行写入前的崩溃也没有自动恢复通道。它们与已存在待审批行时的安全续跑属于不同阶段。当前按单 Python Worker 验收，先补库测及联调，再判定第 20 阶段是否关闭。

#### 20.9 补充恢复与迁移修复

Java V15 按用户和首轮文本摘要保存未完成请求的 UUID。Java 先提交预约，再使用同一 UUID 发起或重发 Python 首轮请求。Python 只在受认证的 Java 入口接受预约标识，重复请求仍校验会话归属。待审批消息、决策和恢复任务落库时，在同一个 Java 事务清除首轮预约。首轮失败后的恢复要求重发相同文本，不会改动客户端接口。

没有待审批行时，Python 从物理会话头定位唯一的根审批中断，再按精确父 Checkpoint 链验证它源自当前安全起点且只有一个输入轮次。Runtime 复核原文、历史组合和记忆候选后补写原提案，不重跑模型或推进安全指针。首次暂停没有安全指针时按 V005 写入空命名空间。分支不一致、没有已持久化中断或安全服务异常时不自动接续。

独立 MySQL 8.0 验收发现尚未通过验证的 V14 使用了引用级联列的 STORED 生成列，建表失败。改用可索引的 VIRTUAL 生成列，保留每会话单一待恢复任务约束和外键级联。Flyway 若已留下 V14 失败记录，恢复步骤见运行手册。

Python 专项 51 项通过，包含真实 MySQL 物理中断及重开连接补登、恢复结果重取和 ACK。Java 编译及 18 项 HTTP 边界与服务测试通过。修正后的 V14/V15 已在另一个无网络的 MySQL 8.0.46 临时数据目录实测建表和级联删除。Java 完整数据库专项及双服务故障注入仍需在修正后的 V14 上跑完。联调夹具使用测试库、临时签名密钥和模型替身。

### 21.8–21.9 健康任务调度与站内通知

Java 在普通确认和审批执行两个入口内随正式计划提交调度记录。V16 以计划条目和本地自然日唯一确定任务。提醒设置、用户所在地变更以及可选的启动初始化复用同一同步流程。手动 IANA 时区优先，缺省时采用有效的所在地时区。没有提醒时间的任务进入 `DISABLED`，缺少可用时区进入 `WAITING_CONFIGURATION`。可执行任务进入 `PENDING`。已过期或已结束的记录不会因同步重新激活。夏令时按 Java 时区规则解释，重叠时取第一次出现的时刻，提醒宽限期最长 30 分钟且截断在本地日末。

到期任务由短事务通过 `FOR UPDATE SKIP LOCKED` 领取，写入唯一领取凭证、执行次数和最长四分钟租约后成为 `PROCESSING`。失败后按 30 秒、2 分钟间隔重试，最多三次。租约超时可重新领取，超过任务截止时间进入 `EXPIRED`，耗尽次数进入 `FAILED`。工作线程上限四个，外部 HTTP 位于读取与完成事务之间。完成时核对租约、计划版本、提醒配置及地区快照，保存通知与标记 `NOTIFIED` 同事务提交。每条调度最多一条通知。

`BODY` 与 `MENTAL` 才按需查询 Python 的 `POST /internal/api/v1/environment/reminder`。Java 每次签发带 `purpose=scheduled_environment` 的服务 JWT。Python 验签和防重放后检查用途，普通聊天与审批接口拒绝该凭证。请求使用所在地 camelCase DTO，响应使用 `region_key`、`status` 与 snake_case 环境字段。查询刷新天气、AQI 与预警，日照使用当地当天。预警 `false` 表示查询成功且无有效预警，`null` 表示状态未知。服务不可用时保留基础提醒，长任务说明优先截断以保留预警段。

前端通过 Java 的提醒设置和通知接口访问本模块。接口地址、可空字段、游标和版本规则见运行手册。调度功能与启动回填分别配置，默认关闭。数据库和真实外部服务的验收状态单独记录。

本轮基准为 `0ff571d` 加 21.1–21.7 工作区。修复了后台路由位置、缺失响应 Schema 与用途鉴权、过时预警误判、响应状态和字段不一致、长通知截断预警及过期任务重新调度。V16 原迁移在无网络的独立 MySQL 8.0 数据目录成功建表，`FOR UPDATE SKIP LOCKED` 通过语句验证。该验证没有覆盖 Spring 事务及并发领取。

### 22.1–22.2 React 页面规划与接口契约

基准为本地 `4348005`。保留现有布局、受保护路由、Axios 认证刷新和 Zustand 会话状态。新 DTO 汇总在 `healthpilot-web/src/types/healthManagement.ts`，业务调用使用 `src/api/healthManagement.ts` 及扩展后的 `src/api/services.ts`。

| 功能 | 页面及组件职责 | 当前 Java 契约 |
| --- | --- | --- |
| 所在地 | 复用 `/profile`，增加地区选择区。按实际 `hasChildren` 浏览层级，按 `selectable` 决定能否保存。搜索使用服务端别名匹配，保存前显示完整路径。 | `GET /api/v1/geo/countries`、`/regions/{id}/children`、`/regions/{id}`、`/regions/search?keyword&limit`，其中 `/regions` 以 `/api/v1/geo` 为前缀。所在地 `GET/PUT /api/v1/user-location`，PUT 仅提交 `regionId`。 |
| 长期记忆 | 规划 `/memories`。列表筛选和分页，表单编辑正式记录，候选继续在审批卡片中处理。 | `GET/POST /api/v1/memories`，列表支持 `category/status/page/size`。详情和修改用 `GET/PUT /{memoryId}`，停用和启用用 `POST /{memoryId}/deactivate`、`/reactivate`，删除用 `DELETE /{memoryId}?version=`。主动录入来源固定为 `USER_STATEMENT`。 |
| 七天计划 | 保留 `/plans` 与聊天计划卡片。计划变更展示候选与同版本目标，审批后读取正式计划。 | `GET /api/v1/health-plans`、`GET /{weekStartDate}`、`POST /draft`、`POST /{planId}/confirm` 保留。AI 候选通过聊天获得，后续用业务决策接口确认或拒绝。 |
| 人工审批 | 决策卡片共用于 `/chat`、`/plans` 与健康首页。Chat 即时响应读取 `decision`，历史读取助手消息中的 `decisions`。 | `GET /api/v1/decisions` 与 `GET /{decisionId}`，`POST /{decisionId}/approve` 或 `/reject` 只提交当前版本。仅记忆 HITL 使用 `POST /{decisionId}/resume`，结果为最终助手消息或 `null`。 |
| 提醒与通知 | `/reminders` 和 `/notifications`。布局仅持有当前用户未读数，通知页管理游标及已读状态。 | `GET/PUT /api/v1/health-reminder-settings`，`GET /api/v1/health-notifications`、`/unread-count`、`PATCH /{notificationId}/read`、`PATCH /read-all?throughId=`。 |
| 首页 | 复用根路由。组合画像、目标、已确认计划、未读数、PENDING 决策和周评估入口。今日任务从正式计划执行星期推导。 | 复用既有 Java 接口。各卡片独立加载和降级。 |

跨模块刷新由写操作的调用方触发。所在地保存后刷新画像区域及有效提醒时区。审批后重新查询决策，按类型刷新计划或记忆，再刷新当前会话。通知已读响应更新列表和角标，定期查询仅在有效登录期间运行，轮询组件卸载或账号变化时取消。读取使用 `useResource` 的取消与重载机制，读取结果按登录代次隔离。冲突时重新读取最新版本，并让用户重新确认写操作。超时先查状态，避免重放审批或聊天请求。通知、记忆、决策及历史消息 ID 保留十进制字符串。

当前 Java 契约有两个前端边界。计划生成时 Python 已使用环境数据，Java 候选计划和历史消息尚未返回结构化环境摘要。通知可以展示后端已保存的环境提醒正文。审批成功后 Java 会尝试恢复记忆 Agent，但终态决策本身无法证明恢复成功。恢复进度需通过当前会话历史或独立恢复接口核实。调整前记录只能查询当前目标，并核对 `targetVersion`，版本变化时不能当作申请创建时的快照。后续完整卡片、页面、前端轮询和真实联调在 22.3–22.9 完成。

本轮前端全量离线 90 项通过，后续定向复验请求层与新业务契约 23 项通过。TypeScript、ESLint 和生产构建通过。Vite 报告入口包约 755 kB，拆包优化留待页面集成阶段评估。

Python 专项 5 项通过。全量离线收集 1342 项，63 项因涉及真实服务、Redis 或 HITL MySQL 排除，首轮 1273 项通过、6 项失败。1 项旧 Runtime 调用断言补齐 HITL 参数后定向通过，剩余 5 项为已记录的 Checkpoint 任务 F。Java 源码和测试编译通过，离线专项 8 项通过。现有无库回归首次因隔离目录缺失地理数据出现 1 项环境错误，补齐既有数据后定向 9 项通过。合并最终 Java 离线报告为 152 通过、1 项真实 Redis 跳过。当前缺少专用测试库密码，Java 全量与新增 Spring/MySQL 测试未执行，真实跨服务环境查询未执行。React 可据契约准备适配，但计划与通知事务、并发领取和所在地变更仍需 MySQL 验收后再联调。

### 22.3–22.9 React 业务接入与验收边界

- 健康画像支持按行政层级浏览或按中文、英文及别名搜索。以服务端的可选状态和完整路径为准，确认保存后重新读取所在地。
- 长期记忆支持分类与状态筛选、分页、查看、创建、编辑、停用、重新启用和删除。正式记录与聊天审批候选分别管理，更新沿用 Java 版本检查。
- 每周计划支持从计划页打开 AI 助手申请生成、确认已有草稿、处理服务端返回的计划审批。调整卡片以同 ID、同版本草稿展示调整前后和任务变更。计划审批只走 Java。版本冲突或请求结果不明时先读取状态，用户确认后才可再次提交。
- AI 助手即时消息和历史消息均可展示待审批的长期记忆，确认或拒绝后刷新当前会话。Agent 恢复通过独立接口检查或重试，不重复写入已经处理的审批。审批刷新不会切回已离开的会话。
- 提醒使用总开关、手动 IANA 时区或所在地时区及五类时间。通知支持未读筛选、字符串游标、单条与截止 ID 批量已读、预警和环境数据不可用提示。布局在登录期间每 60 秒查询未读，已读操作触发刷新。退出或换账号清除角标和私有页面状态。
- 首页复用现有画像、目标和计划，独立读取审批与未读情况。今日任务从已确认计划和有效时区计算，继续提供每周评估入口。

公开 Chat 请求没有来自 Java 的同周草稿目标及版本，前端无法发起可信的 AI 草稿调整。Java 计划和审批 DTO 也尚未返回生成时的结构化环境数据。前端可以处理已存在的调整决策，并展示调度通知所带的环境内容；这两项接口缺口需要后端单独处理。记忆与计划审批的旧版本对比依赖目标仍处于同版本，并无历史快照接口。首页决策列表也没有会话 ID，记忆审批需打开对应的历史会话。真实 Java–Python、数据库持久化及浏览器人工验收使用运行手册的流程确认。

本轮前端共 7 个测试文件、97 项离线测试通过。新增 7 项页面流程测试覆盖所在地确认、记忆写入及停用、审批冲突重读、Agent 恢复失败重试、计划草稿差异与 Java 审批、提醒版本和通知长 ID。TypeScript、ESLint 和 Vite 构建通过。桌面 Chrome 使用仅本机的模拟 API 验证登录、首页和新增业务路由，390px 视口验证抽屉导航及长期记忆、通知页面无横向溢出。Vite 主包约 773 kB（gzip 256 kB），仍有体积提示。本机 Java 8080 和 FastAPI 8000 未监听，真实审批、会话重启恢复、跨账号数据库隔离和到期调度未执行。

## 第五章 HealthPilot-mobile（React Native 手机端）

`healthpilot-mobile` 是独立的 Expo SDK 58 工程，使用 React Native 0.88、React 19.3、TypeScript strict 和 Expo Router。文件路由位于 `src/app`，今日、助手、通知和我的使用原生底部导航。基础工程只显示设备本地日期和入口状态，不读取任何健康数据。

业务接入阶段将由手机端调用 Java，复用已有的身份、会话、计划和审批契约。第一批接入登录、首页和历史会话读取。凭证持久化、审批提交、站内通知读取和系统推送属于后续工作。当前 Android 包名和 iOS Bundle ID `com.healthpilot.mobile` 用于开发，发布前需确认。

基础工程已通过 TypeScript 检查及 Android Metro 导出。锁定 Expo 58.1.5、React Native 0.88.2、React 19.3.0 和 Expo Router 58.1.2。Pixel 7 Pro 模拟器已启动，本轮 Expo Go 下载超时，四页实机渲染仍待验证。
