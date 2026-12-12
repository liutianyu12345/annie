/* 预加载脚本：以 contextBridge 暴露最小化的 window.continuum 接口。
 * 渲染进程拿不到 Node 能力，也拿不到 API Key。 */
'use strict';

const { contextBridge, ipcRenderer } = require('electron');

const backendUrl = ipcRenderer.sendSync('continuum:backend-url');

contextBridge.exposeInMainWorld('continuum', {
  backendUrl,
  /** 打开系统目录选择对话框，返回所选目录或 null。 */
  chooseDirectory: () => ipcRenderer.invoke('continuum:choose-directory'),
  /** 用系统默认方式打开文件/目录，返回错误字符串（空串表示成功）。 */
  openPath: (targetPath) => ipcRenderer.invoke('continuum:open-path', targetPath),
  /** 在资源管理器中定位文件。 */
  showItemInFolder: (targetPath) => ipcRenderer.invoke('continuum:show-item-in-folder', targetPath),
  /** 在鼠标位置弹出主进程「应用」/「编辑」菜单（复用既有菜单命令）。 */
  popupMenu: (name) => ipcRenderer.invoke('continuum:popup-menu', name),
  /** 配置页读取当前配置：{base_url, model, keyMasked, configured}，绝不含明文密钥。 */
  getModelConfig: () => ipcRenderer.invoke('continuum:get-model-config'),
  /** 配置页保存：合并写 .env 并重启后端，返回 {ok, error?, masked}。 */
  saveModelConfig: (cfg) => ipcRenderer.invoke('continuum:save-model-config', cfg),
  /** 外观与聊天操作偏好（userData/preferences.json）。 */
  getPreferences: () => ipcRenderer.invoke('continuum:get-preferences'),
  setPreferences: (patch) => ipcRenderer.invoke('continuum:set-preferences', patch),
  /** dev-only：把当前窗口截图写入 CONTINUUM_SNAPSHOT_DIR。 */
  capture: (name) => ipcRenderer.invoke('continuum:capture', name),
  /** 订阅后端进程事件（如意外退出）。返回取消订阅函数。 */
  onBackendEvent: (callback) => {
    const listener = (_event, payload) => callback(payload);
    ipcRenderer.on('continuum:backend-event', listener);
    return () => ipcRenderer.removeListener('continuum:backend-event', listener);
  },
});