/* 安妮 ANNIE 渲染进程：双主题单页应用（会话 / 项目记忆 / 周报任务 / 模型状态 / 服务配置）。
 * 直接 fetch 本地后端；重试一律沿用原 request_id（pendingRequests 保存待处理请求）。
 * 主题仅由 CSS 变量切换（prefers-color-scheme），不重渲染、不丢草稿/选中/滚动/抽屉/标签。 */
'use strict';

// ---------- 常量与中文映射 ----------

const BRIDGE = window.continuum || null;
const BASE = (BRIDGE && BRIDGE.backendUrl) || 'http://127.0.0.1:8765';
const MASCOT = 'assets/annie/annie-mascot.png';
const WORDMARK = 'assets/annie/annie-wordmark.png';

const KIND_ZH = { task: '任务', focus: '优先事项', decision: '决定', report_preference: '周报偏好' };
const TASK_STATUS_ZH = { todo: '待办', doing: '进行中', blocked: '阻塞', done: '已完成', cancelled: '已取消' };
const RUN_STATUS_ZH = { queued: '排队中', running: '运行中', succeeded: '已成功', failed: '失败' };
const STEP_STATUS_ZH = { pending: '等待中', running: '进行中', succeeded: '已完成', failed: '失败' };
const EVENT_STATUS_ZH = {
  pending: '待处理', applied: '已写入', noop: '无变更',
  needs_clarification: '待澄清', resolved: '已解决', conflict: '版本冲突',
};
const REF_TYPE_ZH = { note: '笔记', git: 'Git 提交', memory: '记忆版本', message: '聊天消息' };
const ERROR_ZH = {
  config_missing: '模型配置还未就绪',
  auth_error: '模型服务拒绝了认证或访问请求',
  rate_limited: '模型服务暂时无法完成请求',
  timeout: '模型服务暂时无法完成请求',
  model_unavailable: '模型服务暂时无法完成请求',
  invalid_output: '这次没有得到可提交的更新或报告',
  invalid_reference: '这次没有得到可提交的更新或报告',
  export_failed: '报告生成后未能保存文件',
  interrupted: '应用中断，运行未完成',
  validation_error: '输入不合法',
  invalid_directory: '目录不存在或不可访问',
  project_exists: '该目录已添加为项目',
  request_conflict: '同一请求标识对应不同输入',
  not_found: '记录不存在',
  scope_error: '操作超出当前项目范围',
  invalid_focus_target: '优先事项目标不可用',
  invalid_state: '状态已变化，请刷新后重试',
};
/* 功能文档「模型状态与异常提示」状态表 */
const ADVICE = {
  config_missing: { title: '模型配置还未就绪', action: '补齐 API 地址、API Key 和模型标识后保存并重启后端。可在「模型状态 → 配置服务」页填写，或直接编辑 G:\\Continuum\\.env 后重启应用。', level: 'warn' },
  auth_error: { title: '模型服务拒绝了认证或访问请求', action: '检查 API Key、模型访问权限和服务地址。', level: 'err' },
  rate_limited: { title: '模型服务暂时无法完成请求', action: '等待后重试原请求。', level: 'warn' },
  timeout: { title: '模型服务暂时无法完成请求', action: '等待后重试原请求。', level: 'warn' },
  model_unavailable: { title: '模型服务暂时无法完成请求', action: '检查网络与服务地址，等待后重试原请求。', level: 'warn' },
  invalid_output: { title: '这次没有得到可提交的更新或报告', action: '重试，或通过记忆面板手动编辑。', level: 'warn' },
  invalid_reference: { title: '这次没有得到可提交的更新或报告', action: '重试，或通过记忆面板手动编辑。', level: 'warn' },
  export_failed: { title: '报告生成后未能保存文件', action: '检查输出目录的可写状态，再重试此任务。', level: 'err' },
  interrupted: { title: '应用中断，运行未完成', action: '重试此任务，沿用同一运行。', level: 'warn' },
};

// ---------- 图标（内联 SVG，currentColor） ----------

function icon(name, size = 16) {
  const s = `width="${size}" height="${size}" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"`;
  const paths = {
    folder: '<path d="M2 4.3h4.1l1.6 1.9H14v7.3H2Z"/>',
    search: '<circle cx="6.8" cy="6.8" r="4.1"/><path d="M9.9 9.9l3.6 3.6"/>',
    plus: '<path d="M8 3.2v9.6M3.2 8h9.6"/>',
    addproj: '<path d="M2 4.3h4.1l1.6 1.9H14v7.3H2Z"/><path d="M8 8.2v3.4M6.3 9.9h3.4"/>',
    chev: '<path d="M6 4l4 4-4 4"/>',
    chevdown: '<path d="M4 6l4 4 4-4"/>',
    dots: '<circle cx="3.4" cy="8" r="1.15" fill="currentColor" stroke="none"/><circle cx="8" cy="8" r="1.15" fill="currentColor" stroke="none"/><circle cx="12.6" cy="8" r="1.15" fill="currentColor" stroke="none"/>',
    drawer: '<rect x="1.8" y="2.6" width="12.4" height="10.8" rx="1.6"/><path d="M10.4 2.6v10.8"/>',
    copy: '<rect x="5.6" y="5.6" width="8" height="8" rx="1.5"/><path d="M3.4 10.4V3.9a1.5 1.5 0 0 1 1.5-1.5h6.5"/>',
    send: '<path d="M8 12.4V3.8M4.6 7.2L8 3.8l3.4 3.4"/>',
    x: '<path d="M4 4l8 8M12 4l-8 8"/>',
    clock: '<circle cx="8" cy="8" r="5.6"/><path d="M8 5v3.2l2.2 1.6"/>',
    question: '<circle cx="8" cy="8" r="5.6"/><path d="M6.4 6.4a1.7 1.7 0 0 1 3.3.5c0 1.1-1.7 1.4-1.7 2.5"/><circle cx="8" cy="11.4" r=".5" fill="currentColor" stroke="none"/>',
    doc: '<path d="M4 1.8h5.4L12.6 5v9.2H4Z"/><path d="M6 8h4.6M6 10.6h4.6"/>',
    target: '<circle cx="8" cy="8" r="5.6"/><circle cx="8" cy="8" r="1.6"/>',
    db: '<ellipse cx="8" cy="4" rx="5.4" ry="2.1"/><path d="M2.6 4v8c0 1.2 2.4 2.1 5.4 2.1s5.4-.9 5.4-2.1V4"/><path d="M2.6 8c0 1.2 2.4 2.1 5.4 2.1S13.4 9.2 13.4 8"/>',
    refresh: '<path d="M13.2 8a5.2 5.2 0 1 1-1.6-3.8"/><path d="M13.4 1.8v2.8h-2.8"/>',
    star: '<path d="M8 1.6L9.7 6.3L14.4 8L9.7 9.7L8 14.4L6.3 9.7L1.6 8L6.3 6.3Z" fill="currentColor" stroke="none"/>',
  };
  return `<svg ${s}>${paths[name] || ''}</svg>`;
}

// ---------- 工具 ----------

function esc(value) {
  return String(value == null ? '' : value)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function fmtTime(ms) {
  if (!ms) return '—';
  return new Date(ms).toLocaleString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit',
  });
}

function fmtClock(ms) {
  if (!ms) return '';
  return new Date(ms).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
}

function fmtRelative(ms) {
  if (!ms) return '';
  const minutes = Math.floor((Date.now() - ms) / 60000);
  if (minutes < 1) return '刚刚';
  if (minutes < 60) return `${minutes}分钟`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}小时`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}天`;
  return fmtDateInput(new Date(ms)).slice(5);
}

function fmtDateInput(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function addDays(dateStr, n) {
  const [y, m, d] = dateStr.split('-').map(Number);
  return fmtDateInput(new Date(y, m - 1, d + n));
}

function defaultWeek() {
  const now = new Date();
  const offset = (now.getDay() + 6) % 7; // 周一=0
  const monday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - offset);
  const sunday = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 6);
  return [fmtDateInput(monday), fmtDateInput(sunday)];
}

function errorText(err) {
  if (!err) return '请求失败';
  return ERROR_ZH[err.code] || err.message || '请求失败';
}

class ApiError extends Error {
  constructor(payload, status) {
    super(payload.message || '请求失败');
    this.code = payload.code || `http_${status}`;
    this.payload = payload;
    this.status = status;
  }
}

async function api(pathname, { method = 'GET', body } = {}) {
  let res;
  try {
    res = await fetch(BASE + pathname, {
      method,
      headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (networkErr) {
    const err = new Error('无法连接本地后端，请确认后端进程仍在运行。');
    err.network = true;
    throw err;
  }
  let data = null;
  try { data = await res.json(); } catch (_) { /* 无 JSON 体 */ }
  if (!res.ok) {
    throw new ApiError((data && data.error) || { message: `请求失败（HTTP ${res.status}）` }, res.status);
  }
  return data;
}

function toast(message, type = 'info') {
  const root = document.getElementById('toast-root');
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.textContent = message;
  root.appendChild(el);
  while (root.children.length > 4) root.removeChild(root.firstChild);
  setTimeout(() => { if (el.parentNode) el.parentNode.removeChild(el); }, 4200);
}

function handleApiError(err) {
  if (err instanceof ApiError) toast(err.payload.message || errorText(err), 'error');
  else toast(err.message || '请求失败', 'error');
}

async function copyText(text) {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (_) { /* 退回 execCommand */ }
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    return ok;
  } catch (_) { return false; }
}

// ---------- 全局状态 ----------

const state = {
  view: 'chat',
  projects: [],
  projectId: null,
  threads: [],
  threadId: null,
  messages: [],
  events: [],
  sending: false,
  composerDraft: '',
  composerFocused: false,
  memories: null,
  runs: [],
  selectedRunId: null,
  runDetail: null,
  runFile: null,
  reportStart: defaultWeek()[0],
  reportEnd: defaultWeek()[1],
  generateRequestId: null,
  reportBusy: false,
  modelStatus: null,
  modelCheck: null,
  modelChecking: false,
  modelConfig: null, // {base_url, model, keyMasked, configured}（脱敏）
  configSaving: false,
  configSaveError: '',
  configDraft: null, // 保存失败时保留用户填写的 base/model（key 不清空回显）
  editing: null, // {item, expectedVersion, requestId, conflict}
  backendAlive: true,
  backendRestarting: false,
  // 壳层与交互状态
  sidebarOpen: window.innerWidth >= 860,
  wsSearch: '',
  wsSearchOpen: false,
  wsSearchFocus: false,
  chatTab: 'chat',
  chatScrollTop: null,
  traceScrollTop: null,
  followBottom: true,
  expandedEvents: new Set(),
  collapsedEvents: new Set(),
  traceExpanded: new Set(),
  detailsOpen: false,
  runningReportCount: null,
};

/* 待处理请求：request_id → {kind:'chat'|'patch'|'report', ...}。
 * 重试沿用同一 request_id 与原输入；终态（成功/澄清/冲突等）后移除。 */
const pendingRequests = new Map();

/* 问题类事件默认展开，保证待澄清/失败始终可见；已生效回执先显示。 */
const DEFAULT_EXPAND = new Set(['needs_clarification', 'pending', 'conflict']);

function currentProject() {
  return state.projects.find((p) => p.id === state.projectId) || null;
}

// ---------- 弹窗（支持栈式返回） ----------

const modalStack = [];

function pushModal(title, bodyHtml, footHtml = '') {
  modalStack.push({ title, bodyHtml, footHtml });
  renderModal();
}
function replaceTopModal(title, bodyHtml, footHtml = '') {
  if (modalStack.length) modalStack[modalStack.length - 1] = { title, bodyHtml, footHtml };
  else modalStack.push({ title, bodyHtml, footHtml });
  renderModal();
}
function popModal() { modalStack.pop(); renderModal(); }
function closeAllModals() { modalStack.length = 0; renderModal(); }

function renderModal() {
  const root = document.getElementById('modal-root');
  if (!modalStack.length) { root.classList.add('hidden'); root.innerHTML = ''; return; }
  const top = modalStack[modalStack.length - 1];
  root.classList.remove('hidden');
  root.innerHTML = `
    <div class="modal-card">
      <div class="modal-head">
        ${modalStack.length > 1 ? '<button class="btn small" data-action="modal-back">返回</button>' : ''}
        <div class="modal-title">${esc(top.title)}</div>
        <button class="modal-x" data-action="modal-close" title="关闭" aria-label="关闭弹窗">×</button>
      </div>
      <div class="modal-body">${top.bodyHtml}</div>
      ${top.footHtml ? `<div class="modal-foot">${top.footHtml}</div>` : ''}
    </div>`;
}

// ---------- 弹出菜单（溢出 / ＋） ----------

function showPopover(anchor, items) {
  const root = document.getElementById('popover-root');
  root.innerHTML = `<div class="popover" role="menu">${items.map((it) =>
    `<button class="popover-item" data-action="${esc(it.action)}"${it.view ? ` data-view="${esc(it.view)}"` : ''}>${it.icon || ''}${esc(it.label)}</button>`).join('')}</div>`;
  root.classList.remove('hidden');
  const pop = root.firstElementChild;
  const r = anchor.getBoundingClientRect();
  const left = Math.min(Math.max(8, r.left), window.innerWidth - pop.offsetWidth - 8);
  let top = r.bottom + 6;
  if (top + pop.offsetHeight > window.innerHeight - 8) top = Math.max(8, r.top - pop.offsetHeight - 6);
  pop.style.left = `${left}px`;
  pop.style.top = `${top}px`;
}

function closePopover() {
  const root = document.getElementById('popover-root');
  root.classList.add('hidden');
  root.innerHTML = '';
}

function popoverOpen() {
  return !document.getElementById('popover-root').classList.contains('hidden');
}

// ---------- 简单 Markdown 渲染（先转义再转换；围栏代码带语言标签与复制） ----------

const codeSnippets = []; // 复制只取原文本

function mdInline(text) {
  let t = esc(text);
  t = t.replace(/`([^`]+)`/g, '<code>$1</code>');
  t = t.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  t = t.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
  t = t.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2">$1</a>');
  return t;
}

function codeBlockHtml(lang, raw) {
  const idx = codeSnippets.push(raw) - 1;
  return `<div class="code-block"><div class="code-head"><span class="code-lang">${esc(lang || '代码')}</span>` +
    `<button class="code-copy" data-action="copy-code" data-code-index="${idx}" aria-label="复制代码">${icon('copy', 13)} 复制</button></div>` +
    `<pre><code>${esc(raw)}</code></pre></div>`;
}

function mdToHtml(md) {
  const lines = String(md || '').replace(/\r\n/g, '\n').split('\n');
  const out = [];
  let inCode = false; const codeBuf = []; let codeLang = '';
  let listType = null; let para = []; let quote = [];
  const flushPara = () => { if (para.length) { out.push(`<p>${mdInline(para.join(' '))}</p>`); para = []; } };
  const flushQuote = () => { if (quote.length) { out.push(`<blockquote>${quote.map(mdInline).join('<br>')}</blockquote>`); quote = []; } };
  const closeList = () => { if (listType) { out.push(listType === 'ul' ? '</ul>' : '</ol>'); listType = null; } };
  const flushAll = () => { flushPara(); flushQuote(); closeList(); };
  for (const line of lines) {
    const fence = line.match(/^\s*```(\S*)\s*$/);
    if (fence) {
      if (inCode) { out.push(codeBlockHtml(codeLang, codeBuf.join('\n'))); codeBuf.length = 0; inCode = false; }
      else { flushAll(); inCode = true; codeLang = fence[1] || ''; }
      continue;
    }
    if (inCode) { codeBuf.push(line); continue; }
    const h = line.match(/^(#{1,6})\s+(.*)$/);
    if (h) { flushAll(); out.push(`<h${h[1].length}>${mdInline(h[2])}</h${h[1].length}>`); continue; }
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) { flushAll(); out.push('<hr>'); continue; }
    const q = line.match(/^>\s?(.*)$/);
    if (q) { flushPara(); closeList(); quote.push(q[1]); continue; }
    const ul = line.match(/^\s*[-*+]\s+(.*)$/);
    const ol = line.match(/^\s*\d+[.、)]\s+(.*)$/);
    if (ul || ol) {
      flushPara(); flushQuote();
      const want = ul ? 'ul' : 'ol';
      if (listType !== want) { closeList(); out.push(want === 'ul' ? '<ul>' : '<ol>'); listType = want; }
      out.push(`<li>${mdInline((ul || ol)[1])}</li>`);
      continue;
    }
    if (!line.trim()) { flushAll(); continue; }
    closeList(); flushQuote();
    para.push(line.trim());
  }
  if (inCode && codeBuf.length) out.push(codeBlockHtml(codeLang, codeBuf.join('\n')));
  flushAll();
  return out.join('\n');
}

// ---------- 记忆值摘要 ----------

function findTaskTitle(taskId) {
  const items = (state.memories && state.memories.items) || [];
  const t = items.find((i) => i.id === taskId && i.kind === 'task');
  return t ? t.value.title : `任务 #${taskId}`;
}

function valueSummary(kind, value) {
  if (!value) return '（空）';
  switch (kind) {
    case 'task': {
      let s = value.title || '（未命名）';
      s += ` · ${TASK_STATUS_ZH[value.status] || value.status || '待办'}`;
      if (value.due_on) s += ` · 截止 ${value.due_on}`;
      if (value.completed_on) s += ` · 完成于 ${value.completed_on}`;
      return s;
    }
    case 'focus':
      return value.task_id == null ? '（未设置优先事项）' : findTaskTitle(value.task_id);
    case 'decision':
      return (value.text || '') + (value.reason ? `（原因：${value.reason}）` : '');
    case 'report_preference':
      return `栏目：${(value.sections || []).join('、')}` + (value.notes ? ` · 备注：${value.notes}` : '');
    default:
      return JSON.stringify(value);
  }
}

function kindBadge(kind) { return `<span class="badge blue">${esc(KIND_ZH[kind] || kind)}</span>`; }
function runStatusBadge(status) {
  const cls = { queued: 'gray', running: 'blue', succeeded: 'green', failed: 'red' }[status] || 'gray';
  return `<span class="badge ${cls}">${esc(RUN_STATUS_ZH[status] || status)}</span>`;
}

// ---------- 数据加载 ----------

async function loadProjects() {
  const data = await api('/api/projects');
  state.projects = data.projects || [];
  if (!state.projectId && state.projects.length) state.projectId = state.projects[0].id;
  if (state.projectId && !state.projects.some((p) => p.id === state.projectId)) {
    state.projectId = state.projects.length ? state.projects[0].id : null;
  }
}

async function selectProject(pid) {
  state.projectId = pid;
  state.threadId = null; state.threads = []; state.messages = []; state.events = [];
  state.memories = null; state.runs = []; state.selectedRunId = null;
  state.runDetail = null; state.runFile = null; state.generateRequestId = null;
  state.expandedEvents.clear(); state.collapsedEvents.clear(); state.traceExpanded.clear();
  state.followBottom = true; state.chatScrollTop = null;
  closeRunStream();
  renderSidebar();
  loadRunningReports();
  if (state.view === 'chat') { await loadThreads(); renderChat(); }
  else if (state.view === 'memory') { await loadMemories(); }
  else if (state.view === 'report') { await loadRuns(); renderReport(); }
  else renderCurrentView();
}

async function loadThreads() {
  if (!state.projectId) return;
  const data = await api(`/api/projects/${state.projectId}/threads`);
  state.threads = data.threads || [];
  if (!state.threadId && state.threads.length) {
    await selectThread(state.threads[0].id);
  } else if (state.threadId && !state.threads.some((t) => t.id === state.threadId)) {
    state.threadId = null; state.messages = []; state.events = [];
  }
  renderSidebar();
}

async function selectThread(tid) {
  state.threadId = tid;
  state.followBottom = true;
  state.chatScrollTop = null;
  state.expandedEvents.clear();
  state.collapsedEvents.clear();
  await refreshThread();
}

/* 聊天回执与优先事项摘要需要任务标题：惰性缓存当前项目记忆。 */
function ensureMemoriesCache() {
  if (state.memories || !state.projectId) return;
  api(`/api/projects/${state.projectId}/memories?include_archived=false`)
    .then((data) => { state.memories = data; if (state.view === 'chat') renderChat(); })
    .catch(() => {});
}

/* 页头元信息：本项目运行中周报数（只展示可确定数值）。 */
async function loadRunningReports() {
  if (!state.projectId) { state.runningReportCount = null; return; }
  try {
    const data = await api(`/api/projects/${state.projectId}/reports`);
    state.runningReportCount = (data.runs || []).filter((r) => ['queued', 'running'].includes(r.status)).length;
    if (state.view === 'chat') renderChat();
  } catch (_) { state.runningReportCount = null; }
}

async function refreshThread() {
  if (!state.threadId) return;
  const data = await api(`/api/threads/${state.threadId}/messages`);
  state.messages = data.messages || [];
  state.events = data.events || [];
  ensureMemoriesCache();
  // 清理已终态的聊天待处理请求
  for (const [rid, p] of Array.from(pendingRequests.entries())) {
    if (p.kind !== 'chat') continue;
    const ev = state.events.find((e) => e.request_id === rid);
    if (ev && ev.status !== 'pending') pendingRequests.delete(rid);
  }
  renderChat();
}

async function createThread() {
  const t = await api(`/api/projects/${state.projectId}/threads`, { method: 'POST' });
  await loadThreads();
  state.threadId = t.id;
  state.messages = []; state.events = [];
  state.followBottom = true;
  renderChat();
  renderSidebar();
  return t;
}

async function loadMemories() {
  if (!state.projectId) { state.memories = null; renderMemory(); return; }
  state.memories = await api(`/api/projects/${state.projectId}/memories?include_archived=false`);
  renderMemory();
}

async function loadRuns() {
  if (!state.projectId) { state.runs = []; renderReport(); return; }
  const data = await api(`/api/projects/${state.projectId}/reports`);
  state.runs = data.runs || [];
  renderReport();
}

async function selectRun(runId) {
  state.selectedRunId = runId;
  state.runFile = null;
  state.runDetail = await api(`/api/runs/${runId}`);
  renderReport();
  if (['queued', 'running'].includes(state.runDetail.status)) openRunStream(runId);
  else if (state.runDetail.status === 'succeeded') await loadRunFile(runId);
}

async function loadRunFile(runId) {
  try {
    const file = await api(`/api/runs/${runId}/file`);
    if (state.selectedRunId === runId) { state.runFile = file; renderReport(); }
  } catch (err) { handleApiError(err); }
}

async function loadModelStatus() {
  state.modelStatus = await api('/api/model/status');
  renderModel();
  renderSidebar();
}

async function loadModelConfig() {
  if (!BRIDGE || !BRIDGE.getModelConfig) return;
  try {
    state.modelConfig = await BRIDGE.getModelConfig();
    renderSidebar();
    if (state.view === 'model') renderModel();
    if (state.view === 'config') renderConfig();
  } catch (_) { /* 桥接不可用时忽略 */ }
}

// ---------- 周报 SSE ----------

let runStream = null;
let runPollTimer = null;

function closeRunStream() {
  if (runStream) { runStream.close(); runStream = null; }
  if (runPollTimer) { clearTimeout(runPollTimer); runPollTimer = null; }
}

function openRunStream(runId) {
  closeRunStream();
  runStream = new EventSource(`${BASE}/api/runs/${runId}/events`);
  runStream.addEventListener('snapshot', (e) => {
    try {
      const run = JSON.parse(e.data);
      if (run.id === state.selectedRunId) { state.runDetail = run; renderReport(); }
    } catch (_) { /* 忽略坏数据 */ }
  });
  runStream.addEventListener('step', (e) => {
    try {
      const d = JSON.parse(e.data);
      if (state.runDetail && d.run_id === state.runDetail.id) {
        const step = state.runDetail.steps.find((s) => s.name === d.step);
        if (step) { step.status = d.status; step.detail = d.detail; step.at = Date.now(); }
        renderReport();
      }
    } catch (_) { /* 忽略 */ }
  });
  runStream.addEventListener('status', (e) => {
    try {
      const d = JSON.parse(e.data);
      if (state.runDetail && d.run_id === state.runDetail.id) { state.runDetail.status = d.status; renderReport(); }
    } catch (_) { /* 忽略 */ }
  });
  runStream.addEventListener('done', (e) => {
    try { finishRun(JSON.parse(e.data).run); } catch (_) { /* 忽略 */ }
  });
  runStream.onerror = () => {
    closeRunStream();
    if (state.runDetail && ['queued', 'running'].includes(state.runDetail.status)) {
      scheduleRunPoll(runId); // SSE 断开时退化为轮询
    }
  };
}

function scheduleRunPoll(runId) {
  runPollTimer = setTimeout(async () => {
    runPollTimer = null;
    if (state.selectedRunId !== runId) return;
    try {
      const run = await api(`/api/runs/${runId}`);
      if (state.selectedRunId !== runId) return;
      state.runDetail = run;
      if (['queued', 'running'].includes(run.status)) { renderReport(); scheduleRunPoll(runId); }
      else finishRun(run);
    } catch (_) { scheduleRunPoll(runId); }
  }, 2000);
}

function finishRun(run) {
  closeRunStream();
  if (!run) return;
  state.runDetail = run;
  const idx = state.runs.findIndex((r) => r.id === run.id);
  if (idx >= 0) state.runs[idx] = run; else state.runs.unshift(run);
  renderReport();
  loadRunningReports();
  if (run.status === 'succeeded') {
    toast('周报生成成功', 'success');
    loadRunFile(run.id);
  } else if (run.status === 'failed') {
    toast(`周报运行失败：${ERROR_ZH[run.error_code] || run.error_code || '未知原因'}`, 'error');
  }
}

// ---------- 聊天动作 ----------

async function sendChat(content, { replyToEventId = null, requestId = null } = {}) {
  content = String(content || '').trim();
  if (!content) { toast('请输入内容', 'error'); return; }
  if (!state.projectId) { toast('请先添加项目', 'error'); return; }
  if (state.sending) return;
  if (!state.threadId) {
    try { await createThread(); } catch (err) { handleApiError(err); return; }
  }
  const tid = state.threadId;
  const rid = requestId || crypto.randomUUID();
  pendingRequests.set(rid, { kind: 'chat', threadId: tid, content, replyToEventId });
  state.sending = true;
  state.composerDraft = '';
  state.followBottom = true;
  renderChat();
  try {
    const res = await api(`/api/threads/${tid}/messages`, {
      method: 'POST',
      body: { request_id: rid, content, reply_to_event_id: replyToEventId },
    });
    const ev = res.event || {};
    const result = res.result || {};
    if (ev.status === 'pending' || result.last_error) {
      toast(errorText(result.last_error) + '，可在消息下方重试。', 'error');
    } else {
      pendingRequests.delete(rid);
    }
    if (Array.isArray(result.applied) && result.applied.length) state.memories = null; // 写入后缓存失效
    if (state.threadId === tid) await refreshThread();
    await loadThreads().catch(() => {});
  } catch (err) {
    if (err instanceof ApiError) {
      pendingRequests.delete(rid);
      if (err.code === 'request_conflict') {
        toast('请求标识冲突，请作为新请求重新发送。', 'error');
      } else if (err.code === 'invalid_state') {
        toast('原澄清事项已处理，无需补答。', 'error');
        await refreshThread().catch(() => {});
      } else {
        handleApiError(err);
      }
    } else {
      toast('发送失败：无法连接本地后端。重试将沿用原请求。', 'error');
    }
  } finally {
    state.sending = false;
    renderChat();
  }
}

function retryChatEvent(eventId) {
  const ev = state.events.find((e) => e.id === eventId);
  if (!ev) { toast('找不到原请求事件', 'error'); return; }
  const userMsg = state.messages.find((m) => m.id === ev.source_message_id);
  const pending = pendingRequests.get(ev.request_id);
  const content = (userMsg && userMsg.content) || (pending && pending.content);
  if (!content) { toast('找不到原请求内容，无法重试', 'error'); return; }
  sendChat(content, { replyToEventId: ev.reply_to_event_id, requestId: ev.request_id });
}

function retryPendingSend(rid) {
  const p = pendingRequests.get(rid);
  if (!p || p.kind !== 'chat') { toast('原请求已不存在', 'error'); return; }
  sendChat(p.content, { replyToEventId: p.replyToEventId, requestId: rid });
}

function submitClarification(eventId, text) {
  const ev = state.events.find((e) => e.id === eventId);
  if (!ev || ev.status !== 'needs_clarification') {
    toast('该澄清事项已处理', 'error');
    refreshThread().catch(() => {});
    return;
  }
  sendChat(text, { replyToEventId: eventId }); // 补答使用新 request_id，关联原事件 ID
}

// ---------- 记忆面板动作 ----------

function findMemoryItem(itemId) {
  if (!state.memories) return null;
  return state.memories.items.find((i) => i.id === itemId)
    || (state.memories.personal_report_preference && state.memories.personal_report_preference.id === itemId
      ? state.memories.personal_report_preference : null);
}

async function openItemSource(itemId, version = null) {
  try {
    const data = await api(`/api/memories/${itemId}/versions`);
    const item = data.item;
    const ver = version != null
      ? data.versions.find((v) => v.version === version) || data.versions[0]
      : data.versions[0];
    if (!ver) { toast('没有版本记录', 'error'); return; }
    pushModal(`记忆来源 · ${KIND_ZH[item.kind] || item.kind}`, sourceHtml(item, ver));
  } catch (err) { handleApiError(err); }
}

function sourceHtml(item, ver) {
  const src = ver.source || {};
  let html = `<div class="small-text muted" style="margin-bottom:8px">
    ${kindBadge(item.kind)} <span class="badge gray">v${esc(ver.version)}</span>
    ${ver.is_current ? '<span class="badge green">当前</span>' : ''}
    ${ver.is_archived ? '<span class="badge gray">已归档</span>' : ''}
    · 生效于 ${esc(fmtTime(ver.valid_from))}</div>
    <div class="mem-summary" style="margin-bottom:10px">${esc(valueSummary(item.kind, ver.value))}</div>`;
  if (src.source === 'chat' && src.message) {
    html += `<h4 style="margin:10px 0 4px">聊天来源</h4>
      <div class="source-quote">${esc(src.message.content)}</div>
      <div class="small-text muted">消息时间：${esc(fmtTime(src.message.created_at))}
        · <button class="btn small" data-action="goto-source-message" data-message-id="${esc(src.message.id)}">跳转到对应会话</button>
      </div>`;
    if (src.reply_to_event_id) {
      const oq = src.original_question || {};
      html += `<h4 style="margin:12px 0 4px">澄清补答 · 回看原问题</h4>`;
      if (src.original_message) {
        html += `<div class="small-text muted">原消息：</div><div class="source-quote">${esc(src.original_message.content)}</div>`;
      }
      if (oq.question) {
        html += `<div class="small-text muted">原问题：</div><div class="source-quote">${esc(oq.question)}</div>`;
        if (Array.isArray(oq.options) && oq.options.length) {
          html += `<div class="small-text muted">当时选项：${oq.options.map((o) => esc(o.label)).join(' / ')}</div>`;
        }
      }
    }
  } else if (src.source === 'panel') {
    const req = src.panel_request || {};
    html += `<h4 style="margin:10px 0 4px">面板编辑</h4>
      <div class="kv"><span class="k">编辑时间</span><span class="v">${esc(fmtTime(src.created_at))}</span></div>
      <div class="kv"><span class="k">改动内容</span><span class="v">${req.archive ? '归档该记忆' : esc(valueSummary(item.kind, req.value))}</span></div>
      <div class="kv"><span class="k">基于版本</span><span class="v">v${esc(req.expected_version)}</span></div>`;
  } else {
    html += `<div class="small-text muted">来源事件 #${esc(src.event_id)}（${esc(EVENT_STATUS_ZH[src.status] || src.status || '未知')}）</div>`;
  }
  return html;
}

async function gotoSourceMessage(messageId) {
  try {
    const data = await api(`/api/messages/${messageId}`);
    const { thread, project } = data;
    closeAllModals();
    if (project.id !== state.projectId) await selectProject(project.id);
    switchView('chat');
    await selectThread(thread.id);
    state.followBottom = false;
    const el = document.getElementById(`msg-${messageId}`);
    if (el) {
      el.scrollIntoView({ block: 'center' });
      el.classList.add('flash');
      setTimeout(() => el.classList.remove('flash'), 1700);
    }
  } catch (err) { handleApiError(err); }
}

async function openHistory(itemId) {
  try {
    const data = await api(`/api/memories/${itemId}/versions`);
    const item = data.item;
    const rows = data.versions.map((v) => `
      <div class="version-item ${v.is_current ? 'current' : ''}">
        <div class="ver-head">
          <span class="badge ${v.is_current ? 'green' : 'gray'}">v${esc(v.version)}</span>
          ${v.is_current ? '<span class="badge green">当前</span>' : ''}
          ${v.is_archived ? '<span class="badge gray">已归档</span>' : ''}
          <span class="spacer" style="flex:1"></span>
          <button class="btn small" data-action="version-source" data-item-id="${esc(itemId)}" data-version="${esc(v.version)}">来源</button>
        </div>
        <div class="ver-value">${esc(valueSummary(item.kind, v.value))}</div>
        <div class="ver-meta">生效：${esc(fmtTime(v.valid_from))}${v.valid_to ? ` ～ ${esc(fmtTime(v.valid_to))}` : ' 至今'}</div>
      </div>`).join('');
    pushModal(`历史版本 · ${KIND_ZH[item.kind] || item.kind}`,
      rows || '<div class="empty-tip">暂无版本记录</div>');
  } catch (err) { handleApiError(err); }
}

function openEdit(itemId) {
  const item = findMemoryItem(itemId);
  if (!item) { toast('找不到该记忆，请刷新', 'error'); return; }
  state.editing = { item, expectedVersion: item.version, requestId: null, conflict: null };
  replaceTopModal(`编辑 · ${KIND_ZH[item.kind] || item.kind}`, editFormHtml(state.editing),
    `<button class="btn" data-action="modal-close">取消</button>
     <button class="btn primary" data-action="mem-edit-submit">保存修改</button>`);
}

function editFormHtml(ed) {
  const item = ed.item;
  const v = item.value || {};
  let conflictBanner = '';
  if (ed.conflict) {
    conflictBanner = `<div class="conflict-banner">
      <strong>这条记忆已更新</strong>（当前版本 v${esc(ed.conflict.current_version)}）。最新内容：
      <div style="margin-top:4px">${esc(valueSummary(item.kind, ed.conflict.current_value))}</div>
      <div style="margin-top:8px">
        <button class="btn small" data-action="mem-edit-reload">载入最新内容重新编辑</button>
      </div></div>`;
  }
  let fields = '';
  if (item.kind === 'task') {
    fields = `
      <label class="field"><span>任务标题</span><input type="text" id="edit-title" value="${esc(v.title || '')}"></label>
      <label class="field"><span>状态</span>
        <select id="edit-status">${Object.entries(TASK_STATUS_ZH).map(([k, zh]) =>
          `<option value="${k}" ${v.status === k ? 'selected' : ''}>${zh}</option>`).join('')}</select></label>
      <label class="field"><span>截止日期（可空）</span><input type="date" id="edit-due" value="${esc(v.due_on || '')}"></label>
      <label class="field"><span>完成日期（可空）</span><input type="date" id="edit-completed" value="${esc(v.completed_on || '')}"></label>`;
  } else if (item.kind === 'focus') {
    const tasks = ((state.memories && state.memories.items) || [])
      .filter((i) => i.kind === 'task' && ['todo', 'doing', 'blocked'].includes(i.value.status));
    const opts = ['<option value="">（清空优先事项）</option>'].concat(tasks.map((t) =>
      `<option value="${esc(t.id)}" ${v.task_id === t.id ? 'selected' : ''}>${esc(t.value.title)}（${esc(TASK_STATUS_ZH[t.value.status] || t.value.status)}）</option>`));
    fields = `
      <label class="field"><span>当前优先事项（仅本项目待办 / 进行中 / 阻塞的任务）</span>
        <select id="edit-task">${opts.join('')}</select></label>
      ${v.task_id != null && !tasks.some((t) => t.id === v.task_id)
        ? `<div class="small-text muted">原优先事项「${esc(findTaskTitle(v.task_id))}」已不在可选范围（可能已完成或归档）。</div>` : ''}`;
  } else if (item.kind === 'decision') {
    fields = `
      <label class="field"><span>决定内容</span><textarea id="edit-text">${esc(v.text || '')}</textarea></label>
      <label class="field"><span>原因（可空）</span><textarea id="edit-reason">${esc(v.reason || '')}</textarea></label>`;
  } else if (item.kind === 'report_preference') {
    fields = `
      <label class="field"><span>栏目（逗号分隔，至少一个）</span>
        <input type="text" id="edit-sections" value="${esc((v.sections || []).join(', '))}"></label>
      <label class="field"><span>备注（可空）</span><textarea id="edit-notes">${esc(v.notes || '')}</textarea></label>`;
  }
  return `${conflictBanner}<div class="form-grid">${fields}</div>
    <div class="small-text muted" style="margin-top:10px">基于版本 v${esc(ed.expectedVersion)} 提交；若期间已有更新会提示冲突并保留你的草稿。</div>`;
}

function readEditForm(kind) {
  const val = (id) => { const el = document.getElementById(id); return el ? el.value.trim() : ''; };
  if (kind === 'task') {
    const title = val('edit-title');
    if (!title) { toast('任务标题不能为空', 'error'); return null; }
    return { title, status: val('edit-status') || 'todo', due_on: val('edit-due') || null, completed_on: val('edit-completed') || null };
  }
  if (kind === 'focus') {
    const raw = val('edit-task');
    return { task_id: raw ? Number(raw) : null };
  }
  if (kind === 'decision') {
    const text = val('edit-text');
    if (!text) { toast('决定内容不能为空', 'error'); return null; }
    return { text, reason: val('edit-reason') || null };
  }
  if (kind === 'report_preference') {
    const sections = val('edit-sections').split(/[,，]/).map((s) => s.trim()).filter(Boolean);
    if (!sections.length) { toast('至少需要一个栏目', 'error'); return null; }
    return { sections, notes: val('edit-notes') || null };
  }
  return null;
}

async function submitMemoryEdit() {
  const ed = state.editing;
  if (!ed) return;
  const value = readEditForm(ed.item.kind);
  if (!value) return;
  // 冲突后重新编辑属于新输入：使用新 request_id；网络失败重试沿用原 request_id。
  if (ed.conflict) ed.requestId = null;
  const rid = ed.requestId || crypto.randomUUID();
  ed.requestId = rid;
  const payload = { request_id: rid, expected_version: ed.expectedVersion, value };
  pendingRequests.set(rid, { kind: 'patch', itemId: ed.item.id, payload });
  try {
    const res = await api(`/api/memories/${ed.item.id}`, { method: 'PATCH', body: payload });
    const result = res.result || {};
    if (result.status === 'conflict') {
      pendingRequests.delete(rid);
      ed.conflict = result.conflict || { current_version: '?', current_value: null };
      // 保留用户草稿：表单值不变，仅追加冲突提示
      replaceTopModal(`编辑 · ${KIND_ZH[ed.item.kind] || ed.item.kind}`, editFormHtml(ed),
        `<button class="btn" data-action="modal-close">取消</button>`);
      toast('这条记忆已更新，请查看最新内容后重新提交。', 'error');
      return;
    }
    pendingRequests.delete(rid);
    state.editing = null;
    popModal();
    toast(result.reply_text || '已保存修改', 'success');
    await loadMemories();
  } catch (err) {
    if (err instanceof ApiError) {
      pendingRequests.delete(rid);
      ed.requestId = null;
      if (err.code === 'request_conflict') toast('请求标识冲突，请重新提交。', 'error');
      else handleApiError(err);
    } else {
      // 网络失败：保留用户已填写的值，重试沿用同一 request_id 与同一输入。
      const edWithInput = Object.assign({}, ed, { item: Object.assign({}, ed.item, { value }) });
      replaceTopModal(`编辑 · ${KIND_ZH[ed.item.kind] || ed.item.kind}`,
        editFormHtml(edWithInput) + `<div class="error-card" style="margin-top:12px">
          <div class="err-title">提交失败</div><div class="err-detail">${esc(err.message)}</div>
          <button class="btn small" data-action="mem-edit-submit">重试（沿用原请求）</button></div>`,
        `<button class="btn" data-action="modal-close">取消</button>
         <button class="btn primary" data-action="mem-edit-submit">保存修改</button>`);
    }
  }
}

async function reloadLatestForEdit() {
  const ed = state.editing;
  if (!ed) return;
  try {
    const data = await api(`/api/memories/${ed.item.id}/versions`);
    const latest = data.versions[0];
    if (!latest) { toast('没有有效版本', 'error'); return; }
    ed.item = Object.assign({}, ed.item, { version: latest.version, value: latest.value });
    ed.expectedVersion = latest.version;
    ed.conflict = null;
    ed.requestId = null;
    replaceTopModal(`编辑 · ${KIND_ZH[ed.item.kind] || ed.item.kind}`, editFormHtml(ed),
      `<button class="btn" data-action="modal-close">取消</button>
       <button class="btn primary" data-action="mem-edit-submit">保存修改</button>`);
  } catch (err) { handleApiError(err); }
}

async function archiveMemory(itemId) {
  const item = findMemoryItem(itemId);
  if (!item) { toast('找不到该记忆，请刷新', 'error'); return; }
  if (!confirm(`确定归档这条${KIND_ZH[item.kind] || '记忆'}吗？\n${valueSummary(item.kind, item.value)}\n归档后离开当前记忆视图，可在历史中回查。`)) return;
  const rid = crypto.randomUUID();
  const payload = { request_id: rid, expected_version: item.version, archive: true };
  pendingRequests.set(rid, { kind: 'patch', itemId, payload });
  try {
    const res = await api(`/api/memories/${itemId}`, { method: 'PATCH', body: payload });
    pendingRequests.delete(rid);
    const result = res.result || {};
    if (result.status === 'conflict') {
      toast('这条记忆已更新，请刷新后重试归档。', 'error');
    } else {
      toast('已归档该记忆', 'success');
    }
    await loadMemories();
  } catch (err) {
    if (err instanceof ApiError) { pendingRequests.delete(rid); handleApiError(err); }
    else toast('归档失败：无法连接本地后端。', 'error');
  }
}

// ---------- 周报动作 ----------

async function generateReport() {
  if (!state.projectId) { toast('请先添加项目', 'error'); return; }
  const start = state.reportStart;
  const endIncl = state.reportEnd;
  if (!start || !endIncl || start > endIncl) { toast('日期范围不合法：开始日期不能晚于结束日期', 'error'); return; }
  const endExcl = addDays(endIncl, 1); // 界面含结束日，提交时结束日 +1 天（排他上界）
  if (!state.generateRequestId) state.generateRequestId = crypto.randomUUID();
  const rid = state.generateRequestId;
  const payload = { request_id: rid, start_date: start, end_date: endExcl };
  pendingRequests.set(rid, { kind: 'report', projectId: state.projectId, payload });
  state.reportBusy = true;
  renderReport();
  try {
    const run = await api(`/api/projects/${state.projectId}/reports`, { method: 'POST', body: payload });
    pendingRequests.delete(rid);
    state.generateRequestId = null;
    await loadRuns();
    await selectRun(run.id);
    toast('周报任务已提交', 'success');
  } catch (err) {
    if (err instanceof ApiError) {
      pendingRequests.delete(rid);
      state.generateRequestId = null;
      handleApiError(err);
    } else {
      toast('提交失败：无法连接本地后端。再次点击将沿用原请求重试。', 'error');
    }
  } finally {
    state.reportBusy = false;
    renderReport();
  }
}

async function retryRun(runId) {
  const run = state.runs.find((r) => r.id === runId)
    || (state.runDetail && state.runDetail.id === runId ? state.runDetail : null);
  if (!run) { toast('找不到运行记录', 'error'); return; }
  const payload = { request_id: run.request_id, start_date: run.start_date, end_date: run.end_date };
  pendingRequests.set(run.request_id, { kind: 'report', projectId: run.project_id, payload });
  try {
    const r = await api(`/api/projects/${run.project_id}/reports`, { method: 'POST', body: payload });
    pendingRequests.delete(run.request_id);
    await loadRuns();
    await selectRun(r.id);
    toast('已沿用原请求重新提交', 'success');
  } catch (err) {
    if (err instanceof ApiError) { pendingRequests.delete(run.request_id); handleApiError(err); }
    else toast('重试失败：无法连接本地后端。', 'error');
  }
}

async function openReportFile() {
  if (!state.runFile || !BRIDGE) { toast('文件不可用', 'error'); return; }
  const err = await BRIDGE.openPath(state.runFile.path);
  if (err) toast(`打开文件失败：${err}`, 'error');
}

function showReportInFolder() {
  if (!state.runFile || !BRIDGE) { toast('文件不可用', 'error'); return; }
  BRIDGE.showItemInFolder(state.runFile.path);
}

// ---------- 模型状态 / 配置页动作 ----------

async function runModelCheck() {
  state.modelChecking = true;
  state.modelCheck = null;
  renderModel();
  renderConfig();
  try {
    state.modelCheck = await api('/api/model/check', { method: 'POST' });
  } catch (err) {
    state.modelCheck = { ok: false, error: { code: 'network', message: err.message } };
  } finally {
    state.modelChecking = false;
    renderModel();
    renderConfig();
  }
}

async function saveConfig() {
  if (!BRIDGE || !BRIDGE.saveModelConfig) { toast('配置保存仅在桌面应用内可用', 'error'); return; }
  const val = (id) => { const el = document.getElementById(id); return el ? el.value.trim() : ''; };
  const base = val('cfg-base');
  const model = val('cfg-model');
  const key = val('cfg-key');
  if (!base || !model) { toast('API 地址与模型标识不能为空', 'error'); return; }
  state.configSaving = true;
  state.configSaveError = '';
  state.configDraft = { base, model };
  // 原地禁用按钮，不重建表单（保留用户输入）
  const saveBtn = document.querySelector('[data-action=save-config]');
  if (saveBtn) { saveBtn.disabled = true; saveBtn.textContent = '保存并重启中…'; }
  try {
    const res = await BRIDGE.saveModelConfig({ base_url: base, model, api_key: key });
    if (res && res.ok) {
      state.configSaveError = '';
      state.configDraft = null;
      toast('已保存，后端已重启', 'success');
      await loadModelConfig();
      await loadModelStatus().catch(() => {});
    } else {
      state.configSaveError = (res && res.error) || '保存失败';
      toast(state.configSaveError, 'error');
    }
  } catch (err) {
    state.configSaveError = err.message || '保存失败';
    toast(state.configSaveError, 'error');
  } finally {
    state.configSaving = false;
    renderConfig(); // 重建表单：key 输入框清空，仅显示脱敏；失败时保留 base/model 草稿
  }
}

// ---------- 项目添加 ----------

function openAddProject() {
  pushModal('添加项目', `
    <div class="form-grid">
      <label class="field"><span>项目名称</span><input type="text" id="proj-name" placeholder="例如：我的网站项目"></label>
      <label class="field"><span>本地目录</span>
        <div style="display:flex;gap:8px">
          <input type="text" id="proj-path" style="flex:1" placeholder="选择或输入项目目录">
          <button class="btn" data-action="choose-dir">选择目录…</button>
        </div></label>
    </div>`,
    `<button class="btn" data-action="modal-close">取消</button>
     <button class="btn primary" data-action="submit-project">添加项目</button>`);
  setTimeout(() => { const el = document.getElementById('proj-name'); if (el) el.focus(); }, 30);
}

async function chooseDirectory() {
  if (!BRIDGE) { toast('目录选择仅在桌面应用内可用', 'error'); return; }
  const dir = await BRIDGE.chooseDirectory();
  if (dir) { const el = document.getElementById('proj-path'); if (el) el.value = dir; }
}

async function submitProject() {
  const name = (document.getElementById('proj-name') || {}).value || '';
  const rootPath = (document.getElementById('proj-path') || {}).value || '';
  if (!name.trim()) { toast('请输入项目名称', 'error'); return; }
  if (!rootPath.trim()) { toast('请选择项目目录', 'error'); return; }
  try {
    const project = await api('/api/projects', { method: 'POST', body: { name: name.trim(), root_path: rootPath.trim() } });
    closeAllModals();
    await loadProjects();
    await selectProject(project.id);
    if (!state.threadId) await createThread(); // 创建后切入该项目会话（无会话则新建）
    switchView('chat');
    toast(`已添加项目「${project.name}」`, 'success');
  } catch (err) {
    if (err instanceof ApiError && err.code === 'project_exists') {
      const existing = err.payload.project;
      if (existing && confirm(`该目录已添加为项目「${existing.name}」。是否打开已有项目？`)) {
        closeAllModals();
        await loadProjects();
        await selectProject(existing.id);
        switchView('chat');
      }
    } else {
      handleApiError(err);
    }
  }
}

// ---------- 视图切换与壳层 ----------

function switchView(view) {
  state.view = view;
  document.querySelectorAll('[data-nav-view]').forEach((b) =>
    b.classList.toggle('active', b.dataset.navView === view));
  ['chat', 'memory', 'report', 'model', 'config'].forEach((v) => {
    document.getElementById(`view-${v}`).classList.toggle('hidden', v !== view);
  });
  renderCurrentView();
  if (view === 'memory' && state.projectId) loadMemories().catch(handleApiError);
  if (view === 'report' && state.projectId) loadRuns().catch(handleApiError);
  if (view === 'model') { loadModelStatus().catch(handleApiError); loadModelConfig(); }
  if (view === 'config') loadModelConfig();
}

function renderCurrentView() {
  renderSidebar();
  if (state.view === 'chat') renderChat();
  else if (state.view === 'memory') renderMemory();
  else if (state.view === 'report') renderReport();
  else if (state.view === 'config') renderConfig();
  else renderModel();
}

function applyResponsive() {
  const w = window.innerWidth;
  document.body.classList.toggle('narrow', w < 860);
  if (w < 860) {
    document.body.classList.remove('sidebar-collapsed');
    document.body.classList.toggle('sidebar-open', state.sidebarOpen);
  } else {
    document.body.classList.remove('sidebar-open');
    document.body.classList.toggle('sidebar-collapsed', !state.sidebarOpen);
  }
  applyCompact();
}

function applyCompact() {
  const main = document.getElementById('main');
  const page = document.getElementById('chat-page');
  if (main && page) page.classList.toggle('compact', main.clientWidth < 826);
}

// ---------- 侧栏：品牌 / 新会话 / 导航 / 工作区树 / 底部状态 ----------

function renderSidebar() {
  const root = document.getElementById('sidebar');
  const q = state.wsSearch.trim().toLowerCase();
  const projects = q
    ? state.projects.filter((p) => p.name.toLowerCase().includes(q))
    : state.projects;
  const tree = projects.map((p) => {
    const expanded = p.id === state.projectId;
    let sessions = '';
    if (expanded) {
      const threads = q
        ? state.threads.filter((t) => (t.preview || '').toLowerCase().includes(q) || p.name.toLowerCase().includes(q))
        : state.threads;
      sessions = `<div class="tree-sessions">${threads.map((t) => `
        <div class="tree-session ${t.id === state.threadId ? 'active' : ''}" data-action="select-thread" data-id="${esc(t.id)}" role="button" tabindex="0" title="${esc(t.preview || `会话 #${t.id}`)}">
          <span class="t">${esc(t.preview || `会话 #${t.id}`)}</span>
          <span class="tree-time">${esc(fmtRelative(t.last_message_at || t.created_at))}</span>
        </div>`).join('') || '<div class="tree-empty">暂无会话</div>'}</div>`;
    }
    return `<div class="tree-project">
      <button class="tree-project-row ${expanded ? 'expanded' : ''}" data-action="select-project-tree" data-id="${esc(p.id)}" aria-expanded="${expanded}">
        ${icon('folder', 15)}<span class="p-name">${esc(p.name)}</span><span class="chev">${icon('chev', 12)}</span>
      </button>${sessions}</div>`;
  }).join('');
  const configured = (state.modelConfig && state.modelConfig.configured) || (state.modelStatus && state.modelStatus.configured);
  root.innerHTML = `
    <div class="brand"><img src="${MASCOT}" alt=""><span class="brand-name">安妮 ANNIE</span></div>
    <button class="new-thread-btn" data-action="new-thread" ${state.projectId ? '' : 'disabled'}>${icon('plus', 15)} 新会话</button>
    <nav class="side-nav" aria-label="功能导航">
      <button class="side-nav-item ${state.view === 'memory' ? 'active' : ''}" data-action="nav" data-view="memory" data-nav-view="memory">${icon('db', 15)} 项目记忆</button>
      <button class="side-nav-item ${state.view === 'report' ? 'active' : ''}" data-action="nav" data-view="report" data-nav-view="report">${icon('doc', 15)} 周报任务</button>
    </nav>
    <div class="ws-head"><span class="ws-title">工作区</span>
      <button class="ws-icon-btn ${state.wsSearchOpen ? 'active' : ''}" data-action="ws-search-toggle" aria-label="搜索项目与会话" title="搜索">${icon('search', 14)}</button>
      <button class="ws-icon-btn" data-action="add-project" aria-label="添加项目" title="添加项目">${icon('addproj', 15)}</button>
    </div>
    ${state.wsSearchOpen ? `<div class="ws-search"><input type="text" id="ws-search-input" placeholder="搜索项目名或会话预览" value="${esc(state.wsSearch)}"></div>` : ''}
    <div class="ws-tree">${tree || '<div class="tree-empty">尚未添加项目<br>点击右上图标添加</div>'}</div>
    <div class="ws-foot">
      <div class="backend-line"><span class="dot ${state.backendAlive && !state.backendRestarting ? '' : 'bad'}"></span>${state.backendRestarting ? '本地后端重启中' : state.backendAlive ? '本地后端在线' : '本地后端离线'}</div>
      <button class="model-entry ${state.view === 'model' || state.view === 'config' ? 'active' : ''}" data-action="nav" data-view="model" data-nav-view="model">
        ${icon('target', 14)} 模型状态<span class="m-state">${configured ? '已配置›' : '未配置›'}</span>
      </button>
    </div>`;
  const si = document.getElementById('ws-search-input');
  if (si && state.wsSearchOpen && document.activeElement !== si && state.wsSearchFocus) {
    si.focus();
    si.setSelectionRange(si.value.length, si.value.length);
  }
}

// ---------- 会话页 ----------

function sessionTitle() {
  if (!state.threadId) return currentProject() ? '开始新会话' : '欢迎使用安妮 ANNIE';
  const t = state.threads.find((x) => x.id === state.threadId);
  return t && t.preview ? t.preview : `会话 #${state.threadId}`;
}

function clarifyCount() {
  return state.events.filter((e) => e.status === 'needs_clarification').length;
}

function focusPendingClarification() {
  return state.events.some((e) => e.status === 'needs_clarification'
    && e.result && e.result.clarification && e.result.clarification.kind === 'focus_target');
}

function focusSummaryHtml() {
  const mem = state.memories;
  const focus = mem && mem.items.find((i) => i.kind === 'focus');
  const value = focus && focus.value.task_id != null ? findTaskTitle(focus.value.task_id) : '暂无优先事项';
  const pending = focusPendingClarification();
  return `<div class="focus-summary">
    <span class="focus-star">${icon('star', 18)}</span>
    <div class="focus-main">
      <div class="focus-label">当前优先事项</div>
      <div class="focus-value">${esc(value)}${pending ? '<span class="badge amber">待确认</span>' : ''}</div>
    </div>
    <button class="link-btn focus-link" data-action="nav" data-view="memory">查看项目记忆›</button>
  </div>`;
}

function renderChat() {
  const root = document.getElementById('view-chat');
  const p = currentProject();
  const box = document.getElementById('messages');
  const prevScroll = box ? box.scrollTop : state.chatScrollTop;
  const follow = state.followBottom;
  const title = sessionTitle();
  const sendEnabled = !!p && !state.sending && !!state.composerDraft.trim();
  if (!state.projects.length) {
    root.innerHTML = `
      <div class="welcome">
        <div class="wordmark-box"><img src="${WORDMARK}" alt="安妮 ANNIE"></div>
        <p>安妮 ANNIE 接续你的项目进度：记录任务与决定、澄清歧义、按本地笔记与 Git 记录生成周报。先添加一个本地项目目录开始。</p>
        <button class="btn-primary-big" data-action="add-project">添加项目</button>
      </div>`;
    return;
  }
  root.innerHTML = `
    <div class="chat-page" id="chat-page">
      <div class="chat-head">
        <div class="chat-path"><span>工作区</span><span class="sep">/</span><span>${esc(p ? p.name : '未选择项目')}</span></div>
        <div class="chat-title-row">
          <h1 class="chat-title" title="${esc(title)}">${esc(title)}</h1>
          <button class="details-btn ${state.detailsOpen ? 'active' : ''}" data-action="toggle-details" id="details-toggle" aria-label="项目详情" title="项目详情">项目详情›</button>
        </div>
        <div class="chat-tabs-row" role="tablist">
          <button class="tab ${state.chatTab === 'chat' ? 'active' : ''}" data-action="chat-tab" data-tab="chat" role="tab" aria-selected="${state.chatTab === 'chat'}">对话</button>
          <button class="tab ${state.chatTab === 'trace' ? 'active' : ''}" data-action="chat-tab" data-tab="trace" role="tab" aria-selected="${state.chatTab === 'trace'}">轨迹${state.events.length ? `<span class="tab-count">${state.events.length}</span>` : ''}</button>
        </div>
      </div>
      ${state.chatTab === 'chat' ? `
      <div class="chat-body">
        <div class="messages" id="messages"><div class="msg-col">${focusSummaryHtml()}${renderMessages()}</div></div>
        <div class="composer-zone">
          <div class="composer">
            <textarea id="composer-input" class="composer-input" rows="2"
              placeholder="${p ? '记录进度，或问问项目的下一步…' : '请先添加项目'}"
              ${p ? '' : 'disabled'}>${esc(state.composerDraft)}</textarea>
            <div class="composer-bar">
              <button class="plus-btn" data-action="plus-menu" data-popover aria-label="工具菜单" title="工具菜单">＋</button>
              <span class="kbd-hint">Enter 发送 · Shift+Enter 换行</span>
              <button class="send-btn" data-action="send-message" aria-label="发送" ${sendEnabled ? '' : 'disabled'}>发送 ${icon('send', 14)}</button>
            </div>
          </div>
        </div>
      </div>` : `
      <div class="trace-list" id="trace-list"><div class="trace-col">${renderTrace()}</div></div>`}
      <button class="new-msg-jump ${follow || state.chatTab !== 'chat' ? 'hidden' : ''}" id="new-msg-jump" data-action="jump-bottom">查看新消息 ↓</button>
      <div class="details-drawer ${state.detailsOpen ? 'open' : ''}" id="details-drawer" aria-label="项目详情" aria-hidden="${!state.detailsOpen}">
        <div class="drawer-head">项目详情<span style="flex:1"></span>
          <button class="icon-btn" data-action="toggle-details" aria-label="关闭详情">${icon('x')}</button></div>
        <div class="drawer-body">${drawerHtml()}</div>
      </div>
    </div>`;
  // 滚动位置：跟随底部则贴底；上翻阅读则保留位置
  const nb = document.getElementById('messages');
  if (nb) {
    if (follow) nb.scrollTop = nb.scrollHeight;
    else if (prevScroll != null) nb.scrollTop = Math.min(prevScroll, nb.scrollHeight);
    const jump = document.getElementById('new-msg-jump');
    if (jump) jump.classList.toggle('hidden', follow);
  }
  const tl = document.getElementById('trace-list');
  if (tl && state.traceScrollTop != null) tl.scrollTop = state.traceScrollTop;
  const ta = document.getElementById('composer-input');
  if (ta) {
    autosizeComposer(ta);
    if (state.composerFocused && !ta.disabled) {
      ta.focus();
      ta.setSelectionRange(ta.value.length, ta.value.length);
    }
  }
  applyCompact();
}

function autosizeComposer(ta) {
  ta.style.height = 'auto';
  const h = Math.min(ta.scrollHeight, 200);
  ta.style.height = `${Math.max(h, 44)}px`;
  ta.style.overflowY = ta.scrollHeight > 200 ? 'auto' : 'hidden';
}

function updateComposerControls() {
  const btn = document.querySelector('.send-btn');
  if (btn) btn.disabled = !(currentProject() && !state.sending && state.composerDraft.trim());
}

function renderMessages() {
  if (!state.threadId) {
    return '<div class="empty-tip">选择或新建一个会话开始对话。<br>项目记忆会在会话之间延续。</div>';
  }
  const evByMsg = new Map();
  const orphans = [];
  for (const ev of state.events) {
    const amid = ev.result && ev.result.assistant_message_id;
    if (amid) evByMsg.set(amid, ev); else orphans.push(ev);
  }
  let html = '';
  if (!state.messages.length) html += '<div class="empty-tip">新会话已就绪。试试「这个项目现在做到哪了」。</div>';
  for (const m of state.messages) {
    if (m.role === 'user') {
      html += `
        <div class="msg user" id="msg-${esc(m.id)}">
          <div class="user-surface">${esc(m.content)}</div>
          <div class="msg-role-time"><span>${esc(fmtClock(m.created_at))}</span></div>
        </div>`;
    } else {
      const ev = evByMsg.get(m.id);
      html += `
        <div class="msg assistant" id="msg-${esc(m.id)}">
          <div class="annie-head"><img src="${MASCOT}" alt=""><span class="a-name">安妮</span><span class="a-time">${esc(fmtClock(m.created_at))}</span></div>
          <div class="md-body">${mdToHtml(m.content)}</div>
          <div class="msg-actions">
            <button class="msg-action-btn" data-action="copy-message" data-message-id="${esc(m.id)}" aria-label="复制回复" title="复制">${icon('copy', 14)}</button>
            ${ev ? `<button class="link-btn" data-action="msg-source" data-event-id="${esc(ev.id)}">来源</button>` : ''}
          </div>
        </div>`;
      if (ev) html += eventRowHtml(ev);
    }
  }
  for (const ev of orphans) html += eventRowHtml(ev);
  // 网络失败、尚未落库的发送请求
  for (const [rid, p] of pendingRequests) {
    if (p.kind === 'chat' && p.threadId === state.threadId && !state.events.some((e) => e.request_id === rid)) {
      html += `<div class="panel-row failed expanded">
        <div class="panel-head"><span class="status-icon err">!</span>
          <span class="panel-summary">发送失败：${esc(p.content)}</span></div>
        <div class="panel-body"><button class="btn small" data-action="retry-pending-send" data-request-id="${esc(rid)}" ${state.sending ? 'disabled' : ''}>重试（沿用原请求）</button></div>
      </div>`;
    }
  }
  if (state.sending) html += '<div class="typing">安妮正在处理…</div>';
  return html;
}

function eventSummary(ev) {
  const result = ev.result || {};
  switch (ev.status) {
    case 'applied': {
      const first = (result.applied || [])[0];
      return first ? valueSummary(first.kind, first.value) : `已写入 ${(result.applied || []).length} 项记忆更新`;
    }
    case 'noop': return '本次没有记忆变更';
    case 'needs_clarification': return (result.clarification && result.clarification.question) || '需要进一步确认';
    case 'resolved': return `已解决${result.clarification && result.clarification.question ? `：${result.clarification.question}` : ''}`;
    case 'pending': return result.last_error ? errorText(result.last_error) : '这次请求尚未完成';
    case 'conflict': return '这条记忆已更新';
    default: return EVENT_STATUS_ZH[ev.status] || ev.status;
  }
}

function eventIconInfo(ev) {
  switch (ev.status) {
    case 'applied': case 'resolved': return { cls: 'ok', glyph: '✓' };
    case 'needs_clarification': return { cls: 'warn', glyph: '?' };
    case 'conflict': return { cls: 'warn', glyph: '⚠' };
    case 'pending': return { cls: 'err', glyph: '!' };
    default: return { cls: 'mute', glyph: '–' };
  }
}

function eventExpanded(ev) {
  if (state.collapsedEvents.has(ev.id)) return false;
  return state.expandedEvents.has(ev.id) || DEFAULT_EXPAND.has(ev.status);
}

function eventRowHtml(ev) {
  const expanded = eventExpanded(ev);
  const info = eventIconInfo(ev);
  const result = ev.result || {};
  const firstApplied = (result.applied || [])[0];
  const rowCls = ev.status === 'needs_clarification' ? 'clarify'
    : ev.status === 'pending' ? 'failed' : ev.status === 'conflict' ? 'conflict' : '';
  return `<div class="panel-row ${rowCls} ${expanded ? 'expanded' : ''}" id="event-${esc(ev.id)}">
    <div class="panel-head">
      <button class="panel-toggle" data-action="toggle-event" data-event-id="${esc(ev.id)}" aria-expanded="${expanded}">
        <span class="status-icon ${info.cls}">${info.glyph}</span>
        ${ev.status === 'needs_clarification' ? '<span class="badge amber">需要确认</span>' : ''}
        <span class="panel-summary">${esc(eventSummary(ev))}</span>
        <span class="panel-time">${esc(fmtClock(ev.handled_at || ev.created_at))}</span>
        <span class="panel-chevron">${icon('chevdown', 14)}</span>
      </button>
      ${firstApplied ? `<button class="link-btn" data-action="open-item-source" data-item-id="${esc(firstApplied.item_id)}" data-version="${esc(firstApplied.version)}">查看来源›</button>` : ''}
    </div>
    ${expanded ? `<div class="panel-body">${eventBodyHtml(ev)}</div>` : ''}
  </div>`;
}

function eventBodyHtml(ev) {
  const result = ev.result || {};
  let html = '';
  if (Array.isArray(result.applied) && result.applied.length) {
    html += result.applied.map((a) => `
      <div class="receipt-item">${kindBadge(a.kind)}
        <span>${esc(valueSummary(a.kind, a.value))}</span>
        <span class="badge gray">v${esc(a.version)}</span>
        ${a.auto_cleared ? '<span class="badge amber">自动清空</span>' : ''}
        <button class="link-btn" data-action="open-item-source" data-item-id="${esc(a.item_id)}" data-version="${esc(a.version)}">查看来源›</button>
      </div>`).join('');
  }
  if (ev.status === 'needs_clarification' && result.clarification) {
    const c = result.clarification;
    html += `<div class="clarify-q">${esc(c.question)}</div>
      <div class="clarify-options">${(c.options || []).map((o) =>
        `<button class="option-btn" data-action="clarify-option" data-event-id="${esc(ev.id)}" data-label="${esc(o.label)}" ${state.sending ? 'disabled' : ''}>${esc(o.label)}</button>`).join('')}</div>
      <div class="clarify-input-row">
        <input type="text" id="clarify-input-${esc(ev.id)}" placeholder="也可以直接输入回答…" aria-label="补答输入">
        <button class="btn small primary" data-action="clarify-submit" data-event-id="${esc(ev.id)}" ${state.sending ? 'disabled' : ''}>提交补答</button>
      </div>`;
  } else if (ev.status === 'resolved') {
    html += `<div class="resolved-note">✓ 已解决${result.resolved_by_event_id ? '（已补答）' : ''}</div>`;
  } else if (ev.status === 'pending') {
    const err = result.last_error;
    html += `<div class="error-note">${esc(err ? (err.message || errorText(err)) : '可重试原请求。')}${err && err.code ? `（${esc(err.code)}）` : ''}</div>
      <button class="btn small" data-action="retry-chat" data-event-id="${esc(ev.id)}" ${state.sending ? 'disabled' : ''}>重试（沿用原请求）</button>`;
  } else if (ev.status === 'conflict') {
    const c = result.conflict || {};
    html += `<div class="conflict-note"><strong>这条记忆已更新</strong>（当前 v${esc(c.current_version)}）：${esc(valueSummary(c.kind, c.current_value))}</div>
      <button class="btn small" data-action="nav" data-view="memory">去记忆面板查看</button>`;
  } else if (ev.status === 'noop') {
    html += '<div class="small-text muted">本次没有记忆变更。</div>';
  }
  if (ev.source_message_id) {
    html += `<div style="margin-top:8px"><button class="link-btn" data-action="goto-source-message" data-message-id="${esc(ev.source_message_id)}">查看来源消息</button></div>`;
  }
  return html || '<div class="small-text muted">无明细。</div>';
}

/* 事件详情弹窗（静态，避免与页面输入框 id 冲突） */
function eventDetailStaticHtml(ev) {
  const result = ev.result || {};
  let html = `<div class="small-text muted" style="margin-bottom:8px">
    <span class="badge blue">${esc(EVENT_STATUS_ZH[ev.status] || ev.status)}</span>
    · ${esc(fmtTime(ev.created_at))}</div>`;
  if (Array.isArray(result.applied) && result.applied.length) {
    html += result.applied.map((a) => `
      <div class="receipt-item">${kindBadge(a.kind)}<span>${esc(valueSummary(a.kind, a.value))}</span>
        <span class="badge gray">v${esc(a.version)}</span>
        <button class="link-btn" data-action="open-item-source" data-item-id="${esc(a.item_id)}" data-version="${esc(a.version)}">查看来源›</button>
      </div>`).join('');
  }
  if (result.clarification && result.clarification.question) {
    html += `<div class="clarify-q" style="margin-top:8px">${esc(result.clarification.question)}</div>`;
    if (ev.status === 'needs_clarification') {
      html += `<button class="btn small" data-action="locate-event" data-event-id="${esc(ev.id)}">到对话中回答</button>`;
    }
  }
  if (result.last_error) {
    html += `<div class="error-note" style="margin-top:8px">${esc(result.last_error.message || errorText(result.last_error))}</div>`;
  }
  if (result.conflict) {
    html += `<div class="conflict-note" style="margin-top:8px">这条记忆已更新（v${esc(result.conflict.current_version)}）：${esc(valueSummary(result.conflict.kind, result.conflict.current_value))}</div>`;
  }
  if (ev.source_message_id) {
    html += `<div style="margin-top:10px"><button class="btn small" data-action="goto-source-message" data-message-id="${esc(ev.source_message_id)}">跳转到来源消息</button></div>`;
  }
  return html;
}

// ---------- 轨迹标签 ----------

function renderTrace() {
  if (!state.events.length) return '<div class="empty-tip">本会话暂无记忆事件。<br>发送消息后，写入、澄清与重试会在这里按时间记录。</div>';
  return state.events.map((ev) => {
    const expanded = state.traceExpanded.has(ev.id);
    const info = eventIconInfo(ev);
    return `<div class="trace-item">
      <button class="trace-head" data-action="toggle-trace" data-event-id="${esc(ev.id)}" aria-expanded="${expanded}">
        <span class="status-icon ${info.cls}">${info.glyph}</span>
        <span class="badge ${ev.status === 'applied' || ev.status === 'resolved' ? 'green' : ev.status === 'pending' ? 'red' : ev.status === 'needs_clarification' || ev.status === 'conflict' ? 'amber' : 'gray'}">${esc(EVENT_STATUS_ZH[ev.status] || ev.status)}</span>
        <span class="t-sum">${esc(eventSummary(ev))}</span>
        <span class="t-time">${esc(fmtTime(ev.created_at))}</span>
        <span class="panel-chevron">${icon('chevdown', 14)}</span>
      </button>
      ${expanded ? `<div class="trace-body">${eventBodyHtml(ev)}</div>` : ''}
    </div>`;
  }).join('');
}

// ---------- 详情抽屉：项目上下文 ----------

function drawerHtml() {
  const p = currentProject();
  if (!p) return '<div class="empty-tip">尚未选择项目。</div>';
  ensureMemoriesCache();
  const mem = state.memories;
  const focus = mem && mem.items.find((i) => i.kind === 'focus');
  const recent = mem ? [...mem.items].sort((a, b) => b.valid_from - a.valid_from).slice(0, 5) : [];
  const clarify = state.events.filter((e) => e.status === 'needs_clarification');
  return `
    <div class="drawer-section"><h4>当前优先事项</h4>
      <div class="drawer-item">${focus ? esc(valueSummary('focus', focus.value)) : '（暂无记录）'}
        ${focusPendingClarification() ? '<span class="badge amber" style="margin-left:6px">待确认</span>' : ''}
        <div style="margin-top:6px"><button class="link-btn" data-action="nav" data-view="memory">打开项目记忆</button></div>
      </div>
    </div>
    <div class="drawer-section"><h4>近期记忆变更</h4>
      ${recent.length ? recent.map((it) => `
        <div class="drawer-item">${kindBadge(it.kind)} ${esc(valueSummary(it.kind, it.value))}
          <div class="muted" style="margin-top:4px">${esc(fmtTime(it.valid_from))}
            <button class="link-btn" data-action="open-item-source" data-item-id="${esc(it.id)}" data-version="${esc(it.version)}">来源</button></div>
        </div>`).join('') : '<div class="drawer-item muted">暂无记忆变更。</div>'}
    </div>
    <div class="drawer-section"><h4>未解澄清（${clarify.length}）</h4>
      ${clarify.length ? clarify.map((ev) => `
        <div class="drawer-item">${esc((ev.result && ev.result.clarification && ev.result.clarification.question) || '需要进一步确认')}
          <div style="margin-top:6px"><button class="link-btn" data-action="locate-event" data-event-id="${esc(ev.id)}">定位到对话</button></div>
        </div>`).join('') : '<div class="drawer-item muted">没有待澄清事项。</div>'}
    </div>`;
}

function locateEvent(eventId) {
  state.chatTab = 'chat';
  state.expandedEvents.add(eventId);
  state.collapsedEvents.delete(eventId);
  state.followBottom = false;
  closeAllModals();
  renderChat();
  const el = document.getElementById(`event-${eventId}`);
  if (el) {
    el.scrollIntoView({ block: 'center' });
    el.classList.add('flash');
    setTimeout(() => el.classList.remove('flash'), 1700);
  }
}

// ---------- 记忆面板 ----------

function renderMemory() {
  const root = document.getElementById('view-memory');
  const p = currentProject();
  if (!p) { root.innerHTML = '<div class="empty-tip">请先在左侧工作区添加项目。</div>'; return; }
  if (!state.memories) { root.innerHTML = '<div class="empty-tip">正在加载记忆…</div>'; return; }
  const { items, personal_report_preference: personal, effective_report_preference: effective } = state.memories;
  const prefScope = effective ? (effective.project_id == null ? '个人默认' : '项目设置') : '默认栏目';
  const prefSummary = effective ? valueSummary('report_preference', effective.value) : '已完成、阻塞、下一步（系统默认）';
  const personalHtml = personal
    ? `<div class="mem-summary">${esc(valueSummary('report_preference', personal.value))}</div>
       <div class="mem-meta">v${esc(personal.version)} · 更新于 ${esc(fmtTime(personal.valid_from))}</div>
       <div style="margin-top:8px;display:flex;gap:6px">
         <button class="btn small" data-action="mem-edit" data-item-id="${esc(personal.id)}">编辑</button>
         <button class="btn small" data-action="mem-history" data-item-id="${esc(personal.id)}">历史</button>
         <button class="btn small" data-action="mem-source" data-item-id="${esc(personal.id)}">来源</button>
       </div>`
    : '<div class="small-text muted">暂无个人默认偏好。在聊天中说「所有项目的周报以后按……写」即可创建。</div>';
  const rows = items.map((it) => `
    <div class="card mem-item">
      <div class="mem-main">
        <div class="mem-title">${kindBadge(it.kind)}
          ${it.kind === 'focus' && it.value.task_id == null ? '<span class="badge gray">未设置</span>' : ''}
          <span class="badge gray">v${esc(it.version)}</span></div>
        <div class="mem-summary">${esc(valueSummary(it.kind, it.value))}</div>
        <div class="mem-meta">更新于 ${esc(fmtTime(it.valid_from))} · 来源：${it.source && it.source.source === 'chat' ? '聊天' : '面板编辑'}</div>
      </div>
      <div class="mem-actions">
        <button class="btn small" data-action="mem-source" data-item-id="${esc(it.id)}">查看来源</button>
        <button class="btn small" data-action="mem-history" data-item-id="${esc(it.id)}">历史</button>
        <button class="btn small" data-action="mem-edit" data-item-id="${esc(it.id)}">编辑</button>
        <button class="btn small danger" data-action="mem-archive" data-item-id="${esc(it.id)}">归档</button>
      </div>
    </div>`).join('');
  root.innerHTML = `
    <div class="page-head"><h2>项目记忆</h2><span class="muted">当前项目：${esc(p.name)}</span>
      <span class="spacer"></span><button class="btn small" data-action="mem-refresh">刷新</button></div>
    <div class="page-scroll"><div class="page-col">
      <div class="pref-row">
        <div class="card pref-card">
          <h3>生效中的周报偏好 <span class="badge blue">${esc(prefScope)}</span></h3>
          <div class="mem-summary">${esc(prefSummary)}</div>
        </div>
        <div class="card pref-card">
          <h3>个人周报偏好（默认值）</h3>
          ${personalHtml}
        </div>
      </div>
      <div class="mem-list">${rows || '<div class="empty-tip">暂无有效记忆。在聊天中告诉助手任务、决定或周报偏好即可自动记录。</div>'}</div>
    </div></div>`;
}

// ---------- 周报 ----------

function renderReport() {
  if (state.view !== 'report') return;
  const root = document.getElementById('view-report');
  const p = currentProject();
  if (!p) { root.innerHTML = '<div class="empty-tip">请先在左侧工作区添加项目。</div>'; return; }
  const runItems = state.runs.map((r) => `
    <div class="run-item ${r.id === state.selectedRunId ? 'active' : ''}" data-action="report-select-run" data-id="${esc(r.id)}">
      <div class="run-line"><span>#${esc(r.id)}</span>${runStatusBadge(r.status)}
        <span class="small-text muted">${esc(r.start_date)} ~ ${esc(addDays(r.end_date, -1))}</span></div>
      <div class="run-time">${esc(fmtTime(r.created_at))}</div>
    </div>`).join('');
  root.innerHTML = `
    <div class="page-head"><h2>周报任务</h2><span class="muted">当前项目：${esc(p.name)}</span>
      <span class="spacer"></span><button class="btn small" data-action="report-refresh">刷新</button></div>
    <div class="page-scroll">
      <div class="card report-controls">
        <label class="field"><span>开始日期</span><input type="date" id="report-start" data-change="report-start" value="${esc(state.reportStart)}"></label>
        <label class="field"><span>结束日期（含当日）</span><input type="date" id="report-end" data-change="report-end" value="${esc(state.reportEnd)}"></label>
        <button class="btn primary" data-action="report-generate" ${state.reportBusy ? 'disabled' : ''}>${state.reportBusy ? '提交中…' : '生成周报'}</button>
        <span class="small-text muted">默认本地时区本周一至周日；提交时结束日按排他上界 +1 天。</span>
      </div>
      <div class="report-body">
        <div class="card run-list"><h3>运行记录</h3>${runItems || '<div class="empty-tip small-text">暂无运行记录</div>'}</div>
        <div class="card run-detail">${renderRunDetail()}</div>
      </div>
    </div>`;
}

function renderRunDetail() {
  const run = state.runDetail;
  if (!run) return '<div class="empty-tip">选择左侧运行查看进度，或点击「生成周报」。</div>';
  const steps = (run.steps || []).map((s) => `
    <div class="step">
      <span class="dot ${esc(s.status)}"></span>
      <span class="step-label">${esc(s.label)}</span>
      <span class="badge ${{ pending: 'gray', running: 'blue', succeeded: 'green', failed: 'red' }[s.status] || 'gray'}">${esc(STEP_STATUS_ZH[s.status] || s.status)}</span>
      <span class="step-detail">${esc(s.detail || '')}${s.at ? ` · ${esc(fmtTime(s.at))}` : ''}</span>
    </div>`).join('');
  let html = `<h3>运行 #${esc(run.id)} ${runStatusBadge(run.status)}
    <span class="small-text muted">${esc(run.start_date)} ~ ${esc(addDays(run.end_date, -1))}</span></h3>
    <div class="steps">${steps}</div>`;
  if (run.status === 'failed') {
    const advice = ADVICE[run.error_code];
    html += `<div class="error-card">
      <div class="err-title">${esc(ERROR_ZH[run.error_code] || run.error_code || '运行失败')}</div>
      ${advice ? `<div class="err-detail">${esc(advice.action)}</div>` : ''}
      <button class="btn small" data-action="report-retry" data-run-id="${esc(run.id)}">重试（沿用原请求）</button>
    </div>`;
  }
  if (run.status === 'succeeded' && state.runFile) {
    html += `<div class="report-actions">
      <button class="btn primary" data-action="report-open-file">打开文件</button>
      <button class="btn" data-action="report-show-folder">在文件夹中显示</button>
      <span class="small-text muted" style="align-self:center">${esc(state.runFile.path)}</span>
    </div>
    <div class="md-preview">${mdToHtml(state.runFile.markdown)}</div>`;
  } else if (run.status === 'succeeded') {
    html += '<div class="small-text muted">正在加载报告内容…</div>';
  }
  if (Array.isArray(run.source_refs) && run.source_refs.length) {
    html += `<div class="refs-title">证据来源（${run.source_refs.length}）</div>` + run.source_refs.map((r) => `
      <div class="ref-item">
        <div class="ref-head">
          <span class="badge blue">${esc(REF_TYPE_ZH[r.type] || r.type)}</span>
          <code>${esc(r.ref)}</code>
          <span class="small-text muted">${esc(r.date || '日期未知')}</span>
        </div>
        ${r.excerpt ? `<div class="ref-excerpt">${esc(r.excerpt)}</div>` : ''}
      </div>`).join('');
  }
  return html;
}

// ---------- 模型状态 ----------

function modelCheckHtml() {
  const check = state.modelCheck;
  if (!check) return '';
  return check.ok
    ? `<div class="card advice-card ok"><h3>✓ 连接正常</h3>
        <p>延迟：${esc(check.latency_ms != null ? check.latency_ms + ' ms' : '未知')}</p>
        ${check.reply ? `<p>模型回复：${esc(check.reply)}</p>` : ''}</div>`
    : `<div class="card advice-card err"><h3>✗ 连接失败</h3>
        <p>${esc(ERROR_ZH[check.error && check.error.code] || (check.error && check.error.message) || '未知错误')}</p>
        ${check.error && check.error.message ? `<p class="muted">${esc(check.error.message)}${check.error.code ? `（${esc(check.error.code)}）` : ''}</p>` : ''}</div>`;
}

function modelAdviceHtml() {
  const st = state.modelStatus;
  const check = state.modelCheck;
  let advice = null;
  if (st && !st.configured) advice = ADVICE.config_missing;
  else if (check && !check.ok && check.error) advice = ADVICE[check.error.code] || null;
  else if (check && check.ok) advice = { title: '模型服务可用', action: '可以正常进行聊天记忆提取与周报生成。', level: 'ok' };
  return advice
    ? `<div class="card advice-card ${esc(advice.level)}"><h3>${esc(advice.title)}</h3><p>${esc(advice.action)}</p></div>`
    : '';
}

function renderModel() {
  const root = document.getElementById('view-model');
  const st = state.modelStatus;
  const cfg = state.modelConfig;
  const dark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
  const configured = (cfg && cfg.configured) || (st && st.configured);
  const check = state.modelCheck;
  const recentText = check
    ? (check.ok ? `最近检查：连接正常（${check.latency_ms != null ? check.latency_ms + ' ms' : '延迟未知'}）` : `最近检查：连接失败（${ERROR_ZH[check.error && check.error.code] || (check.error && check.error.code) || '未知'}）`)
    : '最近检查：尚未检查';
  root.innerHTML = `
    <div class="page-head"><h2>模型状态</h2><span class="spacer"></span>
      <button class="btn small" data-action="nav" data-view="config">配置服务›</button></div>
    <div class="page-scroll"><div class="page-col model-grid">
      <div class="card">
        <h3 style="margin:0 0 6px;font-size:14px">当前模式</h3>
        <p class="small-text muted" style="margin:4px 0;line-height:1.7">跟随系统（Windows 应用模式）。当前为${dark ? '深色' : '浅色'}主题；切换系统主题时仅改变样式，草稿、选中、滚动与打开的详情保持不变。</p>
        <div class="kv"><span class="k">本地后端</span><span class="v">${state.backendRestarting
          ? '<span class="badge amber">重启中</span>' : state.backendAlive
            ? '<span class="badge green">在线</span>' : '<span class="badge red">离线</span>'}</span></div>
      </div>
      <div class="card">
        <h3 style="margin:0 0 6px;font-size:14px">服务模型配置</h3>
        <div class="kv"><span class="k">配置状态</span><span class="v">${configured
          ? '<span class="badge green">已配置</span>' : '<span class="badge red">未配置</span>'}</span></div>
        <div class="kv"><span class="k">API 地址</span><span class="v">${esc((cfg && cfg.base_url) || '（未设置）')}</span></div>
        <div class="kv"><span class="k">模型标识</span><span class="v">${esc((cfg && cfg.model) || (st && st.model) || '（未设置）')}</span></div>
        <div class="kv"><span class="k">API Key</span><span class="v">${cfg && cfg.keyMasked ? `<code>${esc(cfg.keyMasked)}</code>` : '（未设置）'}</span></div>
        <div class="kv"><span class="k">缺失环境变量</span><span class="v">${st && st.missing && st.missing.length
          ? st.missing.map((m) => `<code>${esc(m)}</code>`).join(' ') : '无'}</span></div>
        <p class="small-text muted" style="margin:6px 0">${esc(recentText)}</p>
        <div class="config-actions">
          <button class="btn primary" data-action="model-check" ${state.modelChecking ? 'disabled' : ''}>${state.modelChecking ? '检查中…' : '检查连接'}</button>
          <button class="btn" data-action="nav" data-view="config">配置服务</button>
          <button class="btn" data-action="model-refresh">刷新状态</button>
        </div>
      </div>
      ${modelCheckHtml()}
      ${modelAdviceHtml()}
      <div class="card">
        <h3 style="margin:0 0 6px;font-size:14px">说明</h3>
        <p class="small-text muted" style="line-height:1.8;margin:4px 0">
          模型访问由本地后端读取启动配置（G:\\Continuum\\.env 或进程环境变量）。API Key 只由本地后端读取，
          界面仅显示脱敏值，不会进入日志、提示词或报告。<br>
          模型不可用时，仍可以管理本机已保存的项目和记忆、浏览来源、打开已有周报；
          待处理的聊天操作和失败的周报任务会保留可识别的状态，并可沿用原请求重试。
        </p>
      </div>
    </div></div>`;
}

// ---------- 配置页（view config） ----------

function renderConfig() {
  if (state.view !== 'config') return;
  const root = document.getElementById('view-config');
  const cfg = state.modelConfig || {};
  const draft = state.configDraft || {};
  root.innerHTML = `
    <div class="page-head"><h2>服务模型配置</h2><span class="muted">安妮 ANNIE</span>
      <span class="spacer"></span><button class="btn small" data-action="nav" data-view="model">返回模型状态›</button></div>
    <div class="page-scroll"><div class="page-col model-grid">
      <div class="card">
        <div class="config-form">
          <label class="field"><span>API 地址（PERSONAL_AGENT_BASE_URL）</span>
            <input type="text" id="cfg-base" value="${esc(draft.base || cfg.base_url || '')}" placeholder="https://你的服务地址/v1"></label>
          <label class="field"><span>API Key（PERSONAL_AGENT_API_KEY，留空保留当前密钥）</span>
            <input type="password" id="cfg-key" autocomplete="off" placeholder="${cfg.keyMasked ? `当前：${esc(cfg.keyMasked)}` : '尚未设置'}"></label>
          <label class="field"><span>模型标识（PERSONAL_AGENT_MODEL）</span>
            <input type="text" id="cfg-model" value="${esc(draft.model || cfg.model || '')}" placeholder="模型标识"></label>
        </div>
        <div class="config-actions">
          <button class="btn primary" data-action="save-config" ${state.configSaving ? 'disabled' : ''}>${state.configSaving ? '保存并重启中…' : '保存并重启后端'}</button>
          <button class="btn" data-action="model-check" ${state.modelChecking ? 'disabled' : ''}>${state.modelChecking ? '检查中…' : '检查连接'}</button>
        </div>
        <p class="small-text muted" style="margin:10px 0 0;line-height:1.7">
          保存后主进程合并写入 G:\\Continuum\\.env（保留无关行与注释），自动重启后端并轮询健康；
          成功后清空密钥输入框，仅显示脱敏值（前3+****+末4）。密钥不写日志、不进入提示词或报告。</p>
        ${state.configSaveError ? `<div class="error-card" style="margin-top:12px">
          <div class="err-title">保存失败</div><div class="err-detail">${esc(state.configSaveError)}</div>
          <button class="btn small" data-action="save-config">重试</button></div>` : ''}
      </div>
      ${modelCheckHtml()}
      ${modelAdviceHtml()}
    </div></div>`;
}

// ---------- 事件委托 ----------

const POPOVER_ACTIONS = new Set(['chat-overflow', 'plus-menu', 'popup-menu']);

const actions = {
  'nav': (el) => { switchView(el.dataset.view); if (document.body.classList.contains('narrow')) { state.sidebarOpen = false; applyResponsive(); } },
  'modal-close': () => closeAllModals(),
  'modal-back': () => popModal(),
  'add-project': () => openAddProject(),
  'choose-dir': () => chooseDirectory(),
  'submit-project': () => submitProject(),
  'toggle-sidebar': () => { state.sidebarOpen = !state.sidebarOpen; applyResponsive(); },
  'popup-menu': (el) => {
    if (BRIDGE && BRIDGE.popupMenu) BRIDGE.popupMenu(el.dataset.menu);
    else toast('菜单仅在桌面应用内可用', 'error');
  },
  'chat-overflow': (el) => showPopover(el, [
    { label: '刷新会话', action: 'refresh-thread', icon: icon('refresh', 14) },
    { label: '打开项目记忆', action: 'nav', view: 'memory', icon: icon('db', 14) },
    { label: '生成周报', action: 'nav', view: 'report', icon: icon('doc', 14) },
    { label: '模型状态', action: 'nav', view: 'model', icon: icon('target', 14) },
  ]),
  'plus-menu': (el) => showPopover(el, [
    { label: '打开项目记忆', action: 'nav', view: 'memory', icon: icon('db', 14) },
    { label: '生成周报', action: 'nav', view: 'report', icon: icon('doc', 14) },
    { label: '添加项目', action: 'add-project', icon: icon('addproj', 14) },
  ]),
  'refresh-thread': async () => {
    try { await refreshThread(); await loadThreads(); loadRunningReports(); toast('会话已刷新', 'success'); }
    catch (err) { handleApiError(err); }
  },
  'toggle-details': () => {
    state.detailsOpen = !state.detailsOpen;
    renderChat();
    if (!state.detailsOpen) {
      const btn = document.getElementById('details-toggle');
      if (btn) btn.focus();
    }
  },
  'chat-tab': (el) => {
    const tab = el.dataset.tab;
    if (tab === state.chatTab) return;
    const box = document.getElementById('messages');
    if (box) state.chatScrollTop = box.scrollTop;
    const tl = document.getElementById('trace-list');
    if (tl) state.traceScrollTop = tl.scrollTop;
    state.chatTab = tab;
    renderChat();
  },
  'toggle-event': (el) => {
    const id = Number(el.dataset.eventId);
    const ev = state.events.find((e) => e.id === id);
    if (!ev) return;
    if (eventExpanded(ev)) {
      state.collapsedEvents.add(id);
      state.expandedEvents.delete(id);
    } else {
      state.expandedEvents.add(id);
      state.collapsedEvents.delete(id);
    }
    renderChat();
  },
  'toggle-trace': (el) => {
    const id = Number(el.dataset.eventId);
    if (state.traceExpanded.has(id)) state.traceExpanded.delete(id);
    else state.traceExpanded.add(id);
    renderChat();
  },
  'jump-bottom': () => {
    state.followBottom = true;
    const box = document.getElementById('messages');
    if (box) box.scrollTop = box.scrollHeight;
    const jump = document.getElementById('new-msg-jump');
    if (jump) jump.classList.add('hidden');
  },
  'copy-code': async (el) => {
    const text = codeSnippets[Number(el.dataset.codeIndex)] || '';
    toast(await copyText(text) ? '已复制代码' : '复制失败', 'success');
  },
  'copy-message': async (el) => {
    const m = state.messages.find((x) => x.id === Number(el.dataset.messageId));
    if (!m) return;
    toast(await copyText(m.content) ? '已复制回复' : '复制失败', 'success');
  },
  'msg-source': (el) => {
    const ev = state.events.find((e) => e.id === Number(el.dataset.eventId));
    if (ev) pushModal('事件详情与来源', eventDetailStaticHtml(ev));
  },
  'locate-event': (el) => locateEvent(Number(el.dataset.eventId)),
  'ws-search-toggle': () => {
    state.wsSearchOpen = !state.wsSearchOpen;
    state.wsSearchFocus = state.wsSearchOpen;
    if (!state.wsSearchOpen) state.wsSearch = '';
    renderSidebar();
  },
  'select-project-tree': async (el) => {
    const pid = Number(el.dataset.id);
    if (state.view !== 'chat') switchView('chat');
    if (pid !== state.projectId) {
      try { await selectProject(pid); } catch (err) { handleApiError(err); }
    }
    if (document.body.classList.contains('narrow')) { state.sidebarOpen = false; applyResponsive(); }
  },
  'new-thread': async () => {
    try { await createThread(); toast('已新建会话', 'success'); }
    catch (err) { handleApiError(err); }
  },
  'select-thread': async (el) => {
    try {
      if (state.view !== 'chat') switchView('chat');
      await selectThread(Number(el.dataset.id));
      if (document.body.classList.contains('narrow')) { state.sidebarOpen = false; applyResponsive(); }
    } catch (err) { handleApiError(err); }
  },
  'send-message': () => {
    const input = document.getElementById('composer-input');
    const content = input ? input.value : state.composerDraft;
    sendChat(content);
  },
  'retry-chat': (el) => retryChatEvent(Number(el.dataset.eventId)),
  'retry-pending-send': (el) => retryPendingSend(el.dataset.requestId),
  'clarify-option': (el) => submitClarification(Number(el.dataset.eventId), el.dataset.label),
  'clarify-submit': (el) => {
    const id = Number(el.dataset.eventId);
    const input = document.getElementById(`clarify-input-${id}`);
    const text = input ? input.value.trim() : '';
    if (!text) { toast('请输入补答内容', 'error'); return; }
    submitClarification(id, text);
  },
  'open-item-source': (el) => openItemSource(Number(el.dataset.itemId), Number(el.dataset.version)),
  'mem-source': (el) => {
    const item = findMemoryItem(Number(el.dataset.itemId));
    if (item) pushModal(`记忆来源 · ${KIND_ZH[item.kind] || item.kind}`, sourceHtml(item, item));
    else openItemSource(Number(el.dataset.itemId));
  },
  'version-source': (el) => openItemSource(Number(el.dataset.itemId), Number(el.dataset.version)),
  'mem-history': (el) => openHistory(Number(el.dataset.itemId)),
  'mem-edit': (el) => openEdit(Number(el.dataset.itemId)),
  'mem-edit-submit': () => submitMemoryEdit(),
  'mem-edit-reload': () => reloadLatestForEdit(),
  'mem-archive': (el) => archiveMemory(Number(el.dataset.itemId)),
  'mem-refresh': () => loadMemories().catch(handleApiError),
  'goto-source-message': (el) => gotoSourceMessage(Number(el.dataset.messageId)),
  'report-generate': () => generateReport(),
  'report-select-run': (el) => selectRun(Number(el.dataset.id)).catch(handleApiError),
  'report-retry': (el) => retryRun(Number(el.dataset.runId)),
  'report-open-file': () => openReportFile(),
  'report-show-folder': () => showReportInFolder(),
  'report-refresh': () => loadRuns().catch(handleApiError),
  'model-check': () => runModelCheck(),
  'model-refresh': () => loadModelStatus().catch(handleApiError),
  'save-config': () => saveConfig(),
};

document.addEventListener('click', (e) => {
  if (popoverOpen() && !e.target.closest('.popover') && !e.target.closest('[data-popover]')) closePopover();
  const el = e.target.closest('[data-action]');
  if (!el || el.disabled) return;
  const fn = actions[el.dataset.action];
  if (fn) {
    e.preventDefault();
    if (!POPOVER_ACTIONS.has(el.dataset.action)) closePopover();
    fn(el);
  }
});

document.getElementById('modal-root').addEventListener('click', (e) => {
  if (e.target.id === 'modal-root') closeAllModals();
});

document.addEventListener('change', (e) => {
  const el = e.target;
  const kind = el.dataset && el.dataset.change;
  if (kind === 'report-start') {
    state.reportStart = el.value; state.generateRequestId = null;
  } else if (kind === 'report-end') {
    state.reportEnd = el.value; state.generateRequestId = null;
  }
});

document.addEventListener('input', (e) => {
  if (e.target.id === 'composer-input') {
    state.composerDraft = e.target.value;
    autosizeComposer(e.target);
    updateComposerControls();
  } else if (e.target.id === 'ws-search-input') {
    state.wsSearch = e.target.value;
    state.wsSearchFocus = true;
    renderSidebar();
  }
});

document.addEventListener('focusin', (e) => {
  if (e.target.id === 'composer-input') state.composerFocused = true;
});
document.addEventListener('focusout', (e) => {
  if (e.target.id === 'composer-input') state.composerFocused = false;
});

document.addEventListener('keydown', (e) => {
  if (e.target.id === 'composer-input' && e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
    e.preventDefault();
    if (!state.sending) sendChat(e.target.value);
    return;
  }
  if ((e.target.classList && e.target.classList.contains('tree-session')) && (e.key === 'Enter' || e.key === ' ')) {
    e.preventDefault();
    actions['select-thread'](e.target);
    return;
  }
  if (e.key === 'Escape') {
    if (popoverOpen()) { closePopover(); return; }
    if (state.detailsOpen) {
      state.detailsOpen = false;
      renderChat();
      const btn = document.getElementById('details-toggle');
      if (btn) btn.focus();
      return;
    }
    if (modalStack.length) closeAllModals();
  }
});

// 消息区滚动：上翻保留阅读位置，回底部恢复跟随
document.addEventListener('scroll', (e) => {
  if (e.target.id === 'messages') {
    const box = e.target;
    const follow = box.scrollTop + box.clientHeight >= box.scrollHeight - 48;
    state.followBottom = follow;
    const jump = document.getElementById('new-msg-jump');
    if (jump) jump.classList.toggle('hidden', follow);
  } else if (e.target.id === 'trace-list') {
    state.traceScrollTop = e.target.scrollTop;
  }
}, true);

let resizeTimer = null;
window.addEventListener('resize', () => {
  if (resizeTimer) clearTimeout(resizeTimer);
  resizeTimer = setTimeout(applyResponsive, 100);
});

// 系统主题变化：仅 CSS 变量切换；模型页「当前模式」文字同步（不重渲染会话）
if (window.matchMedia) {
  const mq = window.matchMedia('(prefers-color-scheme: dark)');
  const onTheme = () => { if (state.view === 'model') renderModel(); };
  if (mq.addEventListener) mq.addEventListener('change', onTheme);
  else if (mq.addListener) mq.addListener(onTheme);
}

// ---------- 后端事件 ----------

function setBanner(text, kind) {
  const banner = document.getElementById('backend-banner');
  if (!text) { banner.classList.add('hidden'); banner.textContent = ''; return; }
  banner.textContent = text;
  banner.classList.toggle('info', kind === 'info');
  banner.classList.remove('hidden');
}

if (BRIDGE && BRIDGE.onBackendEvent) {
  BRIDGE.onBackendEvent((payload) => {
    if (!payload) return;
    if (payload.type === 'restarting') {
      state.backendRestarting = true;
      setBanner('后端重启中，请稍候…（保存配置后自动重启）', 'info');
      renderSidebar();
    } else if (payload.type === 'restarted') {
      state.backendRestarting = false;
      state.backendAlive = true;
      setBanner('');
      renderSidebar();
      if (state.view === 'chat') renderChat();
      toast('后端已重启并就绪', 'success');
    } else if (payload.type === 'restart-failed') {
      state.backendRestarting = false;
      state.backendAlive = false;
      setBanner(`后端重启失败：${payload.error || '未知原因'}。可在配置页重试保存。`);
      renderSidebar();
    } else if (payload.type === 'exit') {
      state.backendAlive = false;
      setBanner(`本地后端进程已意外退出${payload.code != null ? `（代码 ${payload.code}）` : ''}。聊天与周报功能暂不可用，请重启应用；已保存的项目与记忆不受影响。`);
      renderSidebar();
      if (state.view === 'chat') renderChat();
      toast('本地后端已退出，请重启应用。', 'error');
    }
  });
}

// ---------- 初始化 ----------

/* dev-only：CONTINUUM_INITIAL_VIEW=chat|memory|reports|model|config（主进程经 URL query 传入） */
const INITIAL_VIEW_MAP = { chat: 'chat', memory: 'memory', reports: 'report', report: 'report', model: 'model', config: 'config' };
const requestedInitialView = INITIAL_VIEW_MAP[
  new URLSearchParams(window.location.search).get('continuumView') || 'chat'] || 'chat';

async function init() {
  applyResponsive();
  try {
    await loadProjects();
    if (state.projectId) await loadThreads();
  } catch (err) {
    toast('初始化失败：' + (err.message || '无法连接本地后端'), 'error');
  }
  loadModelStatus().catch(() => {});
  loadModelConfig();
  loadRunningReports();
  renderCurrentView();
  if (requestedInitialView !== 'chat') switchView(requestedInitialView);
}

init();