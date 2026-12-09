# 安妮 ANNIE 前端改版验收记录

验收基准：[安妮ANNIE前端设计实施文档](./安妮ANNIE前端设计实施文档.md)（设计稿 `assets/annie/annie-workspace-light.png` / `annie-workspace-dark.png`，1440×900 逻辑基准）。
实施对象：`G:\Continuum\desktop`。品牌「安妮 ANNIE」；主题跟随 Windows；新增 api_key 配置页（主进程 IPC 写 `.env`，三项全配置）。
前序深色双栏改版记录见 [改版验收记录](./改版验收记录.md)（其会话页尺寸基准已被本文档取代）。

## 1. 布局锚点（DOM rect 真值，1440×900）

方法：`tests/verify_layout.py`（dev-only 截图钩子 + 页内探针）。环境：Windows 缩放 175%。

| 锚点 | 基准 | 实测 | 判定 |
| --- | --- | --- | --- |
| 菜单高 | 40 | 40.0 | PASS |
| 侧栏宽 | 248 | 248.0 | PASS |
| 标签底线 y（页头约 124） | 164±8 | 163.4 | PASS |
| 输入器宽 | 820±2 | 820.0 | PASS |
| 输入器左沿 | 431±2 | 431.6 | PASS |
| 优先事项摘要高 | ≥66 | 66.0 | PASS |
| 摘要左沿（同轴） | 431±2 | 431.7 | PASS |

**PASS。** 截图存档 `assets/annie-capture.png`。

## 2. 响应式断点与可达性

`tests/annie_extra_checks.py`：

| 视口 | 结果 |
| --- | --- |
| 1280×860 | 侧栏 248、发送可达 PASS |
| 1000×680 | 侧栏 216、发送可达 PASS |
| 760×680 | 侧栏覆盖式收起、主区占满（输入器左沿 16）、发送可达 PASS |

125%/150% 缩放：断点按 CSS 视口逻辑宽度判断（本轮 175% 实测通过）；其余缩放档建议人工抽查。

## 3. 跟随系统与状态保留

`tests/theme_check.py`：浅色启动→留草稿「主题切换保留草稿测试」＋开项目详情＋滚动→注册表反转＋WM_SETTINGCHANGE 广播切深色→
草稿/抽屉/滚动/标签**全部保持**，仅语义变量与窗口底色变化（`rgb(242,236,250)`→`rgb(25,20,38)`），测毕恢复原系统主题。**PASS**。
截图：`assets/theme-light.png`、`assets/theme-dark.png`（双主题目检符合设计稿：雾紫侧栏/近黑紫画布、星金摘要、回执与澄清卡分离、336 抽屉、输入器独立行、模型入口在侧栏底部）。

## 4. 对比度（WCAG）

`tests/contrast_check.py`：两套主题全部文字对 ≥4.5:1；控件辨识所需描边/焦点/短竖标 ≥3:1。**PASS**。
分隔线、选中底色、星金高光为装饰/冗余元素（状态另有文字与形状），按文档口径信息性报告。

## 5. 欢迎页与配置页

- 欢迎页（空数据目录）：wordmark 图像盒加载、alt="安妮 ANNIE"、CTA「添加项目」存在。**PASS**（`assets/annie-welcome.png`）。
- 配置页功能（净零测试）：三项表单、API Key 为 password+autocomplete=off；保存经主进程 IPC 合并写 `.env`→自动重启后端→
  输入框清空、仅显脱敏 `当前：sk-****abcd`、状态「已配置」、重启横幅消失；测试后 `.env` 已删除恢复未配置。**PASS**（`assets/annie-config.png`）。
- 凭据路径符合确认决策：渲染进程不回读明文；密钥不进日志/提示词/报告。

## 6. 业务回归（真实 Electron＋后端＋mock 模型 HTTP 链路）

`tests/gui_regression.py`（隔离数据目录）：**8/8 PASS** —— 澄清卡片与补答关联（focus=CSV、原事件 resolved、来源回看原问题）、
轨迹真实事件、详情抽屉优先事项、记忆历史、周报生成含引用、模型连接检查、限流失败沿用原 request_id 重试且仅一个版本。
后端 `pytest tests/`：**55/55 通过**。

## 7. 品牌与快捷方式

- 窗口标题/启动窗/退出菜单/文档标题/侧栏品牌/回复头像/欢迎字标统一「安妮 ANNIE」；mascot 42/32 图像盒 alt=""、wordmark alt="安妮 ANNIE"。
- 桌面快捷方式 `D:\Users\Lenovo\Desktop\安妮 ANNIE.lnk`：目标 powershell.exe -NoProfile -ExecutionPolicy Bypass -File "G:\Continuum\start-desktop.ps1"，
  起始位置 G:\Continuum，图标 `desktop\assets\annie-shortcut.ico,0`（九尺寸）。
  **修复记录**：子代理初建时文件名被空格截断为「安妮.lnk」，已重建标准名并删除错名文件，读回验证目标/图标/起始位置正确。
- Explorer 小/中/大图标视图轮廓与透明边：建议人工目检一次。

## 8. 遗留与人工项

- **快捷方式启动失败修复（用户报告「双击无法打开」）**：根因为干净启动时 `desktop/config.json` 不存在且用户环境变量
  `PERSONAL_AGENT_PYTHON` 未设置，main.js 回退 `'python'`（WindowsApps 商店占位符）→ 依赖自检失败退出。
  修复：新增 `desktop/config.json`（pythonPath=G:\anaconda3\python.exe、backendPort 8765）；
  `start-desktop.ps1` 增加 Python 自动解析（env→config.json→常见安装位→PATH）、清除 `ELECTRON_RUN_AS_NODE` 干扰、
  转 UTF-8 BOM 兼容 Windows PowerShell 5.1。以快捷方式完全相同命令行复现：后端 3s 就绪、窗口「安妮 ANNIE」可见；
  直接调用 .lnk 验证单实例聚焦正常。
- 拖动/双击最大化/还原/关闭：沿用前序整窗验收结论（最大化/还原/关闭自动 PASS；拖动为人工项，拖拽区域 HTCAPTION 已验证）。
- 125%/150% 缩放与 Explorer 图标视图：人工抽查。
- 配置保存后重启约 5–8s（taskkill＋Python 冷启动），期间「后端重启中」横幅属预期。
- 未配置 `.env` 时聊天/周报显示 config_missing 与重试入口（AC-05 预期降级）；可在配置页直接补齐三项并保存生效。

## 9. 复现命令

```powershell
G:\anaconda3\python.exe tests/verify_layout.py          # ANNIE 锚点
G:\anaconda3\python.exe tests/theme_check.py            # 主题切换状态保留
G:\anaconda3\python.exe tests/contrast_check.py         # WCAG 对比度
G:\anaconda3\python.exe tests/annie_extra_checks.py     # 断点/欢迎页/配置页净零
G:\anaconda3\python.exe tests/mock_model_server.py      # 另开终端
G:\anaconda3\python.exe tests/gui_regression.py         # 8 步业务回归
G:\anaconda3\python.exe -m pytest tests/                # 后端回归
```

## 10. 0.2.0 V2 升级验收（2026-12-08）

基准：[V2记忆模型计量升级实施文档](./V2记忆模型计量升级实施文档.md)。

| 项目 | 结果 |
| --- | --- |
| 后端 pytest（含 V2 专项 10 例） | **67/67 PASS** |
| 评测 run_eval | **23/23 用例、52/52 断言、引用 2/2** |
| GUI 业务回归（mock 模型 HTTP 全链路，隔离数据目录） | **8/8 PASS**（澄清补答关联、轨迹、抽屉、记忆历史、周报引用、连接检查、限流重试沿用原 request_id 且仅一个版本） |
| ANNIE 布局锚点（1440×900 DOM 真值） | 7/7 PASS（菜单 40／侧栏 248／标签 163.4／820 列／摘要 66） |
| 主题切换状态保留 | PASS（草稿/抽屉/滚动/标签不变） |
| WCAG 对比度 | PASS |
| 迁移备份 | V1 库升级前生成并验证 `agent.db.backup-v1` |

V2 截图存档：`assets/v2-chat.png`（picker＋优先事项摘要）、`assets/v2-config.png`（provider 编辑器：掩码/启用/角色覆盖/DPAPI 说明）、`assets/v2-usage-data.png`（堆叠柱/按模型柱/环图/单价估算/明细展开）。

### 本轮发现并修复的问题

1. **图一 invalid_output 根因**：V1 对每条消息强制 JSON 提取；V2 回复自由文本＋后台 judge 根除；judge 形状校验 extra=forbid＋一次修复重试；judge 任务加未预期异常兜底（不允许静默卡 judging）。
2. **回复失败误显示「重试提取」**：桌面端按 `turn.reply_message_id` 区分回复失败（重试原请求）与提取失败（重试提取）。
3. **回归消耗真实凭据风险**：main.js loadDotEnv 以 `.env` 覆盖进程 env，导致 GUI 回归一度命中真实 DeepSeek 配置；新增 dev-only `CONTINUUM_IGNORE_DOTENV` 钩子，回归强制隔离（用户真实 `.env` 保留不动）。
4. **截图偶发空 PNG**：capture 钩子加非空重试＋捕获前双 rAF 强制重绘。
5. mock 服务路由：judge/reply/evidence/draft 按 system 与 payload 精确分流（Skill 正文含「资料 Agent」字样曾误截 draft 请求）。

### 遗留与人工项

- 概念图谱/一跳、embedding、Anthropic 原生协议、流式 stream_usage、会话级模型固定、启动访问令牌：二期。
- 异步澄清 ≤2s 可见性已在 GUI 回归 R2 以 3s 等待覆盖；真实模型下的 judge 质量依赖用户配置的服务。
- 单价编辑器预填来自会话态（重启后预填为空但后端单价仍生效）——已知小瑕疵，列二期打磨。
- **打包**：`ANNIE-Setup-0.2.0.exe`（123.9 MB，内置 84.9 MB 自包含后端 exe，目标机无需 Python）已构建并通过安装冒烟；详见 [打包说明](./打包说明.md)。安装包二进制不入库。

## 11. 0.2.1 会话记忆与周报任务修复验收（2026-12-09）

基准：[ANNIE 会话记忆与周报任务修复实施文档](./ANNIE%20会话记忆与周报任务修复实施文档.md)，并合入 [回复成功后误显示失败卡修复](./回复成功后误显示失败卡修复实施文档.md) 与 [项目记忆与模型配置优化](./项目记忆与模型配置优化实施文档.md)。

| 项目 | 结果 |
| --- | --- |
| 后端 pytest（新增修复文档专项 9 例） | **76/76 PASS** |
| 评测 run_eval | **23/23 用例、52/52 断言、引用 2/2** |
| GUI 业务回归（mock 模型，含流式与 SSE） | **11/11 PASS** |
| 布局锚点 / 主题切换 / WCAG 对比度 / 窗口按钮 | 通过（详见第 1–5 节脚本） |

修复文档专项覆盖（`tests/test_fixdoc.py`）：会话级回复模型与继承、无效模型 400、软删除（409 活跃轮次、204 幂等、列表/消息/来源过滤）、逐条回执（项目记忆/画像/待审核计数与 noop 收尾）、自动学习关闭回执、设置枚举校验、本项目与全部会话重新分析（按消息幂等）、流式 202＋增量持久化、停止生成并原请求重试替换片段、报告运行期间状态可并发读取且导出成功后可读文件。

GUI 回归重点：项目树折叠/会话菜单（数据层）、流式气泡与停止、回执渲染与来源、终态周报立即加载正文、模型测试回复、发送后刷新故障不误报、丢失响应对账。

### 本轮发现并修复的问题

1. **流式后前端停在进行中**：SSE `reply_failed` 未订阅、临时气泡无兜底；增加 reply_failed/stopped 处理与 1.2s 活跃轮次轮询收敛，后台执行异常也统一收敛轮次状态，避免永远 `judging`。
2. **报告导出非原子**：导出步骤与 succeeded/路径分开写；改为一次 UPDATE 提交 steps＋结果，并补发 export step 事件供 SSE/回归使用。
3. **分析标记跨范围串用**：`memory_analysis_marks` 由单主键改为 `(message_id, scope)` 复合主键并迁移旧表。
4. **测试脚本受流式默认值影响**：pytest/eval fixture 显式关闭流式；GUI 回归的限流用例临时关闭流式并在断言后恢复。
5. **草稿串会话**：候选方案是逐项目/会话持久化；回归中发现旧草稿串入新会话，发送受理后立即清空并持久化。

## 12. 0.2.2 会话删除与批阅入口修复（2026-12-09）

用户反馈两项：会话删除无效、批阅记忆没有操作按钮。定位与修复：

| 问题 | 根因 | 修复 | 验证 |
| --- | --- | --- | --- |
| 删除/重命名会话无反应 | `showPopover()` 只渲染 action/view，`thread-more` 传入的会话 ID 未写入 DOM；删除/重命名拿到 `undefined` | `showPopover` 支持 `data` 透传；会话行与顶栏「更多」均携带 `data-id` | Electron 探针：创建→菜单→删除确认→列表消失→接口 404/二次删除 204；重命名后标题生效 |
| 记忆没有批阅按钮 | 待审候选只在「待审」标签内；记忆主页默认「记忆」标签看不到批准入口 | 记忆主页新增「待审核建议」区（候选、原因、原话与「批准/编辑后批准/拒绝」），保留候选列表与侧栏计数 | Electron 探针：待审建议区展示、批准后 pending 减一 |

回归：`tests/gui_regression.py` 新增 R12（待审建议批准 + 会话菜单删除），全套 **12/12 PASS**；pytest 76/76 保持通过。

## 13. 0.2.3 四项遗留补齐（2026-12-09）

| 项目 | 完成内容 | 验证 |
| --- | --- | --- |
| 记忆页四区重排 | 纵向五段：记忆学习 / 待审核建议 / 用户画像 / 已保存记忆 / 添加记忆；已保存记忆支持本项目·个人画像·有效·已归档筛选与搜索；新增任务、决定、周报偏好与个人画像的面板添加（`POST /api/projects/{id}/memories`、`POST /api/profile`） | GUI R13：筛选 4 个、添加任务后列表出现、归档筛选生效；pytest 面板添加用例 |
| 设置页内联 | 默认回复模型与四角色覆盖下拉、服务商启用/禁用、用量摘要与最近调用、周报生效栏目/来源/个人默认编辑与导出目录均内联展示，不再是纯跳转 | GUI R13：模型区下拉≥2、用量行≥3、周报区含「生效栏目」 |
| 周报引用定位 | 预览内「来源：id」渲染为可点击编号，点击定位证据卡并高亮；键盘可达 | GUI R13：cite 按钮存在且 `.ref-item.focused` 生效 |
| 跨项目搜索 + 预览高亮 | 新增 `GET /api/search`，按项目名、会话标题、消息预览跨项目检索；侧栏分组显示并以 `<mark>` 高亮命中，点击直达项目与会话 | GUI R13：结果含高亮与跨项目条目；pytest 跨项目搜索用例 |
| 字号全局缩放 | 外观「较小/标准/较大」通过全局缩放作用于整窗文本与控件并持久化；标准字号下布局锚点不变 | 布局锚点 7/7 PASS、主题/对比度 PASS |

回归：pytest **77/77**；GUI **13/13**；安装包静默安装与启动冒烟 PASS。

## 14. 0.2.4 删除会话首次点击报错修复（2026-12-09）

| 问题 | 根因 | 修复 | 验证 |
| --- | --- | --- | --- |
| 第一次点「删除会话」提示「closeThreadStream 未定义」，第二次才真正删除 | 删除接口成功后清理会话订阅时调用了未定义的 `closeThreadStream()`，异常被 catch 成删除失败；第一次已删除成功但界面未刷新，第二次因会话已不存在走另一分支才刷新 | 补齐 `closeThreadStream()`（关闭 SSE、清理轮询与流式定时器），并把停订阅放到状态清理之前；删除成功后必定刷新列表与弹窗 | Electron 探针首次点击即删除：无错误 toast、工作区会话消失、接口 404；GUI R12 增加 `noErrorToast` 与 `goneFromTree` 断言，全套 **13/13 PASS** |

回归：pytest 77/77；GUI 13/13；安装包静默安装与启动冒烟 PASS。

## 15. 0.2.5 项目删除（2026-12-09）

| 项目 | 内容 |
| --- | --- |
| 交互 | 工作区项目行「⋯ → 删除项目」，确认弹窗说明项目与会话从工作区移除、记忆/画像证据/周报记录保留、同目录可恢复；删除当前项目后自动切到下一个项目，无项目时回到欢迎页 |
| 后端 | `DELETE /api/projects/{id}`：204 幂等、未知 404、项目有活跃回复/提取 409；软删除项目并同步软删除其会话；项目列表、会话与消息、搜索、报告列表统一排除已删除项目；同目录重新添加恢复原项目 |
| 验证 | pytest **78/78**（新增项目删除/恢复用例）；GUI 新增 R14（创建→菜单→确认→列表消失、无错误提示），全套 **14/14 PASS**；安装包安装与启动冒烟 PASS |

### 遗留与人工项（0.2.3 后）

- 记忆页四区重排、设置页内联、周报引用定位、跨项目搜索高亮与全局字号缩放均已在 0.2.3 补齐（见第 13 节）。
- 搜索最多返回 20 个项目与 20 个会话，暂未分页。
- 全局缩放会同时缩放间距；极窄窗口配大字号时可能触发窄布局。
- 安装包与 GitHub Release 见 [打包说明](./打包说明.md) 与 CHANGELOG。
