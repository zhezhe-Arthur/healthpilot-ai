# HealthPilot Web 前端基础建设与联调验收

日期：2026-12-11。项目：`D:\AI\healthpilot-ai\healthpilot-web`。

## 1. 结论与版本基线

前端基础工程、常规健康管理页面和非流式 AI 对话已实现。58 项离线测试通过；ESLint、TypeScript strict、生产构建及格式检查通过。通过真实 Vite 代理验证 Java 健康业务接口；用户完成依赖服务启动后，问候、咨询及同会话追问均返回 HTTP 200 / READY。

这属于前端基础功能及少量真实链路验收，不代表真实模型能力、临床安全、Skills 读取或生产部署全部通过。

任务开始时基线为 `69eb993`；后续用户操作后本地 HEAD 为 `56e1b0f feat(web): 搭建React前端基础工程并接入AI健康管理业务`。助手未执行 Git add / commit / push。本报告与手册是后续补充成果，不宣称已进入该提交。

本轮未修改 Java/Python 生产代码、RSA、业务权限、意图定义或安全策略；未引入新的 Agent、Redis 组件或前端大型框架。未停止或重启用户的后端服务。仅停止了助手自行启动并造成项目锁冲突的 Vite PID 19180，后续使用用户启动的前端。

## 2. 实际技术版本

| 项目 | 版本 |
| --- | --- |
| Node.js / npm | 26.15.0 / 11.21.3，使用已有 NVM 安装目录 |
| React / React DOM | 19.3.1 |
| TypeScript | 6.0.3，strict 与 noUncheckedIndexedAccess |
| Vite / React 插件 | 8.4.2 / 6.3.1 |
| Ant Design / Icons | 6.7.3 / 6.3.4 |
| React Router / Zustand | 8.5.4 / 5.1.0 |
| Axios / React Markdown | 1.22.0 / 10.1.0 |
| Vitest / jsdom | 5.1.2 / 31.2.0 |
| React Testing Library | 16.3.3 |
| jest-dom / user-event | 8.0.0 / 14.6.15 |
| ESLint / typescript-eslint | 10.16.0 / 8.75.0 |
| Prettier | 3.10.2 |

直接依赖固定版本，传递依赖在 package-lock.json。安装阶段 npm 审计报告 0 漏洞，此结果只代表当时的依赖数据库查询。参考 [Vite 环境要求](https://vite.dev/guide/) 与 [React Router 声明式路由说明](https://reactrouter.com/start/declarative/installation)，实际兼容性以本地类型检查、构建和测试为证据；不依赖附件中对 Node LTS 的描述作判断。

## 3. 页面、接口与边界

所有下列地址以 `/api/v1` 为前缀，由浏览器经 Vite `/api` 代理到 Java `127.0.0.1:8080`。

| 页面/能力 | 已接入 Java 接口 | 当前行为 |
| --- | --- | --- |
| 登录 / 注册 | POST auth/login、auth/register | 字段验证，注册后手动登录，错误提示 |
| 登录保持 / 退出 | POST auth/refresh、auth/logout | 内存 Token、并发刷新合并、一次认证重试、退出清理 |
| 健康总览 | GET health-profile、health-goals、health-plans | 展示真实画像状态、活动目标数、本周计划；空状态与错误区分 |
| AI 健康助手 | POST agent/chat | message/threadId，当前页会话续聊，新建会话、非流式回复 |
| 健康画像 | GET / POST / PATCH health-profile | 创建、修改、version、clearFields |
| 健康目标 | GET / POST health-goals，PATCH health-goals/{id} | 列表、新建、修改与状态变化，已结束目标不可编辑 |
| 每周计划 | GET health-plans，POST health-plans/{id}/confirm | 列表、安排详情、携带 version 确认已有草稿 |
| 每周评估 | GET / POST health-weekly-assessments，PATCH .../{weekStartDate} | 日期范围、已结束周的反馈与指标、两种版本号、显式清空 |

计划页面的确认仅调用既有 Java DRAFT→CONFIRMED 业务接口，没有实现 Agent HITL。

未接入：`auth/logout-all`（本期仅退出当前会话）；单项目标/周计划/评估 GET（现有页面使用列表查询）；`health-plans/draft` 前端写入（留给后续受控生成流程，真实 HTTP 测试仅用它准备虚构草稿）。没有假造生成按钮、每日打卡、趋势数据、持久化会话列表、SSE、Tools 实时事件、RAG、长期记忆、Token 监控或工作流视图。

## 4. 安全与并发实现

- 浏览器只持有用户 Access / Refresh Token，均为 Zustand 内存状态；无持久化中间件、localStorage 或 sessionStorage 写入。页面刷新后重新登录。
- 并行 401 共享 refresh promise。迟到的旧 Token 401 使用已轮换的 Access Token，不再次消耗 Refresh Token。最多一次认证重试；普通网络失败、429、502、503 和超时不自动重发聊天。
- 会话 generation 隔离退出与换账号；中断在途请求，拒绝迟到响应重新登录或写入旧健康数据。离开登录页取消未完成登录，避免切换页面后被旧请求重新登录。
- 私有内容区随账号 generation 重建；聊天 revision 隔离旧会话。聊天发送状态同步设置，防止重复提交。
- 非 READY 仅显示提示，不使用返回的 data、memoryCandidates、adjustmentTarget。READY 结构化数据不会擅自保存为健康资料或计划。
- React Markdown 禁止 raw HTML，过滤危险 URL；不请求模型给出的外链图片；外链使用 noopener/noreferrer。
- 请求超时提示明确说明服务端可能仍在执行。前端取消不等于后端事务回滚，不承诺请求幂等或取消执行。
- 表单保留 Java 字段、枚举、范围及版本校验；资料不存在时显示建立入口，503 时不伪造空列表。
- `.env.*`、node_modules、dist、test-results 不跟踪；`.env.example` 保留。VITE_ 配置公开，不能含认证或模型密钥。

## 5. 离线测试

最终执行 `npm run lint`、`npm run typecheck`、`npm test`、`npm run build`、`npm run format:check` 均成功。最终测试 JSON 为 58 收集、58 通过、0 失败、0 跳过/待实现；没有筛选或取消选择。

| 文件 | 数量 | 重点覆盖 |
| --- | ---: | --- |
| src/test/client.test.ts | 17 | 同时/迟到 401、轮换、刷新失败、有限重试、退出刷新竞争、换账号、Token 不落盘、429/503、Retry-After、超时 |
| src/test/chat.test.tsx | 20 | 新建与续聊、防重复、READY/REVIEW/REJECT、非 READY 隔离、旧会话迟到结果、输入边界、IME、Markdown XSS |
| src/test/auth.test.tsx | 8 | 登录成功/失败、注册、UTF-8 密码字节限制、路由保护、退出清理、离开登录页取消请求 |
| src/test/health.test.tsx | 13 | 画像创建/清空/版本冲突、目标空状态与失败、已结束目标、计划确认版本、评估双版本、旧查询隔离、本地周日期 |

最近一次文本报告为 4.86 秒；最终 JSON 运行各文件测试时段约 991 / 432 / 132 / 1028 毫秒，文件并行，不将其相加当作总耗时。最终 JSON 未单列完整 wall-clock，总耗时不另行臆测。去除机器绝对路径后的逐项证据：[离线测试记录](frontend-unit-2026-12-11.json)。

普通测试统一拦截未提供替身的 Axios、fetch 与 XHR，不访问真实 Java/Redis/模型；没有删除有效断言或通过跳过失败用例得到通过结果。

## 6. 真实 HTTP 验收

使用 `scripts/http-smoke.mjs`，所有业务请求经 `http://127.0.0.1:5173/api/v1`，测试账号随机生成，凭证只在脚本内存中，记录不保存响应正文及健康内容。

**初轮：19 通过、1 失败。** 已通过注册、登录、未登录 401、新账号画像 404、创建中文画像、PATCH 清空、过期版本 409、目标创建/暂停、计划列表/确认、周评估创建/修改/查询、Token 轮换及退出后 401。聊天首条失败；随后只复查聊天，明确收到 HTTP 503，健康咨询/追问未执行。保留初轮证据：[初轮 HTTP 记录](frontend-http-initial-2026-12-11.json)。503 根因未进一步取证，不将健康检查 200 当作模型依赖就绪。

用户按《HealthPilot AI 的前后端联调文档.md》启动完整服务后，**聊天补测 8 项全部通过**（其中 5 项为代理/认证/退出检查，3 项为聊天）：

| 请求 | HTTP / 业务状态 | 意图 | 请求耗时 |
| --- | --- | --- | ---: |
| 问候 | 200 / READY | GREETING | 8.485 秒 |
| 简短健康咨询 | 200 / READY | HEALTH_CHAT | 17.187 秒 |
| 同会话追问 | 200 / READY | HEALTH_CHAT | 12.690 秒 |

三轮 UUID4 会话 ID 保持一致；中文 JSON 正确解码；退出后原会话的用户认证请求返回 401。补测证据：[真实聊天记录](frontend-http-chat-2026-12-11.json)。本次未评价具体建议是否正确理解前文，不因 ID 一致就宣称语义记忆质量通过；没有取证实际 Skills 文件读取或健康记忆候选提取。

初轮与补测有重复认证场景，不能简单合并为独立 27 项全通过。整个过程实际发出 5 条聊天请求（前两条 503，补测三条 200）；没有真实模型并发压测。

创建了 3 个 `web-smoke-` 独立测试账号：首个有虚构画像、目标、计划和评估，另外两个仅用于聊天复查。测试结束均调用退出。数据保留，未删除账号或清空数据库/Redis，后续可按项目测试数据维护流程清理。

## 7. 修复与未解决项

本轮修复/预防：并发 Refresh Token 轮换竞争、旧 Token 迟到 401 重复刷新、退出/换账号后的迟到响应、离开登录页后的旧请求登录、查询变化时旧数据显示、非 READY 数据展示、重复发消息、Markdown 原始 HTML 与外链图片请求、周评估默认值伪装用户反馈、按钮图标污染无障碍名称。使用 Ant Design 6 的 variant 属性替换弃用的 Tag bordered 写法，保持严格 Lint。

仍需独立验收：

1. 浏览器控制工具连接失效，未完成真实浏览器截图、桌面/移动端视觉验收或浏览器网络端到端录制。RTL/jsdom 结果与 HTTP 接口结果分别记录，不冒充真实浏览器端到端测试。
2. 构建主包约 754.80 kB（gzip 250.92 kB）；页面已按路由懒加载，但 UI 公共依赖仍较大。Vite 保留大于 500 kB 的提示，后续再按实际首屏指标优化。
3. 内存 Token、内存会话、单 Worker、服务重启后旧 threadId 403 是当前边界。用户需手动新建会话。
4. 用户关闭页面不保证服务端停止执行；缺少请求幂等、取消事务、总体截止时间。退出撤销失败会提示，但不能保证已撤销远端会话。
5. 未测试生产 HTTPS、CORS、CSP、静态托管回退、移动软键盘与多浏览器兼容。没有全量重跑 Java/Python 测试，因为本轮未改后端代码；历史后端验收不能记为本次复测。
6. 跨标签页刷新/同步登录未实现；每个标签页独立登录。正式部署可后续评估服务端 HttpOnly Cookie 方案，不能在前端单方面改协议。

## 8. 修改文件与运行入口

前端新增/维护：package.json / package-lock.json、index.html、tsconfig.json、vite.config.ts、eslint.config.js、Prettier 配置、.gitignore、.env.example、README.md；src 下 API、类型、状态、布局、7 类页面、组件、样式及测试；scripts/http-smoke.mjs。

项目文档同步：docs/development.md 第四章、docs/run.md 第四章（继续本地忽略）、AGENTS.md、当前报告及三份脱敏 JSON。未改变原第一章 Server、第二章 Docker 的结构。

本地启动：`cd D:\AI\healthpilot-ai\healthpilot-web` → `npm run dev` → <http://127.0.0.1:5173/>。服务清单、启动顺序与故障说明见运行手册第四章。

下一阶段可开展用户预留的 Agent Tools 业务接入，先明确授权数据读取、结构化结果和保存确认边界，再分阶段增加 SSE / HITL / 长期记忆与评估。不要将本轮手动表单 API 连接等同于 Agent 已能调用这些业务工具。
