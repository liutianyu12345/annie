# 安妮 ANNIE 桌面端（Electron）

「安妮 ANNIE · 项目记忆与协作 Agent」的 Windows 桌面壳。主进程负责启动并守护本地
Python 后端（`<python> -m backend`，工作目录为仓库根 `G:\Continuum`），渲染进程是
全中文单页应用：跟随系统的双主题（浅色雾紫 / 深色近黑紫），会话页（优先事项摘要、
对话／轨迹标签、写入回执与澄清面板、820 居中列），业务视图为项目记忆 / 周报任务 /
模型状态 / 服务模型配置。

## 准备

1. 安装依赖（在本目录执行，使用国内镜像）：

   ```powershell
   $env:ELECTRON_MIRROR='https://npmmirror.com/mirrors/electron/'
   npm install --registry=https://registry.npmmirror.com
   ```

2. 后端 Python 依赖需已安装（fastapi、uvicorn、openai、langgraph、sse-starlette、
   pydantic 等）。启动时会先用 `<python> -c "import fastapi, uvicorn, openai, langgraph"`
   自检，缺失会弹窗提示。

3. 可选配置：复制 `config.example.json` 为 `config.json`：

   ```json
   { "pythonPath": "G:\\anaconda3\\python.exe", "backendPort": 8765 }
   ```

   - Python 解析顺序：环境变量 `PERSONAL_AGENT_PYTHON` → `config.json` 的 `pythonPath` → `python`。
   - 端口解析顺序：`config.json` 的 `backendPort` → 环境变量 `PERSONAL_AGENT_PORT` → `8765`。

4. 模型配置：推荐在应用内「模型状态 → 配置服务」页填写三项（API 地址 / API Key /
   模型标识），保存后主进程合并写入仓库根 `G:\Continuum\.env`（保留无关行与注释）、
   自动重启后端并轮询健康；界面只回显脱敏密钥（前3+****+末4），保存后清空输入框。
   也可直接编辑 `.env`（简单 KEY=VALUE，`#` 为注释）后重启应用：

   ```
   PERSONAL_AGENT_BASE_URL=https://你的服务地址/v1
   PERSONAL_AGENT_API_KEY=你的密钥
   PERSONAL_AGENT_MODEL=模型标识
   ```

   API Key 只进入后端子进程环境与 .env，不会以明文传给渲染进程、不写日志、不进入
   提示词或报告。未配置时仍可管理项目与记忆、浏览来源、打开已有周报；需要模型的
   操作会给出中文提示与重试入口。

## 启动

```powershell
npm start
```

主进程启动后端并轮询 `http://127.0.0.1:<port>/api/health`（30 秒超时），就绪后打开
1280×860 主窗口。主题跟随 Windows 应用模式（`nativeTheme.themeSource='system'`），
窗口底色、原生标题栏覆盖层与启动窗随系统浅/深同步；渲染层仅切换 CSS 变量，不丢
草稿/选中/滚动/抽屉/标签。退出应用时自动结束整棵后端进程树（Windows 用
`taskkill /T /F`）；后端意外退出或配置保存重启时界面顶部显示横幅提示。

## 桌面快捷方式

用户桌面的「安妮 ANNIE.lnk」：目标 `powershell.exe -NoProfile -ExecutionPolicy Bypass
-File "G:\Continuum\start-desktop.ps1"`，起始位置 `G:\Continuum`，图标
`G:\Continuum\desktop\assets\annie-shortcut.ico,0`（WScript.Shell COM 创建）。

## 目录

- `main.js`：后端启动/健康检查/重启、双主题窗口（hidden 标题栏 + Windows
  titleBarOverlay）、配置 IPC（`continuum:get-model-config` / `continuum:save-model-config`）、
  退出清理、dev 验收钩子。
- `preload.js`：`contextBridge` 暴露 `window.continuum`（backendUrl、chooseDirectory、
  openPath、showItemInFolder、popupMenu、getModelConfig、saveModelConfig、onBackendEvent）。
- `renderer/`：单页应用（index.html、app.js、styles.css），直接 fetch 本地后端，
  周报进度用 EventSource（SSE）实时更新。
- `renderer/assets/annie/`：annie-mascot.png（品牌位 42×42、回复头像 32×32）、
  annie-wordmark.png（欢迎页 256×206 图像盒）。
- `assets/annie-shortcut.ico`：窗口图标与桌面快捷方式图标（九尺寸）。
- `config.example.json`：配置示例。

## dev-only 验收辅助

不设置以下环境变量时行为完全不变：

- `CONTINUUM_WINDOW_SIZE="宽x高"`：覆盖主窗口初始尺寸（默认 1280×860）。
- `CONTINUUM_SCREENSHOT=<png路径>`：主窗口加载完成（后端已就绪）后延迟
  `CONTINUUM_SCREENSHOT_DELAY` 毫秒（默认 3000）调用 `capturePage()` 写 PNG 并退出。
  截图模式会给 body 加 `continuum-capture`（禁指针事件、抑制 hover 背景），保证截图确定性。
  注意 `capturePage` 只截 Web 内容，Windows 原生窗控按钮不在其中，整窗验收需另用整窗截图。
- `CONTINUUM_INITIAL_VIEW=chat|memory|reports|model|config`：启动时切到对应视图（默认 chat）。
- `CONTINUUM_EVAL_JS=<javascript>`：截图延迟结束后在页面执行该脚本（可点击澄清选项、
  切标签、开抽屉等驱动 UI），再等 `CONTINUUM_EVAL_DELAY` 毫秒（默认 1200）后截图。
- `CONTINUUM_EVAL_RESULT=<路径>`：把 `CONTINUUM_EVAL_JS` 的返回值 JSON（UTF-8）写入该文件，
  再截图退出，供自动化验收断言 DOM/接口状态。
- `CONTINUUM_THEME_SWITCH=1`：第一轮 EVAL_JS+截图后，用 reg.exe 反转
  `HKCU\...\Themes\Personalize\AppsUseLightTheme` 并广播 WM_SETTINGCHANGE
  ("ImmersiveColorSet")，等 1500ms 让 nativeTheme updated 生效，执行
  `CONTINUUM_EVAL_JS2`（返回值写 `CONTINUUM_EVAL_RESULT2`），截第二张图
  `CONTINUUM_SCREENSHOT2`，恢复原注册表值后退出。用于验收主题切换保留草稿/抽屉/滚动/标签。

示例：

```powershell
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue
$env:PERSONAL_AGENT_PYTHON='G:\anaconda3\python.exe'
$env:CONTINUUM_WINDOW_SIZE='1280x860'
$env:CONTINUUM_SCREENSHOT='G:\Continuum\desktop\dev-shot.png'
npx electron .
```

## 说明

- 若当前 shell 预设了 `ELECTRON_RUN_AS_NODE=1`（部分自动化环境会设置），`npm start`
  会把 Electron 当 Node 运行。先执行 `Remove-Item Env:ELECTRON_RUN_AS_NODE` 再启动。
- 所有重试沿用原 `request_id`（界面用 Map 保存待处理请求）；记忆编辑遇到版本冲突
  会提示「这条记忆已更新」，载入最新版本后作为新输入重新提交（新 request_id）。
- 周报日期区间含结束日，提交时自动把结束日 +1 天作为排他上界。
- 时间均按本地时区显示。