# 更新日志

本文件记录 ANNIE（安妮）的版本发布说明与变更。格式参考 Keep a Changelog。

## 0.2.0 - 2026-12-08

### 发布说明

V2：仿 slothy 的记忆双层架构、回复/提取分离、多 Provider 模型配置与切换、全量消费计量；修复图一 invalid_output 错误链。实施基准见 [V2记忆模型计量升级实施文档](docs/V2记忆模型计量升级实施文档.md)。

- **回复/提取分离**：聊天回复自由文本（根除「输出不是合法 JSON」类错误）；后台 judge 异步提取记忆/画像/澄清，SSE 推送；judge 失败不影响回复，提供「重试提取」；`extraction_mode=sync_fallback` 回滚开关。
- **记忆双层**：项目记忆（task/focus/decision/report_preference）保留全部 V1 语义；新增个人画像层（preference/habit/goal/fact/experience）claim＋证据＋作用域＋不可变版本＋按会话强化 `f/(f+4)`＋FTS5 相关检索＋上下文监控（注入/未召回原因）。
- **审核队列**：可靠且有证据自动写入；低置信/敏感/全人工模式待审；批准/编辑后批准走同一记忆服务；拒绝防复活。
- **多 Provider**：内置模板（DeepSeek/OpenAI/Anthropic/Kimi/Qwen/MiMo）＋自定义；模型列表与上下文窗口；密钥 **DPAPI 加密落盘**、API 仅掩码；composer 模型 picker；回复/judge/周报证据/周报草稿按角色选模型；`.env` 一次性导入；首启引导（桌面端）。
- **消费计量**：每调用 usage（含厂商 cached tokens、`usage_reported` 标志）＋耗时＋角色＋模型落库；消息用量行、会话统计、计量页（按日/按模型柱状＋输入构成环图＋可展开明细）；费用仅配置单价后显示。
- **修复**：重试原地更新不追加重复错误气泡；会话标题取首条用户消息；judge 形状校验（extra forbid）＋一次修复重试。
- **迁移**：V1 库升级前自动备份并验证（`agent.db.backup-v1`），存储版本核验。
- **打包**：PyInstaller 自包含后端 exe＋electron-builder NSIS 安装包（`ANNIE-Setup-0.2.0.exe`，目标机无需 Python）；构建脚本 `build-backend.ps1` / `build-installer.ps1` 与 [打包说明](docs/打包说明.md)。
  - 安装包通过 [GitHub Release v0.2.0](https://github.com/liutianyu12345/annie/releases/tag/v0.2.0) 附件分发（118.2 MiB；SHA-256 `b3705f4f…c872f`，完整值见 Release 页与打包说明）。
- **仓库更名**：`project-continuum` → [`liutianyu12345/annie`](https://github.com/liutianyu12345/annie)，文档同步。

### 质量

- pytest 67/67（含 V2 专项 10 例）；评测 23/23 用例、52/52 断言、引用正确率 100%。
- 桌面端 V2 UI 与 GUI 回归见 [ANNIE验收记录](docs/ANNIE验收记录.md)（0.2.0 增补）。

### 已知限制

- 概念图谱/一跳关联、embedding、Anthropic 原生协议、流式 stream_usage、会话级模型固定、启动访问令牌列二期。
- DPAPI 绑定当前 Windows 用户；换机需重填密钥。
- 每轮 2 次模型调用（回复＋judge），计量页可见；judge 可配置更便宜的角色模型。

## 0.1.0 - 2026-12-08

### 发布说明

第一版完整交付：本地优先的个人项目 Agent，跨会话接续进度、版本化长期记忆、澄清补答、周报 Skill 与证据引用、Electron 桌面端（安妮 ANNIE，跟随 Windows 深浅主题）与模型配置页。

- **记忆数据层**：SQLite 六表 + 报告运行表；事务写入、回执重放、版本冲突、归档、历史时点查询；失败注入完整回滚。
- **模型与自动记忆**：OpenAI 兼容客户端（错误映射、有界重试、连接检查）；LangGraph 聊天编排；证据片段校验；澄清与补答关联。
- **周报协作**：weekly-report Skill；`read_notes` / `read_git_log` / `export_report`（根目录限定、日期过滤、原子导出）；资料 Agent 工具循环；五步 SSE 进度；引用校验；同请求复用运行与文件；中断恢复。
- **桌面端**：工作区树、会话页（优先事项摘要 / 回执 / 澄清卡 / 轨迹）、记忆面板、周报页、模型状态与配置页；双主题跟随系统且切换保留状态；欢迎页；桌面快捷方式 ICO。
- **配置页**：三项模型配置经主进程 IPC 写 `.env`，不回读明文、脱敏显示、保存自动重启后端。
- **质量**：pytest 55/55；评测 23/23 用例、52/52 断言、引用正确率 100%；GUI 业务回归 8/8；布局锚点、主题保留、WCAG 对比度、整窗交互验收通过。

### 已知限制

- 真实模型联调需自行配置 `.env` 或配置页；未配置时聊天/周报为预期降级（config_missing + 重试）。
- 标题栏拖动为人工验收项（拖拽区域已验证 HTCAPTION）；125%/150% 缩放建议人工抽查。
- 配置保存后后端重启约 5–8 秒，期间显示「后端重启中」横幅。

### 变更

- 新增：以上全部能力与验收脚本、文档。
- 修复：菜单拖拽区子元素未声明 `-webkit-app-region` 导致拖动失效；快捷方式名称空格截断；干净启动 Python 解析回退 WindowsApps 占位符（新增 `desktop/config.json` 与启动脚本自动解析）。
- 安全：凭据仅后端/主进程持有；`.env`、`desktop/config.json`、node_modules、回归数据目录不入库。
