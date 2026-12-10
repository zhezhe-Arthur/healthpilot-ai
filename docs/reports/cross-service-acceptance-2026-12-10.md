# HealthPilot AI 跨服务工程验收（2026-12-10）

## 1. 结论与证据范围

**开发阶段有条件通过：可以开始 React 登录、基础聊天、会话失效及错误提示页面；不能认定完整健康业务或生产发布验收完成。** Python 内存会话在重启后失效是当前明确契约，计划生成/保存、查询画像、周复盘等仍未全部接入 HTTP 业务链路。首轮真实健康咨询的记忆提取失败、实际Skills读取证据仍待处理；用户手动重启后的最小复测已完成。

以 `D:\AI\healthpilot-ai` 本地工作区为准。任务开始时存在大量已暂存但尚未完成内容的文件及未暂存改动，未用远程提交替代本地源码。基准 HEAD 为 `f3a7b32`；本次没有 add、commit、push，也没有改动用户已有索引。索引 SHA256 前后均为 `0A0DBB9D91E4933F508389293D6E6B929314452C0CB92DBC3737716270640608`。

五个本机端口 8080/8000/3306/6379/11434 均可连接；Java `/api/v1/health`、Python `/health`、Ollama `/api/version` 返回200。这些是本机 Windows 工具实际访问结果。助手没有停止、重启现有服务；用户随后手动重启Java/FastAPI并授权继续复测。没有执行清库命令、覆盖RSA密钥或修改真实健康资料。

证据分三层，不互相替代：

1. **现有进程真实 HTTP**：Java→Python→本地安全/意图模型→DeepSeek，少量虚构请求；反映运行进程当时的代码。
2. **当前工作区代码测试**：Python完整回归；Java从本地源码复制到忽略目录，在独立测试库和临时密钥下运行全量测试。未覆盖正在运行服务的 `target/classes`。
3. **控制条件和压力测试**：真实RSA、Redis及真实JDK HTTP，业务/模型用替身；不是生产模型吞吐量。

## 2. 通信及安全审查

| 项目 | 当前代码及验证结论 |
|---|---|
| 可信用户 | Java Controller使用`@AuthenticationPrincipal AuthenticatedUser.id()`，经用户JWT、登录会话及数据库用户检查；Java→Python请求DTO不含user_id。Python仅用验签sub，禁止请求体新增字段 |
| 独立服务JWT | AgentClient每次调用issuer；RS256签名，30秒、3秒容差，iss/aud/token_type/sub/iat/exp/jti必需。实测两次请求JTI不同；无令牌复用缓存 |
| 验签限制 | 固定RS256，RSA至少2048位，正整数Java Long用户ID，规范UUID JTI，整数时间及最大TTL；错误签名/算法/声明拒绝。Java audience数组与Python兼容 |
| 防重放 | `SET NX EX`一次原子写；TTL=`ceil(exp+leeway-now)`，过期/重复/异常响应均拒绝。真实Redis 10/40/100竞争同JWT仅一请求进Runtime |
| 限流 | Depends链只执行一次认证、一次用户限流、一次全局限流；真实Redis计数断言证明没有重复扣减。顺序执行而非两级原子事务，详见风险 |
| 会话授权 | 新ID由服务端UUID4产生并NX绑定；已有ID先验证归属，再调用Runtime/读取历史。未知和跨用户均403，不自动认领 |
| Redis故障 | 防重放、限流、归属三个边界均503且不调用Runtime；GET /health不依赖Chat认证/限流。不因Redis异常开放访问 |
| DTO | Java前端camelCase，服务间snake_case；只传message/thread_id。Python及Java Adapter均在REVIEW/REJECT清除data、memory候选及adjustment_target；新增Java返回UUID4核验 |
| 异常转换 | Python401→Java502，403→403，422→502，429→429并保留合法Retry-After，503→503，网络超时→503。控制上游真实HTTP测试覆盖，消息不回传上游敏感body |
| 超时/重试 | JDK强制HTTP/1.1，不跟随重定向；连接3秒、读取180秒（当前配置）。受控上游超时/错误POST只发送一次。Redis不自动重试；模型SDK自身仍可能重试，不等于整请求幂等 |
| 日志 | 审查范围内生产认证/客户端日志只记录异常类型/统一错误码，未发现主动输出JWT/私钥/健康正文；移除原手工测试打印真实JWT路径。未审计所有外部代理/IDE历史日志 |
| 重启生命周期 | 已修复：归属值绑定进程状态epoch；新进程拒绝旧值及旧纯用户ID格式，避免历史丢失后静默续聊。单Worker限制保留，不提供重启恢复 |

Qwen/Qwen3Guard继续共享`local_model_limiter`；双Agent、记忆提取、OUT_OF_SCOPE使用受限DeepSeek模型。BoundedSemaphore、同步/异步/流式释放、重试、排队、异常后恢复及失败不提交安全Checkpoint均经现有完整回归。安全指针只标记经过规定流程的会话快照，不代表整个Agent State或工具数据全部安全。

## 3. 发现及修复

| 问题 | 修复与影响 |
|---|---|
| Redis归属比内存历史寿命长 | 归属记录加入进程epoch，旧会话在Runtime前403。用户重启后合成旧归属HTTP403已验证；旧客户端应提示新建会话，不能自动认领旧ID |
| Java默认测试YAML重复spring/server/jwt/security根节点 | 合并为一组测试配置，保留测试限流阈值8。初次Java全量运行59项上下文错误均来自重复节点；修复后全部通过 |
| 测试配置可能指向业务库和开发私钥 | 测试classpath专用Initializer强制healthpilot_test_db、临时RSA及测试HMAC，Agent URL为不可用本机端口，避免遗漏替身时请求运行中Agent；修正application-test.yml的Flyway层级 |
| 新Python认证依赖未写入安装依赖 | 添加本机已验证`PyJWT[crypto]==2.15.1`；cryptography 50.0.2为本轮环境版本，未声称全项目已锁依赖 |
| Java对新会话响应仅检查非空字符串 | 检查标准小写UUID4，非法上游会话转AGENT_INVALID_RESPONSE，防止首次返回不可继续使用的ID |
| 旧API/容量/生命周期测试仍假定无认证、Runtime自行生成会话 | 显式启用认证/归属边界替身，Runtime替身返回已授权ID；限流替身移至实际模块，保留全部业务、安全与并发断言。新安全链测试不使用该隔离fixture |
| 原禁用的手工JWT测试使用开发私钥并打印JWT | 改为独立测试密钥的内存校验，移除Disabled，不打印令牌；不修改开发RSA文件 |

未改变Agent、Runtime、意图定义、临床安全策略；未引入多Worker、消息队列、数据库Checkpointer或前端框架。

## 4. 现有服务真实 HTTP 联调

完整脱敏记录：[首次业务HTTP](cross-service-http-2026-12-10.json)、[首次JWT边界](cross-service-jwt-http-2026-12-10.json)、[重启后业务HTTP](cross-service-after-restart-2026-12-10.json)、[重启后JWT及旧归属](cross-service-jwt-after-restart-2026-12-10.json)。首次和重启后分别创建两名专用随机`example.invalid`账号，密码随机生成、只存在脚本内存；四次logout均200。账号本身保留，不删除业务库用户，未创建健康画像或计划数据。

| 场景 | 实测 |
|---|---|
| 注册/登录 | 两账号注册201、登录200；记录脚本早期expected=200字段为注册预期书写错误，actual=201是正常结果 |
| Java未登录、Python无JWT/非法JWT | 均401 |
| 新会话问候 | 200 / READY / GREETING，7.376秒，UUID4 |
| 用户A未知会话、B访问A会话 | 均403；Java未将其当作500 |
| 虚构睡眠健康咨询 | 200 / READY / HEALTH_CHAT，20.426秒，沿用会话ID；**出现“本次健康记忆提取未成功”** |
| 同会话后续追问 | 200 / READY / HEALTH_CHAT，19.534秒，沿用会话ID，无警告；未从外部HTTP抓取内部Checkpoint内容 |
| 中文 | 请求JSON与响应原始字节UTF-8正常，无替换字符；未修改服务端字符集配置 |
| 过期、错误Issuer/Audience、超长TTL | Python均401 |
| 同一个合法JWT访问随机未知会话后重发 | 首次403，第二次401；证明被拒绝业务请求的JWT也已消费 |

JWT边界脚本只读使用开发私钥签署合成服务身份，始终访问随机不存在会话，不调用模型；这与上方真正Java登录身份的验证分开记录。令牌未写入报告或工具输出。

首次只有问候和两轮健康咨询进入真实模型链路，重启后另外执行一次问候，没有运行27项live测试、计划生成或模型并发压测。按当前规则这两条咨询需要L2；真实响应返回HEALTH_CHAT。**API没有暴露工具事件，无法据此证明实际read_file读取了睡眠Skill；中文回答和READY也不证明历史被模型正确理解。** 内部历史一致性另由真实InMemorySaver+模型替身测试验证。记忆提取失败原因本轮没有用额外付费请求追查，不能将该能力标为真实验收通过。

## 5. Python全量回归

命令（healthpilot-agent目录）：

```powershell
$env:TEST_REDIS_URL = 'redis://127.0.0.1:6379/0'
try {
    .venv/Scripts/python.exe -m pytest tests/ -m "not live" -v --tb=short -ra --durations=10 --junitxml=.pytest_cache/cross-service-python.xml
} finally { Remove-Item Env:TEST_REDIS_URL -ErrorAction SilentlyContinue }
```

**976收集，949通过，0失败/错误/跳过，27项live排除，15.97秒；已执行通过率100%。** 其中37项真实本机Redis，其余为隔离单元/ASGI/真实执行图测试。本任务新增27项：安全链19、归属重启2、Runtime并发6。新建tests/api/test_security_chain.py；未删除有效测试。

| 目录 | 通过 |
|---|---:|
| api | 69 |
| infrastructure | 331 |
| runtime | 146 |
| intent | 161 |
| memory | 97 |
| guardrails | 88 |
| planning | 35 |
| services | 13 |
| skills | 9 |

排除原因全部是未选择live：意图模型11、安全模型9、安全中间件4、Runtime2、计划1。37项Redis用例要求TEST_REDIS_URL；没配置时应明确跳过，不能按通过计算。普通Redis命令拦截与所有非live的HTTP模型拦截保持原样。真实Redis使用`healthpilot:test:<uuid>`和TTL，仅清理自身Key；归属测试额外注入测试TTL，生产归属记录仍没有回收TTL。

初始基线因Windows受限socketpair阻塞被主动中止，没有完整基线通过率；随后获准运行，定向140项通过，中间全量941通过，补齐并发后得到上述最终结果。不将环境阻塞当作业务死锁或把中间结果当最终结果。

## 6. Java全量回归

从当前healthpilot-server/src与pom.xml复制到`healthpilot-agent/.pytest_cache/java-cross-service`执行`mvn -o test -Dstyle.color=never`，复用已安装JDK17与Maven，不安装框架。`TEST_DB_PASSWORD`从本机现有IDE运行配置读取到子进程环境，未输出。测试Initializer强制测试库及临时RSA，未修改现有服务编译产物。

**112执行，112通过，0失败/错误/跳过，17.363秒；通过率100%。** 20个测试类；重点类：ServiceJwtIssuer9、AgentClient9、AgentService5、AgentController7、新AgentHttpBoundary11。其余用户认证、会话生命周期、健康画像/目标/计划、周评估、Java计划契约测试全部执行。

新增11项使用独立JDK HttpServer真实TCP，覆盖中文JSON、RS256 claims/JTI、401/403/422/429/503/500转换、读取超时无POST重试、REVIEW/REJECT数据清除及非法新会话。原手工禁用项改为独立密钥测试并执行。明细见[机器可读测试结果](cross-service-tests-2026-12-10.json)。

## 7. 并发及故障测试

同JWT竞争10/40/100次：每组1次成功、其余401，Runtime调用1次。不同JWT同用户阈值3：每组准确3次成功；不同用户竞争全局阈值5：每组准确5次成功。拒绝返回429/Retry-After且不执行Runtime。模拟Redis故障覆盖认证、限流、归属三个层次，均503。

同会话10/40/100请求的真实执行图最终包含全部成功用户消息，没有丢失或重复，安全指针对应已完成执行；不同会话每个历史只包含自己的消息。既有测试另外覆盖输出拒绝后不提交、恢复安全分支、提交失败无业务结果、锁释放及错误分支不能替代本次Checkpoint。

下表是本机ASGI TestClient + 真RSA/Redis + 30ms模拟数据源 + Mock模型的**单次基础设施测量**，不是网络服务/真实模型容量。线程容量由本机配置决定；使用单进程，连接池20。完整12组指标及缓存/连接池统计见[压力测试原始JSON](cross-service-benchmark-2026-12-10.json)。

| Chat并发 | 总秒 | 尝试请求/秒 | 均值ms | P50 | P95 | P99 | 放行/拒绝 | 异常/池超时 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 0.078549 | 127.31 | 54.082 | 54.478 | 77.906 | 77.963 | 5/5 | 0/0 |
| 40 | 0.163592 | 244.51 | 138.629 | 140.397 | 161.957 | 162.651 | 20/20 | 0/0 |
| 100 | 0.180174 | 555.02 | 160.706 | 167.196 | 178.048 | 178.772 | 50/50 | 0/0 |

冷缓存每组回源1次；热缓存每组回源0、GET命中率100%。API每组回源1次，模型替身调用5/20/50次，与放行数一致。缓存命中率分母含Double Check的GET，不把SingleFlight共享算作Redis命中。

API三组连接池队列等待最大值分别0.009/52.993/59.816ms，P95为0.005/7.839/39.375ms，无正常场景池超时。容量1的独立池被测试主动占满、超时配置50ms，10/40/100次请求全部得到预期连接超时；平均59.421/73.322/65.678ms，包含线程调度开销。没有停止运行中的Redis、MySQL或模型服务。

## 8. 修改文件清单

下表仅列本任务修改或新建文件；用户开始前已有的认证/客户端代码没有因此全部算成本次新增。相对项目根目录：

| 文件 | 原因 |
|---|---|
| healthpilot-agent/app/infrastructure/thread_ownership.py | 绑定进程状态epoch，拒绝失去内存历史的旧会话 |
| healthpilot-agent/requirements.txt、.env.example | 补PyJWT加密依赖及可信用户限流说明 |
| healthpilot-agent/tests/shared/api_fixtures.py | 显式认证/归属/公钥IO边界替身 |
| healthpilot-agent/tests/shared/redis_fixtures.py | 适配新依赖位置，保留真实Redis隔离 |
| healthpilot-agent/tests/api/test_chat_api.py、test_capacity_behavior.py、test_rate_limiter.py | 旧测试适配授权ID与认证依赖 |
| healthpilot-agent/tests/api/test_security_chain.py | 新增真实JWT/Redis完整依赖链与并发/故障测试 |
| healthpilot-agent/tests/infrastructure/test_lifespan.py、test_thread_ownership.py | 生命周期IO隔离与重启边界测试 |
| healthpilot-agent/tests/runtime/test_context_runtime.py | 10/40/100真实内存状态并发测试 |
| healthpilot-agent/tests/manual/benchmark_redis.py | 压测接入真验签、防重放及用户限流，保留Mock模型 |
| healthpilot-agent/tests/manual/verify_cross_service_http.py、verify_service_jwt_http.py | 可复查的脱敏真实HTTP脚本 |
| healthpilot-server/src/main/java/com/healthpilot/server/agent/client/AgentClient.java | 拒绝无效新会话响应 |
| healthpilot-server/src/test/java/com/healthpilot/server/agent/AgentClientTest.java | 正常响应使用UUID4 |
| healthpilot-server/src/test/java/com/healthpilot/server/agent/AgentHttpBoundaryTest.java | 新增真实JDK HTTP边界测试 |
| healthpilot-server/src/test/java/com/healthpilot/server/auth/ServiceJwtIssuerTest.java | 去除真实密钥/JWT打印手工项，改为可运行独立测试 |
| healthpilot-server/src/test/java/com/healthpilot/server/support/IsolatedTestInitializer.java | 临时密钥、测试库、禁用真实Agent目的地址 |
| healthpilot-server/src/test/resources/META-INF/spring.factories | 仅测试classpath注册隔离初始化 |
| healthpilot-server/src/test/resources/application.yml、application-test.yml | 合并重复配置并修复测试数据库/Flyway配置 |
| docs/development.md、docs/run.md、AGENTS.md | 架构、环境、验证状态及重启边界同步；run.md继续本地忽略 |
| healthpilot-agent/README.md、tests/README.md | 使用与测试说明同步 |
| docs/reports/cross-service-*-2026-12-10.* | 本报告及6份脱敏机器可读证据 |

助手没有改动真实.env、RSA文件、conftest.py联网保护或Git暂存区。Java测试在源码副本进行；用户手动重启时IDE更新了原target编译产物，保留用户这些改动。

## 9. 未执行、未解决及生产风险

- **重启后最小复测已完成**：用户手动重启后，Java PID4664、Python PID22432，分别于本机13:33:31/13:33:36启动；Java AgentClient.class与测试副本SHA256均为`D0CB1718E5039B54AFAA46D7FF7A449055FF61296122A3BE06F97DDA2805F0E5`。新会话7.092秒READY/GREETING，认证及跨用户隔离再次通过；用随机UUID、NX及60秒TTL的合成归属验证旧格式/旧epoch均403，并清理本例Key。没有提取重启前原会话ID做恢复，不宣称持久化恢复。未在新进程重复健康咨询或完整live套件。
- **真实记忆提取首轮失败**；二轮无警告、候选仍为空，不足以验收真实记忆能力。未抓取真实工具事件，Skills实际读取待人工/受控追踪确认。
- **持久化边界**：Checkpointer、安全指针、澄清、锁仍仅内存；重启后旧会话403。Redis归属无TTL会累积；状态回收、数据库持久化、多Worker协调仍未实现。
- **限流不是请求事务**：用户额度先扣后查全局，全局拒绝仍可能消耗用户额度；认证及限流也可能发生在请求体最终422或会话403之前。不是重复执行，但需产品明确该计数语义。Redis回包丢失可能出现“已消费但客户端503”；不能自动重发Service JWT，也不能将新JWT视作业务幂等。
- **HTTP认证不绑定请求正文/路径**：Bearer服务令牌需在可信网络/TLS传递；被窃取者可抢先消费。开发环境localhost不代表生产认证授权全覆盖；生产需网络边界、密钥权限/轮换及可靠时钟同步。
- **超时不是取消**：Java读取超时、模型排队/网络超时均不是整请求截止时间。线程池/会话锁等待无总预算；客户端断开后Python仍可能执行并在安全成功后提交。没有请求幂等和取消事务。
- **Redis持久性/高可用未验收**：重启、驱逐、故障切换可能清除防重放/限流记录；37项本机测试不覆盖这些生产故障。仅Mock模拟不可用，未停机破坏当前业务服务。
- **缓存非强一致**：仍只有进程内失效版本保护；在途读取、其他进程和删除失败可返回旧值。SingleFlight不跨进程且Follower超时不取消Leader。健康数据源尚未接入缓存。
- **业务范围**：Chat只携带message/threadId，不接入可信计划请求、Java草稿保存/版本冲突、画像查询更新及周复盘完整业务。未测复杂医疗安全、临床有效性、真实模型压力、远程模型服务、完整27项live套件或前端。
- **测试结果可复查但不是长期保证**：依赖仅部分锁定，Redis ACL/TLS、日志保留脱敏、审计与监控、生产网关容量与超时需要部署前专项验收。

因此允许前端围绕已验证的登录/基础聊天契约开发，必须处理REVIEW/REJECT、401/403/429/502/503、Retry-After和会话失效，不自动重发可能已执行的请求；不要提前把计划保存、持久化记忆或生产安全能力标为完成。
