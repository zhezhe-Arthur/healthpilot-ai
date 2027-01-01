# HealthPilot Mobile

HealthPilot 的独立 React Native 工程。使用 Expo SDK 58、Expo Router 和 TypeScript。路由位于 `src/app`，共用页面组件位于 `src/components`。

当前提供今日、助手、通知和我的四个原生标签页。首页显示设备本地日期，可以跳转到助手页。各业务入口展示尚未接入的状态，运行页面无需启动后端。

## Windows 开发

使用 Node.js 22.13 或更高版本。在此目录执行：

```powershell
npm ci
npm run typecheck
npm run export:android
npm start
```

使用兼容 SDK 58 的 Android Expo Go 扫码，或在 Android 模拟器启动后执行 `npm run android`。Android 导出生成 Metro bundle，产物在 `dist`。

## 后续接入

手机端通过 Java API 接入登录、首页和历史会话。登录凭证存储、聊天发送、审批、提醒以及原生发布单独开发。正式上架前确定包名、签名和商店资料。
