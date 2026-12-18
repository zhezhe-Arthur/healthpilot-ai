# HealthPilot AI 健康计划生成与预览验收

2026-12-17 · 基线 `e9a7958` · Windows 单进程开发环境

## 结论

“规划健康计划”已在独立实例中用虚构账号走通真实模型链路。第二轮返回 `HTTP 200 / READY / GENERATE_PLAN`。2026-12-21 至 2026-12-27 共 9 项，覆盖七天，包含运动、饮食、睡眠和目标。本轮未返回心理类别，组件对心理类别的展示用虚构样本验证。生成前后该用户在 Java 计划列表中的条数均为 0。

通过开发阶段候选预览验收。原有 Java 和 FastAPI 常驻进程没有重启，仍需用户部署新代码后亲自检查页面。未接入聊天候选保存、确认、自动调整、多轮参数补充或定时生成。

- [人工验收步骤](../testing/健康计划生成验收-2026-12-17.md)
- [HTTP 与模型脱敏记录](plan-generation-evidence-2026-12-17.json)
- [开发手册](../development.md)第 1.10、3.16、4.8 节及本机运行手册第 1.9 节

## 修复与业务边界

1. **入口**。原先聊天只有文本和会话 ID，命中计划路由后缺少完整 `plan_request` 便直接返回。现将“规划健康计划”纳入明确的健康计划生成规则，保留否定、非健康对象及复杂表达的原有处理。外部 ChatRequest 不增加任何计划参数。只有经过入口审查并路由到生成时才取数。
2. **授权**。Java 每次聊天按可信用户、登录会话签发委托。Python 每次 GET 单独签发服务 JWT，Java 分别校验画像与目标权限、委托绑定、登录会话和防重放。新增内部 GET 只查当前用户 ACTIVE 目标。已有画像单权限不能读取目标。登录审计测试改为只统计本例注册的用户，保留成功记录等于 1 的断言。
3. **编排**。Python 用现有客户端逐次读画像和进行中目标，校验响应大小、类型、必填字段、目标状态、数值和单位配对。只传必要字段给模型。默认取画像当地下一自然周一，周一当天也取七天后。支持本周、下周、下下周、明确 ISO 周一等有限表达。冲突、已过周或无法处理的已识别日期要求重述。缺少资料时给出对应页面指引，权限、服务或格式异常时停止。
4. **生成**。固定 MANUAL 和 GENERATE，不使用对话记忆填补正式资料。保留显式内部请求和 ADJUST 的已有约束。澄清了初次手动新建与缺反馈延续的 Skill 适用范围。中间件对完整 JSON 和结构化输出再次审查。运行原计划守卫、Pydantic 和 Java 草稿转换，星期拒绝字符串和布尔值。异常日志只记类型。候选不推进咨询 Checkpoint。
5. **展示**。React 只在 READY 且意图和数据结构满足条件时展示候选。按分类和排序展开日期、数量及单位，保留安全提示。不渲染非法计划字符串，不展示非 READY 业务数据，不在预览里调用保存或确认接口。每周健康计划页仍只展示已保存数据。
6. **验收工具**。新增隔离的 `--plans` 路径。模拟时只替换模型边界，继续执行真实 Weekly Plan Agent 图、双向认证、资料查询、审查中间件及 DTO 转换。真实模型轮单独执行。普通离线测试同时阻止 httpx 和已安装的 httpx2 真实网络访问，保留 Redis 保护。

## 测试结果

| 范围 | 结果 | 耗时及边界 |
| --- | --- | --- |
| Java Maven 全量 | 209 通过，0 失败、错误或跳过 | 26.196 秒。JDK 17，隔离源码副本、临时密钥、healthpilot_test_db |
| Python 离线 | 收集 1,174，1,110 通过，64 取消选择 | 21.46 秒。排除 37 项 Redis 与 27 项 live |
| Python 含本机 Redis | 收集 1,174，1,147 通过，0 失败、错误或跳过，27 项 live 取消选择 | 24.82 秒。包括上一行的离线用例和 37 项真实 Redis，不能把两行相加 |
| React | 4 个测试文件，77 通过 | 4.65 秒。类型、ESLint、Prettier 和生产构建通过。Vite 仍提示主包约 755 kB |
| 计划 HTTP | 5 次同一会话聊天，2 次预期 REVIEW、3 次 READY，另验证内部接口授权 | 12.937 秒含启动。Vite preview → Java → FastAPI → Java，临时端口、测试库和隔离 Redis 前缀，模型替身 |
| 既有双向认证回归 | 原 E01 至 E25 场景通过，8 次顶层聊天 | 17.172 秒含启动。真实本机 HTTP、模拟模型。并发重放只放行 1/10，依赖故障 503 |
| 真实模型第一轮 | 业务 READY，计数断言失败 | 聊天 22.469 秒。记录了 12 次生成，旧计数器漏记 httpx2，原定 8 次上限未生效，实际 HTTP 次数无法还原 |
| 真实模型第二轮 | 业务及脚本断言通过 | 聊天 16.421 秒。13 次模型生成和 13 次 DeepSeek HTTP 请求，读取 weekly-planning 入口 1 次、其他文件 15 次，护栏两次输入与一次输出 PASS |

两次真实聊天均使用虚构资料。第二次采用独立的 16 次上限，生成与实际发送分别计数，包含重试。测试上限不约束常驻生产进程。未核对供应商账单。第二次模型联调后进一步补充日期表达、测试脚本中的权限场景和列表说明，最终回归使用模型替身，没有再次调用付费模型。HTTP 经前端代理验证，React 渲染由组件测试验证，未进行浏览器人工视觉或移动端实测。

### 初次失败及处置

- Java 首次运行 209 项中 1 项失败。登录审计统计了测试库中其他用户的 12 条历史记录。按当前测试用户核对后通过，未清空数据库。
- Python 最初新增的 3 个反例用例把 L1 未匹配误判为返回 None。按原有契约明确断言 `IntentType.UNKNOWN`，并独立验证纯否定不取数、不调用 Agent。
- 前端初次严格类型检查发现 5 处数组索引可能为空。修正索引访问并补充消息条数断言，未降低编译选项。
- 首轮模型证据文件保留失败记录。确认 SDK 使用 httpx2 后同时纳入两个客户端，增加生成层上限及离线计数回归。两轮计数应分别阅读。

## T01 至 T20 证据

| 编号 | 场景和结果 | 验证方式 |
| --- | --- | --- |
| T01 | 原句生成正确周的有效候选 | 两轮真实聊天，第二轮计数完整 |
| T02、T03 | 缺画像不查询目标，无有效目标不调用模型，均提示补充 | 真实业务 HTTP、模型替身 |
| T04 | 错误权限两方向均 403，普通用户凭证访问内部目标 401 | HTTP、Spring 集成 |
| T05 | 只返回使用者本人的 ACTIVE 目标，错误委托匹配 401 | 两个虚构账号，另用 Spring 集成核验附加用户参数无效 |
| T06、T07 | 过期委托 401，首次查询 200 且 no-store，重复凭证 401 | 真实内部 HTTP，测试密钥 |
| T08、T09 | 网络、超时、非法响应、异常目标字段均阻止候选 | Python 模拟 HTTP 与 Runtime，未停止常驻 Java |
| T10、T11 | 修改作息和目标后，本轮输入反映最新数据 | 真实 HTTP，同一会话，替身精确复核两个字段 |
| T12、T13 | 错误日期、错误类别、无效星期、非法数量等被拒绝 | Python、React 反例 |
| T14 | 原始输入、完整 JSON 或输出未通过审查时无有效数据 | 模拟审查拒绝与前端异常响应测试 |
| T15、T16、T17 | 咨询、画像、非健康问答回归通过 | 离线测试，画像另有真实业务 HTTP。未单独复测真实咨询和非健康模型 |
| T18 | 跨年日期、五类任务、数量、缺资料提示、异常数据隔离通过 | React 组件及状态测试 |
| T19 | 同一会话连续请求分别取数，保持会话 ID | 5 次连续 HTTP 与离线测试 |
| T20 | 用户计划列表生成前后均为 0 | 经 Java 对该用户全部计划的数据库查询验证，未做全库审计或并发写入验证 |

## 风险和后续验证

- 当前没有独立目标确认字段，采用用户手动保存且进行中的目标。目标日期不等同于过期时间。两次只读请求之间可能发生资料编辑，无法保证同一数据库快照。
- 聊天委托在意图识别之前同时具备两项只读权限。回调范围由固定接口、JWT、会话和权限共同约束。健康资料及用户输入会传给审查和生成模型，生产前应评估用户知情授权、数据最小化、日志与供应商处理边界。
- 单个响应上限 64 KiB，目标过多时整次拒绝。自然语言日期解析范围有限，复杂时间表达仍可能误判。提示补充资料后需要重新发完整请求。
- 结构与安全分类通过无法证明临床适用性、用药建议绝对安全或每个领域都已充分覆盖。未对模型内容做临床审核。真实读取文件只能证明发生读取，不能证明每一条规则都被遵守。
- 未运行 27 项常规 live 用例、付费压力测试或移动端验收。保留原有单进程、内存会话、超时与取消边界。生产前仍需请求成本控制、用户复核、幂等保存和版本冲突处理。

## 文件清单

以下路径分别相对于各小节的目录。保留原有 `healthpilot-server/target/classes/application.yml` 工作区改动，未将其计入本次修改。未暂存、提交或推送。

### healthpilot-server

- 修改 [src/main/java/com/healthpilot/server/agent/client/AgentClient.java](../../healthpilot-server/src/main/java/com/healthpilot/server/agent/client/AgentClient.java)
- 修改 [src/main/java/com/healthpilot/server/auth/security/service/DelegationJwtService.java](../../healthpilot-server/src/main/java/com/healthpilot/server/auth/security/service/DelegationJwtService.java)
- 修改 [src/main/java/com/healthpilot/server/auth/security/service/InternalServiceAuthenticationFilter.java](../../healthpilot-server/src/main/java/com/healthpilot/server/auth/security/service/InternalServiceAuthenticationFilter.java)
- 修改 [src/main/java/com/healthpilot/server/config/SecurityConfig.java](../../healthpilot-server/src/main/java/com/healthpilot/server/config/SecurityConfig.java)
- 新增 [src/main/java/com/healthpilot/server/healthgoal/controller/InternalHealthGoalController.java](../../healthpilot-server/src/main/java/com/healthpilot/server/healthgoal/controller/InternalHealthGoalController.java)
- 修改 [src/test/java/com/healthpilot/server/agent/AgentClientTest.java](../../healthpilot-server/src/test/java/com/healthpilot/server/agent/AgentClientTest.java)
- 修改 [src/test/java/com/healthpilot/server/agent/AgentHttpBoundaryTest.java](../../healthpilot-server/src/test/java/com/healthpilot/server/agent/AgentHttpBoundaryTest.java)
- 修改 [src/test/java/com/healthpilot/server/auth/InternalSecurityIntegrationTest.java](../../healthpilot-server/src/test/java/com/healthpilot/server/auth/InternalSecurityIntegrationTest.java)
- 修改 [src/test/java/com/healthpilot/server/auth/LoginGuardTest.java](../../healthpilot-server/src/test/java/com/healthpilot/server/auth/LoginGuardTest.java)
- 修改 [src/test/java/com/healthpilot/server/auth/SignedCredentialTest.java](../../healthpilot-server/src/test/java/com/healthpilot/server/auth/SignedCredentialTest.java)

### healthpilot-agent

- 修改 [app/agent/weekly_plan_agent.py](../../healthpilot-agent/app/agent/weekly_plan_agent.py)
- 修改 [app/infrastructure/java_business_client.py](../../healthpilot-agent/app/infrastructure/java_business_client.py)
- 修改 [app/intent/classifier.py](../../healthpilot-agent/app/intent/classifier.py)
- 修改 [app/intent/rules.py](../../healthpilot-agent/app/intent/rules.py)
- 修改 [app/runtime_context.py](../../healthpilot-agent/app/runtime_context.py)
- 修改 [app/runtime.py](../../healthpilot-agent/app/runtime.py)
- 新增 [app/schemas/health_goal.py](../../healthpilot-agent/app/schemas/health_goal.py)
- 修改 [app/schemas/health_plan.py](../../healthpilot-agent/app/schemas/health_plan.py)
- 新增 [app/services/plan_request_builder.py](../../healthpilot-agent/app/services/plan_request_builder.py)
- 修改 [app/skills/weekly-planning/SKILL.md](../../healthpilot-agent/app/skills/weekly-planning/SKILL.md)
- 修改 [README.md](../../healthpilot-agent/README.md)
- 修改 [requirements.txt](../../healthpilot-agent/requirements.txt)
- 修改 [tests/conftest.py](../../healthpilot-agent/tests/conftest.py)
- 修改 [tests/infrastructure/test_java_business_client.py](../../healthpilot-agent/tests/infrastructure/test_java_business_client.py)
- 新增 [tests/infrastructure/test_model_budget.py](../../healthpilot-agent/tests/infrastructure/test_model_budget.py)
- 修改 [tests/manual/bidirectional_acceptance.py](../../healthpilot-agent/tests/manual/bidirectional_acceptance.py)
- 新增 [tests/manual/model_budget.py](../../healthpilot-agent/tests/manual/model_budget.py)
- 修改 [tests/planning/test_plan_contract.py](../../healthpilot-agent/tests/planning/test_plan_contract.py)
- 新增 [tests/runtime/test_plan_generation.py](../../healthpilot-agent/tests/runtime/test_plan_generation.py)
- 修改 [tests/shared/profile_fixtures.py](../../healthpilot-agent/tests/shared/profile_fixtures.py)

### healthpilot-web

- 修改 [README.md](../../healthpilot-web/README.md)
- 新增 [src/components/PlanPreviewCard.tsx](../../healthpilot-web/src/components/PlanPreviewCard.tsx)
- 修改 [src/pages/ChatPage.tsx](../../healthpilot-web/src/pages/ChatPage.tsx)
- 修改 [src/pages/PlansPage.tsx](../../healthpilot-web/src/pages/PlansPage.tsx)
- 修改 [src/stores/chat.ts](../../healthpilot-web/src/stores/chat.ts)
- 修改 [src/styles/global.css](../../healthpilot-web/src/styles/global.css)
- 修改 [src/test/chat.test.tsx](../../healthpilot-web/src/test/chat.test.tsx)
- 修改 [src/test/health.test.tsx](../../healthpilot-web/src/test/health.test.tsx)
- 新增 [src/utils/planPreview.ts](../../healthpilot-web/src/utils/planPreview.ts)

### docs

- 修改 [development.md](../../docs/development.md)
- 新增 [reports/plan-generation-2026-12-17.md](../../docs/reports/plan-generation-2026-12-17.md)
- 新增 [reports/plan-generation-evidence-2026-12-17.json](../../docs/reports/plan-generation-evidence-2026-12-17.json)
- 本地更新，按原规则忽略 [run.md](../../docs/run.md)
- 新增 [testing/健康计划生成验收-2026-12-17.md](../../docs/testing/健康计划生成验收-2026-12-17.md)
