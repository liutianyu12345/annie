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
