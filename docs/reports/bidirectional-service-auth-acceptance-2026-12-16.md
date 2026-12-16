# HealthPilot AI 双向服务认证与健康画像查询工程验收

2026-12-16 · 本地工作区 · 单进程开发环境

## 1. 结论与范围

**当前版本可进入受控 Agent Tools 的开发准备阶段，尚未验证生产部署条件。** 本轮验证了登录用户只读查询本人画像的完整服务路径，未发现仍可复现的 P0/P1 缺陷。未开放通用工具、写操作、任意 URL、HITL、SSE 或长期记忆。未启动下一阶段开发。

- Java、Python、React 的自动化测试共 1342 项通过。真实 Redis 已计入对应语言的统计。Java 全量包含 1 项显式真实 Redis 并发测试，Python 真实 Redis 单独执行。
- HTTP 的 E01–E25 均有对应证据。最后一轮经 Vite 代理执行公开请求，另有一条真实 422 脱敏检查。E25 的普通健康咨询由真实请求 M04 补充。实际浏览器页面操作和视觉效果不在本次验证结果中。
- 真实模型请求共 6 次，5 次 READY，1 次符合预期的 REVIEW。Guard 观测到 11 次通过，L2 意图模型 1 次。普通咨询返回 HEALTH_CHAT，**DeepSeek 底层调用次数未可靠记录**。未追加请求补计数。
- [脱敏 HTTP 与模型证据](bidirectional-service-auth-evidence-2026-12-16.json)包含状态、断言结果、计数及耗时，不包含令牌、账号、会话标识或画像内容。

## 2. 工作区和隔离措施

开始时分支 `main`，HEAD 为 `d42ee471870971ecf5ae4b52e9572d867d14d094`。复核了 `git status`、工作树和索引差异。初次检查已有 13 个暂存文件、36 行新增，工作树对索引有 46 个差异文件，用户启动服务后复查为 47 个。两侧有重叠，包含开发中的 Java、Python 双向认证、查询逻辑、配置、测试、手册以及已有编译产物。采用本地源码，未以远程代码覆盖，未暂存、提交或推送。

用户启动后复核 Java 8080、FastAPI 8000、前端 5173、Ollama 11434 均为 HTTP 200，Redis 6379 返回 PONG。MySQL 3306 通过测试库查询、迁移校验、真实登录和画像读回验证。原端口只用于检查服务状态，修复效果以独立实例为准。

| 隔离项 | 实际做法 |
|---|---|
| Java | 将当前 POM 和 src 复制到独立目录，全量使用 JDK 17、Maven 离线依赖。测试初始化器强制测试库、临时密钥，默认 Python 和 Redis 地址均指向本机不可用端口。 |
| MySQL | 仅使用 `healthpilot_test_db`。集成测试执行 `SELECT DATABASE()` 断言库名，会话撤销和过期用例在测试事务内操作。HTTP 脚本注册随机虚构账号并保留测试库中的业务记录。 |
| 凭证 | Java 和 Python 分别临时生成 2048 位 RSA，登录密钥单独随机生成。测试库口令经本机既有配置传入进程。没有用开发环境服务私钥签发测试凭证。 |
| Redis | 使用本机 Redis 及 `healthpilot:test:<uuid>` 随机命名空间。防重放和限流键有 TTL，仅删除本次前缀下的键，未清库。生产归属键自身仍无回收 TTL。 |
| HTTP | 临时 Java、Uvicorn、Vite 预览、MySQL 和 Redis 测试代理只绑定回环地址。故障通过切断测试代理的连接注入，仅关闭脚本创建的进程。未重启或停止用户的服务。 |
| 模型 | 普通 pytest 保留网络拦截。HTTP 功能批次仅替换安全模型响应，禁止调用真实 DeepSeek。真实批次启用本机 Ollama 和现有咨询模型，关闭追踪，只使用虚构输入。 |

## 3. 实际链路

```text
React → Vite /api → Java 用户过滤链 → AgentController / Service / Client
  → Java RS256 服务 JWT（内含独立签名的委托 JWT）
  → FastAPI 验签和身份一致性 → Redis 防重放、限流、归属 → Runtime
  → 输入审查 → QUERY_PROFILE → JavaBusinessClient
  → Python RS256 服务 JWT + X-User-Delegation
  → Java 内部过滤链 → 验签、摘要、受托服务、MySQL 登录会话、Redis JTI、到期复核、权限
  → GET /internal/api/v1/health-profile → MySQL
  → Python DTO 校验、固定模板、输出审查 → Java 响应适配 → React
```

1. Java 仅从已认证 Principal 读取用户 ID 和登录会话 ID。委托的 `sub`、`sid`、`delegate`、`scope`、`aud`、`jti`、签发及过期时间随签名保护。登录会话可包含多个聊天线程。
2. 外层服务令牌和回调服务令牌均为 30 秒，委托为 180 秒。Python 验证外层签名后，用 Java 公钥验证嵌套凭证，核对签发方、接收方、受托服务和用户。缺少委托字段的旧令牌仍可用于普通聊天，显式空值被拒绝。没有委托授权的查询返回 REVIEW。
3. 每次回调独立签发 Python 服务令牌。其 `delegation_sha256` 绑定原始委托。Java 在通过验签、摘要和委托校验后查询登录会话，检查用户归属、撤销和过期。Redis 原子写入带过期时间的 JTI。最后再次严格比较两份凭证的过期时间，不再叠加 3 秒时钟容差。
4. 仅授权持有 `health-profile:read` 的内部 GET 路径。查询用户由内部认证上下文确定。Python 不直连 MySQL。模型不能指定账户、请求头、任意业务地址或路径。既有计划生成与调整路径保留。
5. 画像查询保留原 threadId，数据格式为字符串。非 READY 不向前端返回业务数据、候选记忆或调整目标。画像查询不调用 Health Agent、不写 Agent Checkpoint。输出审查仍会看到格式化的画像正文。

## 4. 发现、复现和修复

| 级别 | 复现和影响 | 修复与证据 |
|---|---|---|
| P1 | Chat 路由执行 Runtime 后没有返回 Adapter 结果。已通过认证的普通请求也触发响应校验异常。 | 返回 `to_chat_response(result)`。原 API、并发容量测试及 E06、E07、E24、E25 均通过。 |
| P1 | 两个用户的合法委托和外层服务凭证被错误组合时，Python 原先只检查委托格式。外层用户可能用于限流、归属，内层用户用于查询。 | 专门构造两份真实临时签名的错配凭证，修复前 1 项失败。现在进入 Redis 和 Runtime 前验签并核对内外用户。Java 仍完成最终授权。 |
| P2 | API 拒绝额外身份字段或错误类型时，默认 422 详情包含原始输入，误传的凭证或健康备注会被回显。 | 5 项断言先复现。保留 422 和 detail 列表，只输出错误类别、受控位置和固定说明。自动化及真实 HTTP 脱敏复测通过。 |
| P2 | 主配置与测试配置中的 Redis 块位于 `delegation-jwt.data`。Spring 可能回退默认 Redis，偏离指定实例和超时。 | 移回 `spring.data.redis`。普通测试强制隔离，真实测试另建连接。E18 切断指定代理返回 503，恢复后 E20 成功。 |
| P2 | 在凭证已过期但仍处于时钟容差内时，原逻辑会尝试消费 Redis 键。统一认证最终仍会拒绝。 | 消费前拒绝已过期服务凭证，延长 TTL 只用于防重放记录。保留消费后的严格复核。 |
| P2 | RSA 私钥加载可接受缺少 PEM 包装的原始编码，重复标记也可能被全局替换删除。 | 两项参数化测试复现。公私钥统一校验外层标记，仅解码内部内容。保留 RSA 类型、长度及公私钥匹配检查。 |
| P2 | Python 独立签发入口允许部分非法三段格式，底层签名失败可能暴露原始异常。 | 复用委托格式检查，统一转换为无敏感值异常，签名失败不重试。 |
| P2 | Java 出站未显式排除系统代理，双方地址校验存在缺口。Python 对上游响应整包读取，缺少体积限制。 | 两向禁用系统代理和跳转，限定本机 HTTP 或 HTTPS。Python 按固定路径发送独立凭证，拒收 Cookie、非预期编码，流式读取上限 64 KiB，出错也关闭响应。 |
| P2 | 已验证的画像 DTO 再验证时，时间字段为 datetime，原验证器只接受字符串。文本中的 HTML 标记也需明确转义。 | 支持无时区 datetime 再校验，继续拒绝带偏移的值。转义 HTML 尖括号、Markdown 图片和多行结构，保留前端安全渲染。 |
| 测试适配 | 旧替身只接收 thread_id，未核对请求业务上下文。首次过期会话用例写入了本地时区时间，实际没有过期。 | 适配精确参数和调用验证。过期夹具按项目 UTC DATETIME 写入，先断言会话无效，再要求 401。未改变业务时钟策略。 |

首轮 Python 专项 218 通过、24 失败，修复后 242 通过。后续独立加入身份错配和响应脱敏回归。Java 首轮专项 115 项中 4 项失败，修复及补充传输测试后专项 124 项全通过。上述中间批次均未累加到全量统计。

## 5. 最终测试统计

| 模块 | 收集数量 | 通过 | 失败 / 错误 | 跳过 / 排除 | 耗时 |
|---|---:|---:|---:|---:|---:|
| Java 全量 | 202 | 202 | 0 / 0 | 0 / 0 | 28.416 s |
| Python 离线 | 1104 | 1040 | 0 / 0 | 0 / 64 | 18.30 s |
| Python Redis | 1104 | 37 | 0 / 0 | 0 / 1067 | 6.72 s |
| React Vitest | 63 | 63 | 0 / 0 | 0 / 0 | 7.03 s |
| HTTP E01–E25 | 25 | 25 | 0 / 0 | 0 / 0 | 16.094 s |
| 真实模型 M01–M06 | 6 | 6 | 0 / 0 | 0 / 0 | 47.203 s |

- Maven 使用 `mvn -o test`。29 个测试类的 Surefire XML 合计 202 项，包含原业务回归。Java 真实 Redis 用例 `realRedisOnlyOneWinner` 耗时 0.648 秒，40 个线程对同一 JTI 只放行一次，其他 JTI 可以独立使用。
- 两轮 Python 在同一集合选取互斥标记。离线排除 37 个 Redis 和 27 个 live。Redis 轮排除 1040 个离线和 27 个 live。去重后运行 1077 项。27 个 live 涉及意图、医疗安全、真实中间件、Runtime 和计划，未直接执行，受本轮真实模型请求上限约束。M01–M06 不替代这些用例。
- React 共 4 个测试文件。先核对 `npm run`，再执行 test、lint、typecheck、build。后三项退出码均为 0，命令分别耗时约 3.98、3.11、4.12 秒。前端代码未改。构建预览通过独立 Vite 代理完成公开接口联调，未做人工页面验收。
- 表中 HTTP 为最终独立实例批次，另有测试账号准备和 422 脱敏验证，不重复计入 25 项。此前受控联调也使用虚构账号。真实模型批次独立执行，在最后的 422 错误响应脱敏修改之前完成。最终版已重跑两轮 Python 和完整受控 HTTP，未重复消耗模型额度。

### 场景与测试映射

| 范围 | 实际覆盖 |
|---|---|
| J01–J21 | SignedCredentialTest、ServiceJwtIssuerTest、ServiceJwtVerifierTest。合法及错误 PEM、密钥类型与长度、错签、算法、主体、受众、时间、JTI、摘要和必填字段。 |
| J22–J36 | DelegationJwtServiceTest、SignedCredentialTest、AgentHttpBoundaryTest、Python 身份错配回归。包含用户范围、sid、超期、凭证互换、类型冒充和内外用户一致性。 |
| J37–J48 | RedisReplayProtectionTest、InternalServiceAuthenticatorTest、E09–E14、E21。真实 SET NX、TTL、重复消费、异常及签名无效不扣额。 |
| J49–J60 | InternalServiceAuthenticatorTest、InternalSecurityIntegrationTest。测试库真实会话、失效、全部撤销、归属、依赖异常和上下文。最终到期检查用受控时间声明验证，未人为阻塞真实数据库直至令牌过期。 |
| J61–J80 | InternalServiceAuthenticationFilterTest 和实际双过滤链 SpringBootTest。权限不足的用例仅替换已认证结果，仍经过真实授权链。其余正常链使用临时 RSA，Redis 故障另经 HTTP 代理验证。普通登录注册、健康检查由原测试和 E01–E03 验证。 |
| J81–J90 | 测试库、MockMvc 及真实 HTTP。用户参数无法改变查询主体，正常 200、未建 404、中文、可空字段、no-store 与实际 DTO 互通。 |
| P01–P24 | test_service_jwt_issuer、test_service_auth。私钥缓存、独立签发、摘要、异常脱敏、委托必填条件、签名、错配、不可变上下文和隐藏 repr。 |
| P25–P58 | test_java_business_client 的 46 项，使用 MockTransport 模拟响应状态、四类超时、断流、越界、响应格式、无重试、无跳转、Cookie、并发身份及资源关闭。 |
| P59–P66 | test_lifespan。共享客户端、重启、关闭异常、取消、Redis 关闭和 AnyIO 容量恢复。 |
| P67–P84 | test_health_profile 的 34 项及真实 DTO 往返。Java BigDecimal 实际收到 JSON 数值，LocalDateTime 实际收到无偏移 ISO 字符串，Python 成功解析。 |
| P85–P116 | test_query_profile 的 18 项，加上 Chat API、security_chain、原计划、短期记忆与并发测试。覆盖上下文传递、归属、路由、模型隔离、失败关闭、输出审查、同线程串行、跨用户并行和安全指针不变。 |

## 6. 真实 HTTP 和真实模型

| 编号 | 结果与判定 |
|---|---|
| E01–E05 | Java、FastAPI、MySQL、Redis 可用，公开 API 经 Vite 代理。A、B 注册 201、登录 200、不同画像创建 201。另有一个未建画像账号。 |
| E06–E07 | 两次均 HTTP 200、QUERY_PROFILE、READY，分别核对各自的虚构标记，客户端和安全审查均实际走到。 |
| E08–E11 | 普通 Access Token 访问内部路径 401。有效双凭证 200。相同服务 JWT 再次发送 401。同一委托搭配新服务 JWT 200。 |
| E12–E14 | 互换委托、签名变更、过期凭证均为 401，无业务数据。 |
| E15–E17 | A 退出 200。退出前尚在有效期内的委托搭配新服务 JWT 返回 401。B 继续查询 200、READY。 |
| E18–E20 | 断开隔离 Redis 代理为 503，断开隔离 MySQL 代理为 503。恢复后用新服务凭证查询为 200，画像内容和 no-store 正确。 |
| E21–E22 | 10 个请求同时使用相同服务 JWT，1 个 200、9 个 401。两用户同步发起画像查询均为 200，只出现各自标记。 |
| E23–E24 | 更新后版本递增并读回最新标记。没有画像的账号收到 REVIEW 和填写提示，无数据或候选记忆。 |
| E25 | 受控批次验证 GREETING、READY。真实批次 M04 验证 HEALTH_CHAT、READY。 |
| 追加 | 使用临时签发服务 JWT 向 FastAPI 提交未知凭证字段，HTTP 422，响应不含误传值。 |

HTTP 受控批次使用真实网络、真实 Java 和 Python 认证、真实 MySQL 与 Redis，替换 Guard 响应。内部边界测试用临时密钥及实际测试登录会话生成受控凭证。公开聊天链由 Java 正常签发委托，Python 正常生成回调服务凭证。

| 请求 | 结果 | 记录的调用 | 请求耗时 |
|---|---|---|---:|
| M01 用户 A | QUERY_PROFILE / READY | 输入、输出审查各 1，画像回调 1 | 8.781 s |
| M02 用户 B | QUERY_PROFILE / READY | 输入、输出审查各 1，画像回调 1 | 1.047 s |
| M03 无画像 | QUERY_PROFILE / REVIEW，提示补充 | 输入审查 1，画像回调 1，无画像正文 | 0.453 s |
| M04 普通咨询 | HEALTH_CHAT / READY | 输入、输出审查各 1，L2 分类 1 | 24.313 s |
| M05 更新后查询 | QUERY_PROFILE / READY | 输入、输出审查各 1，画像回调 1 | 1.313 s |
| M06 沿用咨询线程 | QUERY_PROFILE / READY，threadId 一致 | 输入、输出审查各 1，画像回调 1 | 1.031 s |

真实批次统计包含独立进程启动、账号准备和回收时间。无顶层请求失败，未追加顶层重试。M04 的调用计数器未捕获可核对的 DeepSeek HTTP 次数，不能据此推断零调用，也不能据此给出账单数量、Skills 实际读取或记忆提取成功结论。脚本后续增加生成入口计数，未用新计数器重跑付费请求。多轮断言只证明沿用同一线程正确查询，未覆盖所有上下文语义。

## 7. 本轮实际修改文件

以下为本轮增改，相对开始验收时的本地工作区。链接指向完整源码和测试文件。用户此前已经完成的 Controller、Service、Client 方法签名和 5 个旧测试文件适配保持原状，已纳入回归。

| 位置 | 完整文件与原因 |
|---|---|
| Java 认证与传输 | [RsaKeyLoader.java](../../healthpilot-server/src/main/java/com/healthpilot/server/auth/security/service/RsaKeyLoader.java)、[RedisReplayProtection.java](../../healthpilot-server/src/main/java/com/healthpilot/server/auth/security/service/RedisReplayProtection.java)、[AgentClientConfig.java](../../healthpilot-server/src/main/java/com/healthpilot/server/config/AgentClientConfig.java)。严格 PEM、到期检查及出站地址和代理。 |
| Java 配置 | [application.yml](../../healthpilot-server/src/main/resources/application.yml)、[application.yml](../../healthpilot-server/src/test/resources/application.yml)、[IsolatedTestInitializer.java](../../healthpilot-server/src/test/java/com/healthpilot/server/support/IsolatedTestInitializer.java)。Redis 配置归位、隔离默认连接、临时 Python 测试签名。 |
| Java 新增测试 | [AgentTransportConfigTest.java](../../healthpilot-server/src/test/java/com/healthpilot/server/agent/AgentTransportConfigTest.java)、[SignedCredentialTest.java](../../healthpilot-server/src/test/java/com/healthpilot/server/auth/SignedCredentialTest.java)、[RedisReplayProtectionTest.java](../../healthpilot-server/src/test/java/com/healthpilot/server/auth/RedisReplayProtectionTest.java)、[InternalServiceAuthenticatorTest.java](../../healthpilot-server/src/test/java/com/healthpilot/server/auth/InternalServiceAuthenticatorTest.java)、[InternalServiceAuthenticationFilterTest.java](../../healthpilot-server/src/test/java/com/healthpilot/server/auth/InternalServiceAuthenticationFilterTest.java)、[InternalSecurityIntegrationTest.java](../../healthpilot-server/src/test/java/com/healthpilot/server/auth/InternalSecurityIntegrationTest.java)。6 个文件共 68 个测试实例。 |
| Agent 配置与认证 | [.env.example](../../healthpilot-agent/.env.example)、[config.py](../../healthpilot-agent/app/config.py)、[service_auth.py](../../healthpilot-agent/app/infrastructure/service_auth.py)、[service_jwt_issuer.py](../../healthpilot-agent/app/infrastructure/service_jwt_issuer.py)。去重服务地址，声明委托受众，核对身份，签发失败脱敏。 |
| Agent API 与画像 | [chat.py](../../healthpilot-agent/app/api/chat.py)、[exception_handlers.py](../../healthpilot-agent/app/api/exception_handlers.py)、[java_business_client.py](../../healthpilot-agent/app/infrastructure/java_business_client.py)、[health_profile.py](../../healthpilot-agent/app/schemas/health_profile.py)、[runtime.py](../../healthpilot-agent/app/runtime.py)。响应返回、422 脱敏、受控 HTTP、时间校验、展示转义。 |
| Python 原测试适配与扩展 | [test_chat_api.py](../../healthpilot-agent/tests/api/test_chat_api.py)、[test_rate_limiter.py](../../healthpilot-agent/tests/api/test_rate_limiter.py)、[test_security_chain.py](../../healthpilot-agent/tests/api/test_security_chain.py)、[test_lifespan.py](../../healthpilot-agent/tests/infrastructure/test_lifespan.py)、[test_service_auth.py](../../healthpilot-agent/tests/infrastructure/test_service_auth.py)。显式检查业务上下文，保留认证、限流、归属、原有断言和网络保护。 |
| Python 新测试与数据 | [test_service_jwt_issuer.py](../../healthpilot-agent/tests/infrastructure/test_service_jwt_issuer.py)、[test_java_business_client.py](../../healthpilot-agent/tests/infrastructure/test_java_business_client.py)、[test_health_profile.py](../../healthpilot-agent/tests/schemas/test_health_profile.py)、[test_query_profile.py](../../healthpilot-agent/tests/runtime/test_query_profile.py)、[profile_fixtures.py](../../healthpilot-agent/tests/shared/profile_fixtures.py)。BusinessRequestContext 验证并入 Runtime 用例。 |
| HTTP 与手册 | [bidirectional_acceptance.py](../../healthpilot-agent/tests/manual/bidirectional_acceptance.py)、[README.md](../../healthpilot-agent/tests/README.md)、[开发手册](../development.md)、[本地运行手册](../run.md)、本报告及[脱敏证据](bidirectional-service-auth-evidence-2026-12-16.json)。run.md 仍按原规则忽略。 |

## 8. 安全复核、剩余风险与下一阶段

| 边界 | 已验证及代码结论 | 仍需关注 |
|---|---|---|
| 身份 | 用户来自 Principal，委托绑定登录会话，外层和内层主体必须一致。回调使用新服务 JTI 和绑定摘要，控制器不读请求用户 ID。 | 登录撤销阻止新的认证，无法自动取消已通过检查的在途业务。当前约定 Java 服务和委托使用同一密钥对，分离或轮换需同步配置。 |
| 凭证和数据 | 请求级上下文排除凭证 repr，共享客户端不持有用户认证头或 Cookie。未发现将委托传给模型、Checkpoint、记忆、前端或 Redis 值的路径。错误响应及日志检查覆盖身份拒绝、网络异常和请求校验。 | 本轮关闭追踪，未对外部 APM、LangSmith 或生产网关做抓包或审计。生产应禁止记录认证头和画像正文。若将安全模型部署到远端，输出审查会发送格式化画像，需在启用前确认数据出境、脱敏及留存要求。 |
| 防重放 | 两个方向均使用带过期时间的原子条件写入，区分命名空间。Java 存储期含时钟容差并向上取整，Redis 不可用时拒绝访问。 | Redis 重启、驱逐和故障切换可能丢失未过期的记录。需明确持久化、禁止驱逐、监控和故障恢复策略，不能依赖普通缓存的可用性假设。 |
| HTTP | 内部方法和路径固定，禁止重定向和系统代理，明文限本机。Python 回调的画像正文限制为 64 KiB。Java 继续用 HTTP/1.1，无应用层自动重发。 | Java 接收 Agent 响应尚无同等大小上限。未做远程 HTTPS、代理链、生产 TLS 或断线重发专项。反向代理应拒绝外网访问 `/internal` 及其子路径。 |
| 并发与资源 | Java 客户端和 FastAPI 共享连接池按进程复用。Python 每次请求构建独立头，Lifespan 清理客户端、Redis 并恢复线程容量。默认 AnyIO 40、Java 回调连接 20、空闲 10，连接、读、写、等池分别为 3、10、3、2 秒。 | Java 同步等待 Python 又需要线程处理回调，过载可能互相等待。尚未验证生产峰值吞吐、跨进程一致性和整链路截止时间。需预留回调容量并监控排队时间、限流和超时。令牌排队期间可能过期，不能复用已消费的 JTI。 |
| 业务与状态 | 先审查输入再查询，输出审查失败不返回画像。拒绝和待审不产生业务数据。真实 HTTP 读回更新值，未发现本轮用户间数据串扰。 | 当前单 Worker、内存 Checkpointer、进程内锁。安全指针不证明整个 Agent State 均已审查。本轮未验证浏览器视觉、持久化、跨节点接管、全部模型语义及长期记忆。 |

生产前优先补齐 Java 响应大小限制、回调并发压力与总超时预算、Redis 记录可靠性、内部网络隔离和遥测脱敏。未来接入工具时继续由服务端确定用户、路径、权限和最终保存条件，模型不得控制凭证。本轮停在验收阶段。

## 9. 复核方法

1. 本地[运行手册第 1.8 节](../run.md)提供独立编译和联调命令。须先安全配置测试库凭据，确认 JDK、Maven、Python 虚拟环境、Node、MySQL 和 Redis 可用。凭证不得写入报告、测试数据或命令行。
2. Java 复制 POM 和 src 到临时目录执行 `mvn -o test`。真实 Redis 并发要求 `TEST_REDIS_URL` 指向本机。未配置时该项按环境条件跳过，不能据此认定真实防重放通过。
3. Python 使用 `python -m pytest tests -m "not live and not redis" -q` 和 `python -m pytest tests -m "redis and not live" -q`。真实 Redis 只清理本次测试键。前端执行 `npm run test`、`npm run lint`、`npm run typecheck`、`npm run build`。
4. 在 healthpilot-agent 中运行 `python tests/manual/bidirectional_acceptance.py --target <隔离构建的target目录> --web --output .pytest_cache/auth-http.json`。脚本需 Windows、JAVA_HOME、Node 可执行文件和 Maven 生成的 Surefire XML。六条真实请求使用单独的 `--live` 模式，本轮已经达到上限。
5. 本机复核可查看 `healthpilot-agent/.pytest_cache/hp-auth-final/target/surefire-reports`、`p-final.xml` 和 `p-redis-final.xml`（后两者位于 .pytest_cache 根目录）。缓存不进 Git。只随报告保存经过脱敏的 HTTP 证据。
