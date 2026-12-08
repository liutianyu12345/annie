# Continuum · 项目记忆与协作 Agent

本地个人 Agent 助手（仓库名建议 `project-continuum`）：跨会话接续个人项目进度，维护可追溯的项目记忆（任务、优先事项、决定、周报偏好），并按周报 Skill 协作取证生成带引用的 Markdown 周报。桌面端品牌为 **安妮 ANNIE**，主题跟随 Windows 深浅模式。

- 模型推理由 API Key 认证的 OpenAI 兼容服务提供；应用运行、记忆存储、资料读取与文件导出全部在本机完成。
- API Key 只由本地后端读取，不进入桌面渲染进程、模型提示词、日志或报告文件。
- 模型不可用时，仍可打开项目、浏览与编辑记忆、查看已有周报；需要推理的操作显示失败原因并可按原请求标识重试。

文档：[需求文档](docs/需求文档.md) · [功能文档](docs/功能文档.md) · [架构文档](docs/架构文档.md) · [项目实施文档](docs/项目实施文档.md) · [评测结果](docs/评测结果.md)

## 架构

```
Electron 桌面端 ── HTTP ──> FastAPI 本地后端（127.0.0.1）
                              ├─ 主 Agent（LangGraph）── 记忆服务 ── SQLite
                              ├─ 资料 Agent（LangGraph）── read_notes / read_git_log
                              ├─ Skills 加载器（skills/weekly-report）
                              ├─ 引用校验 + export_report（Markdown 导出）
                              └─ 模型客户端（OpenAI 兼容 Chat Completions）
```

数据与报告保存在应用数据目录 `%LOCALAPPDATA%/PersonalAgent/`（`agent.db` 与 `exports/<project_id>/<run_id>.md`），可用 `PERSONAL_AGENT_DATA_DIR` 覆盖。

## 目录结构

| 目录 | 责任 |
| --- | --- |
| `backend/` | 项目与会话、数据迁移、记忆服务、模型适配、Agent 编排、文件工具、报告运行 |
| `desktop/` | Electron 桌面端：项目与聊天、记忆面板、追问卡片、周报任务、模型状态 |
| `skills/weekly-report/` | 周报 Skill 正文与 Markdown 模板 |
| `tests/` | 数据层、接口、工作流与跨会话验收用例；`run_eval.py` 评测脚本 |
| `docs/` | 需求、功能、架构、实施文档与评测结果 |

## 快速开始

### 1. 后端

需要 Python 3.11+（本机可复用 Anaconda：`G:\anaconda3\python.exe`）。

```powershell
# 安装依赖（Anaconda 环境已包含全部依赖，可跳过）
G:\anaconda3\python.exe -m pip install -r requirements.txt

# 配置模型服务：复制 .env.example 为 .env 并填写
Copy-Item .env.example .env
notepad .env

# 启动（二选一）
.\start-backend.ps1
# 或
G:\anaconda3\python.exe -m backend
```

后端默认监听 `http://127.0.0.1:8765`，健康检查 `GET /api/health`。

| 环境变量 | 用途 |
| --- | --- |
| `PERSONAL_AGENT_BASE_URL` | 模型服务接口前缀（OpenAI 兼容） |
| `PERSONAL_AGENT_API_KEY` | Bearer 认证密钥（仅后端读取） |
| `PERSONAL_AGENT_MODEL` | 模型标识 |
| `PERSONAL_AGENT_PORT` | 后端端口，默认 8765 |
| `PERSONAL_AGENT_DATA_DIR` | 数据目录，默认 `%LOCALAPPDATA%/PersonalAgent` |
| `PERSONAL_AGENT_PYTHON` | 桌面端启动后端所用的 Python 解释器 |

未配置模型时应用仍可运行：模型状态页显示「模型配置还未就绪」，本地记忆与已有报告不受影响。

### 2. 桌面端

需要 Node.js 18+。

```powershell
cd desktop
$env:ELECTRON_MIRROR='https://npmmirror.com/mirrors/electron/'
npm install --registry=https://registry.npmmirror.com
npm start
# 或直接：..\start-desktop.ps1
```

桌面端会自动拉起本地后端（Python 解析顺序：`PERSONAL_AGENT_PYTHON` → `desktop/config.json` 的 `pythonPath` → `python`），退出时结束后端进程。

## 测试与评测

```powershell
G:\anaconda3\python.exe -m pytest tests/          # 单元/接口/工作流测试（55 例）
G:\anaconda3\python.exe tests/run_eval.py         # 23 组评测样例 → docs/评测结果.md
```

验收对照（详见[评测结果](docs/评测结果.md)）：

| 验收 | 覆盖 |
| --- | --- |
| AC-01 跨会话与重启 | 数据层跨会话测试、E01–E05 |
| AC-02 歧义与补答 | 澄清补答测试、E10–E12 |
| AC-03 重放与版本冲突 | 重放/冲突测试、E13–E16 |
| AC-04 周报与引用 | 报告流程测试、E18–E21 |
| AC-05 模型故障提示 | 故障注入测试、E22–E23 |
| AC-06 项目隔离 | 隔离测试、E17–E18 |

评测使用可替换测试客户端（脚本化模型输出）度量编排与校验链路；真实模型联调请在 `.env` 配置服务后，在模型状态页执行连接检查并按演示顺序验证。

## 演示顺序

1. 同一项目两段会话更正优先事项（会话 A「先做登录」→ 会话 B「接下来先做 CSV 导出」）。
2. 打开记忆面板查看来源与历史版本（含原话定位）。
3. 处理一项有歧义的变更（「登录完成了，接下来做导出」→ 追问 CSV/PDF → 补答），展示已确认事项先保存。
4. 触发周报 Skill：查看资料 Agent 证据、五步进度与导出的 Markdown 文件。

## 安全说明

- FastAPI 仅绑定回环地址；文件读取受所选项目目录约束（路径解析后校验）。
- 日志只记录任务 ID、阶段、耗时与错误类型；密钥、认证头、完整提示词与原始资料正文不进入日志。
- 报告导出使用同目录临时文件原子提交；重复请求按 `request_id` 复用已有结果。
- 模型配置页凭据经主进程 IPC 写入 `.env`，渲染进程不回读明文；`.env` 与 `desktop/config.json` 不入库。

## 许可证

[MIT](LICENSE) · Copyright (c) 2026 liutianyu12345
