# ANNIE 前端重设计验收记录

按[实施方案](ANNIE前端UI与交互重设计实施方案.md)复核。Windows x64，Electron 33.4.11，基线 `140e7a4a38f6f75cb957c86ad74cd49e91a7c792`。本次按 0.2.7 → 0.2.8 → 重启 → 0.2.7 核对程序和历史兼容性。

## T13 长对话

在 1280 × 860 的隔离 Electron 窗口加载 300 条模拟消息。固定窗口大小，禁用硬件加速和隐藏窗口节流。两版共用输入，每种场景分别预热 3 次、记录 5 次。判据为新版耗时中位数增幅不超过 10%。

| 场景 | 基线中位数（毫秒） | 新版中位数（毫秒） | 变化 | 结论 |
| --- | ---: | ---: | ---: | --- |
| 同一帧合并 30 段 | 3.60 | 3.70 | +2.78% | 通过 |
| 连续 30 帧 | 141.60 | 140.20 | -0.99% | 通过 |

同帧场景记录首段进入到增量正文完成布局。连续场景每帧输入一段，等末段更新后的下一次绘制回调再计时。两项均校验首条历史消息节点身份。此处记录浏览器帧回调时间，未测显示器硬件延迟。[各 5 次原始数据](assets/annie-ui-acceptance/metrics.json)

首次同帧测试增幅约 36%。修正流式消息查找范围，限制聊天滚动区的布局影响，并将普通文本与 Markdown 分开更新。新增 300 条上翻用例，固定面板、专注切换、草稿选区、阅读锚点及正文格式切换均通过。

## T14 Windows 包体与数据兼容

| 程序 | SHA-256 |
| --- | --- |
| 原安装包 | `ab81b219fc74e40ea1e010aee0fbf3cbd5cefe42b0a3f35e3458244ebad3bb0d` |
| 新安装包 | `08321926c09fb8188822e16e0cc178fa111e5529363a8721c34462707c1708e0` |
| 新包 app.asar | `bc246c616ed09225cd6102528da9a03ceb8f69b22566b9d5e6460cd78fd6f5eb` |

使用本地 NSIS 缓存重新编译自包含后端并生成 `desktop/release/ANNIE-Setup-0.2.8.exe`。安装包未签名。新包 app.asar 中的主进程、预加载和整个 renderer 目录与工作区逐字节一致，未打入 .env。检查了后端可执行文件、周报技能和本地样式资源。

从两份 NSIS 安装包分别解包，使用同一临时用户目录和项目库。启动参数屏蔽 Chromium 外部域名解析，模型请求指向本机模拟服务。四次启动均从本地文件加载，页面记录的外部 HTTP 资源数为 0。

| 阶段 | 结果 |
| --- | --- |
| 原版 | 创建 Alpha、Beta 两个项目，各生成一组问答，设置深色、110% 字号、Ctrl+Enter 发送并关闭自动跟随 |
| 新版 | 两个项目的路径、会话号、消息编号、角色和内容逐条一致，历史消息在界面可见。切换松绿 |
| 新版重启 | 松绿、生效字号、主题、发送键和跟随设置保留 |
| 回退原版 | 原项目与历史一致，两个项目各新增一轮问答、一个任务和一份成功的周报，交叉核对任务标题及周报所属项目 |

[四阶段断言数据](assets/annie-ui-acceptance/roundtrip.json) · [升级截图](assets/annie-ui-acceptance/upgrade.png) · [同版 0.2.7 前次回退截图](assets/annie-ui-acceptance/rollback.png)

验收范围覆盖安装包解出的程序和数据兼容性。本轮 0.2.7 回退阶段写出回执后，截图与退出等待超过 150 秒，测试进程超时。已单独复核四份 JSON 中的项目、消息与偏好。注册表覆盖、开始菜单、桌面快捷方式、NSIS 降级和卸载向导未实测。

## 回归矩阵

- 浏览器 38 个场景通过，覆盖尺寸断点、配色、字号、草稿、抽屉焦点、图谱、任务、周报延迟响应和长会话。
- Electron 15 项脚本断言通过，使用独立数据目录和模拟模型。[逐项结果](assets/annie-ui-acceptance/electron.json)
- 1440 × 900 布局检查通过，菜单 40、侧栏 248、页头 60、消息和输入列 760 逻辑像素。[DOM 测量](assets/annie-ui-acceptance/layout.json)
- 六套主题的规定文本、必要控件及焦点对比度检查通过。后端 pytest 90 项通过。

## 复测入口

在仓库根目录运行，需已安装 desktop 依赖、Windows Electron 和项目 Python 环境。安装包测试会创建隔离目录，接受旧包和新包两个参数。

```powershell
python tests/stream_benchmark.py 140e7a4
python tests/package_roundtrip.py desktop/release/ANNIE-Setup-0.2.7.exe desktop/release/ANNIE-Setup-0.2.8.exe
pwsh -File tests/workspace_smoke.ps1
python tests/contrast_check.py
python -m pytest tests -q
```
