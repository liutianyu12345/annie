<p align="center">
  <img src="desktop/renderer/assets/annie/annie-mascot.png" alt="" width="120">
</p>

<h1 align="center">ANNIE · 安妮</h1>

<p align="center"><i>跨会话接续项目进度，让每一次更新都有来源</i></p>

<p align="center">
  <a href="#"><img src="https://img.shields.io/badge/source-0.2.8-brightgreen" alt="source 0.2.8"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-orange" alt="license MIT"></a>
  <a href="#快速开始"><img src="https://img.shields.io/badge/python-3.11%2B-blue" alt="python 3.11+"></a>
  <a href="#快速开始"><img src="https://img.shields.io/badge/electron-33-9cf" alt="electron 33"></a>
  <a href="#快速开始"><img src="https://img.shields.io/badge/platform-Windows-lightgrey" alt="platform Windows"></a>
</p>

<p align="center">
  <a href="README.en.md">English</a> ·
  <a href="#架构">架构</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#本地-api">API</a> ·
  <a href="#品牌与主题">品牌</a> ·
  <a href="https://github.com/liutianyu12345/annie">仓库</a>
</p>

<p align="center">
  <a href="https://github.com/liutianyu12345/annie/releases/tag/v0.2.6"><b>下载 ANNIE 0.2.6 安装包（Windows x64 · 内置后端）</b></a> ·
  <a href="docs/打包说明.md">自行构建</a> ·
  <a href="#快速开始">源码运行</a> ·
  <a href="CHANGELOG.md#026---2026-12-09">0.2.6 发布说明</a> ·
  <a href="CHANGELOG.md">更新日志</a> ·
  <a href="docs/assets/annie-ui-demo.mp4">新版演示（专注模式、项目进度与自定义模型）</a> ·
  <a href="docs/assets/annie-progress-demo.mp4">演示视频（进度演示）</a> ·
  <a href="docs/assets/annie-demo-0.2.6.mp4">旧版演示（无声）</a>
</p>

---

**ANNIE（安妮）** 是一个桌面端的本地优先个人项目 Agent。它由 Electron 原生外壳和运行在**本机**的 FastAPI + LangGraph 服务组成：会话、长期记忆、周报产物都保存在本地 SQLite 与本地输出目录，**不依赖云端账号**。模型推理由你配置的 OpenAI 兼容服务提供；模型不可用时，项目、记忆与已有周报仍完全可用。

它从你**明确说出**的任务、变更、决定与周报偏好中提取结构化更新，将可靠且有原话证据的信息**自动保存为版本化记忆**；对象或意图不明确时保留待澄清卡片、先保存可独立确认的部分，补答后关联原问题关闭。每个版本可追溯到聊天原话或面板操作；重复请求按 `request_id` 复用回执，旧版本提交返回冲突与最新值。周报由主 Agent 加载 Skill、委托资料 Agent 读取项目内笔记与 Git 记录取证，结论附可定位引用，导出为本地 Markdown。API Key 只由本地后端读取，**不进入渲染进程、提示词、日志或报告**。

## 工作区操作（源码版）

- 按 **Ctrl + K** 搜索项目、会话标题和消息正文。可切换到当前项目，用方向键选择，Enter 打开，Esc 关闭。每个会话显示最近一条匹配的消息，点击后定位到原文。
- 新会话显示项目优先事项、已完成任务比例和阻塞项数量。进度统计排除已取消、已归档的任务。记录进展和规划下一步会向草稿末尾添加提示，确认后再发送。
- 桌面端按项目记住上次会话。关闭「设置 → 启动恢复上次会话」后启动时打开空白输入区，首次发送时创建会话。
- Windows 开发环境可用 `pwsh -File tests/workspace_smoke.ps1` 检查工作区。测试使用独立浏览器配置和模拟接口，不调用模型。默认使用 Edge，其他 Chromium 浏览器可通过 `-Browser` 指定路径。

## 长期记忆 V1

| 能力 | 行为 |
| --- | --- |
| 版本化记忆 | 任务 / 优先事项 / 决定 / 周报偏好四类条目；当前值 + 历史版本 + 来源（消息原话 / 面板操作 / 补答回看原问题） |
| 自动提取 | 仅依据用户明确表达；临时设想保留在当次对话；完成/取消优先事项时同次清空或切换到明确新任务 |
| 澄清与补答 | 歧义时给出具体问题与已知候选；可独立确认的更新先保存；补答关联原事件并标记 resolved；目标状态变化时刷新追问 |
| 重放与冲突 | 同请求同输入复用回执；同请求不同输入 409；旧版本提交提示「这条记忆已更新」并保留草稿 |
| 编辑与归档 | 面板编辑带 `expected_version`；归档追加可追踪版本，历史可回查 |
| 项目隔离 | 记忆、取证与周报限于当前项目；仅周报偏好支持个人默认作用范围 |

## V2：记忆双层 · 回复/提取分离 · 多 Provider · 消费计量

- **回复/提取分离**：回复自由文本先落库；后台 judge 异步提取（SSE 推送），judge 失败不阻塞回复并可重试提取。
- **个人画像层**：偏好/习惯/目标/事实/经历 claim＋原文证据＋作用域＋不可变版本；按会话去重强化 `f/(f+4)`；FTS5＋别名相关检索（无 embedding）；上下文监控显示注入与未召回原因；手动编辑与自动学习共用同一服务。
- **审核队列**：可靠且有证据自动写入；低置信/敏感候选待审（可切全人工）；拒绝防复活。
- **多 Provider 与切换**：内置模板＋自定义；密钥 DPAPI 加密落盘、API 仅掩码；composer 模型 picker；回复/judge/周报按角色选模型；`.env` 兼容导入。
- **消费计量**：每调用 usage/耗时/角色/模型落库；消息用量行、会话统计、计量页图表；费用仅配置单价后估算，未报告用量不编造。
- 详见 [V2 实施文档](docs/V2记忆模型计量升级实施文档.md) 与 [CHANGELOG](CHANGELOG.md)。

## 周报 Skill 与证据引用

- 对话或周报页指定日期范围，默认本地时区自然周（周一至周日）；提交时结束日 +1 天作为排他上界。
- 主 Agent 加载 `skills/weekly-report`，委托资料 Agent 通过 `read_notes` / `read_git_log` 取证（根目录限定、日期过滤）。
- 默认栏目「已完成 / 阻塞 / 下一步」，项目偏好覆盖个人默认；完成日期优先取 `completed_on`，日期不明标「本周记录，完成日期待确认」。
- 每项结论附来源 ID（证据 / 记忆版本 / 消息），后端校验后原子导出 `exports/<project_id>/<run_id>.md`；五步进度 SSE 可视；失败沿用原运行重试。

## 架构

```
Electron 桌面端（安妮 ANNIE · 跟随 Windows 深浅主题）
        │ 本地 HTTP（127.0.0.1）
        ▼
FastAPI 本地后端 ── 主 Agent（LangGraph）── 记忆服务 ── SQLite
        │                ├─ 资料 Agent（LangGraph）── read_notes / read_git_log
        │                ├─ Skills 加载器（weekly-report）
        │                ├─ 引用校验 + export_report
        │                └─ 模型客户端（OpenAI 兼容 Chat Completions）
        └─ 数据目录 %LOCALAPPDATA%/PersonalAgent（agent.db · exports/）
```

| 目录 | 责任 |
| --- | --- |
| `backend/` | 项目与会话、迁移、记忆服务、模型适配、Agent 编排、文件工具、报告运行 |
| `desktop/` | Electron 桌面端：工作区树、会话、记忆面板、周报、模型状态与配置页 |
| `skills/weekly-report/` | 周报 Skill 正文与 Markdown 模板 |
| `tests/` | 数据层 / 接口 / 工作流 / 跨会话验收、评测与 GUI / 主题 / 对比度 / 整窗验收脚本 |
| `docs/` | 需求、功能、架构、实施、ANNIE 设计文档与验收记录 |

## 快速开始

需要 Python 3.11+（本机复用 Anaconda 亦可）与 Node.js 18+。

```powershell
# 0) 克隆仓库
git clone https://github.com/liutianyu12345/annie.git
cd annie

# 1) 后端依赖（Anaconda 环境已含全部依赖时可跳过）
G:\anaconda3\python.exe -m pip install -r requirements.txt

# 2) 模型配置：复制 .env.example 为 .env 填写三项；或启动后在「模型状态 → 配置服务」页填写保存（自动重启生效）
Copy-Item .env.example .env

# 3) 启动桌面端（自动拉起后端）；或仅后端
.\start-desktop.ps1
.\start-backend.ps1
```

| 环境变量 | 用途 |
| --- | --- |
| `PERSONAL_AGENT_BASE_URL` | OpenAI 兼容接口前缀 |
| `PERSONAL_AGENT_API_KEY` | Bearer 密钥（仅后端读取） |
| `PERSONAL_AGENT_MODEL` | 模型标识 |
| `PERSONAL_AGENT_PORT` | 后端端口，默认 8765 |
| `PERSONAL_AGENT_DATA_DIR` | 数据目录，默认 `%LOCALAPPDATA%/PersonalAgent` |
| `PERSONAL_AGENT_PYTHON` | 桌面端启动后端所用解释器（亦可在 `desktop/config.json` 配置） |

未配置模型时应用仍可运行：模型状态显示「未就绪」，聊天/周报给出失败原因与重试入口（预期降级）。

## 本地 API

| 操作 | 接口 |
| --- | --- |
| 项目与会话 | `GET/POST /api/projects`、`GET/POST /api/projects/{id}/threads` |
| 聊天与补答 | `GET/POST /api/threads/{id}/messages`（`request_id`、`reply_to_event_id`） |
| 记忆与来源 | `GET /api/projects/{id}/memories`、`GET /api/memories/{id}/versions`、`GET /api/messages/{id}` |
| 编辑与归档 | `PATCH /api/memories/{id}`（`expected_version`，冲突返回当前版本） |
| 报告运行 | `POST /api/projects/{id}/reports`、`GET /api/runs/{id}`、`GET /api/runs/{id}/events`（SSE）、`GET /api/runs/{id}/file` |
| 模型 | `GET /api/model/status`、`POST /api/model/check` |

## 品牌与主题

- 品牌「安妮 ANNIE」：窗口 / 启动窗 / 菜单 / 侧栏 / 回复头像 / 欢迎字标统一；mascot 与 wordmark 见 `desktop/renderer/assets/annie/`。
- 主题跟随 Windows 应用模式（`nativeTheme.themeSource='system'`），浅色雾紫 / 深色近黑紫两套语义变量；切换保留草稿、选中、滚动与抽屉。
- 桌面快捷方式「安妮 ANNIE」绑定九尺寸 ICO（`desktop/assets/annie-shortcut.ico`），目标 `start-desktop.ps1`。
- 模型配置页凭据经主进程 IPC 写入 `.env`：渲染进程不回读明文、仅显脱敏；保存自动重启后端。

## 测试与验收

```powershell
G:\anaconda3\python.exe -m pytest tests/          # 单元/接口/工作流：55 通过
G:\anaconda3\python.exe tests/run_eval.py         # 23 组评测 → docs/评测结果.md
G:\anaconda3\python.exe tests/gui_regression.py   # 8 步 GUI 业务回归（mock 模型 HTTP 链路）
G:\anaconda3\python.exe tests/verify_layout.py    # ANNIE 布局锚点
G:\anaconda3\python.exe tests/theme_check.py      # 主题切换状态保留
G:\anaconda3\python.exe tests/contrast_check.py   # WCAG 对比度
```

验收对照 AC-01~AC-06 与实测结果见 [评测结果](docs/评测结果.md)、[改版验收记录](docs/改版验收记录.md)、[ANNIE 验收记录](docs/ANNIE验收记录.md)。

## 安全说明

- FastAPI 仅绑定回环地址；文件读取受项目根目录约束（解析后校验）。
- 日志只记任务 ID、阶段、耗时与错误类型；密钥、认证头、完整提示词与原始资料正文不入日志。
- 导出同目录临时文件原子提交；重复请求按 `request_id` 复用结果。
- `.env` 与 `desktop/config.json` 不入库。

## 许可证

[MIT](LICENSE) · Copyright (c) 2026 liutianyu12345
