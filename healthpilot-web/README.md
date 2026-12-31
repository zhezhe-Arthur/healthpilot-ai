# HealthPilot Web

HealthPilot AI 的 React 用户端。采用每周反馈与七天计划，没有每日手动打卡。浏览器只调用 Java，Java 再调用 Python Agent。

## 运行

使用已安装的 Node.js 26.15.0 / npm 11.21.3，本项目未重装 Node 或 NVM。依赖精确版本与传递依赖分别记录在 `package.json`、`package-lock.json`。

```powershell
cd D:\AI\healthpilot-ai\healthpilot-web
node --version
npm --version
npm ci
Copy-Item .env.example .env.local
npm run dev
```

访问 <http://127.0.0.1:5173/>。已有依赖时无需再次安装；已有配置时不要覆盖 `.env.local`。Vite 固定监听 127.0.0.1:5173，并启用 `strictPort`。

完整联调启动顺序：MySQL → Redis / Ollama → FastAPI → Java → 前端。端口分别为 3306、6379、11434、8000、8080、5173。Java 和 Python `/health` 返回 200 不代表 Redis、模型与服务认证均可用。

若出现 `vite:command-lock / Found another Vite dev process`，复用已启动的地址，或在原启动终端按 Ctrl+C 后再启动。不要默认使用 `--bypass-lock`，不要结束未知进程。验收时助手启动的 PID 19180 已退出，现有前端由用户自行启动。

## 配置

| 变量                   | 默认                    | 用途                                       |
| ---------------------- | ----------------------- | ------------------------------------------ |
| `VITE_API_BASE_URL`    | `/api`                  | 浏览器调用的 Java API 前缀                 |
| `VITE_CHAT_TIMEOUT_MS` | `200000`                | 聊天等待上限，毫秒；不等于服务端总截止时间 |
| `JAVA_PROXY_TARGET`    | `http://127.0.0.1:8080` | 仅 Vite 开发服务器使用的代理目标           |

`VITE_*` 都是公开的构建配置，不能写入 JWT、密码、Service JWT、RSA 密钥或模型 Key。生产默认采用同源 `/api` 反向代理；Vite 开发代理不会进入 `dist`。跨域生产地址需要 Java 另行配置允许的 CORS 来源，本次没有修改后端安全配置。BrowserRouter 部署在站点根路径，需要 Web 服务将非 API 页面路径回退到 `index.html`。

## 技术与目录

React 19、TypeScript 6（strict）、Vite 8、Ant Design 6、React Router 8、Zustand 5、Axios、React Markdown。Vitest + React Testing Library，ESLint + Prettier。具体补丁版本见验收报告和锁文件。

```text
src/
  api/          # Java HTTP、统一错误、认证刷新、业务接口
  stores/       # 仅内存 session / chat
  layouts/      # 桌面侧栏、移动导航、受保护内容区
  pages/        # 登录注册、总览、聊天、画像、目标、计划、评估
  components/   # 安全 Markdown、反馈与空状态
  hooks/        # 可取消的数据加载、过期结果隔离
  types/        # Java DTO 对应类型
  utils/        # 日期与枚举中文映射
  styles/       # 响应式样式
  test/         # 4 个测试文件及共享离线替身
scripts/http-smoke.mjs   # 显式执行的本机真实 HTTP 验收
```

## 22.1–22.2 数据访问

所在地、长期记忆、审批、提醒设置和站内通知的 DTO 与 Java API 封装位于 `src/types/healthManagement.ts` 和 `src/api/healthManagement.ts`。七天计划继续复用 `healthApi`。聊天按会话保存服务端审批数据，能识别 `WAITING_APPROVAL`，具体审批交互随业务页面接入。API 规划、数据刷新规则及后端暂未提供的结构化环境字段见 [开发手册](../docs/development.md#221222-react-页面规划与接口契约)。

## 已接入功能

- 注册、登录、退出、受保护路由；Access / Refresh Token 仅保存在内存，刷新网页需要重新登录。
- 多个 401 合并为一次刷新；旧 Token 的迟到 401 不重复轮换；最多重试认证一次。退出或换账号取消在途请求并清除私有界面、对话和错误状态。
- 健康画像查询、创建、修改、显式清空字段；保留版本校验。
- 健康目标查询、创建、编辑和状态更新；已结束目标不可编辑。
- 七天计划列表、详情、已有草稿的业务确认；确认请求携带版本。此确认不是 Agent HITL 编排。
- 每周评估按日期查询、新建、修改；保留反馈/快照两个版本，要求实际选择主观反馈，创建只允许已完成的周。
- AI 非流式对话、快捷提问、Markdown、当前会话续聊、新建对话、防重复发送、429 等待提示、503/超时反馈。只有 READY 显示计划数据，WAITING_APPROVAL 仅显示关联的长期记忆审批。
- 健康画像内的所在地浏览与别名搜索，长期记忆分类、分页和版本化编辑，确认与拒绝计划或记忆候选。
- 提醒总开关、时区及五类时间，通知游标、未读筛选、单条和批量已读，登录期间更新未读角标。首页汇总今日任务、待审批事项及未读。

历史会话通过 Java 分页查询，支持重命名、删除、按 beforeId 加载历史消息。刷新后需重新登录，由服务端重新鉴权并加载历史。聊天正文、健康数据和结构化候选只保存在前端内存并按需从服务端恢复。计划预览保留只读展示，有对应的业务决策才提供审批按钮。记忆审批处理后可查看会话历史，或单独检查并重试 Agent 恢复。七天计划审批由 Java 执行。

## 验证

```powershell
npm run lint
npm run typecheck
npm test
npm run build
npm run format:check
```

前端离线测试使用 HTTP 替身，不调用 Java、Redis 或模型。第 22 阶段集中回归 97 项通过，TypeScript、ESLint 和 Vite 构建通过。主包约 773 kB（gzip 256 kB），仍有 Vite 体积提示。Chrome 使用本地模拟 API 检查了桌面路由、390px 导航抽屉及记忆、通知页面宽度。

真实测试必须由开发者明确执行：

```powershell
# 创建独立虚构测试账号及健康数据，不调用聊天模型
node scripts/http-smoke.mjs --run
# 仅补测登录、三条聊天和退出，会访问真实模型链路
node scripts/http-smoke.mjs --run --models --chat-only
# 两个独立虚构账号的业务/版本/隔离检查，不调用模型
node scripts/business-http.mjs --run
# 真实语义样本，最多8条串行顶层请求，失败不自动重试；须另行明确授权
node scripts/chat-business-http.mjs --run --models
```

测试通过 Vite `/api` 代理，生成 `test-results/http-*.json`（Git 忽略），不输出或保存密码和 Token。测试账号前缀 `web-smoke-`；不会清理业务库，虚构测试记录会保留。重复运行会新增测试账号，不应当作压力测试使用。

完整结果和边界见 [前端验收报告](../docs/reports/frontend-foundation-2026-12-11.md)。

后续业务检查 30 组 HTTP 全通过；真实聊天 8 条响应契约通过，仍有纠正/回忆路由和健康记忆提取缺口，详见 [业务验收报告](../docs/reports/business-acceptance-2026-12-11.md)。页面由开发者按 [手动测试手册](../docs/testing/业务手动测试手册-2026-12-11.md) 检查；不能把组件/HTTP 测试当成已完成浏览器验收。

## 已知边界

Markdown 禁止原始 HTML、危险链接及远程图片请求。页面禁止记录凭证与健康内容。客户端取消或超时后服务端可能仍在处理，网络失败不自动重发聊天或审批。审批写入结果不明时先重新读取状态。

当前 Java 公开接口不提供从浏览器发起同周 AI 草稿调整所需的可信目标，也未对外提供生成计划时的结构化环境数据。现有调整审批可以展示并处理，环境提醒可在通知中心查看。真实跨服务、模型与持久化需要在隔离环境使用虚构数据验收，步骤见[运行手册](../docs/run.md)。
