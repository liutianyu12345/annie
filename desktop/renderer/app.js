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
const DIMENSION_ZH = { preference: '偏好', habit: '习惯', goal: '目标', fact: '事实', experience: '经历' };
const ROLE_ZH = { reply: '回复', judge: '提取', report_evidence: '取证', report_draft: '草稿' };
const CALL_ROLE_ZH = { reply: '回复', judge: '提取', report_evidence: '取证', report_draft: '草稿', check: '检查' };
const TASK_STATUS_ZH = { todo: '待办', doing: '进行中', blocked: '阻塞', done: '已完成', cancelled: '已取消' };
const RUN_STATUS_ZH = { queued: '排队中', running: '运行中', succeeded: '已成功', failed: '失败' };
const STEP_STATUS_ZH = { pending: '等待中', running: '进行中', succeeded: '已完成', failed: '失败' };
const EVENT_STATUS_ZH = {
  pending: '待处理', applied: '已写入', noop: '无变更',
  needs_clarification: '待澄清', resolved: '已解决', conflict: '版本冲突',
  replying: '回复中', extracting: '提取中', reply_failed: '回复失败', extraction_failed: '提取失败',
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
    chat: '<path d="M3 2.5h10a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1H7l-4.5 2v-10a1 1 0 0 1 .5-1Z"/><path d="M5.5 6h5M5.5 8.5h3"/>',
    chart: '<path d="M2 2v12h12M5 10V7M9 10V3M13 10V5"/>',
    plan: '<rect x="2" y="3" width="12" height="11" rx="2"/><path d="M5 2v2m6-2v2M2 6h12M5 10l2 2 4-4"/>',
    edit: '<path d="m3 10 8-8 3 3-8 8-4 1zM9 4l3 3"/>',
    settings: '<path d="M2 5h3m3 0h6m-12 6h6m3 0h3"/><circle cx="6.5" cy="5" r="1.5"/><circle cx="9.5" cy="11" r="1.5"/>',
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

async function api(pathname, { method = 'GET', body, signal } = {}) {
  let res;
  try {
    res = await fetch(BASE + pathname, {
      method, signal,
      headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (networkErr) {
    if (signal?.aborted) throw networkErr;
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
  skipTurnMemory: false,
  memories: null,
  runs: [],
  selectedRunId: null,
  runDetail: null,
  runFile: null,
  runError: '',
  runFileError: '',
  reportStart: defaultWeek()[0],
  reportEnd: defaultWeek()[1],
  reportPreview: null,
  modelStatus: null,
  modelCheck: null,
  modelCheckTarget: null,
  modelConfigRevision: 0,
  modelChecking: false,
  modelConfig: null, // {base_url, model, keyMasked, configured}（脱敏）
  configSaving: false,
  configSaveError: '',
  configDraft: null, // 保存失败时保留用户填写的 base/model（key 不清空回显）
  // ---- V2：轮次/审核/画像/providers/计量/设置 ----
  turns: [],
  threadStats: null,
  providers: null, // 公开列表（仅掩码，绝不存明文/密文）
  providersError: '',
  activeModel: null, // {provider_id, model_id}
  roles: {},
  templates: {},
  settings: { review_mode: 'auto', extraction_mode: 'async' },
  reviewItems: [],
  reviewPending: 0,
  profileClaims: [],
  reviewScope: 'project',
  reviewTarget: null,
  reviewError: '',
  contextMonitor: null, // {injected, not_recalled}
  usage: { day: [], model: [], calls: [], prices: {}, loaded: false, showCalls: false, from: '', to: '' },
  providerForm: null, // 编辑中的 provider 表单（api_key 瞬态）
  onboarding: null, // 首启引导表单
  onboardingDismissed: false,
  editing: null, // {item, expectedVersion, requestId, conflict}
  backendAlive: true,
  backendRestarting: false,
  // 壳层与交互状态
  sidebarOpen: window.innerWidth >= 860,
  chatTab: 'chat',
  chatScrollTop: null,
  traceScrollTop: null,
  followBottom: true,
  expandedEvents: new Set(),
  collapsedEvents: new Set(),
  traceExpanded: new Set(),
  detailsOpen: false,
  focusMode: false,
  // ---- 修复文档：会话树/线程模型/流式/草稿/设置 ----
  expandedProjectId: null,
  threadModelPref: null, // 新建会话前暂存的模型选择 {provider_id,model_id}|null
  modelCatalog: [],
  activeTurn: null, // {turn_id, attempt_id}
  streaming: null, // {turn_id, attempt_id, text, seq}
  drafts: {}, // threadId|new -> {text, version}
  prefs: { theme: 'system', fontScale: 1, sendKey: 'enter', followNew: true,
           restoreLast: true, showUsage: true, projectReminders: false },
  settingsLoaded: false,
  learning: null,
  threadMenuOpen: null,
  memFilter: 'project',
  memQuery: '',
  memoriesArchived: null,
  memAdd: { scope: 'project', kind: 'task', dimension: 'preference' },
  memViewByProject: {},
  taskFilter: 'all',
  taskLoadError: '',
  reportFocusRef: null,
  memView: 'tasks',
  memScope: 'project',
  graph: null,
  graphLoading: false,
  graphError: '',
  graphFocus: null,
  graphView: { x: 0, y: 0, k: 1 },
  graphKind: '',
  graphStatus: 'active',
  graphQuery: '',
  catalog: [],
  thinking: {},
};

/* 待处理请求保留原输入，供重试或与后端记录对账。 */
const pendingRequests = new Map();
let threadSelection = { id: null };

const DEFAULT_EXPAND = new Set(['needs_clarification', 'reply_failed', 'extraction_failed', 'conflict']);

function currentProject() {
  return state.projects.find((p) => p.id === state.projectId) || null;
}

// ---------- 弹窗（支持栈式返回） ----------

const modalStack = [];
let modalReturnFocus;

function pushModal(title, bodyHtml, footHtml = '') {
  if (!modalStack.length) modalReturnFocus = document.activeElement;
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
  if (!modalStack.length) {
    root.classList.add('hidden');
    root.innerHTML = '';
    modalReturnFocus?.focus({preventScroll:true});
    modalReturnFocus = null;
    return;
  }
  const top = modalStack[modalStack.length - 1];
  root.classList.remove('hidden');
  root.innerHTML = `
    <div class="modal-card" role="dialog" aria-modal="true" aria-label="${esc(top.title)}">
      <div class="modal-head">
        ${modalStack.length > 1 ? '<button class="btn small" data-action="modal-back">返回</button>' : ''}
        <div class="modal-title">${esc(top.title)}</div>
        <button class="modal-x" data-action="modal-close" title="关闭" aria-label="关闭弹窗">×</button>
      </div>
      <div class="modal-body">${top.bodyHtml}</div>
      ${top.footHtml ? `<div class="modal-foot">${top.footHtml}</div>` : ''}
    </div>`;
  root.querySelector('.modal-x')?.focus({preventScroll:true});
}

// ---------- 弹出菜单（溢出 / ＋） ----------

function showPopover(anchor, items) {
  const root = document.getElementById('popover-root');
  root.innerHTML = `<div class="popover" role="menu">${items.map((it) =>
    `<button class="popover-item" data-action="${esc(it.action)}"${it.view ? ` data-view="${esc(it.view)}"` : ''}${Object.entries(it.data || {}).map(([k, v]) => ` data-${esc(k)}="${esc(v)}"`).join('')}>${it.icon || ''}${esc(it.label)}</button>`).join('')}</div>`;
  root.classList.remove('hidden');
  const pop = root.firstElementChild;
  const r = anchor.getBoundingClientRect();
  popoverTrigger = anchor;
  pop.querySelector('button')?.focus({preventScroll:true});
  const left = Math.min(Math.max(8, r.left), window.innerWidth - pop.offsetWidth - 8);
  let top = r.bottom + 6;
  if (top + pop.offsetHeight > window.innerHeight - 8) top = Math.max(8, r.top - pop.offsetHeight - 6);
  pop.style.left = `${left}px`;
  pop.style.top = `${top}px`;
}

let popoverTrigger;
function closePopover() {
  const root = document.getElementById('popover-root');
  root.classList.add('hidden');
  root.innerHTML = '';
}

function popoverOpen() {
  return !document.getElementById('popover-root').classList.contains('hidden');
}

// ---------- 简单 Markdown 渲染（先转义再转换；围栏代码带语言标签与复制） ----------


function mdInline(text) {
  let t = esc(text);
  t = t.replace(/`([^`]+)`/g, '<code>$1</code>');
  t = t.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  t = t.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
  t = t.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2">$1</a>');
  return t;
}

function codeBlockHtml(lang, raw) {
  return `<div class="code-block"><div class="code-head"><span class="code-lang">${esc(lang || '代码')}</span>` +
    `<button class="code-copy" data-action="copy-code" aria-label="复制代码">${icon('copy', 13)} 复制</button></div>` +
    `<details open><summary>代码内容</summary><pre><code>${esc(raw)}</code></pre></details></div>`;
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
  let last = null;
  try { last = Number(localStorage.getItem('annie.lastProject') || 0); } catch (_) { last = 0; }
  if (!state.projectId && state.projects.length) {
    state.projectId = last && state.projects.some((p) => p.id === last)
      ? last : state.projects[0].id;
  }
  if (state.projectId && !state.projects.some((p) => p.id === state.projectId)) {
    state.projectId = state.projects.length ? state.projects[0].id : null;
  }
  state.expandedProjectId = state.expandedProjectId || state.projectId;
}

let projectSelection = 0;

async function selectProject(pid, threadId) {
  if (state.projectId !== pid) {
    projectSelection++;
    closeAllModals();
    state.reviewItems = [];
    state.reviewPending = 0;
    state.reviewTarget = null;
    state.reviewError = '';
    state.reviewScope = 'project';
    state.taskFilter = 'all';
    state.taskLoadError = '';
    state.reportPreview = null;
    state.memScope = 'project';
    state.memView = rememberedMemoryView(pid);
    state.graphQuery = '';
    state.graphKind = '';
    state.graphStatus = 'active';
    clearTimeout(graphSearchTimer);
  }
  state.projectId = pid;
  state.expandedProjectId = pid;
  try { localStorage.setItem('annie.lastProject', String(pid)); } catch (_) { /* 忽略 */ }
  state.threads = [];
  invalidateMemories();
  state.memoriesArchived = null; state.profileClaims = []; state.learning = null;
  graphRequest++;
  state.graph = null; state.graphFocus = null; state.graphLoading = false;
  state.graphError = ''; state.graphView = { x: 0, y: 0, k: 1 };
  state.runs = [];
  clearRunSelection();
  activateThread(null);
  await loadThreads({ target: threadId });
  if (pid === state.projectId) switchView(state.view);
}

function rememberedThread(pid) {
  try {
    const saved = localStorage.getItem(`annie.lastThread.${pid}`) ?? localStorage.getItem('annie.lastThread');
    return Number(saved) || null;
  } catch (_) { return null; }
}

async function loadThreads({ target, restore = true } = {}) {
  const pid = state.projectId;
  const selection = threadSelection;
  if (!pid) return;
  const request = api(`/api/projects/${pid}/threads`);
  selection.threadListRequest = request;
  const data = await request;
  if (selection !== threadSelection || selection.threadListRequest !== request || pid !== state.projectId) return;
  state.threads = data.threads || [];
  if (!state.threadId && restore && state.threads.length) {
    const desired = target || rememberedThread(pid);
    const match = state.threads.find(t => t.id === desired);
    await selectThread((match || state.threads[0]).id);
  } else if (state.threadId && !state.threads.some(t => t.id === state.threadId)) {
    activateThread(null);
  }
  renderSidebar();
}

async function selectThread(tid) {
  if (tid !== threadSelection.id) activateThread(tid);
  await refreshThread();
}

function activateThread(tid) {
  state.focusMode = false;
  state.detailsOpen = state.prefs.panelPinned && !document.body.classList.contains('narrow');
  closeThreadStream();
  state.skipTurnMemory = false;
  state.chatTab = 'chat';
  const selection = { id: tid };
  threadSelection = selection;
  state.threadId = tid;
  state.messages = [];
  state.events = [];
  state.turns = [];
  state.threadStats = null;
  state.chatScrollTop = null;
  if (tid) {
    try {
      const saved = localStorage.getItem(`annie.readPosition.${tid}`);
      if (saved !== null && Number.isFinite(Number(saved))) state.chatScrollTop = Number(saved);
    } catch (_) { /* 存储不可用 */ }
  }
  state.followBottom = state.chatScrollTop === null;
  state.traceScrollTop = null;
  state.expandedEvents.clear();
  state.collapsedEvents.clear();
  state.traceExpanded.clear();
  state.contextMonitor = null;
  state.streaming = null;
  state.activeTurn = null;
  state.expandedProjectId = state.projectId;
  if (tid) {
    try { localStorage.setItem(`annie.lastThread.${state.projectId}`, String(tid)); } catch (_) { /* 存储不可用 */ }
  }
  loadDraft();
  if (tid) openThreadStream(selection);
  renderSidebar();
  if (state.view === 'chat') renderChat();
}

/* 聊天回执与优先事项摘要需要任务标题：惰性缓存当前项目记忆。 */
let memoriesRequest = null;
function invalidateMemories({ keepCurrent = false } = {}) {
  memoriesRequest = null;
  if (!keepCurrent) state.memories = null;
}

function fetchMemories() {
  const pid = state.projectId;
  if (memoriesRequest?.pid === pid) return memoriesRequest.promise;
  const request = { pid };
  memoriesRequest = request;
  request.promise = api(`/api/projects/${pid}/memories?include_archived=false`)
    .then(data => {
      if (state.projectId !== pid || memoriesRequest !== request) return;
      state.memories = data;
      state.taskLoadError = '';
      updateProjectReminder();
      state.memoriesArchived = null;
      if (state.view === 'chat') renderChat();
      if (state.view === 'memory') renderMemory();
    }).catch(err => {
      if (state.projectId === pid && memoriesRequest === request) {
        if (!state.memories) state.taskLoadError = errorText(err);
        if (state.view === 'memory') renderMemory();
        if (state.view === 'chat' && state.detailsOpen) {
          const body = document.querySelector('#details-drawer .drawer-body');
          if (body) body.innerHTML = drawerHtml();
        }
      }
      throw err;
    }).finally(() => { if (memoriesRequest === request) memoriesRequest = null; });
  return request.promise;
}

function ensureMemoriesCache() {
  if (!state.memories && !state.taskLoadError && state.projectId && !memoriesRequest) fetchMemories().catch(() => {});
}

function refreshThread(selection = threadSelection) {
  if (!selection.id || selection !== threadSelection) return Promise.resolve(null);
  if (selection.refresh) {
    selection.refresh.queued = true;
    return selection.refresh.promise;
  }
  const refresh = { queued: false };
  selection.refresh = refresh;
  refresh.promise = (async () => {
    do {
      refresh.queued = false;
      let data;
      try {
        data = await api(`/api/threads/${selection.id}/messages`);
        if (data?.thread?.id !== selection.id) throw new Error('无法读取会话状态');
      } catch (err) {
        if (selection !== threadSelection) return null;
        if (refresh.queued) continue;
        throw err;
      }
      if (selection !== threadSelection) return null;
      // 读取期间收到新状态通知时，再拉取一次再更新界面。
      if (refresh.queued) continue;
      state.messages = data.messages || [];
      state.events = data.events || [];
      state.turns = data.turns || [];
      // SSE 断线或晚到时以持久化状态收敛：没有运行中的轮次就结束临时气泡
      if (!state.turns.some(t => t.status === 'judging' && !t.reply_message_id
          && (!state.activeTurn || t.id === state.activeTurn.turn_id))) {
        state.streaming = null;
        state.activeTurn = null;
      }
      for (const item of threadEventDetails()) reconcilePendingSend(item, selection.id);
      ensureMemoriesCache();
      state.threadStats = data.stats || null;
      if (state.view === 'chat') renderChat();
      return data;
    } while (refresh.queued);
  })().finally(() => { selection.refresh = null; });
  return refresh.promise;
}

function threadUsageLabel() {
  return state.threadStats?.calls && state.prefs.showUsage
    ? `· 会话 ${state.threadStats.total_tokens} tok` : '';
}

function turnForEvent(eventId) {
  return state.turns.find((t) => t.event_id === eventId) || null;
}

function usageForMessage(messageId) {
  const turn = state.turns.find((t) => t.reply_message_id === messageId);
  return turn ? turn.usage : null;
}

// ---------- 会话 SSE（judge/澄清/审核计数异步推送；断线回退轮询） ----------

function refreshChatStatus(selection) {
  return refreshThread(selection).catch(() => { scheduleThreadPoll(selection); });
}

function closeThreadStream() {
  if (!threadSelection) return;
  threadSelection.stream?.close();
  clearTimeout(threadSelection.pollTimer);
  clearTimeout(threadSelection.watchTimer);
  cancelAnimationFrame(threadSelection.paint);
}

function watchStreamingTurn(selection) {
  if (!selection || selection !== threadSelection) return;
  clearTimeout(selection.watchTimer);
  selection.watchTimer = setTimeout(async () => {
    selection.watchTimer = null;
    if (selection !== threadSelection) return;
    // 收到增量时 SSE 正常，等流静默后再用消息接口核对。
    if (!selection.lastDelta || Date.now() - selection.lastDelta >= 1200) {
      try { await refreshThread(selection); } catch (_) { /* 继续重试 */ }
    }
    if (state.activeTurn && selection === threadSelection) watchStreamingTurn(selection);
  }, 1200);
}

function scheduleThreadPoll(selection) {
  if (selection !== threadSelection || selection.pollTimer || !selection.id) return;
  selection.pollTimer = setTimeout(async () => {
    selection.pollTimer = null;
    if (selection !== threadSelection) return;
    try {
      await refreshThread(selection);
      if (selection !== threadSelection || selection.stream?.readyState === EventSource.OPEN) return;
      if (selection === threadSelection) await loadReview();
    } catch (_) { /* 继续轮询 */ }
    scheduleThreadPoll(selection);
  }, 2000);
}

async function createThread() {
  const selection = threadSelection;
  const body = state.threadModelPref
    ? { reply_provider_id: state.threadModelPref.provider_id,
        reply_model_id: state.threadModelPref.model_id }
    : {};
  const t = await api(`/api/projects/${state.projectId}/threads`,
                      { method: 'POST', body });
  state.threadModelPref = null;
  if (selection === threadSelection) {
    state.expandedProjectId = state.projectId;
    activateThread(t.id);
    loadThreads().catch(() => {});
    refreshChatStatus(threadSelection);
  }
  return t;
}

async function loadMemories() {
  if (!state.projectId) { state.memories = null; renderMemory(); return; }
  return fetchMemories();
}

async function loadArchivedMemories() {
  if (!state.projectId) return;
  try {
    const pid = state.projectId;
    const data = await api(`/api/projects/${pid}/memories?include_archived=true`);
    if (pid !== state.projectId) return;
    state.memoriesArchived = data;
  } catch (err) { handleApiError(err); return; }
  if (state.view === 'memory') renderMemory();
}

const memoryDrafts = new Map();
const savingMemoryDrafts = new Set();
const uncertainMemoryDrafts = new Set();
let memoryEditorTrigger;

function memoryDraftKey() {
  const { scope, kind, dimension } = state.memAdd;
  return scope === 'personal' ? `personal:${dimension}` : `${state.projectId}:${kind}`;
}

function openMemoryEditor(trigger) {
  state.memAdd.scope = !state.projectId || state.memView === 'profile' ||
    (state.memView === 'graph' && state.memScope === 'personal') ? 'personal' : 'project';
  if (trigger?.dataset.kind) state.memAdd = { ...state.memAdd, scope: 'project', kind: trigger.dataset.kind };
  memoryEditorTrigger = trigger;
  renderMemoryEditor();
}

function renderMemoryEditor() {
  const key = memoryDraftKey();
  const busy = savingMemoryDrafts.has(key);
  const uncertain = uncertainMemoryDrafts.has(key);
  const body = addMemorySectionHtml();
  const foot = `<button class="btn" data-action="mem-add-cancel">关闭</button>
    <button class="btn" data-action="mem-add-discard" ${busy ? 'disabled' : ''}>放弃草稿</button>
    ${uncertain ? '<button class="btn primary" data-action="mem-add-check">刷新并核对</button>'
      : `<button class="btn primary" data-action="mem-add-submit" ${busy ? 'disabled' : ''}>${busy ? '保存中…' : '保存记忆'}</button>`}`;
  if (document.getElementById('mem-add')) replaceTopModal('添加记忆', body, foot);
  else pushModal('添加记忆', body, foot);
  document.querySelector('#mem-add input')?.focus();
}

function closeMemoryEditor(discard = false) {
  if (discard) {
    memoryDrafts.delete(memoryDraftKey());
    uncertainMemoryDrafts.delete(memoryDraftKey());
  }
  closeAllModals();
  (memoryEditorTrigger?.isConnected ? memoryEditorTrigger :
    document.querySelector('#view-memory .page-head [data-action="mem-add-focus"]'))?.focus();
  memoryEditorTrigger = null;
}

async function submitAddMemory() {
  const a = { ...state.memAdd };
  const pid = state.projectId;
  if (!pid && a.scope === 'project') { toast('请先选择项目', 'error'); return; }
  const draftKey = memoryDraftKey();
  if (savingMemoryDrafts.has(draftKey) || uncertainMemoryDrafts.has(draftKey)) return;
  const editor = document.getElementById('mem-add');
  const button = document.querySelector('[data-action="mem-add-submit"]');
  const val = (id) => { const el = document.getElementById(id); return el ? el.value.trim() : ''; };
  let result;
  savingMemoryDrafts.add(draftKey);
  button.disabled = true;
  editor.querySelectorAll('input, select, button').forEach(control => { control.disabled = true; });
  try {
    if (a.scope === 'personal') {
      const text = val('mem-add-text');
      if (!text) { toast('请填写画像内容', 'error'); return; }
      result = await api('/api/profile', { method: 'POST', body: {
        dimension: a.dimension || 'preference', text, scope: 'personal' } });
    } else if (a.kind === 'task') {
      const title = val('mem-add-title');
      if (!title) { toast('请填写任务标题', 'error'); return; }
      const status = val('mem-add-status') || 'todo';
      result = await api(`/api/projects/${pid}/memories`, { method: 'POST', body: {
        kind: 'task', value: { title, status, completed_on: status === 'done' ? fmtDateInput(new Date()) : null } } });
    } else if (a.kind === 'decision') {
      const text = val('mem-add-text');
      if (!text) { toast('请填写决定内容', 'error'); return; }
      const reason = val('mem-add-reason');
      result = await api(`/api/projects/${pid}/memories`, { method: 'POST', body: {
        kind: 'decision', value: { text, ...(reason ? { reason } : {}) } } });
    } else {
      const sections = val('mem-add-sections').split(/[,，]/).map((s) => s.trim()).filter(Boolean);
      if (!sections.length) { toast('请填写至少一个栏目', 'error'); return; }
      result = await api(`/api/projects/${pid}/memories`, { method: 'POST', body: {
        kind: 'report_preference', value: { sections } } });
    }
    memoryDrafts.delete(draftKey);
    if (pid !== state.projectId) return;
    invalidateMemories({ keepCurrent: true });
    if (!editor.isConnected) {
      if (a.scope === 'personal') await loadProfile();
      else if (pid) await loadMemories();
      return;
    }
    closeMemoryEditor();
    toast('已保存记忆', 'success');
    state.memQuery = '';
    state.memFilter = 'project';
    state.taskFilter = 'all';
    state.memView = a.scope === 'personal' ? 'profile' :
      a.kind === 'task' && state.memView === 'tasks' ? 'tasks' : 'list';
    await (a.scope === 'personal' ? loadProfile() : loadMemories());
    if (pid !== state.projectId || state.view !== 'memory') return;
    renderMemory();
    const id = Number(result.item?.item_id || result.claim_id);
    const row = document.querySelector(`#view-memory [data-task-id="${id}"], #view-memory [data-memory-id="${id}"], #view-memory [data-profile-id="${id}"]`);
    row?.scrollIntoView({ block: 'nearest' });
    row?.querySelector('button')?.focus({ preventScroll: true });
  } catch (err) {
    if (!(err instanceof ApiError) || err.status >= 500) uncertainMemoryDrafts.add(draftKey);
    if (editor.isConnected) {
      const feedback = editor.querySelector('.memory-editor-error');
      feedback.textContent = errorText(err);
    }
  } finally {
    savingMemoryDrafts.delete(draftKey);
    if (editor.isConnected && uncertainMemoryDrafts.has(draftKey)) renderMemoryEditor();
    else if (document.getElementById('mem-add') && memoryDraftKey() === draftKey &&
             !editor.isConnected && document.querySelector('[data-action="mem-add-submit"]')?.disabled) renderMemoryEditor();
    else if (editor.isConnected) editor.querySelectorAll('input, select, button').forEach(control => {
      control.disabled = !state.projectId && control.dataset.scope === 'project';
    });
    button.disabled = false;
  }
}

async function checkMemoryAdd() {
  const pid = state.projectId;
  const scope = state.memAdd.scope;
  const key = memoryDraftKey();
  const editor = document.getElementById('mem-add');
  try {
    const data = scope === 'personal' ? await api(pid ? `/api/profile?project_id=${pid}` : '/api/profile')
      : await api(`/api/projects/${pid}/memories`);
    if (!editor.isConnected || pid !== state.projectId) return;
    uncertainMemoryDrafts.delete(key);
    closeMemoryEditor();
    state.memView = scope === 'personal' ? 'profile' : 'list';
    if (scope === 'personal') state.profileClaims = data.claims || [];
    else {
      invalidateMemories();
      state.memories = data;
    }
    if (pid === state.projectId && state.view === 'memory') renderMemory();
    toast('已刷新记忆。请核对列表后再决定是否提交草稿。');
  } catch (err) { handleApiError(err); }
}

let runsRequest = 0;
async function loadRuns(pid = state.projectId) {
  if (!pid || state.projectId !== pid) return;
  const request = ++runsRequest;
  const data = await api(`/api/projects/${pid}/reports`);
  if (state.projectId !== pid || request !== runsRequest) return;
  state.runs = data.runs || [];
  renderReport();
}

let runSelection = null;

function isCurrentRun(selection) {
  return selection === runSelection && selection.projectId === state.projectId;
}

function clearRunSelection() {
  closeRunStream();
  runSelection = null;
  state.selectedRunId = null;
  state.runDetail = null;
  state.runFile = null;
  state.runError = '';
  state.runFileError = '';
  state.reportFocusRef = null;
  state.reportReturn = null;
}

async function selectRun(runId) {
  if (!state.projectId) return;
  clearRunSelection();
  const selection = { id: runId, projectId: state.projectId };
  runSelection = selection;
  state.selectedRunId = runId;
  renderReport();
  let detail;
  try {
    detail = await api(`/api/runs/${runId}`);
    if (detail.id !== runId || detail.project_id !== selection.projectId) throw new Error('这份周报不属于当前项目。');
  } catch (err) {
    if (isCurrentRun(selection)) { state.runError = errorText(err); renderReport(); }
    return;
  }
  if (!isCurrentRun(selection)) return;
  state.runDetail = detail;
  renderReport();
  if (['queued', 'running'].includes(detail.status)) openRunStream(selection);
  else if (detail.status === 'succeeded') await loadRunFile(selection);
}

async function loadRunFile(selection) {
  state.runFileError = '';
  renderReport();
  try {
    const file = await api(`/api/runs/${selection.id}/file`);
    if (!isCurrentRun(selection)) return;
    state.runFile = file;
  } catch (err) {
    if (!isCurrentRun(selection)) return;
    state.runFileError = errorText(err);
  }
  renderReport();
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
    if (state.view === 'config' && !state.providerForm) renderConfig();
  } catch (_) { /* 桥接不可用时忽略 */ }
}

// ---------- 周报 SSE ----------

let runStream = null;
let runPollTimer = null;

function closeRunStream() {
  if (runStream) { runStream.close(); runStream = null; }
  if (runPollTimer) { clearTimeout(runPollTimer); runPollTimer = null; }
}

function openRunStream(selection) {
  closeRunStream();
  const stream = new EventSource(`${BASE}/api/runs/${selection.id}/events`);
  runStream = stream;
  const live = () => runStream === stream && isCurrentRun(selection);
  stream.addEventListener('snapshot', (e) => {
    if (!live()) return;
    try {
      const run = JSON.parse(e.data);
      if (run.id !== selection.id || run.project_id !== selection.projectId) return;
      if (['succeeded', 'failed'].includes(run.status)) { finishRun(selection, run); return; }
      state.runDetail = run; renderReport();
    } catch (_) { /* 忽略坏数据 */ }
  });
  stream.addEventListener('step', (e) => {
    if (!live()) return;
    try {
      const d = JSON.parse(e.data);
      if (state.runDetail && d.run_id === state.runDetail.id) {
        const step = state.runDetail.steps.find((s) => s.name === d.step);
        if (step) { step.status = d.status; step.detail = d.detail; step.at = Date.now(); }
        renderReport();
      }
    } catch (_) { /* 忽略 */ }
  });
  stream.addEventListener('status', (e) => {
    if (!live()) return;
    try {
      const d = JSON.parse(e.data);
      if (state.runDetail && d.run_id === state.runDetail.id) { state.runDetail.status = d.status; renderReport(); }
    } catch (_) { /* 忽略 */ }
  });
  stream.addEventListener('done', (e) => {
    if (!live()) return;
    try { finishRun(selection, JSON.parse(e.data).run); } catch (_) { /* 忽略 */ }
  });
  stream.onerror = () => {
    if (!live()) return;
    closeRunStream();
    if (state.runDetail && ['queued', 'running'].includes(state.runDetail.status)) {
      scheduleRunPoll(selection);
    }
  };
}

function scheduleRunPoll(selection) {
  if (!isCurrentRun(selection)) return;
  runPollTimer = setTimeout(async () => {
    runPollTimer = null;
    if (!isCurrentRun(selection)) return;
    try {
      const run = await api(`/api/runs/${selection.id}`);
      if (!isCurrentRun(selection) || run.id !== selection.id || run.project_id !== selection.projectId) return;
      state.runDetail = run;
      if (['queued', 'running'].includes(run.status)) { renderReport(); scheduleRunPoll(selection); }
      else finishRun(selection, run);
    } catch (_) { scheduleRunPoll(selection); }
  }, 2000);
}

function finishRun(selection, run) {
  if (!isCurrentRun(selection) || run?.id !== selection.id || run.project_id !== selection.projectId) return;
  closeRunStream();
  state.runDetail = run;
  const idx = state.runs.findIndex((r) => r.id === run.id);
  if (idx >= 0) state.runs[idx] = run; else state.runs.unshift(run);
  renderReport();
  if (run.status === 'succeeded') {
    toast('周报生成成功', 'success');
    loadRunFile(selection);
  } else if (run.status === 'failed') {
    toast(`周报运行失败：${ERROR_ZH[run.error_code] || run.error_code || '未知原因'}`, 'error');
  }
}

function openRunRename(runId) {
  const run = (state.runs || []).find((r) => r.id === runId)
    || (state.runDetail && state.runDetail.id === runId ? state.runDetail : null);
  pushModal(`重命名运行 #${runId}`, `
    <label class="field"><span>名称（可空，用于区分运行）</span>
      <input type="text" id="run-title" maxlength="120" value="${esc((run && run.title) || '')}"></label>`,
    `<button class="btn" data-action="modal-close">取消</button>
     <button class="btn primary" data-action="run-rename-submit" data-id="${esc(runId)}">保存</button>`);
}

async function submitRunRename() {
  const input = document.getElementById('run-title');
  const btn = document.querySelector('[data-action="run-rename-submit"]');
  if (!input || !btn) return;
  const owner = projectSelection;
  btn.disabled = true;
  try {
    const updated = await api(`/api/runs/${btn.dataset.id}`, {
      method: 'PATCH', body: { title: input.value } });
    if (owner !== projectSelection || updated.project_id !== state.projectId) return;
    state.runs = state.runs.map((r) => r.id === updated.id ? { ...r, ...updated } : r);
    if (state.runDetail && state.runDetail.id === updated.id) state.runDetail = { ...state.runDetail, ...updated };
    if (input.isConnected) closeAllModals();
    renderReport();
    toast('运行已重命名', 'success');
  } catch (err) {
    if (owner === projectSelection) handleApiError(err);
  } finally { btn.disabled = false; }
}

async function openRunEdit(runId) {
  const owner = projectSelection;
  let markdown = state.runDetail && state.runDetail.id === runId && state.runFile
    ? state.runFile.markdown : '';
  if (!markdown) {
    try {
      const f = await api(`/api/runs/${runId}/file`);
      markdown = f.markdown || '';
    } catch (err) {
      if (owner === projectSelection) handleApiError(err);
      return;
    }
  }
  if (owner !== projectSelection || state.view !== 'report') return;
  state.runEditing = runId;
  pushModal(`编辑报告正文 · 运行 #${runId}`, `
    <label class="field"><span>Markdown 正文（保存后同步导出文件）</span>
      <textarea id="run-markdown" rows="18" class="mono">${esc(markdown)}</textarea></label>`,
    `<button class="btn" data-action="modal-close">取消</button>
     <button class="btn primary" data-action="run-edit-submit">保存正文</button>`);
}

async function submitRunEdit() {
  const ta = document.getElementById('run-markdown');
  if (!ta || !state.runEditing) return;
  const id = state.runEditing;
  const owner = projectSelection;
  const button = document.querySelector('[data-action="run-edit-submit"]');
  if (button) button.disabled = true;
  try {
    const res = await api(`/api/runs/${id}/file`, {
      method: 'PATCH', body: { markdown: ta.value } });
    if (owner !== projectSelection) return;
    if (state.selectedRunId === id) state.runFile = { path: res.path, markdown: res.markdown };
    if (ta.isConnected) closeAllModals();
    renderReport();
    toast('报告正文已保存', 'success');
  } catch (err) {
    if (owner === projectSelection) handleApiError(err);
  } finally { if (button) button.disabled = false; }
}

function confirmDeleteRun(runId) {
  state.deleteRunId = runId;
  pushModal('删除运行记录', `
    <p>确定删除运行 #${runId}？</p>
    <p class="small-text muted">运行记录与导出的 Markdown 文件将一并删除；已写入的项目记忆不受影响。</p>`,
    `<button class="btn" data-action="modal-close">取消</button>
     <button class="btn danger" data-action="run-delete-confirm">删除运行</button>`);
}

async function doDeleteRun() {
  const id = state.deleteRunId;
  if (!id) return;
  const owner = projectSelection;
  const button = document.querySelector('[data-action="run-delete-confirm"]');
  if (button) button.disabled = true;
  try {
    await api(`/api/runs/${id}`, { method: 'DELETE' });
    if (owner !== projectSelection) return;
    if (button?.isConnected) closeAllModals();
    state.deleteRunId = null;
    state.runs = state.runs.filter((r) => r.id !== id);
    if (state.selectedRunId === id) clearRunSelection();
    renderReport();
    toast('运行已删除', 'success');
  } catch (err) {
    if (owner === projectSelection) handleApiError(err);
  } finally { if (button) button.disabled = false; }
}

// ---------- 聊天动作 ----------

const composerFiles = new Map();
const supportedAttachments = /\.(?:txt|md|markdown|csv|json)$/i;
const attachmentLimit = 32 * 1024;

async function addComposerFiles(files) {
  const key = draftKey();
  if (!state.projectId || state.sending) return;
  const selected = Array.from(files || []);
  if (!selected.length) return;
  const existing = composerFiles.get(key) || [];
  if (existing.length + selected.length > 3 ||
      [...existing, ...selected].reduce((bytes, file) => bytes + file.size, 0) > attachmentLimit) {
    toast('每条消息最多添加 3 份文本附件，合计不超过 32 KB', 'error');
    return;
  }
  try {
    const additions = await Promise.all(selected.map(async file => {
      if (!supportedAttachments.test(file.name)) throw new Error('请选择 TXT、Markdown、CSV 或 JSON 文本文件');
      const decoder = new TextDecoder('utf-8', {fatal:true});
      const content = decoder.decode(await file.arrayBuffer());
      if (content.includes(String.fromCharCode(0))) throw new Error('附件必须是 UTF-8 文本');
      return { name: file.name, size: file.size, content };
    }));
    if (draftKey() !== key || state.sending) return;
    const latest = composerFiles.get(key) || [];
    const combined = [...latest, ...additions];
    if (combined.length > 3 || combined.reduce((bytes, file) => bytes + file.size, 0) > attachmentLimit) {
      toast('每条消息最多添加 3 份文本附件，合计不超过 32 KB', 'error');
      return;
    }
    composerFiles.set(key, combined);
    renderChat();
  } catch (err) {
    if (draftKey() === key) toast(err instanceof TypeError ? '附件必须是 UTF-8 文本' : errorText(err), 'error');
  }
}

function composerFilesHtml() {
  const files = composerFiles.get(draftKey()) || [];
  return files.length ? `<div class="composer-files">
    <div class="small-text muted">文本随消息发送给当前模型，并保存在聊天记录中。本轮暂停记忆写入。</div>
    <ul>${files.map((file,index) => `<li>${esc(file.name)} <span class="muted">${Math.ceil(file.size / 1024)} KB</span>
      <button class="link-btn" data-action="remove-composer-file" data-index="${index}"
        aria-label="移除 ${esc(file.name)}">移除</button></li>`).join('')}</ul>
  </div>` : '';
}

async function sendChat(content, { replyToEventId = null, requestId = null,
  skipMemory = !replyToEventId && !requestId && state.skipTurnMemory, useAttachments = false } = {}) {
  content = String(content || '');
  if (!requestId) content = content.trim();
  if (!content) { toast('请输入内容', 'error'); return; }
  if (!state.projectId) { toast('请先添加项目', 'error'); return; }
  if (state.sending || state.activeTurn) return;
  const sourceKey = draftKey();
  const attachments = useAttachments ? composerFiles.get(sourceKey) : null;
  const originalText = content;
  if (attachments?.length) {
    const text = attachments.map(file => `附件 ${file.name.replace(/[\u0000-\u001f]/g, ' ')}\n${file.content}`).join('\n\n');
    content += '\n\n' + text;
    skipMemory = true;
  }
  const sentDraft = state.drafts[sourceKey];
  state.sending = true;
  try {
    if (!state.threadId) {
      const t = await createThread();
      if (state.threadId !== t.id) return;
    }
    const selection = threadSelection;
    const rid = requestId || crypto.randomUUID();
    const pending = { kind: 'chat', threadId: selection.id, content, replyToEventId, skipMemory, phase: 'sending' };
    pendingRequests.set(rid, pending);
    const sendingDraft = useAttachments || (!requestId && !replyToEventId && sentDraft?.text === originalText);
    if (attachments && composerFiles.get(sourceKey) === attachments) composerFiles.delete(sourceKey);
    if (sendingDraft) {
      state.composerDraft = '';
      state.skipTurnMemory = false;
    }
    state.followBottom = true;
    renderChat();

    let result;
    try {
      result = await api(`/api/threads/${selection.id}/messages`, {
        method: 'POST',
        body: { request_id: rid, content, reply_to_event_id: replyToEventId,
                thinking_level: currentThinking(), skip_memory: skipMemory },
      });
      if (result?.event?.request_id !== rid) throw new Error('未收到完整的发送回执');
      // 只清理发送时那份草稿。请求等待期间可能已切到其他会话或输入下一条。
      if (sendingDraft && sentDraft && state.drafts[sourceKey] === sentDraft) {
        delete state.drafts[sourceKey];
        persistDrafts();
      }
      if (result.streaming) {
        if (selection !== threadSelection) {
          pendingRequests.delete(rid);
          return;
        }
        pending.phase = 'streaming';
        const known = state.turns.find(t => t.id === result.turn_id);
        if (!known || (known.status === 'judging' && !known.reply_message_id)) {
          state.activeTurn = { turn_id: result.turn_id, attempt_id: result.attempt_id };
          if (state.streaming?.attemptId !== result.attempt_id) {
            state.streaming = { turnId: result.turn_id, attemptId: result.attempt_id, seq: 0, text: '' };
          }
          watchStreamingTurn(selection);
        }
        refreshChatStatus(selection);
        return;
      }
    } catch (err) {
      if (err instanceof ApiError && err.status < 500) {
        pendingRequests.delete(rid);
        if (selection === threadSelection) {
          if (sendingDraft && !state.composerDraft) {
            state.composerDraft = originalText;
            state.skipTurnMemory = skipMemory;
            if (attachments && !composerFiles.has(draftKey())) composerFiles.set(draftKey(), attachments);
            saveDraft(originalText);
          }
          handleApiError(err);
          refreshChatStatus(selection);
        }
        return;
      }
      await confirmChatSend(selection, rid, pending);
      return;
    }

    const assistant = result.assistant_message;
    const reply = assistant?.thread_id === selection.id && assistant.role === 'assistant' ? assistant : null;
    const item = chatEventDetail(result.event, result.turn, reply);
    reconcilePendingSend(item, selection.id);
    if (pendingRequests.get(rid) === pending) pending.phase = 'unconfirmed';
    if (selection === threadSelection) {
      applyChatResponse(item, pending);
      if (item.phase === 'reply_failed') toastReplyFailure(item);
      if (item.event.result?.applied?.length) invalidateMemories();
      refreshChatStatus(selection);
      loadThreads().catch(() => {});
    } else if (state.threadId === selection.id) {
      refreshChatStatus(threadSelection);
    }
  } catch (err) {
    handleApiError(err);
  } finally {
    state.sending = false;
    if (state.view === 'chat') renderChat();
  }
}

function reconcilePendingSend({ event, turn, reply, phase }, threadId) {
  const p = pendingRequests.get(event.request_id);
  if (p?.kind === 'chat' && p.threadId === threadId && (reply || turn || phase !== 'replying')) {
    pendingRequests.delete(event.request_id);
  }
}

async function confirmChatSend(selection, rid, pending) {
  try {
    const data = await refreshThread(selection) || await api(`/api/threads/${selection.id}/messages`);
    const item = threadEventDetails(data).find(({ event }) => event.request_id === rid);
    if (item) {
      reconcilePendingSend(item, selection.id);
      if (item.phase === 'reply_failed' && selection === threadSelection) toastReplyFailure(item);
      if (state.threadId === selection.id) loadThreads().catch(() => {});
    }
  } catch (_) { /* 允许沿用原请求标识补发 */ }
  if (pendingRequests.get(rid) === pending) pending.phase = 'unconfirmed';
  if (state.threadId === selection.id) refreshChatStatus(threadSelection);
}

function applyChatResponse({ event, turn, reply }, pending) {
  const saved = state.events.find((e) => e.id === event.id);
  if (saved && saved.status !== 'pending') return;
  const known = turnForEvent(event.id);
  if (known && (!turn || known.updated_at > turn.updated_at || (known.reply_message_id && !reply))) return;
  if (event.source_message_id && !state.messages.some((m) => m.id === event.source_message_id)) {
    upsertChatRecord(state.messages, { id: event.source_message_id, role: 'user',
      thread_id: pending.threadId, content: pending.content, created_at: event.created_at });
  }
  if (reply) upsertChatRecord(state.messages, reply);
  if (turn) upsertChatRecord(state.turns, turn);
  upsertChatRecord(state.events, event);
}

function upsertChatRecord(records, record) {
  const index = records.findIndex((item) => item.id === record.id);
  if (index >= 0) records[index] = record;
  else {
    records.push(record);
    records.sort((a, b) => a.id - b.id);
  }
}

function toastReplyFailure({ event }) {
  const error = event.result?.last_error;
  toast(`回复失败，可在消息下方重试。${error?.message || ''}`, 'error');
}

function retryChatEvent(eventId) {
  const item = threadEventDetails().find(({ event }) => event.id === eventId);
  if (item?.phase !== 'reply_failed') return;
  const ev = item.event;
  const userMsg = state.messages.find((m) => m.id === ev.source_message_id);
  const pending = pendingRequests.get(ev.request_id);
  const content = (userMsg && userMsg.content) || (pending && pending.content);
  if (!content) { toast('找不到原请求内容，无法重试', 'error'); return; }
  sendChat(content, { replyToEventId: ev.reply_to_event_id, requestId: ev.request_id,
    skipMemory: Boolean(ev.skip_memory ?? pending?.skipMemory) });
}

function retryPendingSend(rid) {
  const p = pendingRequests.get(rid);
  if (p?.kind !== 'chat' || p.threadId !== state.threadId || p.phase !== 'unconfirmed') return;
  sendChat(p.content, { replyToEventId: p.replyToEventId, requestId: rid, skipMemory: p.skipMemory });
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
    await openWorkspaceResult({ projectId: project.id, threadId: thread.id, messageId });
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

const reportSubmissions = new Map();

async function previewReportSources() {
  const pid = state.projectId;
  const { reportStart: start, reportEnd: end } = state;
  if (!pid || !start || !end || start > end) {
    toast('请选择有效的周报日期范围', 'error');
    return;
  }
  const preview = { pid, start, end, busy: true };
  state.reportPreview = preview;
  renderReport();
  const params = new URLSearchParams({ start_date: start, end_date: addDays(end, 1) });
  try {
    preview.data = await api(`/api/projects/${pid}/reports/preview?${params}`);
  } catch (_) {
    preview.error = true;
  } finally {
    preview.busy = false;
    if (state.reportPreview === preview) {
      renderReport();
      if (state.view === 'report' && document.activeElement === document.body) {
        document.querySelector('[data-action="report-preview"]')?.focus();
      }
    }
  }
}

function generateReport() {
  const pid = state.projectId;
  if (!pid) { toast('请先添加项目', 'error'); return; }
  const start = state.reportStart;
  const endIncl = state.reportEnd;
  if (!start || !endIncl || start > endIncl) { toast('日期范围不合法：开始日期不能晚于结束日期', 'error'); return; }
  const endExcl = addDays(endIncl, 1); // 界面含结束日，提交时结束日 +1 天（排他上界）
  const previous = reportSubmissions.get(pid)?.payload;
  const rid = previous?.start_date === start && previous.end_date === endExcl
    ? previous.request_id : crypto.randomUUID();
  return submitReport(pid, { request_id: rid, start_date: start, end_date: endExcl });
}

function retryRun(runId) {
  const run = state.runs.find((r) => r.id === runId)
    || (state.runDetail?.id === runId ? state.runDetail : null);
  if (!run || run.project_id !== state.projectId) { toast('找不到运行记录', 'error'); return; }
  return submitReport(run.project_id, {
    request_id: run.request_id, start_date: run.start_date, end_date: run.end_date,
  }, true);
}

async function submitReport(pid, payload, retry = false) {
  if (reportSubmissions.get(pid)?.busy) return;
  const submission = { payload, busy: true };
  reportSubmissions.set(pid, submission);
  const previousSelection = runSelection;
  const previousProjectSelection = projectSelection;
  renderReport();
  try {
    const run = await api(`/api/projects/${pid}/reports`, { method: 'POST', body: payload });
    reportSubmissions.delete(pid);
    if (pid !== state.projectId || run.project_id !== pid) return;
    state.runs = [run, ...state.runs.filter(r => r.id !== run.id)];
    if (state.view === 'report' && previousProjectSelection === projectSelection) {
      if (runSelection === previousSelection) selectRun(run.id);
      toast(retry ? '已重新提交周报' : '周报任务已提交', 'success');
    }
    await loadRuns(pid).catch(err => { if (pid === state.projectId && state.view === 'report') handleApiError(err); });
  } catch (err) {
    if (err instanceof ApiError) reportSubmissions.delete(pid);
    if (pid !== state.projectId || state.view !== 'report' || previousProjectSelection !== projectSelection) return;
    if (err instanceof ApiError) handleApiError(err);
    else toast('提交结果待确认，再次提交相同日期的周报时会沿用原请求。', 'error');
  } finally {
    submission.busy = false;
    if (pid === state.projectId) renderReport();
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
  if (state.modelChecking) return;
  state.modelChecking = true;
  state.modelCheck = null;
  const target = currentModelKey();
  renderModel();
  renderConfig();
  try {
    const result = await api('/api/model/check', { method: 'POST' });
    if (target === currentModelKey()) state.modelCheck = result;
  } catch (err) {
    if (target === currentModelKey()) state.modelCheck = { ok: false, error: { code: 'network', message: err.message } };
  } finally {
    if (target === currentModelKey()) state.modelCheckTarget = target;
    state.modelChecking = false;
    renderModel();
    renderConfig();
    renderSidebar();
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
      state.modelConfigRevision++;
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
  const path = document.getElementById('proj-path');
  const dir = await BRIDGE.chooseDirectory();
  if (dir && path?.isConnected) {
    path.value = dir;
    const name = document.getElementById('proj-name');
    if (name && !name.value.trim()) name.value = dir.split(/[\\/]+/).filter(Boolean).at(-1) || '';
  }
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
    if (state.projectId !== project.id) return;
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
  if (view !== 'chat') {
    state.focusMode = false;
    state.detailsOpen = state.prefs.panelPinned && !document.body.classList.contains('narrow');
  }
  if (document.body.classList.contains('narrow')) state.sidebarOpen = false;
  state.view = view;
  document.body.classList.toggle('reading', !!state.focusMode);
  document.querySelectorAll('[data-nav-view]').forEach((b) =>
    b.classList.toggle('active', b.dataset.navView === view));
  ['chat', 'memory', 'report', 'model', 'config', 'usage', 'settings'].forEach((v) => {
    document.getElementById(`view-${v}`).classList.toggle('hidden', v !== view);
  });
  renderCurrentView();
  applyResponsive();
  if (view === 'memory' && state.memView === 'graph') loadMemoryGraph();
  if (view === 'memory' && state.projectId) {
    loadMemories().catch(handleApiError);
    loadProfile();
    loadLearning().catch(() => {});
  }
  if (view === 'memory' && !state.projectId && ['profile', 'list'].includes(state.memView)) loadProfile();
  if (view === 'memory' || view === 'chat') loadReview();
  if (view === 'report' && state.projectId) {
    loadRuns().catch(handleApiError);
    const pid = state.projectId;
    loadMemories().then(() => {
      if (pid === state.projectId && state.view === 'report') renderReport();
    }).catch(() => {});
  }
  if (view === 'model') { loadModelStatus().catch(handleApiError); loadProviders(); }
  if (view === 'config') loadProviders();
  if (view === 'usage') loadUsage();
  if (view === 'settings') {
    loadSettings();
    loadProviders();
    loadUsage().then(() => { if (state.view === 'settings') renderSettings(); });
    loadMemories().catch(() => {});
  }
}

function renderCurrentView() {
  renderSidebar();
  if (state.view === 'chat') renderChat();
  else if (state.view === 'memory') renderMemory();
  else if (state.view === 'report') renderReport();
  else if (state.view === 'config') renderConfig();
  else if (state.view === 'usage') renderUsage();
  else if (state.view === 'settings') renderSettings();
  else renderModel();
}

function applyResponsive() {
  const w = Math.round(window.innerWidth / (Number(state.prefs.fontScale) || 1));
  document.body.style.setProperty('--side-w', w >= 1180 ? Math.round(Math.min(300,w * .198)) + 'px' : '216px');
  const wasNarrow = document.body.classList.contains('narrow');
  document.body.classList.toggle('narrow', w < 860);
  if (wasNarrow !== (w < 860)) {
    state.sidebarOpen = w >= 860;
    state.detailsOpen = w >= 860 && state.prefs.panelPinned;
  }
  if (w < 860) {
    document.body.classList.remove('sidebar-collapsed');
    document.body.classList.toggle('sidebar-open', state.sidebarOpen);
  } else {
    document.body.classList.remove('sidebar-open');
    document.body.classList.toggle('sidebar-collapsed', !state.sidebarOpen);
  }
  applyCompact();
  if (wasNarrow !== (w < 860) && state.view === 'memory' && state.memView === 'graph') renderMemory();
}

function applyCompact() {
  syncLayout();
}

// ---------- 会话页 ----------

function sessionTitle() {
  if (!state.threadId) return currentProject() ? '新会话' : '欢迎使用安妮 ANNIE';
  const t = state.threads.find((x) => x.id === state.threadId);
  if (t && t.title) return t.title;
  const firstUser = state.messages.find((m) => m.role === 'user');
  if (firstUser && firstUser.content) return firstUser.content;
  return t && t.preview ? t.preview : '新会话';
}

/* ---------- 草稿（按项目/会话/新会话保存） ---------- */
function draftKey() {
  return state.threadId ? `thread:${state.threadId}` : `new:${state.projectId || 0}`;
}
function loadDraft() {
  const d = state.drafts[draftKey()];
  state.composerDraft = d ? d.text : '';
}
function saveDraft(text) {
  state.drafts[draftKey()] = { text, version: Date.now() };
  persistDrafts();
}
function persistDrafts() {
  try { localStorage.setItem('annie.drafts', JSON.stringify(state.drafts)); } catch (_) { /* 忽略 */ }
}
function restoreDrafts() {
  try { state.drafts = JSON.parse(localStorage.getItem('annie.drafts') || '{}') || {}; } catch (_) { state.drafts = {}; }
}

/* ---------- 会话模型（线程覆盖 / 跟随默认） ---------- */
function threadModelLabel() {
  const t = state.threads.find((x) => x.id === state.threadId);
  if (t && t.effective_model) {
    const m = t.effective_model;
    if (m.source === 'thread') return `${m.provider_id} / ${m.model_id}`;
    if (m.source === 'role') return `跟随默认 · ${m.model_id}`;
    return m.model_id ? `跟随环境变量 · ${m.model_id}` : '未配置模型';
  }
  if (state.threadModelPref) return `${state.threadModelPref.provider_id} / ${state.threadModelPref.model_id}`;
  return activeModelLabel();
}
async function saveThreadModel(override) {
  if (!state.threadId) {
    state.threadModelPref = override;
    renderChat();
    return;
  }
  try {
    const updated = await api(`/api/threads/${state.threadId}/model`, {
      method: 'PATCH', body: { model_override: override },
    });
    state.threads = state.threads.map((t) => t.id === updated.id ? { ...t, ...updated } : t);
    renderSidebar();
    renderChat();
    toast(override ? '已切换本会话回复模型' : '已恢复跟随默认回复模型', 'success');
  } catch (err) {
    if (err instanceof ApiError && err.body?.error?.code === 'invalid_model') {
      toast('该模型已失效，请重新选择或恢复默认', 'error');
    } else handleApiError(err);
  }
}

function thinkingKey() {
  const m = state.activeModel;
  return m ? `${m.provider_id}|${m.model_id}` : 'default';
}

function thinkingCapability() {
  const m = state.activeModel;
  const entry = (state.catalog || []).find((c) =>
    c.provider_id === (m && m.provider_id) && c.id === (m && m.model_id));
  return (entry && entry.thinking) || { supported_levels: [], default: null };
}

function currentThinking() {
  const cap = thinkingCapability();
  if (!cap.supported_levels || !cap.supported_levels.length) return null;
  const saved = state.thinking[thinkingKey()];
  return saved && cap.supported_levels.includes(saved) ? saved : cap.default;
}

function thinkingLabel() {
  const cap = thinkingCapability();
  const level = currentThinking();
  if (!cap.supported_levels || !cap.supported_levels.length) return '思考 · 模型默认';
  const zh = { off: 'Off', low: 'Low', high: 'High', max: 'Max' };
  return `思考 · ${zh[level] || level || '默认'}`;
}

function setThinking(level) {
  const cap = thinkingCapability();
  if (level && (!cap.supported_levels || !cap.supported_levels.includes(level))) return;
  state.thinking[thinkingKey()] = level;
  try { localStorage.setItem('annie.thinking', JSON.stringify(state.thinking)); } catch (_) { /* 忽略 */ }
  renderChat();
}

function loadThinking() {
  try { state.thinking = JSON.parse(localStorage.getItem('annie.thinking') || '{}') || {}; }
  catch (_) { state.thinking = {}; }
}

function showThinkingPicker(anchor) {
  const cap = thinkingCapability();
  const levels = cap.supported_levels || [];
  const root = document.getElementById('popover-root');
  const cur = currentThinking();
  const items = levels.length
    ? levels.map((lv) => `<button class="popover-item ${lv === cur ? 'active' : ''}" data-action="thinking-select" data-level="${lv}">
        <span class="p-main">${lv === 'off' ? 'Off · 关闭思考' : lv === 'low' ? 'Low · 轻度' : lv === 'high' ? 'High · 默认' : 'Max · 最大'}</span>
        ${lv === cur ? '<span class="p-sub">当前</span>' : ''}</button>`).join('')
    : '<div class="popover-item muted">该模型未声明思考档位，使用模型默认</div>';
  root.innerHTML = `<div class="popover picker-pop" role="menu">
    <div class="picker-group"><div class="picker-group-name">思考程度 · 下一轮生效</div>${items}</div></div>`;
  root.classList.remove('hidden');
  const pop = root.firstElementChild;
  const r = anchor.getBoundingClientRect();
  pop.style.left = `${Math.min(Math.max(8, r.left), window.innerWidth - pop.offsetWidth - 8)}px`;
  let top = r.top - pop.offsetHeight - 6;
  if (top < 8) top = Math.min(r.bottom + 6, window.innerHeight - pop.offsetHeight - 8);
  pop.style.top = `${top}px`;
}

async function loadCatalog() {
  try {
    const data = await api('/api/models/catalog');
    state.catalog = data.models || [];
    if (state.view === 'settings') renderSettings();
    if (state.view === 'chat') renderChat();
  } catch (_) { /* 保留空目录 */ }
}

/* ---------- 全局当前模型选择（聊天与设置共用） ---------- */
async function chooseGlobalModel(providerId, modelId) {
  try {
    const res = await api('/api/models/active', {
      method: 'PUT', body: { provider_id: providerId, model_id: modelId } });
    state.activeModel = res.active || { provider_id: providerId, model_id: modelId };
    state.modelConfigRevision++;
    toast(`当前模型：${providerId} / ${modelId}`, 'success');
    loadModelStatus().catch(() => {});
    loadCatalog();
    renderSidebar();
    if (state.view === 'chat') renderChat();
    if (state.view === 'settings') renderSettings();
  } catch (err) { handleApiError(err); }
}

/* ---------- 逐条回执 ---------- */
function receiptsHtmlFor(messageId) {
  const turn = state.turns.find((t) => t.reply_message_id === messageId);
  const receipts = turn && Array.isArray(turn.receipts) ? turn.receipts : [];
  if (!receipts.length) return '';
  if (receipts.every(r => r.type === 'noop')) {
    return `<p class="small-text muted">${esc(receipts[0].text || '本轮无新增记忆')}</p>`;
  }
  const tasks = receipts.filter(r => r.type === 'memory' && r.kind === 'task').length;
  const pending = receipts.filter(r => r.type === 'review').length;
  const saved = receipts.filter(r => r.type === 'memory' || r.type === 'profile').length;
  const summary = [tasks ? `已更新 ${tasks} 项任务` : '',
    saved > tasks ? `已保存 ${saved - tasks} 条记忆` : '',
    pending ? `${pending} 项待审核` : ''].filter(Boolean).join(' · ');
  const records = receipts.filter(r => r.type === 'memory' && r.item_id);
  const labels = records.length ? '上下文记录 ' + records.length + ' 条' : summary || '查看本轮记忆';
  return `<details class="turn-receipts reply-context" ${state.focusMode ? 'open' : ''}>
    <summary title="${esc(summary)}">${uiIcon('layers',18)} ${esc(labels)} ${icon('chevdown',14)}</summary>
    <div class="receipts">${receipts.map((r, i) => {
    const scope = r.scope === 'personal' ? '个人跨会话' : '本项目跨会话';
    const label = r.type === 'review' ? '待审核'
      : r.type === 'noop' ? (r.text || '本轮无新增记忆')
        : `已记住 · ${r.text}`;
    const badge = r.type === 'profile' ? '个人画像'
      : r.type === 'review' ? '待审核' : r.type === 'noop' ? '记忆' : '项目记忆';
    return `<button class="receipt-chip ${r.type}" data-action="receipt-open"
        data-turn-id="${esc(turn.id)}" data-index="${i}">
        <span class="receipt-dot"></span>${esc(r.type === 'memory' ? r.text || label : label)}
        <span class="receipt-scope">${esc(scope)}</span>
        <span class="badge gray">${esc(badge)}</span></button>`;
  }).join('')}</div></details>`;
}
function turnForMessage(messageId) {
  return state.turns.find((t) => t.reply_message_id === messageId) || null;
}
async function openReceipt(turnId, index) {
  const turn = state.turns.find((t) => t.id === turnId);
  const r = turn && turn.receipts ? turn.receipts[index] : null;
  if (!r) return;
  const selection = threadSelection;
  const singleUpdate = turn.receipts.filter(receipt => receipt.type !== 'noop').length === 1 &&
    r.type === 'memory' && r.action === 'updated' && ['task', 'decision'].includes(r.kind) && r.version > 1;
  if (r.type === 'review') {
    closeAllModals();
    openReviewQueue(r.scope === 'personal' ? 'personal' : 'project', r.review_id);
    return;
  }
  let quote = '';
  let sourceLine = '';
  if (r.evidence_message_id) {
    try {
      const src = await api(`/api/messages/${r.evidence_message_id}`);
      quote = src.message?.content || '';
      sourceLine = src.thread?.deleted ? '来源会话已删除'
        : `来源会话：${esc(src.thread?.title || src.thread?.preview || '#' + src.message.thread_id)}`;
    } catch (_) { /* 原文可能不可读 */ }
  }
  if (selection !== threadSelection) return;
  pushModal('记忆回执', `
    <div class="receipt-detail">
      <div class="kv"><span class="k">内容</span><span class="v">${esc(r.text || '')}</span></div>
      <div class="kv"><span class="k">类型</span><span class="v">${esc(r.type === 'profile' ? '个人画像' : r.type === 'review' ? '待审核' : '项目记忆')}</span></div>
      <div class="kv"><span class="k">作用范围</span><span class="v">${esc(r.scope === 'personal' ? '个人跨会话' : '本项目跨会话')}</span></div>
      ${r.version ? `<div class="kv"><span class="k">版本</span><span class="v">v${esc(r.version)}</span></div>` : ''}
      ${quote ? `<div class="receipt-quote">「${esc(quote)}」</div>` : ''}
      ${sourceLine ? `<div class="small-text muted">${sourceLine}</div>` : ''}
    </div>`, `
      ${r.type === 'profile' && r.claim_id ? `<button class="btn" data-action="graph-locate" data-type="profile" data-id="${esc(r.claim_id)}" data-scope="${esc(r.scope || 'personal')}">在关系图中查看</button>` : ''}
      ${r.evidence_message_id && quote ? `<button class="btn" data-action="goto-source-message" data-message-id="${esc(r.evidence_message_id)}">定位原话</button>` : ''}
      ${singleUpdate ? `<button class="btn" data-action="undo-memory-receipt" data-item-id="${esc(r.item_id)}" data-version="${esc(r.version)}">撤销本次更新</button>` : ''}
      ${r.type === 'memory' && r.item_id ? `<button class="btn" data-action="graph-locate" data-type="memory" data-id="${esc(r.item_id)}" data-scope="${esc(r.scope || 'project')}">在关系图中查看</button>` : ''}
      <button class="btn" data-action="modal-close">关闭</button>`);
}

const undoRequests = new Map();

async function undoMemoryReceipt(button) {
  const itemId = Number(button.dataset.itemId);
  const version = Number(button.dataset.version);
  const pid = state.projectId;
  const context = threadSelection;
  button.disabled = true;
  const key = `${itemId}:${version}`;
  try {
    const { item, versions } = await api(`/api/memories/${itemId}/versions`);
    if (context !== threadSelection || !button.isConnected) return;
    const [current, previous] = versions;
    if (item.project_id !== pid || current?.version !== version || current.is_archived ||
        !previous || previous.is_archived) {
      undoRequests.delete(key);
      toast('当前版本已变化，请打开历史记录核对。', 'error');
      return;
    }
    if (!confirm(`将「${valueSummary(item.kind, current.value)}」恢复为上一版本？`)) return;
    const request = undoRequests.get(key) || crypto.randomUUID();
    undoRequests.set(key, request);
    const {result} = await api(`/api/memories/${itemId}`, {
      method: 'PATCH', body: { request_id: request, expected_version: version, value: previous.value },
    });
    undoRequests.delete(key);
    if (context !== threadSelection) return;
    if (button.isConnected) popModal();
    if (result.status === 'conflict') toast('当前版本已变化，请打开历史记录核对。', 'error');
    else toast('已恢复上一版内容，历史保留。', 'success');
    invalidateMemories({keepCurrent:true});
    await loadMemories();
  } catch (err) {
    if (context === threadSelection) handleApiError(err);
  } finally {
    if (button.isConnected) button.disabled = false;
  }
}

const openWorkspaceSearch = createWorkspaceSearch({
  dialog: document.getElementById('workspace-search'), api, esc, icon, navigate: openWorkspaceResult,
});

async function openWorkspaceResult({ projectId, threadId, messageId }) {
  state.chatTab = 'chat';
  state.detailsOpen = state.prefs.panelPinned && !document.body.classList.contains('narrow');
  state.focusMode = false;
  if (document.body.classList.contains('narrow')) { state.sidebarOpen = false; applyResponsive(); }
  switchView('chat');
  try {
    if (projectId !== state.projectId) await selectProject(projectId, threadId);
    else if (threadId) await selectThread(threadId);
    if (projectId !== state.projectId || state.view !== 'chat') return;
    state.expandedProjectId = projectId;
    renderSidebar();
    if (!messageId || threadId !== state.threadId) return;
    const el = document.getElementById(`msg-${messageId}`);
    if (!el) { toast('未找到原消息，请刷新会话', 'error'); return; }
    const selection = threadSelection;
    selection.highlight = messageId;
    state.followBottom = false;
    el.scrollIntoView({ block: 'center' });
    el.classList.add('flash');
    setTimeout(() => {
      if (selection !== threadSelection || selection.highlight !== messageId) return;
      selection.highlight = null;
      document.getElementById(`msg-${messageId}`)?.classList.remove('flash');
    }, 1800);
  } catch (err) { handleApiError(err); }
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
  const tasks = projectTasks(mem);
  if (!tasks.length) return pending ? '<button class="btn small" data-action="toggle-details">优先事项待确认</button>' : '';
  const done = tasks.filter(task => task.value.status === 'done').length;
  const blocked = tasks.filter(task => task.value.status === 'blocked').length;
  return `<details class="chat-progress" ${threadSelection.progressOpen ? 'open' : ''}>
    <summary><svg class="completion-ring" viewBox="0 0 20 20" aria-hidden="true">
      <circle cx="10" cy="10" r="8" fill="none" stroke="var(--divider)" stroke-width="3"/>
      <circle cx="10" cy="10" r="8" fill="none" stroke="var(--primary)" stroke-width="3" pathLength="${tasks.length}" stroke-dasharray="${done} ${tasks.length}" transform="rotate(-90 10 10)"/></svg>已完成 ${done} / ${tasks.length}
      ${blocked ? `<span class="progress-warning">${uiIcon('alert')} ${blocked} 项阻塞</span>` : ''}${icon('chevdown',16)}</summary>
    <div class="focus-summary">
    <span class="focus-star">${icon('star', 18)}</span>
    <div class="focus-main">
      <div class="focus-label">当前优先事项</div>
      <div class="focus-value">${esc(value)}${pending ? '<span class="badge amber">待确认</span>' : ''}</div>
    </div>
    ${blocked ? `<button class="link-btn" data-action="open-project-tasks" data-filter="blocked">${blocked} 项阻塞</button>` : ''}
    <button class="link-btn focus-link" data-action="open-project-tasks" data-filter="all">查看任务</button>
  </div></details>`;
}

let lastOnboardForm = '';
function renderChat() {
  document.body.classList.toggle('reading', state.view === 'chat' && state.focusMode);
  const root = document.getElementById('view-chat');
  const previousStream = root.querySelector('#msg-streaming');
  const previousDrawer = root.querySelector('.drawer-body');
  const openSections = [...root.querySelectorAll('.drawer-body details')].map(section => section.open);
  const p = currentProject();
  const previousInput = document.getElementById('composer-input');
  const caret = previousInput && previousInput === document.activeElement && previousInput.value === state.composerDraft
    ? [previousInput.selectionStart, previousInput.selectionEnd] : null;
  const box = document.getElementById('messages');
  const prevScroll = box?.dataset.thread === String(state.threadId) && threadSelection.loaded
    ? box.scrollTop : state.chatScrollTop;
  const follow = state.followBottom && (!threadSelection.loaded || state.prefs.followNew !== false);
  const title = sessionTitle();
  document.body.classList.toggle('native-caption', Boolean(BRIDGE));
  const sendEnabled = !!p && !state.sending && !state.activeTurn && !!state.composerDraft.trim();
  if (!state.projects.length) {
    root.innerHTML = welcomeHtml();
    return;
  }
  if (needsOnboarding() || (state.providersError && !state.onboardingDismissed)) {
    const form = onboardingHtml();
    if (root.querySelector('.onboard-overlay')
        && form === lastOnboardForm) return;
    const key = root.querySelector('#ob-key')?.value || '';
    const focus = root.contains(document.activeElement) ? document.activeElement.id : '';
    lastOnboardForm = form;
    root.innerHTML = `<div class="onboard-overlay">${form}</div>`;
    const keyInput = root.querySelector('#ob-key');
    if (keyInput && !state.onboarding?.busy) keyInput.value = key;
    if (focus) document.getElementById(focus)?.focus({ preventScroll: true });
    return;
  }
  ensureMemoriesCache();
  const starting = !state.messages.length && !state.events.length && !state.streaming && !state.sending
    && ![...pendingRequests.values()].some(r => r.threadId === state.threadId);
  root.innerHTML = `
    <div class="chat-page" id="chat-page" data-project="${esc(state.projectId)}">
      <div class="chat-head">
        <button class="icon-btn sidebar-trigger" data-action="toggle-sidebar" aria-label="切换侧栏" title="切换侧栏"><svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><rect x="1.5" y="2.5" width="13" height="11" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.3"/><line x1="6" y1="2.5" x2="6" y2="13.5" stroke="currentColor" stroke-width="1.3"/></svg></button>
        <div class="chat-path"><span class="path-name">${esc(p ? p.name : '未选择项目')}</span></div>
        <details class="thread-menu">
          <summary title="会话菜单 · 专注、处理记录和会话操作" aria-label="会话菜单"><h1 class="chat-title" title="${esc(title)}">${esc(title)}</h1></summary>
          <div class="thread-options">
            <span id="session-usage">${esc(threadUsageLabel())}</span>
            <div class="chat-tabs-row" role="tablist">
          <button class="tab ${state.chatTab === 'chat' ? 'active' : ''}" data-action="chat-tab" data-tab="chat" role="tab" aria-selected="${state.chatTab === 'chat'}">${icon('chat', 15)} 对话</button>
          <button class="tab ${state.chatTab === 'trace' ? 'active' : ''}" data-action="chat-tab" data-tab="trace" role="tab" aria-selected="${state.chatTab === 'trace'}">${icon('clock', 15)} 处理记录${state.events.length ? `<span class="tab-count">${state.events.length}</span>` : ''}</button>
            </div>
            <button class="btn small" id="reading-toggle" data-action="reading-mode">${state.focusMode ? '退出专注' : '专注'}</button>
            <button class="btn small" data-action="chat-overflow" data-popover>会话操作</button>
            <button class="btn small" data-action="nav" data-view="config">模型服务</button>
            <button class="btn small" data-action="nav" data-view="usage">用量统计</button>
            <button class="btn small" data-action="popup-menu" data-menu="app">应用菜单</button>
            <button class="btn small" data-action="popup-menu" data-menu="edit">编辑菜单</button>
          </div>
        </details>
        <div class="chat-title-row">
          <button class="icon-btn quick-theme" data-action="toggle-scheme" aria-label="切换深浅色" title="切换深浅色">${uiIcon('moon')}</button>
          <button class="details-btn ${state.detailsOpen ? 'active' : ''}" data-action="toggle-details" id="details-toggle" aria-label="项目进度与详情" title="项目进度与详情" aria-controls="details-drawer">${uiIcon('pane')} 项目进度</button>
          <button class="leave-reading" data-action="reading-mode">${uiIcon('pane')} 退出专注</button>
        </div>
      </div>
      ${state.chatTab === 'chat' ? `
      <div class="chat-body">
        <div class="messages ${starting ? 'is-start' : ''}" id="messages" data-thread="${esc(state.threadId)}"><div class="msg-col">
          ${starting ? startConversationHtml(state.memories) : focusSummaryHtml() + renderMessages()}
        </div></div>
        <div class="composer-zone">
          <div class="composer">
            <textarea id="composer-input" class="composer-input" aria-label="消息内容" rows="2"
              placeholder="${p ? '继续问安妮，或记录进展…' : '请先添加项目'}"
              ${p ? '' : 'disabled'}>${esc(state.composerDraft)}</textarea>
            <input id="composer-file-picker" type="file" class="hidden" multiple accept=".txt,.md,.markdown,.csv,.json">
            ${composerFilesHtml()}
            ${state.skipTurnMemory && !composerFiles.get(draftKey())?.length ? `<div class="turn-memory-note" role="status">
              本轮只保留聊天记录。<button class="link-btn" data-action="toggle-turn-memory">恢复记忆写入</button>
            </div>` : ''}
            <div class="composer-bar">
              <button class="memory-choice" data-action="toggle-turn-memory" aria-pressed="${!state.skipTurnMemory && !composerFiles.get(draftKey())?.length}" ${composerFiles.get(draftKey())?.length ? 'disabled' : ''}>${uiIcon('brain')}${composerFiles.get(draftKey())?.length || state.skipTurnMemory ? '本轮不记忆' : '记忆开启'}</button>
              <button class="plus-btn" data-action="plus-menu" data-popover aria-label="工具菜单" title="工具菜单">${uiIcon('clip')}</button>
              <button class="model-picker" data-action="picker-open" data-popover aria-label="选择当前模型" title="全应用当前模型"><span class="m-name">${esc(activeModelLabel().replace('未配置模型','默认模型'))}</span>${icon('chevdown', 12)}</button>
              <button class="model-picker thinking-picker" data-action="thinking-open" data-popover aria-label="选择思考程度" title="思考程度（下一轮生效）">${esc(thinkingLabel().replace('思考 · 模型默认','思考默认'))}${icon('chevdown', 12)}</button>
              <span class="kbd-hint">${state.settings.send_key === 'ctrl_enter' ? 'Ctrl+Enter 发送 · Enter 换行' : 'Enter 发送 · Shift+Enter 换行'}</span>
              ${state.activeTurn ? `<button class="send-btn stop" data-action="stop-generation" aria-label="停止生成">停止 ■</button>` : `<button class="send-btn" data-action="send-message" aria-label="发送" title="发送消息" ${sendEnabled ? '' : 'disabled'}>${uiIcon('up')}</button>`}
            </div>
          </div>
        </div>
      </div>` : `
      <div class="trace-list" id="trace-list"><div class="trace-col">${renderTrace()}</div></div>`}
      <button class="new-msg-jump ${follow || state.chatTab !== 'chat' ? 'hidden' : ''}" id="new-msg-jump" data-action="jump-bottom">查看新消息 ↓</button>
      <div class="drawer-shade" data-action="toggle-details"></div>
      <div class="details-drawer ${state.detailsOpen ? 'open' : ''}" id="details-drawer" aria-label="项目详情" aria-hidden="${!state.detailsOpen}">
        <div class="drawer-head"><h3>项目进度</h3>
          <button class="btn small" data-action="pin-details" title="固定或取消固定项目面板" aria-pressed="${state.prefs.panelPinned}">${state.prefs.panelPinned ? '取消固定' : '固定面板'}</button>
          <button class="icon-btn" data-action="toggle-details" aria-label="关闭详情">${uiIcon('closePane')}</button></div>
        <div class="drawer-body">${state.detailsOpen ? drawerHtml() : ''}</div>
      </div>
    </div>`;
  // 滚动位置：跟随底部则贴底；上翻阅读则保留位置
  applyCompact();
  if (previousStream && !state.streaming && previousStream.closest('#messages')?.dataset.thread === String(state.threadId)
      && state.messages.at(-1)?.role === 'assistant') {
    document.getElementById('msg-' + state.messages.at(-1).id)?.classList.add('just-finished');
  }
  if (state.detailsOpen && previousDrawer && previousDrawer.closest('#chat-page')?.dataset.project === String(state.projectId)) {
    root.querySelectorAll('.drawer-body details').forEach((section, i) => {
      if (i < openSections.length) section.open = openSections[i];
    });
    root.querySelector('.drawer-body').scrollTop = previousDrawer.scrollTop;
  }
  const nb = document.getElementById('messages');
  if (nb) {
    if (threadSelection.highlight) document.getElementById(`msg-${threadSelection.highlight}`)?.classList.add('flash');
    if (follow && !nb.classList.contains('is-start')) nb.scrollTop = nb.scrollHeight;
    else if (prevScroll != null) nb.scrollTop = Math.min(prevScroll, nb.scrollHeight);
    if (state.messages.length) threadSelection.loaded = true;
    const jump = document.getElementById('new-msg-jump');
    if (jump) jump.classList.toggle('hidden', nb.scrollTop + nb.clientHeight >= nb.scrollHeight - 48);
  }
  const tl = document.getElementById('trace-list');
  if (tl && state.traceScrollTop != null) tl.scrollTop = state.traceScrollTop;
  const ta = document.getElementById('composer-input');
  if (ta) {
    autosizeComposer(ta);
    if ((caret || state.composerFocused) && !ta.disabled && !ta.closest('[inert]') && !document.querySelector('dialog[open]')) {
      ta.focus({ preventScroll: true });
      ta.setSelectionRange(...(caret || [ta.value.length, ta.value.length]));
    }
  }
  applyCompact();
}

function autosizeComposer(ta) {
  ta.style.height = 'auto';
  const h = Math.min(ta.scrollHeight, 148);
  ta.style.height = `${Math.max(h, 44)}px`;
  ta.style.overflowY = ta.scrollHeight > 148 ? 'auto' : 'hidden';
}

function updateComposerControls() {
  const btn = document.querySelector('[data-action="send-message"]');
  if (btn) btn.disabled = !(currentProject() && !state.sending && state.composerDraft.trim());
}

function replyContent(content) {
  // 仅把有明确日期前缀的任务列表排成双列，保留原始 Markdown。
  return mdToHtml(content).replace(/<li>(今天|明早|明天|后天|今晚|本周|下周)[：:　 ]+([^<]+)<\/li>/g,
    '<li class="dated-line"><span>$1</span>$2</li>');
}

function replyNextStep(message) {
  if (message !== state.messages.at(-1) || state.streaming || state.activeTurn) return '';
  if (!state.memories || state.taskLoadError) return '';
  const remaining = projectTasks(state.memories).filter(t => t.value.status !== 'done');
  if (!remaining.length) return '';
  const blocked = remaining.find(t => t.value.status === 'blocked');
  return `<div class="reply-next">
    <button class="link-btn next-tasks" data-action="open-project-tasks" data-filter="open">查看剩余任务 ↗</button>
    ${blocked ? `<button class="link-btn next-draft" data-action="task-followup" data-id="${esc(blocked.id)}">帮我起草催办消息 ↵</button>` : ''}
  </div>`;
}

function renderMessages() {
  if (!state.threadId) return '';
  const details = threadEventDetails();
  const eventByMessage = new Map();
  const requestIds = new Set();
  const orphans = [];
  for (const item of details) {
    const messageId = item.reply?.id || item.event.source_message_id;
    requestIds.add(item.event.request_id);
    if (messageId) eventByMessage.set(messageId, item);
    else orphans.push(item);
  }
  let html = '';
  for (const m of state.messages) {
    const item = eventByMessage.get(m.id);
    if (m.role === 'user') {
      html += `
        <div class="msg user" id="msg-${esc(m.id)}">
          <div class="user-surface">${esc(m.content)}</div>
          <div class="msg-role-time"><span>${esc(fmtClock(m.created_at))}</span></div>
        </div>`;
    } else {
      html += `
        <div class="msg assistant" id="msg-${esc(m.id)}">
          <div class="annie-head"><img src="${MASCOT}" alt=""><span class="a-name">安妮</span><span class="a-time">${esc(fmtClock(m.created_at))}</span></div>
          ${receiptsHtmlFor(m.id)}
          <div class="md-body">${replyContent(m.content)}</div>
          ${replyNextStep(m)}
          <div class="msg-actions">
            <button class="msg-action-btn" data-action="copy-message" data-message-id="${esc(m.id)}" aria-label="复制回复" title="复制">${icon('copy', 14)}</button>
            <button class="link-btn" data-action="quote-message" data-message-id="${esc(m.id)}">引用</button>
            ${item?.event.source_message_id ? `<button class="link-btn" data-action="revise-message"
              data-message-id="${esc(item.event.source_message_id)}">编辑后重发</button>
              <button class="link-btn" data-action="regenerate-message"
                data-message-id="${esc(item.event.source_message_id)}" ${state.activeTurn || state.sending ? 'disabled' : ''}>重新生成</button>` : ''}
            ${item ? `<button class="link-btn" data-action="msg-source" data-event-id="${esc(item.event.id)}">来源</button>` : ''}
            ${state.prefs.showUsage ? usageHtmlFor(m.id) : ''}
          </div>
        </div>`;
    }
    if (item && item.phase !== 'noop') html += eventRowHtml(item);
  }
  for (const item of orphans) {
    if (item.phase !== 'noop') html += eventRowHtml(item);
  }
  if (state.streaming && state.streaming.turnId) {
    const text = state.streaming.text || '';
    html += `<div class="msg assistant streaming" id="msg-streaming">
      <div class="annie-head" role="status"><img src="${MASCOT}" alt=""><span class="a-name">安妮</span><span class="a-time">正在回复…</span></div>
      <div class="md-body">${text ? mdToHtml(text) : '<span class="typing-dots">正在生成…</span>'}</div>
    </div>`;
  }
  for (const [rid, p] of pendingRequests) {
    if (p.kind !== 'chat' || p.threadId !== state.threadId) continue;
    if (p.phase === 'unconfirmed') {
      html += `<div class="panel-row expanded">
        <div class="panel-head"><span class="status-icon mute">…</span>
          <span class="panel-summary">发送结果待确认 · ${esc(p.content)}</span></div>
        <div class="panel-body"><button class="btn small" data-action="retry-pending-send" data-request-id="${esc(rid)}" ${state.sending ? 'disabled' : ''}>重试（沿用原请求）</button></div>
      </div>`;
    } else if (!requestIds.has(rid)) {
      html += '<div class="typing">安妮正在处理…</div>';
    }
  }
  return html;
}

function usageHtmlFor(messageId) {
  const u = usageForMessage(messageId);
  if (!u) return '';
  if (!u.usage_reported) return '<span class="msg-usage muted">用量未报告</span>';
  const bits = [`用量 ${u.total_tokens} tok`];
  if (u.hit_rate != null) bits.push(`缓存命中 ${u.hit_rate}%`);
  if (u.thinking_level) bits.push(`思考 ${u.thinking_level}`);
  bits.push(`${u.seconds}s`);
  return `<details class="msg-usage muted"><summary>用量</summary>${esc(bits.join(' · '))}</details>`;
}

function activeModelLabel() {
  const a = state.activeModel;
  if (!a || !a.provider_id) return '未配置模型';
  const p = (state.providers || []).find((x) => x.id === a.provider_id);
  return `${p ? p.name : a.provider_id} / ${a.model_id}`;
}

function chatEventDetail(event, turn, reply) {
  let phase = event.status;
  if (phase === 'pending') {
    if (reply && turn?.status === 'judged') phase = 'noop';
    else if (reply && turn?.status === 'failed') phase = 'extraction_failed';
    else if (reply) phase = 'extracting';
    else if (turn ? turn.status === 'failed' : event.result?.last_error) phase = 'reply_failed';
    else phase = 'replying';
  }
  return { event, turn, reply, phase };
}

function threadEventDetails({ events = [], turns = [], messages = [] } = state) {
  const turnsByEvent = new Map(turns.map((t) => [t.event_id, t]));
  const replies = new Map(messages.filter((m) => m.role === 'assistant').map((m) => [m.id, m]));
  return events.map((event) => {
    const turn = turnsByEvent.get(event.id);
    const replyId = turn ? turn.reply_message_id
      : event.status !== 'pending' ? event.result?.assistant_message_id : null;
    return chatEventDetail(event, turn, replies.get(replyId));
  });
}

function eventSummary({ event: ev, phase }) {
  const result = ev.result || {};
  switch (phase) {
    case 'applied': {
      const first = (result.applied || [])[0];
      return first ? valueSummary(first.kind, first.value) : `已写入 ${(result.applied || []).length} 项记忆更新`;
    }
    case 'noop': return '本次没有项目记忆变更';
    case 'needs_clarification': return (result.clarification && result.clarification.question) || '需要进一步确认';
    case 'resolved': return `已解决${result.clarification && result.clarification.question ? `：${result.clarification.question}` : ''}`;
    case 'replying': return '安妮正在回复…';
    case 'extracting': return '正在提取记忆…';
    case 'reply_failed': return '回复失败';
    case 'extraction_failed': return '记忆提取失败';
    case 'conflict': return '这条记忆已更新';
    default: return EVENT_STATUS_ZH[phase] || phase;
  }
}

function eventIconInfo(phase) {
  switch (phase) {
    case 'applied': case 'resolved': return { cls: 'ok', glyph: '✓', badge: 'green' };
    case 'needs_clarification': return { cls: 'warn', glyph: '?', badge: 'amber' };
    case 'conflict': return { cls: 'warn', glyph: '⚠', badge: 'amber' };
    case 'reply_failed': case 'extraction_failed': return { cls: 'err', glyph: '!', badge: 'red' };
    case 'replying': case 'extracting': return { cls: 'mute', glyph: '…', badge: 'gray' };
    default: return { cls: 'mute', glyph: '–', badge: 'gray' };
  }
}

function eventExpanded(id, phase) {
  if (state.collapsedEvents.has(id)) return false;
  return state.expandedEvents.has(id) || DEFAULT_EXPAND.has(phase);
}

function eventRowHtml(item) {
  const { event: ev, phase } = item;
  const expanded = eventExpanded(ev.id, phase);
  const info = eventIconInfo(phase);
  const result = ev.result || {};
  const firstApplied = (result.applied || [])[0];
  const rowCls = phase === 'needs_clarification' ? 'clarify'
    : phase === 'conflict' ? 'conflict' : info.cls === 'err' ? 'failed' : '';
  return `<div class="panel-row ${rowCls} ${expanded ? 'expanded' : ''}" id="event-${esc(ev.id)}">
    <div class="panel-head">
      <button class="panel-toggle" data-action="toggle-event" data-event-id="${esc(ev.id)}" aria-expanded="${expanded}">
        <span class="status-icon ${info.cls}">${info.glyph}</span>
        ${phase === 'needs_clarification' ? '<span class="badge amber">需要确认</span>' : ''}
        <span class="panel-summary">${esc(eventSummary(item))}</span>
        <span class="panel-time">${esc(fmtClock(ev.handled_at || ev.created_at))}</span>
        <span class="panel-chevron">${icon('chevdown', 14)}</span>
      </button>
      ${firstApplied ? `<button class="link-btn" data-action="open-item-source" data-item-id="${esc(firstApplied.item_id)}" data-version="${esc(firstApplied.version)}">查看来源›</button>` : ''}
    </div>
    ${expanded ? `<div class="panel-body">${eventBodyHtml(item)}</div>` : ''}
  </div>`;
}

function eventBodyHtml({ event: ev, phase }) {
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
  if (phase === 'needs_clarification' && result.clarification) {
    const c = result.clarification;
    html += `<div class="clarify-q">${esc(c.question)}</div>
      <div class="clarify-options">${(c.options || []).map((o) =>
        `<button class="option-btn" data-action="clarify-option" data-event-id="${esc(ev.id)}" data-label="${esc(o.label)}" ${state.sending ? 'disabled' : ''}>${esc(o.label)}</button>`).join('')}</div>
      <div class="clarify-input-row">
        <input type="text" id="clarify-input-${esc(ev.id)}" placeholder="也可以直接输入回答…" aria-label="补答输入">
        <button class="btn small primary" data-action="clarify-submit" data-event-id="${esc(ev.id)}" ${state.sending ? 'disabled' : ''}>提交补答</button>
      </div>`;
  } else if (phase === 'resolved') {
    html += `<div class="resolved-note">✓ 已解决${result.resolved_by_event_id ? '（已补答）' : ''}</div>`;
  } else if (phase === 'extraction_failed' || phase === 'reply_failed') {
    const err = result.last_error;
    const extraction = phase === 'extraction_failed';
    html += `<div class="error-note">${esc(err?.message || (err ? errorText(err) : '可重试此操作。'))}${err?.code ? `（${esc(err.code)}）` : ''}</div>
      ${extraction ? `<button class="btn small" data-action="retry-extraction" data-event-id="${esc(ev.id)}">重试提取</button>`
        : `<button class="btn small" data-action="retry-chat" data-event-id="${esc(ev.id)}" ${state.sending ? 'disabled' : ''}>重试（沿用原请求）</button>`}`;
  } else if (phase === 'conflict') {
    const c = result.conflict || {};
    html += `<div class="conflict-note"><strong>这条记忆已更新</strong>（当前 v${esc(c.current_version)}）：${esc(valueSummary(c.kind, c.current_value))}</div>
      <button class="btn small" data-action="nav" data-view="memory">去记忆面板查看</button>`;
  } else if (phase === 'noop') {
    html += '<div class="small-text muted">本次没有项目记忆变更。</div>';
  }
  if (ev.source_message_id) {
    html += `<div style="margin-top:8px"><button class="link-btn" data-action="goto-source-message" data-message-id="${esc(ev.source_message_id)}">查看来源消息</button></div>`;
  }
  return html || '<div class="small-text muted">无明细。</div>';
}

/* 事件详情弹窗（静态，避免与页面输入框 id 冲突） */
function eventDetailStaticHtml({ event: ev, phase }) {
  const result = ev.result || {};
  let html = `<div class="small-text muted" style="margin-bottom:8px">
    <span class="badge ${eventIconInfo(phase).badge}">${esc(EVENT_STATUS_ZH[phase] || phase)}</span>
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
  if (result.last_error && (phase === 'reply_failed' || phase === 'extraction_failed')) {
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
  return threadEventDetails().map((item) => {
    const { event: ev, phase } = item;
    const expanded = state.traceExpanded.has(ev.id);
    const info = eventIconInfo(phase);
    return `<div class="trace-item">
      <button class="trace-head" data-action="toggle-trace" data-event-id="${esc(ev.id)}" aria-expanded="${expanded}">
        <span class="status-icon ${info.cls}">${info.glyph}</span>
        <span class="badge ${info.badge}">${esc(EVENT_STATUS_ZH[phase] || phase)}</span>
        <span class="t-sum">${esc(eventSummary(item))}</span>
        <span class="t-time">${esc(fmtTime(ev.created_at))}</span>
        <span class="panel-chevron">${icon('chevdown', 14)}</span>
      </button>
      ${expanded ? `<div class="trace-body">${eventBodyHtml(item)}</div>` : ''}
    </div>`;
  }).join('');
}

// ---------- 详情抽屉：项目上下文 ----------

function drawerHtml() {
  const p = currentProject();
  if (!p) return '<div class="empty-tip">尚未选择项目。</div>';
  const mem = state.memories;
  const focus = mem && mem.items.find((i) => i.kind === 'focus');
  const recent = mem ? [...mem.items].sort((a, b) => b.valid_from - a.valid_from).slice(0, 5) : [];
  const clarify = state.events.filter((e) => e.status === 'needs_clarification');
  return `
    ${taskPanelHtml()}
    <details class="drawer-section" ${focusPendingClarification() ? 'open' : ''}><summary>当前优先事项</summary>
      <div class="drawer-item">${focus ? esc(valueSummary('focus', focus.value)) : '（暂无记录）'}
        ${focusPendingClarification() ? '<span class="badge amber" style="margin-left:6px">待确认</span>' : ''}
        <div style="margin-top:6px"><button class="link-btn" data-action="nav" data-view="memory">打开项目记忆</button></div>
      </div>
    </details>
    <details class="drawer-section"><summary>近期记忆变更</summary>
      ${recent.length ? recent.map((it) => `
        <div class="drawer-item">${kindBadge(it.kind)} ${esc(valueSummary(it.kind, it.value))}
          <div class="muted" style="margin-top:4px">${esc(fmtTime(it.valid_from))}
            <button class="link-btn" data-action="open-item-source" data-item-id="${esc(it.id)}" data-version="${esc(it.version)}">来源</button></div>
        </div>`).join('') : '<div class="drawer-item muted">暂无记忆变更。</div>'}
    </details>
    <details class="drawer-section" ${clarify.length ? "open" : ""}><summary>未解澄清（${clarify.length}）</summary>
      ${clarify.length ? clarify.map((ev) => `
        <div class="drawer-item">${esc((ev.result && ev.result.clarification && ev.result.clarification.question) || '需要进一步确认')}
          <div style="margin-top:6px"><button class="link-btn" data-action="locate-event" data-event-id="${esc(ev.id)}">定位到对话</button></div>
        </div>`).join('') : '<div class="drawer-item muted">没有待澄清事项。</div>'}
    </details>
    <details class="drawer-section"><summary>上下文监控</summary><div id="context-section">
      ${state.contextMonitor ? `
        <div class="small-text muted" style="margin-bottom:6px">本轮注入 ${state.contextMonitor.injected.length} 条</div>
        ${state.contextMonitor.injected.map((c) => `<div class="drawer-item">${esc(c.text)}
          <div class="muted" style="margin-top:4px">${esc(DIMENSION_ZH[c.dimension] || c.dimension)} · 强度 ${esc(c.strength)}
            ${c.source_message_id ? `<button class="link-btn" data-action="goto-source-message" data-message-id="${esc(c.source_message_id)}">来源</button>` : ''}</div></div>`).join('') || '<div class="drawer-item muted">本轮无注入。</div>'}
        <div class="small-text muted" style="margin:8px 0 6px">未召回 ${state.contextMonitor.not_recalled.length} 条</div>
        ${state.contextMonitor.not_recalled.map((c) => `<div class="drawer-item muted">${esc(c.text)}
          <div class="muted" style="margin-top:4px">${esc(c.reason)}</div></div>`).join('') || '<div class="drawer-item muted">无。</div>'}
        <div style="margin-top:6px"><button class="link-btn" data-action="ctx-refresh">刷新</button></div>`
        : '<div class="drawer-item muted">加载中… <button class="link-btn" data-action="ctx-refresh">刷新</button></div>'}
    </div></details>`;
}

async function loadContextMonitor() {
  if (!state.threadId) { state.contextMonitor = null; return; }
  const selection = threadSelection;
  const lastUser = [...state.messages].reverse().find((m) => m.role === 'user');
  const query = lastUser ? lastUser.content : '';
  const request = api(`/api/profile/context?thread_id=${selection.id}&query=${encodeURIComponent(query)}`);
  selection.contextRequest = request;
  try {
    const data = await request;
    if (selection === threadSelection && selection.contextRequest === request) {
      state.contextMonitor = {
        ...data,
        injected: Array.isArray(data.injected) ? data.injected : [],
        not_recalled: Array.isArray(data.not_recalled) ? data.not_recalled : [],
      };
      if (state.detailsOpen && state.view === 'chat') {
        const monitor = document.getElementById('context-section');
        if (monitor) {
          const temp = document.createElement('template');
          temp.innerHTML = drawerHtml();
          monitor.replaceChildren(...temp.content.querySelector('#context-section').childNodes);
        }
      }
    }
  } catch (_) { /* 等待后续刷新 */ }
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

let graphSearchTimer = null;

function rememberedMemoryView(pid) {
  const view = state.memViewByProject[pid];
  return ['tasks', 'list', 'review', 'profile', 'graph'].includes(view) ? view : 'tasks';
}

function renderMemory() {
  const root = document.getElementById('view-memory');
  const p = currentProject();
  if (!p && state.memScope === 'project') { state.memScope = 'personal'; }
  const active = state.memView;
  const tabs = [['tasks', '任务'], ['list', '列表'], ['review', '待审核'], ['profile', '画像'], ['graph', '关系图']];
  const head = `<div class="page-head"><h2>项目记忆</h2>
    <span class="muted">${esc(p?.name || '未选择项目')}</span>
    <span class="spacer"></span>
    <button class="btn small primary" data-action="mem-add-focus" ${active === 'tasks' && p ? 'data-kind="task"' : ''}>${active === 'tasks' && p ? '添加任务' : '添加记忆'}</button>
    <button class="btn small" data-action="${active === 'graph' ? 'graph-refresh' : 'mem-refresh'}">刷新</button></div>`;
  const nav = `<nav class="memory-nav" aria-label="记忆视图">${tabs.map(([id, label]) =>
    `<button class="btn small" data-action="mem-view" data-view="${id}" aria-pressed="${id === active}">${label}</button>`).join('')}</nav>`;
  if (active === 'graph') {
    const graph = root.querySelector('.graph-page');
    if (graph && graph.dataset.project === String(state.projectId)) {
      graph.querySelector('.filter-count').textContent = Number(!!state.graphKind) + Number(state.graphStatus !== 'active');
      const activeFilter = graph.querySelector('.graph-filters :focus');
      graph.querySelector('.graph-filters').innerHTML = graphFiltersHtml();
      if (activeFilter) {
        const items = [...graph.querySelectorAll('.graph-filters button')];
        const match = items.find(node => node.dataset.action === activeFilter.dataset.action &&
          node.dataset.kind === activeFilter.dataset.kind && node.dataset.status === activeFilter.dataset.status &&
          node.dataset.scope === activeFilter.dataset.scope);
        (match || graph.querySelector('summary')).focus({preventScroll:true});
      }
      graph.querySelector('.graph-body').innerHTML = memoryGraphHtml();
    } else {
      root.innerHTML = head + nav + `<div class="graph-page" data-project="${esc(state.projectId)}">
        <div class="graph-toolbar">
          <input type="search" id="graph-query" class="mem-search" aria-label="搜索节点" placeholder="搜索节点" value="${esc(state.graphQuery)}">
          <details class="graph-options"><summary class="btn small">筛选 <span class="filter-count">${Number(!!state.graphKind) + Number(state.graphStatus !== 'active')}</span></summary>
            <div class="graph-filters">${graphFiltersHtml()}</div></details>
        </div><div class="graph-body">${memoryGraphHtml()}</div></div>`;
    }
    return;
  }
  const previous = root.querySelector('.page-scroll');
  const identity = `${state.projectId}:${active}`;
  const scrollTop = previous?.dataset.identity === identity ? previous.scrollTop : 0;
  let body;
  if (active === 'tasks') body = taskListHtml();
  else if (active === 'review') body = reviewSuggestionsHtml();
  else if (active === 'profile') body = profileSectionHtml();
  else body = learningHtml() + reviewSuggestionsHtml() + profileSectionHtml() + savedMemorySectionHtml();
  root.innerHTML = head + nav + `<div class="page-scroll" data-identity="${esc(identity)}">
    <div class="page-col memory-sections">${body}</div></div>`;
  root.querySelector('.page-scroll').scrollTop = scrollTop;
}

/* ---------- 记忆关系图 ---------- */

let graphRequest = 0;
async function loadMemoryGraph() {
  const request = ++graphRequest;
  state.graphLoading = true; state.graphError = '';
  if (state.view === 'memory' && state.memView === 'graph') renderMemory();
  try {
    const params = new URLSearchParams({
      scope: state.memScope, status: state.graphStatus, limit: '160' });
    if (state.memScope === 'project' && state.projectId) params.set('project_id', state.projectId);
    if (state.graphKind) params.set('kind', state.graphKind);
    if (state.graphQuery) params.set('q', state.graphQuery);
    if (state.graphFocus) params.set('focus', state.graphFocus);
    const graph = await api(`/api/memory/graph?${params.toString()}`);
    if (request === graphRequest) state.graph = graph;
  } catch (err) {
    if (request === graphRequest) state.graphError = err.message || '图加载失败';
  } finally {
    if (request === graphRequest) {
      state.graphLoading = false;
      if (state.view === 'memory' && state.memView === 'graph') renderMemory();
    }
  }
}

function memoryGraphHtml() {
  if (state.graphError) {
    return `<div class="empty-tip">关系图加载失败：${esc(state.graphError)}<br>
      <button class="btn small" data-action="graph-refresh">重试</button></div>`;
  }
  if (!state.graph) {
    return '<div class="empty-tip" role="status">正在加载记忆关系图…</div>';
  }
  const focus = state.graphFocus;
  const fullGraph = state.graph;
  const neighbors = new Set([focus]);
  for (const e of fullGraph.edges) {
    if (e.source === focus) neighbors.add(e.target);
    if (e.target === focus) neighbors.add(e.source);
  }
  const local = document.body.classList.contains('narrow') && fullGraph.nodes.some(n => n.id === focus);
  const g = local ? { ...fullGraph, nodes: fullGraph.nodes.filter(n => neighbors.has(n.id)) } : fullGraph;
  const pos = graphLayout(g);
  const v = state.graphView;
  const nodeById = new Map(g.nodes.map((n) => [n.id, n]));
  const edges = g.edges.map((e) => {
    const a = pos[e.source], b = pos[e.target];
    if (!a || !b) return '';
    const cls = e.type === 'manual' ? 'manual' : e.type === 'source' ? 'source'
      : e.type === 'focus' ? 'focus' : 'system';
    const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
    const label = e.type === 'manual' || e.type === 'focus'
      ? `<text class="edge-label" x="${mx}" y="${my - 4}">${esc(e.label || '')}</text>` : '';
    return `<g class="graph-edge ${cls}" data-action="graph-edge" data-edge-id="${esc(e.id)}">
      <line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"></line>${label}</g>`;
  }).join('');
  const nodes = g.nodes.map((n) => {
    const pt = pos[n.id];
    if (!pt) return '';
    const dim = focus && !neighbors.has(n.id) ? ' dim' : '';
    return `<g class="graph-node ${esc(n.type)} ${esc(n.kind || '')} ${esc(n.status)}${dim}"
        transform="translate(${pt.x},${pt.y})" data-action="graph-node" data-node-id="${esc(n.id)}"
        aria-label="${esc(n.title)}" tabindex="0" role="button"><title>${esc(n.title)}</title>
      <rect x="-78" y="-27" width="156" height="54" rx="12"></rect>
      <text class="node-title" y="-3">${esc((n.title || '').slice(0, 16))}</text>
      <text class="node-sub" y="16">${esc(nodeSub(n))}</text>
    </g>`;
  }).join('');
  const drawer = focus && nodeById.has(focus) ? graphDetailHtml(g, nodeById) : '';
  const coordinates = Object.values(pos);
  const left = Math.min(-130, ...coordinates.map(p => p.x - 110));
  const right = Math.max(130, ...coordinates.map(p => p.x + 110));
  const top = Math.min(-95, ...coordinates.map(p => p.y - 55));
  const bottom = Math.max(95, ...coordinates.map(p => p.y + 55));
  return `<div class="graph-canvas" id="graph-canvas" aria-busy="${state.graphLoading}">
    <svg viewBox="${left} ${top} ${right - left} ${bottom - top}" preserveAspectRatio="xMidYMid meet">
      <g transform="translate(${v.x},${v.y}) scale(${v.k})">${edges}${nodes}</g>
    </svg>
    <div class="graph-tools">
      <button class="btn small" data-action="graph-zoom" data-delta="0.15">放大</button>
      <button class="btn small" data-action="graph-zoom" data-delta="-0.15">缩小</button>
      <button class="btn small" data-action="graph-fit">适配</button>
      ${focus ? '<button class="btn small" data-action="graph-clear-focus">全图</button>' : ''}
    </div>
    ${local ? '<div class="graph-notice">当前节点与直接关联</div>' :
      g.truncated ? '<div class="graph-notice">仅显示部分节点，请缩小筛选范围或切换列表。</div>' : ''}
    ${!g.nodes.length ? '<div class="graph-notice">当前筛选下没有记忆节点。</div>' : ''}
  </div>${drawer}`;
}

function graphFiltersHtml() {
  const kinds = [['', '全部类型'], ['task', '任务'], ['focus', '优先事项'],
                 ['decision', '决定'], ['report_preference', '周报偏好']];
  if (state.memScope === 'personal') kinds.splice(0, kinds.length,
    ['', '全部'], ['preference', '偏好'], ['habit', '习惯'], ['goal', '目标'],
    ['fact', '事实'], ['experience', '经历']);
  return `
      <button class="chip ${state.memScope === 'project' ? 'active' : ''}" data-action="mem-scope" data-scope="project">项目记忆</button>
      <button class="chip ${state.memScope === 'personal' ? 'active' : ''}" data-action="mem-scope" data-scope="personal">个人画像</button>
      ${kinds.map(([k, l]) => `<button class="chip ${state.graphKind === k ? 'active' : ''}" data-action="graph-kind" data-kind="${k}">${l}</button>`).join('')}
      <button class="chip ${state.graphStatus === 'active' ? 'active' : ''}" data-action="graph-status" data-status="active">有效</button>
      <button class="chip ${state.graphStatus === 'archived' ? 'active' : ''}" data-action="graph-status" data-status="archived">已归档</button>
      <button class="chip ${state.graphStatus === 'pending' ? 'active' : ''}" data-action="graph-status" data-status="pending">待审核</button>
      `;
}

function nodeSub(n) {
  const kindZh = { task: '任务', focus: '优先事项', decision: '决定',
                   report_preference: '周报偏好', preference: '偏好', habit: '习惯',
                   goal: '目标', fact: '事实', experience: '经历' };
  const statusZh = { active: '有效', archived: '已归档', pending: '待审核', source: '来源' };
  const bits = n.type === 'message' ? ['聊天原话'] : [kindZh[n.kind] || n.type, statusZh[n.status] || n.status];
  if (n.meta && n.meta.progress) {
    bits.push({ todo: '待办', doing: '进行中', blocked: '阻塞', done: '完成',
                cancelled: '取消' }[n.meta.progress] || n.meta.progress);
  }
  if (n.version) bits.push('v' + n.version);
  return bits.join(' · ');
}

function graphLayout(g) {
  const groups = { focus: [], task: [], other: [], profile: [], review: [], message: [] };
  for (const n of g.nodes) {
    if (n.type === 'message') groups.message.push(n);
    else if (n.type === 'profile') groups.profile.push(n);
    else if (n.type === 'review') groups.review.push(n);
    else if (n.kind === 'focus') groups.focus.push(n);
    else if (n.kind === 'task') groups.task.push(n);
    else groups.other.push(n);
  }
  const pos = Object.create(null);
  let row = 0;
  for (const nodes of Object.values(groups)) {
    const columns = Math.min(5, Math.ceil(Math.sqrt(nodes.length * 1.6)));
    for (const [index, node] of nodes.entries()) {
      const rowStart = Math.floor(index / columns) * columns;
      const rowLength = Math.min(columns, nodes.length - rowStart);
      pos[node.id] = { x: (index % columns - (rowLength - 1) / 2) * 184,
        y: (row + Math.floor(index / columns)) * 82 };
    }
    if (nodes.length) row += Math.ceil(nodes.length / columns);
  }
  return pos;
}

function graphDetailHtml(g, nodeById) {
  const id = state.graphFocus;
  if (!id || !nodeById.has(id)) {
    return `<div class="graph-detail empty"><div class="small-text muted">
      点击节点查看状态、版本、来源与关联；点击手动连线可移除关联。<br>
      共 ${g.nodes.length} 个节点 · ${g.edges.length} 条连线${g.truncated ? ' · 已截断' : ''}</div></div>`;
  }
  const n = nodeById.get(id);
  const rels = g.edges.filter((e) => e.source === id || e.target === id);
  const relHtml = rels.map((e) => {
    const otherId = e.source === id ? e.target : e.source;
    const other = nodeById.get(otherId);
    return `<div class="graph-rel">${e.type === 'manual' ? '手动关联' : e.label || e.type}
      · <button class="link-btn" data-action="graph-node" data-node-id="${esc(otherId)}">${esc((other && other.title) || otherId)}</button>
      ${e.type === 'manual' ? `<button class="btn small danger" data-action="graph-relation-remove" data-relation-id="${esc(e.relation_id)}">移除</button>` : ''}</div>`;
  }).join('');
  const isMemory = n.type === 'memory';
  const isProfile = n.type === 'profile';
  const itemId = n.meta && (n.meta.item_id || n.meta.claim_id);
  return `<div class="graph-detail">
    <div class="graph-detail-head">
      <span class="badge ${n.status === 'active' ? 'green' : n.status === 'pending' ? 'amber' : 'gray'}">${esc(nodeSub(n))}</span>
      <span class="small-text muted">${esc(n.id)}</span>
    </div>
    <h3>${esc(n.title || '')}</h3>
    <div class="small-text muted">作用范围：${n.scope === 'personal' ? '个人跨会话' : '本项目'}${n.version ? ` · 版本 v${esc(n.version)}` : ''}</div>
    <div class="graph-rel-list">${relHtml || '<div class="small-text muted">暂无关联</div>'}</div>
    <div class="config-actions">
      ${isMemory ? `<button class="btn small" data-action="mem-edit" data-item-id="${esc(itemId)}">编辑</button>
        <button class="btn small" data-action="mem-history" data-item-id="${esc(itemId)}">历史</button>
        <button class="btn small" data-action="mem-source" data-item-id="${esc(itemId)}">来源</button>
        <button class="btn small danger" data-action="mem-archive" data-item-id="${esc(itemId)}">归档</button>` : ''}
      ${isProfile ? `<button class="btn small" data-action="profile-edit" data-id="${esc(itemId)}">编辑</button>
        <button class="btn small" data-action="profile-history" data-id="${esc(itemId)}">历史</button>
        <button class="btn small danger" data-action="profile-archive" data-id="${esc(itemId)}">归档</button>` : ''}
      ${(isMemory || isProfile) ? `<button class="btn small" data-action="graph-expand-focus">展开来源</button>
        <button class="btn small primary" data-action="graph-add-relation">添加关联</button>` : ''}
      <button class="btn small" data-action="graph-clear-focus">取消聚焦</button>
    </div>
  </div>`;
}

function openGraphRelationModal() {
  const g = state.graph || { nodes: [] };
  const id = state.graphFocus;
  const target = g.nodes.find((n) => n.id === id);
  if (!target) return;
  const candidates = g.nodes.filter((n) => (n.type === 'memory' || n.type === 'profile')
    && n.id !== id && n.status === 'active');
  state.relationDraft = { left: target, note: '' };
  pushModal(`添加关联 · ${target.title || target.id}`, `
    <label class="field"><span>关联到</span>
      <select id="relation-target">
        ${candidates.map((n) => `<option value="${esc(n.id)}">${esc(n.title || n.id)} · ${esc(nodeSub(n))}</option>`).join('')}
      </select></label>
    <label class="field"><span>备注（可空）</span><input type="text" id="relation-note" maxlength="200"></label>
    <p class="small-text muted">同一范围的两条有效记忆；重复或反向添加会复用同一条关联。</p>`,
    `<button class="btn" data-action="modal-close">取消</button>
     <button class="btn primary" data-action="graph-relation-submit">保存关联</button>`);
}

async function submitGraphRelation() {
  const targetSel = document.getElementById('relation-target');
  const note = (document.getElementById('relation-note') || {}).value || '';
  const left = state.relationDraft && state.relationDraft.left;
  if (!targetSel || !left) return;
  const rightId = targetSel.value;
  const [rt, ri] = rightId.split(':');
  const [lt, li] = left.id.split(':');
  try {
    await api('/api/memory/relations', { method: 'POST', body: {
      scope: state.memScope,
      project_id: state.memScope === 'project' ? state.projectId : null,
      left: { type: lt, id: Number(li) },
      right: { type: rt, id: Number(ri) },
      note, request_id: crypto.randomUUID(),
    } });
    closeAllModals();
    toast('已添加手动关联', 'success');
    await loadMemoryGraph();
  } catch (err) { handleApiError(err); }
}

async function removeGraphRelation(relationId) {
  try {
    await api(`/api/memory/relations/${relationId}`, { method: 'DELETE' });
    toast('已移除关联', 'success');
    await loadMemoryGraph();
  } catch (err) { handleApiError(err); }
}

function profileSectionHtml() {
  return `<div class="card mem-section" id="mem-profile">
    <div class="mem-title" style="justify-content:space-between">
      <h3 style="margin:0;font-size:14px">用户画像 · ${state.profileClaims.length}</h3>
      <span class="small-text muted">跨会话偏好/习惯/目标/事实</span>
    </div>
    ${renderProfileTab()}
  </div>`;
}

function savedMemorySectionHtml() {
  const filters = [['project', '本项目记录'], ['decision', '项目决定'], ['personal', '个人画像'],
                   ['active', '有效'], ['archived', '已归档']];
  return `<div class="card mem-section" id="mem-saved">
    <div class="mem-title" style="justify-content:space-between">
      <h3 style="margin:0;font-size:14px">已保存记忆</h3>
      <span class="small-text muted">按更新时间倒序</span>
    </div>
    <div class="mem-filters">
      ${filters.map(([k, label]) => `<button class="chip ${state.memFilter === k ? 'active' : ''}"
        data-action="mem-filter" data-filter="${k}">${label}</button>`).join('')}
      <input type="text" id="mem-query" class="mem-search" placeholder="搜索记忆标题或内容"
        value="${esc(state.memQuery)}">
    </div>
    ${renderMemoryItems()}
  </div>`;
}

function addMemorySectionHtml() {
  const a = state.memAdd;
  const draft = memoryDrafts.get(memoryDraftKey()) || {};
  const value = (name, fallback = '') => esc(draft[`mem-add-${name}`] ?? fallback);
  const choices = (options, selected, action, field) => options.map(([key, label]) =>
    `<button class="btn small ${selected === key ? 'primary' : ''}" data-action="${action}"
      data-${field}="${key}">${esc(label)}</button>`).join('');
  const personal = a.scope === 'personal';
  const kinds = [['task', '任务'], ['decision', '决定'], ['report_preference', '周报偏好']];
  let fields;
  if (personal) {
    fields = `<label class="field"><span>画像内容</span><input id="mem-add-text" value="${value('text')}"></label>`;
  } else if (a.kind === 'task') {
    fields = `<label class="field"><span>任务标题</span><input id="mem-add-title" value="${value('title')}"></label>
      <label class="field"><span>状态</span><select id="mem-add-status">
        ${Object.entries(TASK_STATUS_ZH).map(([key, label]) =>
          `<option value="${key}" ${value('status', 'todo') === key ? 'selected' : ''}>${esc(label)}</option>`).join('')}
      </select></label>`;
  } else if (a.kind === 'decision') {
    fields = `<label class="field"><span>决定内容</span><input id="mem-add-text" value="${value('text')}"></label>
      <label class="field"><span>理由（可选）</span><input id="mem-add-reason" value="${value('reason')}"></label>`;
  } else {
    fields = `<label class="field"><span>栏目（以逗号分隔）</span>
      <input id="mem-add-sections" value="${value('sections', '已完成, 阻塞, 下一步')}"></label>`;
  }
  return `<fieldset id="mem-add" ${savingMemoryDrafts.has(memoryDraftKey()) ? 'disabled' : ''}>
    <div class="settings-row"><span>作用范围</span>
      ${state.projectId ? choices([['project', '本项目']], a.scope, 'mem-add-scope', 'scope') : ''}
      ${choices([['personal', '个人跨会话']], a.scope, 'mem-add-scope', 'scope')}
    </div>
    <div class="settings-row"><span>${personal ? '画像类别' : '类型'}</span>
      ${personal ? choices(Object.entries(DIMENSION_ZH), a.dimension, 'mem-add-dimension', 'dimension')
        : choices(kinds, a.kind, 'mem-add-kind', 'kind')}
    </div>
    <div class="form-grid">${fields}</div>
    <div class="memory-editor-error" role="alert">${uncertainMemoryDrafts.has(memoryDraftKey()) ? '保存结果待确认，请先刷新记忆核对。' : ''}</div>
  </fieldset>`;
}

function reviewSuggestionsHtml() {
  const items = state.reviewTarget
    ? state.reviewItems.filter(it => it.id === state.reviewTarget) : state.reviewItems;
  const cards = items.map(it => {
    const pl = it.payload;
    const scopeKnown = pl.scope === 'personal' || pl.scope === 'project';
    const quotes = (it.evidence || []).map(e =>
      `<blockquote class="source-quote">${esc(e.quote || '')}
        ${e.message_id ? `<button class="link-btn" data-action="goto-source-message" data-message-id="${esc(e.message_id)}">查看原话</button>` : ''}
      </blockquote>`).join('');
    const status = { pending: '待审核', rejected: '已拒绝', edited: '已编辑并批准', approved: '已批准' };
    const source = state.projects.find(p => p.id === it.project_id)?.name || '来源项目不可用';
    return `<div class="card review-card" tabindex="-1" data-review-id="${esc(it.id)}">
      <div class="mem-title">${pl.type === 'profile' ? '<span class="badge blue">画像</span>' : kindBadge(pl.kind)}
        <span class="badge ${it.status === 'pending' ? 'amber' : 'gray'}">${esc(status[it.status] || '状态待确认')}</span>
        <span class="small-text muted">${esc(it.pending_reason || '')}</span></div>
      <div class="mem-summary">${esc(payloadSummary(pl))}</div>
      <div class="mem-meta">来源 ${esc(source)} · ${scopeKnown
        ? (pl.scope === 'personal' ? '保存到个人记忆' : '保存到本项目')
        : '保存范围待核对，可回到原消息重新提取'}</div>
      ${quotes}
      ${it.status === 'pending' ? `<div class="mem-actions">
        <button class="btn small primary" data-action="review-approve" data-id="${esc(it.id)}" ${scopeKnown ? '' : 'disabled'}>批准</button>
        <button class="btn small" data-action="review-edit" data-id="${esc(it.id)}" ${scopeKnown ? '' : 'disabled'}>编辑后批准</button>
        <button class="btn small danger" data-action="review-reject" data-id="${esc(it.id)}">拒绝</button>
      </div>` : ''}
    </div>`;
  }).join('');
  return `<div class="card review-section">
    <div class="mem-title"><h3>待审核建议</h3>
      <button class="btn small" data-action="review-scope" data-scope="project" aria-pressed="${state.reviewScope === 'project'}" ${state.projectId ? '' : 'disabled'}>本项目</button>
      <button class="btn small" data-action="review-scope" data-scope="personal" aria-pressed="${state.reviewScope === 'personal'}">个人</button>
    </div>
    ${state.reviewTarget ? '<button class="btn small" data-action="review-show-all">查看全部待审核</button>' : ''}
    ${state.reviewError ? `<div class="empty-tip" role="alert">${esc(state.reviewError)}
      <button class="btn small" data-action="mem-refresh">重试</button></div>`
      : cards || `<div class="empty-tip" role="status">${state.reviewLoading ? '正在加载建议…' : '暂无待审核建议'}</div>`}
  </div>`;
}

function learningHtml() {
  const l = state.learning;
  if (!l) return '';
  const c = l.counts || {};
  const job = l.job;
  const total = (c.analyzed || 0) + (c.pending || 0) + (c.failed || 0);
  const pct = total ? Math.min(100, Math.round(((c.analyzed || 0) / total) * 100)) : 0;
  const status = job ? ({ queued: '排队中', running: '分析中', done: '已完成', failed: '失败' }[job.status] || job.status) : '';
  return `<div class="card learning-card">
    <div class="mem-title" style="justify-content:space-between">
      <h3 style="margin:0;font-size:14px">记忆学习</h3>
      <span class="small-text muted">${job ? `最近任务 #${esc(job.id)} · ${esc(status)}` : '尚未运行重新分析'}</span>
    </div>
    <div class="learning-stats">
      <span>已分析 <strong>${fmtNum(c.analyzed || 0)}</strong></span>
      <span>待处理 <strong>${fmtNum(c.pending || 0)}</strong></span>
      <span>待审核 <strong>${fmtNum(c.review_pending || 0)}</strong></span>
      <span>失败 <strong>${fmtNum(c.failed || 0)}</strong></span>
    </div>
    <div class="progress"><div class="progress-bar" style="width:${pct}%"></div></div>
    <div class="config-actions">
      <button class="btn small" data-action="learning-project" ${job && job.status === 'running' ? 'disabled' : ''}>重新分析本项目会话</button>
      <button class="btn small" data-action="learning-all" ${job && job.status === 'running' ? 'disabled' : ''}>重新分析全部会话</button>
      ${job && job.status === 'failed' ? `<button class="btn small" data-action="learning-retry" data-id="${esc(job.id)}">重试失败项</button>` : ''}
      <button class="btn small" data-action="learning-refresh">刷新进度</button>
    </div>
    <p class="small-text muted" style="margin:6px 0 0">按消息去重，重复分析只补未完成部分；全部会话分析只更新个人画像并进入待审核。</p>
  </div>`;
}

function renderMemoryItems() {
  if (!state.memories) return '<div class="empty-tip">正在加载记忆…</div>';
  const { personal_report_preference: personal, effective_report_preference: effective } = state.memories;
  const prefScope = effective ? (effective.project_id == null ? '个人默认' : '项目设置') : '默认栏目';
  const prefSummary = effective ? valueSummary('report_preference', effective.value) : '已完成、阻塞、下一步（系统默认）';
  let items = state.memFilter === 'archived'
    ? ((state.memoriesArchived && state.memoriesArchived.items) || [])
    : (state.memories.items || []);
  if (state.memFilter === 'personal') items = [];
  if (state.memFilter === 'decision') items = items.filter(it => it.kind === 'decision');
  const q = state.memQuery.trim().toLowerCase();
  if (q) {
    items = items.filter((it) => valueSummary(it.kind, it.value).toLowerCase().includes(q)
      || (KIND_ZH[it.kind] || '').toLowerCase().includes(q));
  }
  const personalHtml = personal
    ? `<div class="mem-summary">${esc(valueSummary('report_preference', personal.value))}</div>
       <div class="mem-meta">v${esc(personal.version)} · 更新于 ${esc(fmtTime(personal.valid_from))}</div>
       <div style="margin-top:8px;display:flex;gap:6px">
         <button class="btn small" data-action="mem-edit" data-item-id="${esc(personal.id)}">编辑</button>
         <button class="btn small" data-action="mem-history" data-item-id="${esc(personal.id)}">历史</button>
         <button class="btn small" data-action="mem-source" data-item-id="${esc(personal.id)}">来源</button>
       </div>`
    : '<div class="small-text muted">暂无个人默认偏好。可在「添加记忆」或设置页的周报与导出中创建。</div>';
  const rows = items.map((it) => `
    <div class="card mem-item" data-memory-id="${esc(it.id)}">
      <div class="mem-main">
        <div class="mem-title">${kindBadge(it.kind)}
          ${it.kind === 'focus' && it.value.task_id == null ? '<span class="badge gray">未设置</span>' : ''}
          ${it.is_archived ? '<span class="badge gray">已归档</span>' : ''}
          <span class="badge gray">v${esc(it.version)}</span></div>
        <div class="mem-summary">${esc(valueSummary(it.kind, it.value))}</div>
        <div class="mem-meta">更新于 ${esc(fmtTime(it.valid_from))} · 来源：${it.source && it.source.source === 'chat' ? '聊天' : '面板编辑'}</div>
      </div>
      <div class="mem-actions">
        <button class="btn small" data-action="mem-source" data-item-id="${esc(it.id)}">查看来源</button>
        <button class="btn small" data-action="mem-history" data-item-id="${esc(it.id)}">历史</button>
        <button class="btn small" data-action="mem-edit" data-item-id="${esc(it.id)}">编辑</button>
        ${it.is_archived ? '' : `<button class="btn small danger" data-action="mem-archive" data-item-id="${esc(it.id)}">归档</button>`}
      </div>
    </div>`).join('');
  const rowsEmpty = state.memFilter === 'archived'
    ? '<div class="empty-tip">暂无已归档记忆。</div>'
    : state.memFilter === 'personal'
      ? '<div class="empty-tip small-text">个人画像见上方「用户画像」区；此处展示个人周报偏好。</div>'
      : '<div class="empty-tip">暂无有效记忆。在聊天中告诉助手任务、决定或周报偏好即可自动记录。</div>';
  return `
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
      <div class="mem-list">${rows || rowsEmpty}</div>`;
}

// ---------- 待审队列 ----------

let reviewRequest = 0;
const reviewing = new Set();

function reviewQuery(scope, pid) {
  const params = new URLSearchParams({scope});
  if (scope === 'project' && pid != null) params.set('project_id', pid);
  return params;
}

function openReviewQueue(scope = 'project', target = null) {
  state.reviewScope = state.projectId ? scope : 'personal';
  state.reviewTarget = Number(target) || null;
  state.reviewItems = [];
  state.reviewError = '';
  state.reviewLoading = true;
  state.memView = 'review';
  if (document.body.classList.contains('narrow')) { state.sidebarOpen = false; applyResponsive(); }
  switchView('memory');
}

async function loadReview() {
  const request = ++reviewRequest;
  const pid = state.projectId;
  const scope = pid ? state.reviewScope : 'personal';
  const target = state.reviewTarget;
  const params = reviewQuery(scope, pid);
  state.reviewLoading = true;
  state.reviewError = '';
  try {
    const [queue, count] = await Promise.all([
      api(`/api/review?${params}`),
      scope === 'project' || !pid ? null : api(`/api/review?${reviewQuery('project', pid)}`),
    ]);
    if (request !== reviewRequest || pid !== state.projectId) return;
    state.reviewPending = (count || queue).pending || 0;
    state.reviewItems = queue.items || [];
    if (target && !state.reviewItems.some(it => it.id === target)) {
      const detail = await api(`/api/review/${target}?${params}`);
      if (request !== reviewRequest || pid !== state.projectId) return;
      state.reviewItems = [detail];
    }
  } catch (err) {
    if (request === reviewRequest && pid === state.projectId) state.reviewError = errorText(err);
  } finally {
    if (request === reviewRequest && pid === state.projectId) {
      state.reviewLoading = false;
      renderSidebar();
      if (state.view === 'memory' && ['review', 'list'].includes(state.memView)) {
        const shouldFocus = target && state.memView === 'review' &&
          (document.activeElement === document.body || document.activeElement.closest('.review-card'));
        renderMemory();
        if (shouldFocus) document.querySelector(`[data-review-id="${target}"]`)?.focus();
      } else if (state.view === 'chat' && !document.getElementById('composer-input')?.matches(':focus')) renderChat();
    }
  }
}

function payloadSummary(pl) {
  if (!pl) return '（空）';
  if (pl.type === 'profile') return `${DIMENSION_ZH[pl.dimension] || pl.dimension || '画像'} · ${pl.text || ''}`;
  return valueSummary(pl.kind, pl.value);
}

async function decideReview(id, action, edits) {
  const pid = state.projectId;
  const scope = pid ? state.reviewScope : 'personal';
  if (!state.reviewItems.some(it => it.id === id && it.status === 'pending') || reviewing.has(id)) return;
  reviewing.add(id);
  document.querySelectorAll(`[data-review-id="${id}"] button[data-id]`).forEach(btn => { btn.disabled = true; });
  try {
    await api(`/api/review/${id}/decide?${reviewQuery(scope, pid)}`, { method: 'POST', body: { action, edits } });
    if (pid !== state.projectId) return;
    toast(action === 'reject' ? '已拒绝' : '已批准写入', 'success');
    invalidateMemories();
    await Promise.all([loadReview(), loadProfile(), pid ? loadMemories().catch(() => {}) : null]);
  } catch (err) {
    if (pid === state.projectId) {
      handleApiError(err);
      await loadReview();
    }
  } finally {
    reviewing.delete(id);
  }
}

function openReviewEdit(id) {
  const it = state.reviewItems.find((x) => x.id === id);
  if (!it) { toast('找不到审核项', 'error'); return; }
  const pl = JSON.parse(JSON.stringify(it.payload || {}));
  state.reviewEditing = { id, payload: pl };
  const isProfile = pl.type === 'profile';
  const fields = isProfile ? `
    <label class="field"><span>claim 文本</span><textarea id="rv-text">${esc(pl.text || '')}</textarea></label>
    <label class="field"><span>别名（逗号分隔，可空）</span><input type="text" id="rv-aliases" value="${esc((pl.aliases || []).join(', '))}"></label>
    <label class="field"><span>value（JSON，可空）</span><textarea id="rv-value">${esc(pl.value == null ? '' : JSON.stringify(pl.value))}</textarea></label>`
    : `
    <label class="field"><span>类型（只读）</span><input type="text" value="${esc(KIND_ZH[pl.kind] || pl.kind || '')}" disabled></label>
    <label class="field"><span>value（JSON）</span><textarea id="rv-value">${esc(JSON.stringify(pl.value || {}))}</textarea></label>`;
  pushModal(`编辑后批准 · 审核 #${id}`, `
    <div class="form-grid">${fields}</div>
    <div class="small-text muted" style="margin-top:8px">证据原话不可编辑；批准后将按编辑内容版本化写入。</div>`,
    `<button class="btn" data-action="modal-close">取消</button>
     <button class="btn primary" data-action="review-edit-submit">批准编辑</button>`);
}

async function submitReviewEdit() {
  const ed = state.reviewEditing;
  if (!ed) return;
  const val = (id) => { const el = document.getElementById(id); return el ? el.value.trim() : ''; };
  const pl = ed.payload;
  if (pl.type === 'profile') {
    const text = val('rv-text');
    if (!text) { toast('claim 文本不能为空', 'error'); return; }
    pl.text = text;
    pl.aliases = val('rv-aliases').split(/[,，]/).map((s) => s.trim()).filter(Boolean);
    const raw = val('rv-value');
    if (raw) {
      try { pl.value = JSON.parse(raw); } catch (_) { toast('value 不是合法 JSON', 'error'); return; }
    } else pl.value = null;
  } else {
    const raw = val('rv-value');
    try { pl.value = JSON.parse(raw || '{}'); } catch (_) { toast('value 不是合法 JSON', 'error'); return; }
  }
  closeAllModals();
  state.reviewEditing = null;
  await decideReview(ed.id, 'edit', pl);
}

// ---------- 个人画像 ----------

async function loadProfile() {
  try {
    const pid = state.projectId;
    const params = new URLSearchParams({include_archived: 'false'});
    if (pid) params.set('project_id', pid);
    const data = await api(`/api/profile?${params}`);
    if (pid !== state.projectId) return;
    state.profileClaims = data.claims || [];
    if (state.view === 'memory' && ['profile', 'list'].includes(state.memView)) renderMemory();
  } catch (err) { handleApiError(err); }
}

function renderProfileTab() {
  if (!state.profileClaims.length) {
    return '<div class="empty-tip">暂无画像 claim。<br>对话中表达的偏好/习惯/目标/事实/经历经提取与审核后出现在这里。</div>';
  }
  return state.profileClaims.map((c) => `<div class="card mem-item" data-profile-id="${esc(c.id)}">
    <div class="mem-main">
      <div class="mem-title"><span class="badge blue">${esc(DIMENSION_ZH[c.dimension] || c.dimension)}</span>
        <span class="badge gray">${c.scope === 'personal' ? '个人' : '项目'}</span>
        <span class="badge gray">v${esc(c.version)}</span>
        <span class="badge gray">强度 ${esc(Math.round((c.frequency / (c.frequency + 4)) * 100))}%</span></div>
      <div class="mem-summary">${esc(c.text)}</div>
      <div class="mem-meta">${esc(c.claim_key)}${(c.aliases || []).length ? ` · 别名：${esc(c.aliases.join('、'))}` : ''} · 强化 ${esc(c.frequency)} 次 · ${esc(fmtTime(c.created_at))}</div>
    </div>
    <div class="mem-actions">
      <button class="btn small" data-action="profile-edit" data-id="${esc(c.id)}">编辑</button>
      <button class="btn small" data-action="profile-history" data-id="${esc(c.id)}">历史</button>
      <button class="btn small danger" data-action="profile-archive" data-id="${esc(c.id)}">归档</button>
    </div>
  </div>`).join('');
}

function openProfileEdit(id) {
  const c = state.profileClaims.find((x) => x.id === id);
  if (!c) { toast('找不到 claim', 'error'); return; }
  state.profileEditing = { claim: c, expectedVersion: c.version, conflict: null };
  replaceTopModal(`编辑画像 · ${DIMENSION_ZH[c.dimension] || c.dimension}`, profileEditFormHtml(state.profileEditing),
    `<button class="btn" data-action="modal-close">取消</button>
     <button class="btn primary" data-action="profile-edit-submit">保存修改</button>`);
}

function profileEditFormHtml(ed) {
  const c = ed.claim;
  const banner = ed.conflict ? `<div class="conflict-banner">
    <strong>这条记忆已更新</strong>（当前版本 v${esc(ed.conflict.current_version)}）。你的草稿已保留；可载入最新内容后重新提交。
    <div style="margin-top:8px"><button class="btn small" data-action="profile-edit-reload">载入最新内容</button></div></div>` : '';
  return `${banner}<div class="form-grid">
    <label class="field"><span>claim 文本</span><textarea id="pf-text">${esc(c.text || '')}</textarea></label>
    <label class="field"><span>别名（逗号分隔，可空）</span><input type="text" id="pf-aliases" value="${esc((c.aliases || []).join(', '))}"></label>
    <label class="field"><span>value（JSON，可空）</span><textarea id="pf-value">${esc(c.value == null ? '' : JSON.stringify(c.value))}</textarea></label>
  </div><div class="small-text muted" style="margin-top:10px">基于版本 v${esc(ed.expectedVersion)} 提交。</div>`;
}

async function submitProfileEdit() {
  const ed = state.profileEditing;
  if (!ed) return;
  const val = (id) => { const el = document.getElementById(id); return el ? el.value.trim() : ''; };
  const text = val('pf-text');
  if (!text) { toast('claim 文本不能为空', 'error'); return; }
  const aliases = val('pf-aliases').split(/[,，]/).map((s) => s.trim()).filter(Boolean);
  let value = null;
  const raw = val('pf-value');
  if (raw) { try { value = JSON.parse(raw); } catch (_) { toast('value 不是合法 JSON', 'error'); return; } }
  const body = { expected_version: ed.expectedVersion, text, value, aliases };
  try {
    const res = await api(`/api/profile/${ed.claim.id}`, { method: 'PATCH', body });
    if (res.status === 'conflict') {
      ed.conflict = res; // 保留草稿
      replaceTopModal(`编辑画像 · ${DIMENSION_ZH[ed.claim.dimension] || ed.claim.dimension}`, profileEditFormHtml(ed),
        `<button class="btn" data-action="modal-close">取消</button>`);
      toast('这条记忆已更新，请查看最新内容后重新提交。', 'error');
      return;
    }
    state.profileEditing = null;
    popModal();
    toast(res.status === 'noop' ? '内容无变化' : '已保存修改', 'success');
    await loadProfile();
  } catch (err) { handleApiError(err); }
}

async function reloadProfileLatest() {
  const ed = state.profileEditing;
  if (!ed || !ed.conflict) return;
  try {
    const data = await api(`/api/profile/${ed.claim.id}/versions`);
    const latest = (data.versions || [])[0];
    const v = (latest && latest.value) || {};
    ed.claim = Object.assign({}, ed.claim, {
      text: v.text != null ? v.text : ed.claim.text,
      value: v.value != null ? v.value : null,
      aliases: v.aliases || [],
      version: ed.conflict.current_version,
    });
    ed.expectedVersion = ed.conflict.current_version;
    ed.conflict = null;
    replaceTopModal(`编辑画像 · ${DIMENSION_ZH[ed.claim.dimension] || ed.claim.dimension}`, profileEditFormHtml(ed),
      `<button class="btn" data-action="modal-close">取消</button>
       <button class="btn primary" data-action="profile-edit-submit">保存修改</button>`);
  } catch (err) { handleApiError(err); }
}

async function archiveProfile(id) {
  const c = state.profileClaims.find((x) => x.id === id);
  if (!c) return;
  if (!confirm(`归档画像 claim？\n${c.text}\n归档后不再参与检索注入，可在历史中回查。`)) return;
  try {
    const res = await api(`/api/profile/${id}`, { method: 'PATCH', body: { expected_version: c.version, archive: true } });
    if (res.status === 'conflict') { toast('这条记忆已更新，请刷新后重试。', 'error'); }
    else toast('已归档', 'success');
    await loadProfile();
  } catch (err) { handleApiError(err); }
}

async function openProfileHistory(id) {
  try {
    const data = await api(`/api/profile/${id}/versions`);
    const rows = (data.versions || []).map((v) => `
      <div class="version-item ${v.is_current ? 'current' : ''}">
        <div class="ver-head"><span class="badge ${v.is_current ? 'green' : 'gray'}">v${esc(v.version)}</span>
          ${v.is_current ? '<span class="badge green">当前</span>' : ''}
          <span class="badge gray">${esc(v.source_kind || '')}</span></div>
        <div class="ver-value">${esc((v.value && v.value.text) || JSON.stringify(v.value || {}))}</div>
        <div class="ver-meta">生效：${esc(fmtTime(v.valid_from))}${v.valid_to ? ` ～ ${esc(fmtTime(v.valid_to))}` : ' 至今'}</div>
      </div>`).join('');
    pushModal('画像历史版本', rows || '<div class="empty-tip">暂无版本记录</div>');
  } catch (err) { handleApiError(err); }
}

// ---------- 周报 ----------

function reportRange(preset) {
  const [monday, sunday] = defaultWeek();
  if (preset === 'last-week') return [addDays(monday, -7), addDays(sunday, -7)];
  if (preset === 'last-seven') {
    const today = fmtDateInput(new Date());
    return [addDays(today, -6), today];
  }
  return [monday, sunday];
}

function renderReport() {
  if (state.view !== 'report') return;
  const root = document.getElementById('view-report');
  const p = currentProject();
  if (root.querySelector('.run-list')?.dataset.project !== String(p?.id) && document.querySelector('.report-history-body')) closeAllModals();
  rememberReportPosition(root);
  if (!p) { root.innerHTML = '<div class="empty-tip">请先在左侧工作区添加项目。</div>'; return; }
  const busy = reportSubmissions.get(p.id)?.busy;
  const preview = state.reportPreview?.pid === p.id && state.reportPreview.start === state.reportStart &&
    state.reportPreview.end === state.reportEnd ? state.reportPreview : null;
  const previewData = preview?.data;
  const runItems = state.runs.map((r) => `
    <div class="run-item ${r.id === state.selectedRunId ? 'active' : ''}">
      <button class="run-select" data-action="report-select-run" data-id="${esc(r.id)}"
        aria-pressed="${r.id === state.selectedRunId}">
        <span class="run-line"><strong>${esc(r.title || `周报 #${r.id}`)}</strong>${runStatusBadge(r.status)}</span>
        <span class="run-time">${esc(r.start_date)} 至 ${esc(addDays(r.end_date, -1))}</span>
      </button>
      <button class="thread-more run-more" data-action="run-more" data-run-id="${esc(r.id)}" data-popover aria-label="周报操作" title="周报操作">⋯</button>
    </div>`).join('');
  root.innerHTML = `
    <div class="page-head"><h2>项目周报</h2><span class="muted">${esc(p.name)}</span>
      <span class="spacer"></span><button class="btn small" data-action="report-refresh">刷新</button></div>
    <div class="page-scroll">
      <div class="card report-controls">
        <div class="report-presets">
          ${[['week', '本周'], ['last-week', '上周'], ['last-seven', '最近七天']].map(([key,label]) => {
            const [start,end] = reportRange(key);
            return `<button class="btn small" data-action="report-preset" data-range="${key}"
              aria-pressed="${start === state.reportStart && end === state.reportEnd}">${label}</button>`;
          }).join('')}
          <span class="small-text muted">栏目 ${esc((state.memories?.effective_report_preference?.value?.sections || ['已完成','阻塞','下一步']).join('、'))}</span>
        </div>
        <label class="field"><span>开始日期</span><input type="date" id="report-start" data-change="report-start" value="${esc(state.reportStart)}"></label>
        <label class="field"><span>结束日期（含当日）</span><input type="date" id="report-end" data-change="report-end" value="${esc(state.reportEnd)}"></label>
        <button class="btn" data-action="report-preview" ${preview?.busy ? 'disabled' : ''}>预览资料</button>
        <button class="btn primary" data-action="report-generate" ${busy ? 'disabled' : ''}>${busy ? '提交中…' : '生成周报'}</button>
        ${preview ? `<div class="report-preview-counts small-text muted" role="status">
          ${preview.busy ? '正在统计资料…' : preview.error ? '暂时无法统计资料' :
            `未完成任务 ${esc(previewData.active_tasks)} 项 · 区间内完成 ${esc(previewData.completed_in_range)} 项
             · 笔记 ${esc(previewData.notes ?? '无法统计')} · Git 提交 ${esc(previewData.commits ?? '无法统计')}
             <br>预览范围最多 20 篇笔记和 50 条提交。
             ${previewData.gaps?.length ? `<br>${esc(previewData.gaps.join('。'))}` : ''}`}
        </div>` : ''}
      </div>
      <div class="report-body">
        <button class="btn history-trigger" data-action="report-history" aria-controls="report-history">历史周报（${state.runs.length}）</button>
        <div class="card run-list" id="report-history" data-project="${esc(p.id)}"><h3>历史周报</h3>${runItems || '<div class="empty-tip small-text">本项目还没有周报</div>'}</div>
        <div class="card run-detail" tabindex="-1" aria-label="周报正文">${renderRunDetail()}</div>
      </div>
    </div>`;
  restoreReportPosition(root, p.id, state.selectedRunId);
  if (state.reportFocusRef) {
    const ref = root.querySelector(`[data-ref-id="${CSS.escape(state.reportFocusRef)}"]`);
    if (ref) {
      ref.scrollIntoView({ block: 'center' });
      ref.classList.add('flash');
      ref.focus({ preventScroll: true });
    }
    state.reportFocusRef = null;
  }
}

function renderRunDetail() {
  const run = state.runDetail;
  if (state.runError) return `<div class="empty-tip" role="alert">${esc(state.runError)}
    <button class="btn small" data-action="report-select-run" data-id="${esc(state.selectedRunId)}">重新加载</button></div>`;
  if (!run) return state.selectedRunId
    ? '<div class="empty-tip" role="status">正在加载周报…</div>'
    : '<div class="empty-tip">选择一份历史周报，或生成新的周报。</div>';
  const steps = (run.steps || []).map((s) => `
    <div class="step">
      <span class="dot ${esc(s.status)}"></span>
      <span class="step-label">${esc(s.label)}</span>
      <span class="badge ${{ pending: 'gray', running: 'blue', succeeded: 'green', failed: 'red' }[s.status] || 'gray'}">${esc(STEP_STATUS_ZH[s.status] || s.status)}</span>
      <span class="step-detail">${esc(s.detail || '')}${s.at ? ` · ${esc(fmtTime(s.at))}` : ''}</span>
    </div>`).join('');
  let html = `<h3>${esc(run.title || `周报 #${run.id}`)} ${runStatusBadge(run.status)}
    <span class="small-text muted">${esc(run.start_date)} ~ ${esc(addDays(run.end_date, -1))}</span>
    <button class="icon-btn" data-action="run-more" data-run-id="${esc(run.id)}" data-popover aria-label="运行操作" title="运行操作">⋯</button></h3>
    ${run.status !== 'succeeded' ? `<div class="steps">${steps}</div>` : ''}`;
  if (run.status === 'failed') {
    const advice = ADVICE[run.error_code];
    html += `<div class="error-card">
      <div class="err-title">${esc(ERROR_ZH[run.error_code] || run.error_code || '运行失败')}</div>
      ${advice ? `<div class="err-detail">${esc(advice.action)}</div>` : ''}
      <button class="btn small" data-action="report-retry" data-run-id="${esc(run.id)}" ${reportSubmissions.get(run.project_id)?.busy ? 'disabled' : ''}>重试</button>
    </div>`;
  }
  if (run.status === 'succeeded' && state.runFile) {
    html += `<div class="report-actions">
       <button class="btn primary" data-action="report-copy">复制正文</button>
       <button class="btn" data-action="report-copy" data-format="markdown">复制 Markdown</button>
      <button class="btn" data-action="report-open-file">打开文件</button>
      <button class="btn" data-action="report-show-folder">在文件夹中显示</button>
      <span class="small-text muted" style="align-self:center">${esc(state.runFile.path)}</span>
    </div>
    <div class="md-preview">${reportMarkdownHtml(state.runFile.markdown, run.source_refs)}</div>`;
  } else if (state.runFileError) {
    html += `<div class="error-card" role="alert">${esc(state.runFileError)}
      <button class="btn small" data-action="report-reload-file">重试加载正文</button></div>`;
  } else if (run.status === 'succeeded') {
    html += '<div class="small-text muted">正在加载报告内容…</div>';
  }
  if (Array.isArray(run.source_refs) && run.source_refs.length) {
    html += `<div class="refs-title">证据来源（${run.source_refs.length}）</div>` + run.source_refs.map(r => {
      const id = r.id || r.ref;
      const message = /^msg:(\d+)$/.exec(id);
      const memory = /^mem:(\d+):(\d+)$/.exec(id);
      return `
      <div tabindex="-1" class="ref-item ${state.reportReturn?.ref === id ? 'focused' : ''}" data-ref-id="${esc(id)}">
        <div class="ref-head">
          <span class="badge blue">${esc(REF_TYPE_ZH[r.type] || r.type)}</span>
          <code>${esc(r.ref)}</code>
          <span class="small-text muted">${esc(r.date || '日期未知')}</span>
        </div>
        ${r.excerpt ? `<div class="ref-excerpt">${esc(r.excerpt)}</div>` : ''}
        ${message ? `<button class="link-btn" data-action="goto-source-message" data-message-id="${message[1]}">查看原消息</button>` : ''}
        ${memory ? `<button class="link-btn" data-action="open-item-source" data-item-id="${memory[1]}" data-version="${memory[2]}">查看记忆版本</button>` : ''}
        ${state.reportReturn?.ref === id ? '<button class="link-btn" data-action="report-return">返回正文</button>' : ''}
      </div>`;
    }).join('');
  }
  if (run.status === 'succeeded' && steps) html += `<details class="run-steps">
    <summary>生成过程</summary><div class="steps">${steps}</div></details>`;
  return html;
}

function reportMarkdownHtml(md, sources = []) {
  const available = new Set((sources || []).map(source => source.id || source.ref));
  return mdToHtml(md).replace(/（来源：([\w ,:、，-]+)）/g, (_m, ids) => {
    const links = ids.split(/[,，、]\s*/).map((sourceId) => {
      const sid = sourceId.trim();
      return available.has(sid) ? `<button class="cite-link" data-action="locate-report-source"
         data-source-id="${esc(sid)}" title="定位到证据卡">${esc(sid)}</button>` : esc(sid);
    }).join('、');
    return `（来源：${links}）`;
  });
}

// ---------- 模型状态 ----------

function modelCheckHtml() {
  const check = state.modelCheckTarget === currentModelKey() ? state.modelCheck : null;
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
  const check = state.modelCheckTarget === currentModelKey() ? state.modelCheck : null;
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
  const dark = document.documentElement.style.colorScheme === 'dark';
  const configured = st && st.configured;
  const check = state.modelCheckTarget === currentModelKey() ? state.modelCheck : null;
  const recentText = state.modelChecking ? '正在检查连接…' : !configured ? '请先配置模型与服务' : check
    ? (check.ok ? `最近检查：连接正常（${check.latency_ms != null ? check.latency_ms + ' ms' : '延迟未知'}）` : `最近检查：连接失败（${ERROR_ZH[check.error && check.error.code] || (check.error && check.error.code) || '未知'}）`)
    : '最近检查：尚未检查';
  const providers = (st && st.providers) || state.providers || [];
  const roles = (st && st.roles) || state.roles || {};
  const roleRows = ['reply', 'judge', 'report_evidence', 'report_draft'].map((r) => {
    const ov = roles[r];
    return `<div class="kv"><span class="k">${esc(ROLE_ZH[r] || r)}</span><span class="v">${ov
      ? `${esc(ov.provider_id)} / ${esc(ov.model_id)}` : '继承当前模型'}</span></div>`;
  }).join('');
  const providerRows = providers.length ? providers.map((p) => `
    <div class="kv"><span class="k">${esc(p.name)}</span><span class="v">
      ${p.enabled ? '<span class="badge green">启用</span>' : '<span class="badge gray">禁用</span>'}
      ${p.has_key ? `<code>${esc(p.key_masked)}</code>` : '<span class="badge red">无密钥</span>'}
      <span class="small-text muted">${esc(p.models.length)} 个模型</span></span></div>`).join('')
    : '<div class="small-text muted">尚未配置 provider。</div>';
  root.innerHTML = `
    <div class="page-head"><h2>模型状态</h2><span class="spacer"></span>
      <button class="btn small" data-action="nav" data-view="usage">消费计量›</button>
      <button class="btn small" data-action="nav" data-view="config">配置服务›</button></div>
    <div class="page-scroll"><div class="page-col model-grid">
      <div class="card">
        <h3 style="margin:0 0 6px;font-size:14px">当前模式</h3>
        <p class="small-text muted" style="margin:4px 0;line-height:1.7">${state.prefs.theme === 'system' ? '跟随系统' : '手动指定'} · ${annieTheme.palettes[state.prefs.palette][0]}。当前为${dark ? '深色' : '浅色'}主题；切换系统主题时仅改变样式，草稿、选中、滚动与打开的详情保持不变。</p>
        <div class="kv"><span class="k">本地后端</span><span class="v">${state.backendRestarting
          ? '<span class="badge amber">重启中</span>' : state.backendAlive
            ? '<span class="badge green">在线</span>' : '<span class="badge red">离线</span>'}</span></div>
        <div class="kv"><span class="k">配置状态</span><span class="v">${configured
          ? '<span class="badge green">已配置</span>' : '<span class="badge red">未配置</span>'}</span></div>
        <div class="kv"><span class="k">当前模型</span><span class="v">${esc(activeModelLabel())}</span></div>
        ${roleRows}
      </div>
      <div class="card">
        <h3 style="margin:0 0 6px;font-size:14px">Providers</h3>
        ${providerRows}
        <p class="small-text muted" style="margin:6px 0">${esc(recentText)}</p>
        <div class="config-actions">
          <button class="btn primary" data-action="model-check" ${state.modelChecking ? 'disabled' : ''}>${state.modelChecking ? '检查中…' : '检查连接'}</button>
          <button class="btn" data-action="nav" data-view="config">配置服务</button>
          <button class="btn" data-action="model-refresh">刷新状态</button>
        </div>
      </div>
      <div class="card">
        <h3 style="margin:0 0 6px;font-size:14px">审核与提取设置</h3>
        <label class="field"><span>审核模式（review_mode）</span>
          <select data-change="settings-review_mode">
            <option value="auto" ${state.settings.review_mode === 'auto' ? 'selected' : ''}>auto · 可靠且有证据自动写入，其余待审</option>
            <option value="manual" ${state.settings.review_mode === 'manual' ? 'selected' : ''}>manual · 全部候选待审</option>
          </select></label>
        <label class="field" style="margin-top:10px"><span>提取模式（extraction_mode）</span>
          <select data-change="settings-extraction_mode">
            <option value="async" ${state.settings.extraction_mode === 'async' ? 'selected' : ''}>async · 回复先落库，judge 异步提取</option>
            <option value="sync_fallback" ${state.settings.extraction_mode === 'sync_fallback' ? 'selected' : ''}>sync_fallback · 单调用 JSON 兜底（回滚开关）</option>
          </select></label>
      </div>
      ${modelCheckHtml()}
      ${modelAdviceHtml()}
      <div class="card">
        <h3 style="margin:0 0 6px;font-size:14px">说明</h3>
        <p class="small-text muted" style="line-height:1.8;margin:4px 0">
          密钥由后端 DPAPI 加密落盘，API 与界面仅显示掩码；不进提示词、日志或报告。<br>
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
  const list = state.providers || [];
  const active = state.activeModel || {};
  const form = state.providerForm;
  const rows = list.map(p => {
    const selected = active.provider_id === p.id;
    const result = state.providerTestResult?.id === p.id ? state.providerTestResult : null;
    return `<article class="provider-row">
      <div class="provider-info">
        <div class="service-icon">${esc(p.name.slice(0,1).toUpperCase())}</div>
        <div class="service-name"><h3>${esc(p.name)}</h3>
          <span class="provider-status" data-enabled="${p.enabled}">${p.enabled ? '已启用' : '已停用'}</span>
          ${selected ? '<span class="provider-active">当前使用</span>':''}
          <div class="provider-url">${esc(p.base_url)}</div>
        </div>
        <div class="service-actions">
          <button class="btn" data-action="provider-test" data-id="${esc(p.id)}">测试连接</button>
          <button class="btn" data-action="provider-edit" data-id="${esc(p.id)}">${icon('edit',15)} 编辑</button>
          <button class="btn" data-action="provider-toggle" data-id="${esc(p.id)}">${p.enabled ? '停用' : '启用'}</button>
          <button class="btn danger" data-action="provider-delete" data-id="${esc(p.id)}" aria-label="删除服务 ${esc(p.name)}" title="删除服务">${uiIcon('trash',17)}</button>
        </div>
      </div>
      <div class="model-chips">${(p.models || []).slice(0,4).map(m => `<span>${esc(m.name || m.id)}</span>`).join('')}
        ${(p.models || []).length > 4 ? `<button class="link-btn" data-action="provider-edit" data-id="${esc(p.id)}">另有 ${p.models.length-4} 个模型</button>` : ''}
        <small>${p.has_key ? '密钥 ' + esc(p.key_masked) : '尚未填写密钥'}</small></div>
      ${result ? `<div role="status" class="provider-result ${result.ok?'ok':'err'}">${result.ok ?
        '连接正常' + (result.latency_ms==null ? '' : ' · '+esc(result.latency_ms)+' ms') :
        '连接失败 · '+esc(ERROR_ZH[result.error?.code] || result.error?.message || '请检查配置')}</div>` : ''}
    </article>`;
  }).join('');
  const roleOptions = (role) => {
    const cur = (state.roles || {})[role];
    const opts = ['<option value="">继承当前模型</option>'];
    for (const p of list) {
      if (!p.enabled) continue;
      for (const m of p.models || []) {
        const val = `${p.id}|${m.id}`;
        const sel = cur && cur.provider_id === p.id && cur.model_id === m.id;
        opts.push(`<option value="${esc(val)}" ${sel ? 'selected' : ''}>${esc(p.name)} / ${esc(m.id)}</option>`);
      }
    }
    return opts.join('');
  };
  const rolesCard = `
    <section class="role-presets">
      <h3>按用途指定模型</h3>
      <p>未单独指定的用途会使用当前模型。</p>
      <div class="role-fields">
      ${['reply', 'judge', 'report_evidence', 'report_draft'].map((r) => `
        <label class="field"><span>${esc(ROLE_ZH[r] || r)}</span>
          <select data-change="role-set" data-role="${esc(r)}">${roleOptions(r)}</select></label>`).join('')}
      </div>
    </section>`;
  const formCard = form ? `
    <div class="service-editor">
      <header class="config-top">
        <button class="config-back" data-action="provider-cancel" aria-label="返回服务列表">←</button>
        <h2>${form.isNew ? '添加模型服务' : '编辑模型服务'}</h2>
        <label class="provider-switch"><input type="checkbox" id="pv-enabled" ${form.enabled ? 'checked' : ''}>
          <i></i>启用服务</label>
      </header>
      <div class="page-scroll"><div class="service-form">
        ${form.errors && form.errors.length ? `<div class="error-card" role="alert" tabindex="-1"><div class="err-title">表单校验失败</div>${form.errors.map((e) => `<div class="err-detail">${esc(e)}</div>`).join('')}</div>` : ''}
        <section>
          <div class="form-heading"><h3>连接信息</h3><label>服务模板<select data-change="provider-template">
            <option value="">自定义</option>
            ${Object.entries(state.templates || {}).map(([k, t]) => `<option value="${esc(k)}" ${form.template === k ? 'selected' : ''}>${esc(t.name)}</option>`).join('')}
          </select></label></div>
          <div class="service-pair">
            <label class="field"><span>服务名称</span><input type="text" id="pv-name" value="${esc(form.name)}" placeholder="例如，团队模型" maxlength="80"></label>
            <label class="field"><span>服务 ID</span><input type="text" id="pv-id" value="${esc(form.id)}" placeholder="team-api" maxlength="48" ${form.isNew ? '' : 'disabled'}>
              <small>${form.isNew ? '用小写字母开头，可含数字和连字符。' : '保存后服务 ID 固定。'}</small></label>
          </div>
          <label class="field"><span>接口地址 <small>Base URL</small></span>
            <input type="url" id="pv-url" spellcheck="false" value="${esc(form.base_url)}" placeholder="https://api.example.com/v1">
            <small>填写兼容 OpenAI 的服务根地址，去掉查询参数和凭据。</small>
          </label>
          <label class="field"><span>访问密钥 <small>API Key</small></span>
            <input type="password" id="pv-key" autocomplete="off" spellcheck="false" placeholder="${form.keyMasked ? `保留当前密钥  ${esc(form.keyMasked)}` : '请输入 API Key'}">
            <small>${form.hasSavedKey ? '留空即可沿用原密钥。' : ''}密钥由 Windows 加密保存在本机，仅当前用户可用。</small>
          </label>
        </section>
        <section class="model-inventory">
          <div class="form-heading"><h3>可用模型 <small>${form.models.length}</small></h3>
            <button class="btn small" data-action="provider-model-add" ${form.models.length >= 200 ? 'disabled' : ''}>＋ 添加模型</button>
          </div>
          <div class="model-columns"><span>模型 ID</span><span>显示名称 · 选填</span><span>上下文窗口 · 选填</span></div>
          ${form.models.map((m, i) => `
            <div class="model-row">
              <input type="text" data-model-field="id" data-index="${i}" value="${esc(m.id)}" placeholder="例如 gpt-4o" aria-label="模型 ID" spellcheck="false">
              <input type="text" data-model-field="name" data-index="${i}" value="${esc(m.name || '')}" placeholder="显示名称" aria-label="显示名称">
              <input type="text" inputmode="numeric" data-model-field="context_window" data-index="${i}" value="${m.context_window == null ? '' : esc(m.context_window)}" placeholder="如 128000" aria-label="上下文窗口">
              <button class="btn small danger" data-action="provider-model-remove" data-index="${i}" aria-label="移除模型" ${form.models.length===1 ? 'disabled':''}>${icon('x',16)}</button>
            </div>`).join('')}
          <small>模型 ID 与服务端保持一致。上下文窗口可填 1,024 至 10,000,000 之间的整数。</small>
        </section>
      </div></div>
      <footer class="provider-footer">
        <button class="btn" data-action="provider-cancel">取消</button>
        <button class="btn primary" data-action="provider-save">保存配置</button>
      </footer>
    </div>` : '';
  if (form) {
    root.innerHTML = formCard;
    root.querySelector('.service-editor').inert = !!form.saving;
    // 用 DOM 属性恢复输入，避免在 HTML 和错误信息中嵌入明文密钥。
    const keyInput = root.querySelector('#pv-key');
    keyInput.value = form.api_key || '';
    const focus = root.querySelector('[role="alert"]') || root.querySelector('#pv-name');
    focus.focus({preventScroll:true});
    return;
  }
  root.innerHTML = `
    <header class="config-top">
      <h2>模型服务</h2><button class="btn" data-action="nav" data-view="model">模型状态 ${icon('chev',14)}</button>
    </header>
    <div class="page-scroll"><div class="services">
      <div class="model-current">
        <div class="service-icon">${uiIcon('layers',26)}</div>
        <div><small>当前模型</small><h3>${esc(activeModelLabel())}</h3></div>
        <button class="btn" data-action="picker-open" data-popover>选择模型 ${icon('chevdown',14)}</button>
      </div>
      <div class="service-heading">
        <h3>模型服务商 <small>${list.length}</small></h3>
        <button class="btn" data-action="provider-import-env">从 .env 导入</button>
        <button class="btn primary" data-action="provider-new">＋ 添加服务</button>
      </div>
      ${state.providersError ? `<div class="error-card" role="alert">${esc(state.providersError)}</div>` : ''}
      ${rows || '<div class="provider-empty">添加服务商并填写 API Key，即可使用自己的模型。</div>'}
      ${rolesCard}
      <div class="service-help">导入后，应用会从本机加密配置读取服务信息，原 .env 文件会保留。</div>
    </div></div>`;
}

// ---------- Provider 表单 / 校验 / 动作 ----------

function readProviderForm() {
  const form = state.providerForm;
  if (!form || !document.getElementById('pv-id')) return null;
  const val = (id) => { const el = document.getElementById(id); return el ? el.value.trim() : ''; };
  form.id = val('pv-id');
  form.name = val('pv-name');
  form.base_url = val('pv-url');
  form.api_key = val('pv-key');
  const en = document.getElementById('pv-enabled');
  form.enabled = en ? en.checked : true;
  document.querySelectorAll('[data-model-field]').forEach((el) => {
    const i = Number(el.dataset.index);
    const field = el.dataset.modelField;
    if (!form.models[i]) return;
    if (field === 'context_window') {
      const raw = el.value.trim();
      form.models[i].context_window = raw === '' ? null : Number(raw);
    } else {
      form.models[i][field] = el.value.trim();
    }
  });
  return form;
}

function validateProviderForm(form, hasSavedKey) {
  const errors = [];
  if (!/^[a-z][a-z0-9-]{0,47}$/.test(form.id || '')) errors.push('服务 ID 必须以小写字母开头，只能使用小写字母、数字和连字符，最多 48 个字符。');
  else if (form.isNew && state.providers?.some(p => p.id === form.id)) errors.push('此服务 ID 已使用，请更换 ID 或编辑已有服务。');
  if (!form.name || form.name.length > 80) errors.push('请填写服务名称，最多 80 个字符。');
  try {
    const u = new URL(form.base_url);
    if (!['http:', 'https:'].includes(u.protocol) || u.username || u.password || u.search || u.hash) {
      errors.push('请填写有效的 HTTP 或 HTTPS 接口地址，去掉凭据、查询参数和片段。');
    }
  } catch (_) { errors.push('请填写有效的 HTTP 或 HTTPS 接口地址，去掉凭据、查询参数和片段。'); }
  if (!form.api_key && !hasSavedKey) errors.push('请填写访问密钥。');
  const models = form.models || [];
  if (!models.length || models.length > 200) errors.push('请配置 1 到 200 个模型。');
  const seen = new Set();
  for (const m of models) {
    if (!m.id || /\s/.test(m.id) || m.id.length > 128) errors.push(`模型 id 不合法：${m.id || '(空)'}`);
    else if (seen.has(m.id)) errors.push(`模型重复：${m.id}`);
    else seen.add(m.id);
    const cw = m.context_window;
    if (cw != null && (!Number.isInteger(cw) || cw < 1024 || cw > 10000000)) errors.push(`上下文窗口不合法：${m.id}`);
  }
  return errors;
}

function openProviderVendorPicker() {
  const names = [['deepseek', 'DeepSeek'], ['openai', 'OpenAI'], ['kimi', 'Kimi'],
                 ['qwen', 'Qwen'], ['mimo', 'MiMo'], ['custom', '自定义兼容服务']];
  pushModal('选择模型服务商', `
    <p class="small-text muted">选择预设以填入接口地址和模型，或添加自定义服务。</p>
    <div class="vendor-grid">
      ${names.map(([id, label]) => `<button class="card vendor-card" data-action="vendor-pick" data-template="${id}">
        <span aria-hidden="true" class="service-mark">${id === 'custom' ? uiIcon('layers') : esc(label[0])}</span>
        <strong>${esc(label)}</strong>
        <span class="small-text muted">${id === 'custom' ? '任意 OpenAI 兼容地址' : esc(((state.templates || {})[id] || {}).base_url || '')}</span>
      </button>`).join('')}
    </div>`,
    '<button class="btn" data-action="modal-close">取消</button>');
}

function openProviderForm(existing) {
  if (existing) {
    state.providerForm = {
      isNew: false, id: existing.id, name: existing.name, template: existing.template || '',
      base_url: existing.base_url, api_key: '', enabled: !!existing.enabled,
      keyMasked: existing.key_masked || '', hasSavedKey: !!existing.has_key,
      models: existing.models.map((m) => ({ id: m.id, name: m.name || '', context_window: m.context_window == null ? null : m.context_window })),
      errors: [],
    };
  } else {
    state.providerForm = {
      isNew: true, id: '', name: '', template: '', base_url: '', api_key: '', enabled: true,
      keyMasked: '', hasSavedKey: false, models: [{ id: '', name: '', context_window: null }], errors: [],
    };
  }
  renderConfig();
}

async function saveProvider() {
  const form = readProviderForm();
  if (!form || form.saving) return;
  const errors = validateProviderForm(form, form.hasSavedKey);
  if (errors.length) { form.errors = errors; renderConfig(); return; }
  const body = {
    id: form.id, name: form.name, template: form.template || null, base_url: form.base_url,
    enabled: form.enabled, models: form.models.map((m) => ({ id: m.id, name: m.name || null, context_window: m.context_window })),
  };
  if (form.api_key) body.api_key = form.api_key;
  form.saving = true;
  const editor = document.querySelector('#view-config .service-editor');
  editor.inert = true;
  editor.setAttribute('aria-busy','true');
  editor.querySelector('[data-action="provider-save"]').textContent = '保存中…';
  try {
    const res = form.isNew
      ? await api('/api/providers', { method: 'POST', body })
      : await api(`/api/providers/${encodeURIComponent(form.id)}`, { method: 'PUT', body });
    if (res && res.key_enc) delete res.key_enc; // 密文也不进渲染进程持久态
    state.modelConfigRevision++;
    if (state.providerForm === form) state.providerForm = null;
    toast('模型服务已保存', 'success');
    await loadProviders();
    await loadModelStatus().catch(() => {});
  } catch (err) {
    form.saving = false;
    if (state.providerForm !== form) return;
    form.errors = [err.payload && err.payload.message ? err.payload.message : (err.message || '保存失败')];
    renderConfig();
  }
}

async function toggleProvider(id) {
  const p = (state.providers || []).find((x) => x.id === id);
  if (!p) return;
  try {
    await api(`/api/providers/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: { id: p.id, name: p.name, template: p.template, base_url: p.base_url, enabled: !p.enabled, models: p.models },
    });
    state.modelConfigRevision++;
    await loadProviders();
    await loadModelStatus().catch(() => {});
    if (state.view === 'settings') renderSettings();
  } catch (err) { handleApiError(err); }
}

async function deleteProvider(id) {
  if (!confirm(`删除 provider「${id}」？其角色覆盖与当前模型选择（若指向它）将被清除。`)) return;
  try {
    await api(`/api/providers/${encodeURIComponent(id)}`, { method: 'DELETE' });
    state.modelConfigRevision++;
    toast('已删除', 'success');
    await loadProviders();
    await loadModelStatus().catch(() => {});
  } catch (err) { handleApiError(err); }
}

async function testProvider(id) {
  try {
    const res = await api(`/api/providers/${encodeURIComponent(id)}/test`, { method: 'POST', body: {} });
    state.providerTestResult = Object.assign({ id }, res);
  } catch (err) {
    state.providerTestResult = { id, ok: false, error: { code: err.code || 'network', message: err.message } };
  }
  renderConfig();
}

async function importEnvProviders() {
  try {
    const res = await api('/api/providers/import-env', { method: 'POST' });
    if (res.imported) state.modelConfigRevision++;
    toast(res.imported ? '已从 .env 导入 provider' : '.env 无可导入配置', res.imported ? 'success' : 'info');
    await loadProviders();
    await loadModelStatus().catch(() => {});
  } catch (err) { handleApiError(err); }
}

async function setRole(role, value) {
  try {
    if (!value) {
      await api('/api/models/roles', { method: 'PUT', body: { role, provider_id: null } });
    } else {
      const [provider_id, model_id] = value.split('|');
      await api('/api/models/roles', { method: 'PUT', body: { role, provider_id, model_id } });
    }
    await loadProviders();
    toast('角色模型已更新', 'success');
  } catch (err) { handleApiError(err); }
}

async function loadProviders() {
  try {
    const data = await api('/api/providers');
    state.providers = (data.providers || []).map((p) => {
      const q = Object.assign({}, p);
      delete q.key_enc; // 密文不进渲染进程
      return q;
    });
    state.activeModel = data.active || null;
    state.roles = data.roles || {};
    state.templates = data.templates || {};
    state.providersError = '';
  } catch (err) {
    state.providersError = err.message || '读取 provider 失败';
  }
  renderSidebar();
  if (state.view === 'config' && !state.providerForm) renderConfig();
  if (state.view === 'model') renderModel();
  if (state.view === 'chat') renderChat();
}

async function loadSettings() {
  try {
    state.settings = await api('/api/settings');
    if (state.view === 'chat') renderChat();
  } catch (_) { /* 保留默认 */ }
  if (state.view === 'model') renderModel();
}

async function saveSettings(patch) {
  try {
    state.settings = await api('/api/settings', { method: 'PUT', body: patch });
    toast('设置已保存', 'success');
  } catch (err) { handleApiError(err); }
  if (state.view === 'model') renderModel();
}

// ---------- composer 模型 picker ----------

function showPicker(anchor) {
  const root = document.getElementById('popover-root');
  const groups = (state.providers || []).filter((p) => p.enabled).map((p) => {
    const items = p.models.map((m) => {
      const sel = state.activeModel && state.activeModel.provider_id === p.id && state.activeModel.model_id === m.id;
      return `<button class="popover-item picker-item ${sel ? 'active' : ''}" data-action="picker-select" data-provider="${esc(p.id)}" data-model="${esc(m.id)}">
        <span class="p-main">${esc(m.name || m.id)}${sel ? ' ✓' : ''}</span>
        <span class="p-sub">${m.context_window ? `${esc(m.context_window)} ctx` : '上下文未知'} · ${esc(m.id)}</span>
      </button>`;
    }).join('');
    return `<div class="picker-group"><div class="picker-group-name">${esc(p.name)}</div>${items}</div>`;
  }).join('');
  root.innerHTML = `<div class="popover picker-pop" role="menu">${groups || '<div class="popover-item muted">无可用 provider，请先配置服务</div>'}</div>`;
  root.classList.remove('hidden');
  const pop = root.firstElementChild;
  const r = anchor.getBoundingClientRect();
  const left = Math.min(Math.max(8, r.left), window.innerWidth - pop.offsetWidth - 8);
  let top = r.top - pop.offsetHeight - 6;
  if (top < 8) top = Math.min(r.bottom + 6, window.innerHeight - pop.offsetHeight - 8);
  pop.style.left = `${left}px`;
  pop.style.top = `${top}px`;
}

async function selectModel(providerId, modelId) {
  try {
    const res = await api('/api/models/active', { method: 'PUT', body: { provider_id: providerId, model_id: modelId } });
    state.activeModel = res.active || { provider_id: providerId, model_id: modelId };
    toast(`已切换模型：${providerId} / ${modelId}`, 'success');
    renderChat();
    renderSidebar();
    if (state.view === 'model') renderModel();
  } catch (err) { handleApiError(err); }
}

// ---------- 首启引导 ----------

function needsOnboarding() {
  if (state.onboardingDismissed) return false;
  if (state.onboarding) return true;
  if (state.providersError) return false; // 读取失败走重试覆盖层，不误判未配置
  if (!state.providers) return false;
  const any = state.providers.some((p) => p.enabled && p.has_key);
  if (any) return false;
  return !(state.modelStatus && state.modelStatus.configured); // env 兜底可用时不阻塞
}

function currentModelKey() {
  const a = state.activeModel;
  return JSON.stringify([a?.provider_id, a?.model_id, state.modelConfigRevision]);
}

function modelConnectionStatus() {
  const configured = state.providers?.some(p => p.enabled && p.has_key)
    || state.modelStatus?.configured || state.modelConfig?.configured;
  if (state.onboarding?.busy || state.modelChecking) return { label: '连接测试中', tone: 'warn' };
  if (state.onboarding?.connectionFailed) return { label: '连接失败', tone: 'error' };
  if (configured && state.modelCheck && state.modelCheckTarget === currentModelKey()) {
    return state.modelCheck.ok ? { label: '已连接', tone: 'ok' } : { label: '连接失败', tone: 'error' };
  }
  return configured ? { label: '尚未验证', tone: 'neutral' } : { label: '未配置', tone: 'neutral' };
}

function onboardingDefaults(template = Object.hasOwn(state.templates, 'deepseek') ? 'deepseek' : '') {
  const tpl = state.templates[template];
  const saved = state.providers?.find(p => p.id === (template || 'custom'));
  return {
    template, base_url: saved?.base_url || tpl?.base_url || '',
    model_id: saved?.models?.[0]?.id || tpl?.models?.[0] || '',
    keySaved: Boolean(saved?.has_key), busy: false, error: '',
  };
}

function onboardingHtml() {
  if (state.providersError && !state.onboarding) {
    return `<div class="onboard-card">
      <h3>读取模型配置失败</h3>
      <p class="muted">${esc(state.providersError)}</p>
      <button class="btn primary" data-action="onboarding-retry">重试</button>
      <button class="btn" data-action="onboarding-skip">稍后配置</button>
    </div>`;
  }
  const ob = state.onboarding || onboardingDefaults();
  return `<div class="onboard-card">
    <div class="onboard-heading"><img src="${MASCOT}" alt=""><div><div class="overline">安妮 ANNIE</div><h3>连接你的模型</h3></div></div>
     <p class="muted">选择服务商并测试模型连接。你也可以先添加项目，在设置中连接模型。</p>
     ${ob.error ? `<div class="error-card" role="alert"><div class="err-detail">${esc(ob.error)}</div></div>` : ''}
     <fieldset class="config-form onboard-fields" ${ob.busy ? 'disabled' : ''}>
       <label class="field"><span>服务商</span>
         <select id="ob-template" data-change="onboard-template">
          ${Object.entries(state.templates || {}).map(([k, t]) => `<option value="${esc(k)}" ${ob.template === k ? 'selected' : ''}>${esc(t.name)}</option>`).join('')}
          <option value="" ${!ob.template ? 'selected' : ''}>自定义</option>
        </select></label>
       <label class="field"><span>服务地址（Base URL）</span><input type="url" id="ob-url" placeholder="https://服务商地址/v1" value="${esc(ob.base_url)}"></label>
       <label class="field"><span>模型 ID</span><input type="text" id="ob-model" placeholder="填写服务商提供的模型 ID" value="${esc(ob.model_id)}"></label>
       <label class="field"><span>API Key</span><input type="password" id="ob-key" autocomplete="off"${ob.keySaved ? ' placeholder="留空继续使用已保存的密钥"' : ''}></label>
     </fieldset>
    <div class="config-actions">
       <button class="btn primary" data-action="onboarding-save" ${ob.busy ? 'disabled' : ''}>${ob.busy ? '正在测试连接…' : '保存并测试连接'}</button>
       <button class="btn" data-action="onboarding-skip" ${ob.busy ? 'disabled' : ''}>稍后配置</button>
    </div>
  </div>`;
}

async function onboardingSave() {
  const template = document.getElementById('ob-template').value;
  const ob = state.onboarding || onboardingDefaults(template);
  if (ob.busy) return;
  state.onboarding = ob;
  ob.base_url = document.getElementById('ob-url').value.trim();
  ob.model_id = document.getElementById('ob-model').value.trim();
  const key = document.getElementById('ob-key').value.trim();
  const tpl = state.templates[template];
  const pid = template || 'custom';
  const modelIds = [...new Set([ob.model_id, ...(tpl?.models || [])])];
  const models = modelIds.map(id => ({ id, name: null, context_window: null }));
  const body = { id: pid, name: tpl?.name || '自定义', template: template || null,
    base_url: ob.base_url, api_key: key, enabled: true, models };
  const errors = validateProviderForm(body, ob.keySaved);
  ob.connectionFailed = false;
  ob.error = errors[0] || '';
  if (ob.error) { renderChat(); return; }
  ob.busy = true;
  renderChat();
  renderSidebar();
  let saved = false;
  try {
    const exists = ob.keySaved || state.providers?.some(p => p.id === pid);
    if (exists) await api(`/api/providers/${encodeURIComponent(pid)}`, { method: 'PUT', body });
    else await api('/api/providers', { method: 'POST', body });
    saved = true;
    ob.keySaved = true;
    state.modelConfigRevision++;
    await loadProviders();
    const target = currentModelKey();
    const test = await api(`/api/providers/${encodeURIComponent(pid)}/test`, {
      method: 'POST', body: { model_id: ob.model_id },
    });
    if (target !== currentModelKey() || state.onboarding !== ob) {
      ob.error = '模型配置已变化，请重新测试。';
      return;
    }
    if (!test.ok) {
      ob.error = `连接测试失败：${ERROR_ZH[test.error && test.error.code] || (test.error && test.error.message) || '未知'}。可修改后重试或稍后配置。`;
      ob.connectionFailed = true;
      if (state.activeModel?.provider_id === pid && state.activeModel?.model_id === ob.model_id) {
        state.modelCheck = test;
        state.modelCheckTarget = target;
      }
      return;
    }
    const result = await api('/api/models/active', {
      method: 'PUT', body: { provider_id: pid, model_id: ob.model_id },
    });
    state.activeModel = result.active;
    state.modelCheck = test;
    state.modelCheckTarget = currentModelKey();
    state.onboarding = null;
    state.onboardingDismissed = true;
    toast('模型服务已就绪', 'success');
    await loadModelStatus().catch(() => {});
  } catch (err) {
    ob.error = errorText(err);
    ob.connectionFailed = saved;
  } finally {
    ob.busy = false;
    renderSidebar();
    if (state.view === 'chat') {
      renderChat();
      const keyInput = document.getElementById('ob-key');
      if (!saved && keyInput) keyInput.value = key;
    }
  }
}

// ---------- 消费计量 ----------

async function loadUsage() {
  const u = state.usage;
  try {
    const q = (g) => `/api/usage/summary?group=${g}${u.from ? `&from=${u.from}` : ''}${u.to ? `&to=${u.to}` : ''}`;
    const [day, model, calls] = await Promise.all([api(q('day')), api(q('model')), api('/api/usage/calls?limit=200')]);
    u.day = day.buckets || [];
    u.model = model.buckets || [];
    u.calls = calls.calls || [];
    u.loaded = true;
  } catch (err) { handleApiError(err); }
  if (state.view === 'usage') renderUsage();
}

function fmtNum(n) {
  return Number(n || 0).toLocaleString('zh-CN');
}

function svgStackedDay(buckets) {
  if (!buckets.length) return '<div class="empty-tip">该范围暂无调用记录。</div>';
  const W = 720, H = 210, padL = 46, padB = 26, padT = 10;
  const max = Math.max(...buckets.map((b) => b.input + b.output), 1);
  const bw = Math.min(46, (W - padL - 10) / buckets.length - 6);
  const bars = buckets.map((b, i) => {
    const x = padL + i * ((W - padL - 10) / buckets.length) + 3;
    const fresh = Math.max(0, b.input - b.cached);
    const segs = [
      { v: fresh, cls: 'seg-input' },
      { v: b.cached, cls: 'seg-cached' },
      { v: b.output, cls: 'seg-output' },
    ];
    let y = H - padB;
    const rects = segs.map((s) => {
      const h = (s.v / max) * (H - padB - padT);
      y -= h;
      return h > 0 ? `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" class="${s.cls}"><title>${esc(b.key)} · ${fmtNum(s.v)} tok</title></rect>` : '';
    }).join('');
    const label = buckets.length > 16 ? b.key.slice(5) : b.key;
    return `${rects}<text x="${(x + bw / 2).toFixed(1)}" y="${H - 8}" class="chart-label" text-anchor="middle">${esc(label)}</text>`;
  }).join('');
  const ticks = [0, 0.5, 1].map((f) => {
    const y = H - padB - f * (H - padB - padT);
    return `<line x1="${padL}" y1="${y}" x2="${W - 6}" y2="${y}" class="chart-grid"/><text x="${padL - 6}" y="${y + 4}" class="chart-label" text-anchor="end">${fmtNum(Math.round(max * f))}</text>`;
  }).join('');
  return `<svg viewBox="0 0 ${W} ${H}" class="chart" role="img" aria-label="按日堆叠用量柱状图">${ticks}${bars}</svg>
    <div class="chart-legend"><span><i class="seg-input"></i>输入（不含缓存）</span><span><i class="seg-cached"></i>缓存命中</span><span><i class="seg-output"></i>输出</span></div>`;
}

function svgModelBars(buckets) {
  if (!buckets.length) return '<div class="empty-tip">暂无模型用量。</div>';
  const W = 720, rowH = 30, H = buckets.length * rowH + 10;
  const max = Math.max(...buckets.map((b) => b.total), 1);
  const rows = buckets.map((b, i) => {
    const y = i * rowH + 6;
    const w = (b.total / max) * (W - 380);
    return `<text x="0" y="${y + 14}" class="chart-label">${esc(b.key)}</text>
      <rect x="150" y="${y}" width="${Math.max(w, 2).toFixed(1)}" height="16" rx="4" class="seg-input"><title>${esc(b.key)} · ${fmtNum(b.total)} tok</title></rect>
      <text x="${150 + Math.max(w, 2) + 6}" y="${y + 13}" class="chart-label">${fmtNum(b.total)} tok · ${b.calls} 次${b.cost != null ? ` · ¥${b.cost}` : ''}</text>`;
  }).join('');
  return `<svg viewBox="0 0 ${W} ${H}" class="chart" role="img" aria-label="按模型用量柱状图">${rows}</svg>`;
}

function svgDonut(cached, fresh) {
  const total = cached + fresh;
  if (!total) return '<div class="empty-tip">暂无已报告用量的输入构成。</div>';
  const R = 54, C = 2 * Math.PI * R;
  const frac = cached / total;
  return `<svg viewBox="0 0 160 160" class="chart donut" role="img" aria-label="输入构成环图">
    <circle cx="80" cy="80" r="${R}" class="donut-fresh" stroke-width="22" fill="none"/>
    <circle cx="80" cy="80" r="${R}" class="donut-cached" stroke-width="22" fill="none"
      stroke-dasharray="${(frac * C).toFixed(2)} ${C.toFixed(2)}" transform="rotate(-90 80 80)"/>
    <text x="80" y="76" class="donut-text" text-anchor="middle">${Math.round(frac * 100)}%</text>
    <text x="80" y="96" class="chart-label" text-anchor="middle">缓存命中</text>
  </svg>
  <div class="chart-legend"><span><i class="seg-cached"></i>缓存 ${fmtNum(cached)}</span><span><i class="seg-input"></i>新输入 ${fmtNum(fresh)}</span></div>`;
}

function renderUsage() {
  if (state.view !== 'usage') return;
  const root = document.getElementById('view-usage');
  const usageScroll = root.querySelector('.page-scroll')?.scrollTop || 0;
  const u = state.usage;
  const totals = u.day.reduce((a, b) => ({
    calls: a.calls + b.calls, total: a.total + b.total, seconds: a.seconds + b.seconds,
    cost: a.cost + (b.cost || 0), hasCost: a.hasCost || b.cost != null,
  }), { calls: 0, total: 0, seconds: 0, cost: 0, hasCost: false });
  const cachedSum = u.day.reduce((s, b) => s + b.cached, 0);
  const freshSum = u.day.reduce((s, b) => s + Math.max(0, b.input - b.cached), 0);
  const hitTokens = u.day.reduce((s, b) => s + (b.cache_hit_tokens || 0), 0);
  const hitPrompt = u.day.reduce((s, b) => s + (b.cache_prompt_tokens || 0), 0);
  const hitRate = hitPrompt ? (hitTokens / hitPrompt * 100).toFixed(2) : null;
  const reportedCalls = u.day.reduce((s, b) => s + (b.cache_known_calls || 0), 0);
  const coverage = totals.calls ? (reportedCalls / totals.calls * 100).toFixed(1) : '0.0';
  const callsRows = u.calls.map((c) => `
    <tr>
      <td>${esc(fmtTime(c.created_at))}</td>
      <td>${esc(CALL_ROLE_ZH[c.role] || c.role)}</td>
      <td>${esc(c.model || '—')}</td>
      <td>${fmtNum(c.input_tokens)}</td>
      <td>${fmtNum(c.output_tokens)}</td>
      <td>${c.cached_tokens == null ? '—' : fmtNum(c.cached_tokens)}</td>
      <td>${esc(c.seconds)}s</td>
      <td>${c.usage_reported ? '<span class="badge green">已报告</span>' : '<span class="badge amber">用量未报告</span>'}</td>
      <td>${c.error_code ? `<span class="badge red">${esc(c.error_code)}</span>` : '—'}</td>
    </tr>`).join('');
  const priceModels = Array.from(new Set([
    ...u.model.map((b) => b.key), ...u.calls.map((c) => c.model).filter(Boolean), ...Object.keys(u.prices || {}),
  ]));
  const priceRows = priceModels.map((m) => {
    const pr = (u.prices || {})[m] || {};
    return `<div class="model-row">
      <span class="price-model" title="${esc(m)}">${esc(m)}</span>
      <input type="text" data-price-model="${esc(m)}" aria-label="${esc(m)} 每百万输入 Token 价格" data-price-field="input_per_m" value="${pr.input_per_m == null ? '' : esc(pr.input_per_m)}" placeholder="输入 / 百万 tok">
      <input type="text" data-price-model="${esc(m)}" aria-label="${esc(m)} 每百万输出 Token 价格" data-price-field="output_per_m" value="${pr.output_per_m == null ? '' : esc(pr.output_per_m)}" placeholder="输出 / 百万 tok">
    </div>`;
  }).join('');
  root.innerHTML = `
    <div class="page-head"><h2>消费计量</h2><span class="spacer"></span>
      <button class="btn small" data-action="usage-refresh">刷新</button></div>
    <div class="page-scroll"><div class="page-col model-grid">
      <div class="card report-controls">
        <label class="field"><span>开始日期（可空）</span><input type="date" data-change="usage-from" value="${esc(u.from)}"></label>
        <label class="field"><span>结束日期（可空）</span><input type="date" data-change="usage-to" value="${esc(u.to)}"></label>
        ${usageOverview(totals, hitRate, coverage)}
      </div>
      <div class="card"><h3 style="margin:0 0 8px;font-size:14px">按日堆叠（输入/缓存/输出）</h3>${svgStackedDay(u.day)}</div>
      <div class="card"><h3 style="margin:0 0 8px;font-size:14px">按模型</h3>${svgModelBars(u.model)}</div>
      <div class="card"><h3 style="margin:0 0 8px;font-size:14px">输入构成（仅已报告部分）</h3>${svgDonut(cachedSum, freshSum)}</div>
      <div class="card">
        <div class="mem-title" style="justify-content:space-between">
          <h3 style="margin:0;font-size:14px">调用明细（最近 ${u.calls.length} 条）</h3>
          <button class="btn small" data-action="usage-toggle-calls">${u.showCalls ? '收起' : '展开'}</button>
        </div>
        ${u.showCalls ? `<div class="table-wrap"><table class="usage-table">
          <thead><tr><th>时间</th><th>角色</th><th>模型</th><th>input</th><th>output</th><th>cached</th><th>耗时</th><th>用量</th><th>错误</th></tr></thead>
          <tbody>${callsRows || '<tr><td colspan="9">暂无调用</td></tr>'}</tbody></table></div>` : ''}
      </div>
      <div class="card">
        <h3 style="margin:0 0 8px;font-size:14px">单价设置（每百万 token）</h3>
        ${priceRows || '<div class="small-text muted">暂无模型记录。</div>'}
        <div class="config-actions"><button class="btn primary" data-action="usage-save-prices">保存单价</button></div>
        <p class="small-text muted" style="margin:8px 0 0">未配置单价的模型不显示金额；配置后汇总与按模型图显示估算费用。</p>
      </div>
    </div></div>`;
  root.querySelector('.page-scroll').scrollTop = usageScroll;
}

async function savePrices() {
  const prices = {};
  document.querySelectorAll('[data-price-model]').forEach((el) => {
    const m = el.dataset.priceModel;
    const f = el.dataset.priceField;
    const raw = el.value.trim();
    if (raw === '') return;
    const n = Number(raw);
    if (!Number.isFinite(n) || n < 0) { toast(`单价不合法：${m}.${f}`, 'error'); return; }
    prices[m] = prices[m] || {};
    prices[m][f] = n;
  });
  try {
    const res = await api('/api/usage/prices', { method: 'PUT', body: prices });
    state.usage.prices = res.prices || prices;
    toast('单价已保存', 'success');
    await loadUsage();
  } catch (err) { handleApiError(err); }
}

// ---------- 偏好（本地 IPC + 后端设置）与记忆学习 ----------

function persistPrefs() {
  try { localStorage.setItem('annie.prefs', JSON.stringify(state.prefs)); } catch (_) { /* 忽略 */ }
  if (BRIDGE && BRIDGE.setPreferences) BRIDGE.setPreferences(state.prefs).catch(() => toast('偏好保存失败，仅本次生效', 'error'));
}

function loadPrefs() {
  try {
    const saved = JSON.parse(localStorage.getItem('annie.prefs') || 'null');
    if (saved) state.prefs = { ...state.prefs, ...saved };
  } catch (_) { /* 忽略 */ }
}

function applyPrefs() {
  const p = state.prefs;
  Object.assign(p, annieTheme.normalize(p));
  applyColors(p);
  document.documentElement.dataset.theme = p.theme;
  const scale = Number(p.fontScale) || 1;
  document.documentElement.style.setProperty('--font-scale', String(scale));
  document.body.style.zoom = scale === 1 ? '' : String(scale);
  applyResponsive();
  document.body.classList.toggle('font-large', scale > 1.05);
  document.body.classList.toggle('font-small', scale < 0.96);
}

async function saveBackendSetting(patch) {
  try {
    state.settings = await api('/api/settings', { method: 'PUT', body: patch });
    state.settingsLoaded = true;
    if (state.view === 'settings') renderSettings();
    if (state.view === 'chat') renderChat();
    toast('设置已保存', 'success');
  } catch (err) { handleApiError(err); }
}

async function loadLearning() {
  if (!state.projectId) { state.learning = null; return; }
  try {
    const pid = state.projectId;
    const data = await api(`/api/memory/analysis?project_id=${pid}&scope=project`);
    if (pid !== state.projectId) return;
    state.learning = data;
  } catch (_) { state.learning = null; }
  if (state.view === 'memory') renderMemory();
}

async function startLearning(scope) {
  try {
    if (scope === 'project') {
      await api('/api/memory/analysis', { method: 'POST',
        body: { scope: 'project', project_id: state.projectId } });
      toast('已开始重新分析本项目会话', 'success');
    } else {
      await api('/api/memory/analysis', { method: 'POST', body: { scope: 'all' } });
      toast('已开始分析全部会话（结果进入个人画像）', 'success');
    }
  } catch (err) {
    if (err instanceof ApiError && err.status === 409) toast('已有分析任务在运行', 'error');
    else handleApiError(err);
  }
  await loadLearning();
  scheduleLearningPoll();
}

let learningPoll = null;
function scheduleLearningPoll() {
  clearTimeout(learningPoll);
  learningPoll = setTimeout(async () => {
    await loadLearning();
    if (state.learning && state.learning.job
        && ['queued', 'running'].includes(state.learning.job.status)) scheduleLearningPoll();
    else if (state.view === 'memory') loadMemories().catch(() => {});
  }, 1200);
}

async function retryLearning(jobId) {
  try {
    await api(`/api/memory/analysis/${jobId}/retry`, { method: 'POST' });
    toast('已重试失败项', 'success');
    await loadLearning();
    scheduleLearningPoll();
  } catch (err) { handleApiError(err); }
}

function confirmDeleteProject(pid) {
  const p = state.projects.find((x) => x.id === pid);
  if (!p) return;
  state.deleteProjectId = pid;
  pushModal('删除项目', `
    <p>确定从工作区删除项目「<strong>${esc(p.name)}</strong>」？</p>
    <p class="small-text muted">该项目的会话会一并从工作区移除；项目记忆、个人画像证据与周报运行记录仍保留，用于来源追溯。之后添加同一目录可恢复该项目。</p>`,
    `<button class="btn" data-action="modal-close">取消</button>
     <button class="btn danger" data-action="delete-project-confirm">删除项目</button>`);
}

async function doDeleteProject() {
  const pid = state.deleteProjectId;
  if (!pid) return;
  try {
    await api(`/api/projects/${pid}`, { method: 'DELETE' });
    closeAllModals();
    state.deleteProjectId = null;
    const wasCurrent = state.projectId === pid;
    if (wasCurrent) {
      closeThreadStream();
      clearRunSelection();
      state.runs = [];
      state.threadId = null;
      threadSelection = { id: null };
      state.messages = []; state.events = []; state.turns = [];
      state.threadStats = null; state.memories = null; state.learning = null;
      state.reviewItems = []; state.reviewPending = 0;
      state.projectId = null;
      state.expandedProjectId = null;
    }
    await loadProjects();
    if (wasCurrent && state.projects.length) {
      await selectProject(state.projects[0].id);
    } else {
      if (wasCurrent) {
        state.threads = [];
        state.threadId = null;
        threadSelection = { id: null };
        state.composerDraft = '';
        renderSidebar();
        if (state.view === 'chat') renderChat();
      } else {
        renderSidebar();
      }
    }
    toast('项目已删除', 'success');
  } catch (err) {
    if (err instanceof ApiError && err.status === 409) {
      toast('该项目有正在进行的回复或提取，请稍后再删除', 'error');
      return;
    }
    handleApiError(err);
  }
}

/* ---------- 关系图画布：拖动平移与滚轮缩放 ---------- */
let graphDrag = null;

function applyGraphTransform() {
  const g = document.querySelector('#graph-canvas svg > g');
  if (!g) return;
  const v = state.graphView;
  g.setAttribute('transform', `translate(${v.x},${v.y}) scale(${v.k})`);
}

document.addEventListener('mousedown', (e) => {
  if (!e.target.closest('#graph-canvas')) return;
  if (e.target.closest('.graph-node, .graph-edge')) return;
  if (e.button !== 0 || e.target.closest('button')) return;
  const svg = document.querySelector('#graph-canvas svg');
  if (!svg) return;
  const scale = svg.getScreenCTM()?.a || 1;
  graphDrag = { x: e.clientX, y: e.clientY, vx: state.graphView.x, vy: state.graphView.y, scale };
  svg.style.cursor = 'grabbing';
});
document.addEventListener('mousemove', (e) => {
  if (!graphDrag) return;
  state.graphView = { ...state.graphView,
                      x: graphDrag.vx + (e.clientX - graphDrag.x) / graphDrag.scale,
                      y: graphDrag.vy + (e.clientY - graphDrag.y) / graphDrag.scale };
  applyGraphTransform();
});
document.addEventListener('mouseup', () => {
  if (!graphDrag) return;
  graphDrag = null;
  const svg = document.querySelector('#graph-canvas svg');
  if (svg) svg.style.cursor = 'grab';
});
document.addEventListener('wheel', (e) => {
  if (!e.target.closest('#graph-canvas')) return;
  e.preventDefault();
  const delta = e.deltaY > 0 ? -0.12 : 0.12;
  const k = Math.max(0.35, Math.min(2.6, state.graphView.k + delta));
  state.graphView = { ...state.graphView, k };
  applyGraphTransform();
}, { passive: false });

document.addEventListener('keydown', (e) => {
  if (e.target.matches?.('.graph-node') && (e.key === 'Enter' || e.key === ' ')) {
    e.preventDefault();
    actions['graph-node'](e.target);
  }
});

// ---------- 会话操作：重命名 / 删除 / 停止生成 ----------

function openThreadRename(tid) {
  const t = state.threads.find((x) => x.id === tid);
  const value = (t && (t.title || t.preview)) || '';
  pushModal('重命名会话', `
    <label class="field"><span>会话名称</span>
      <input type="text" id="rename-input" maxlength="120" value="${esc(value)}"></label>
    <p class="small-text muted">工作区、聊天标题与搜索都使用该名称；清空后恢复首条消息预览。</p>`,
    `<button class="btn" data-action="modal-close">取消</button>
     <button class="btn primary" data-action="rename-thread-submit" data-id="${esc(tid)}">保存</button>`);
  const input = document.getElementById('rename-input');
  if (input) { input.focus(); input.select(); }
}

async function submitThreadRename() {
  const input = document.getElementById('rename-input');
  if (!input) return;
  const id = Number(input.dataset.threadId || (state.renameId || 0));
  const btn = document.querySelector('[data-action="rename-thread-submit"]');
  const tid = btn ? Number(btn.dataset.id) : id;
  const title = input.value.trim();
  try {
    const updated = await api(`/api/threads/${tid}`, { method: 'PATCH', body: { title } });
    state.threads = state.threads.map((t) => t.id === tid ? { ...t, ...updated } : t);
    closeAllModals();
    renderSidebar();
    if (state.view === 'chat') renderChat();
    toast('会话已重命名', 'success');
  } catch (err) { handleApiError(err); }
}

function confirmDeleteThread(tid) {
  const t = state.threads.find((x) => x.id === tid);
  const title = (t && (t.title || t.preview)) || `会话 #${tid}`;
  state.deleteThreadId = tid;
  pushModal('删除会话', `
    <p>确定删除会话「<strong>${esc(title)}</strong>」？</p>
    <p class="small-text muted">会话将从工作区移除；底层记录用于保留既有项目记忆、个人画像证据与周报的来源追溯。删除期间正在进行的回复需要先结束。</p>`,
    `<button class="btn" data-action="modal-close">取消</button>
     <button class="btn danger" data-action="delete-thread-confirm">删除会话</button>`);
}

async function doDeleteThread() {
  const tid = state.deleteThreadId;
  if (!tid) return;
  try {
    await api(`/api/threads/${tid}`, { method: 'DELETE' });
    closeAllModals();
    state.deleteThreadId = null;
    state.threads = state.threads.filter((t) => t.id !== tid);
    if (state.threadId === tid) {
      activateThread(null);
      state.threadModelPref = null;
    }
    renderSidebar();
    await loadThreads();
    if (!state.threadId && state.threads.length) {
      await selectThread(state.threads[0].id);
    } else if (state.view === 'chat') renderChat();
    toast('会话已删除', 'success');
  } catch (err) {
    if (err instanceof ApiError && err.status === 409) {
      toast('会话有正在进行的回复或提取，请完成后再删除', 'error');
      return;
    }
    handleApiError(err);
  }
}

async function stopGeneration() {
  if (!state.activeTurn) return;
  try {
    await api(`/api/threads/${state.threadId}/turns/${state.activeTurn.turn_id}/stop`, {
      method: 'POST', body: { attempt_id: state.activeTurn.attempt_id },
    });
    toast('正在停止生成…', 'info');
  } catch (err) {
    if (err instanceof ApiError && err.status === 409) {
      state.activeTurn = null; state.streaming = null;
      await refreshChatStatus(threadSelection);
    } else handleApiError(err);
  }
}

/* ---------- 会话模型选择器（线程级） ---------- */

function showGlobalModelPicker(anchor) {
  const groups = (state.providers || []).filter((p) => p.enabled).map((p) => {
    const items = (p.models || []).map((m) => {
      const sel = state.activeModel
        && state.activeModel.provider_id === p.id && state.activeModel.model_id === m.id;
      const cap = (state.catalog || []).find((c) =>
        c.provider_id === p.id && c.id === m.id)?.thinking;
      return `<button class="popover-item picker-item ${sel ? 'active' : ''}"
          data-action="picker-select" data-provider="${esc(p.id)}" data-model="${esc(m.id)}">
        <span class="p-main">${esc(m.name || m.id)}${sel ? ' ✓' : ''}</span>
        <span class="p-sub">${m.context_window ? `${esc(fmtNum(m.context_window))} ctx` : '上下文未知'} · ${esc(m.id)}${cap && cap.supported_levels && cap.supported_levels.length ? ' · 支持思考档位' : ''}</span>
      </button>`;
    }).join('');
    return `<div class="picker-group"><div class="picker-group-name">${esc(p.name)}</div>${items}</div>`;
  }).join('');
  const root = document.getElementById('popover-root');
  root.innerHTML = `<div class="popover picker-pop" role="menu">
    <div class="picker-group"><div class="picker-group-name">全应用当前模型</div>
      ${groups || '<div class="popover-item muted">无可用服务商，请先配置</div>'}</div></div>`;
  root.classList.remove('hidden');
  const pop = root.firstElementChild;
  const r = anchor.getBoundingClientRect();
  const left = Math.min(Math.max(8, r.left), window.innerWidth - pop.offsetWidth - 8);
  let top = r.top - pop.offsetHeight - 6;
  if (top < 8) top = Math.min(r.bottom + 6, window.innerHeight - pop.offsetHeight - 8);
  pop.style.left = `${left}px`;
  pop.style.top = `${top}px`;
}

/* ---------- 设置页（分区） ---------- */

function renderSettings() {
  const prior = document.querySelector('#view-settings .settings-body');
  const section = state.settingsSection || 'appearance';
  const scrollTop = prior?.dataset.section === section ? prior.scrollTop : 0;
  const root = document.getElementById('view-settings');
  if (!root) return;
  const s = state.settings || {};
  const p = state.prefs;
  const nav = [
    ['appearance', '外观'], ['chat', '聊天操作'], ['persona', '回复个性化'],
    ['memory', '记忆'], ['model', '模型与服务'], ['usage', '用量与费用'],
    ['report', '周报与导出'], ['diagnostics', '应用与诊断'],
  ].map(([k, label]) => `<button class="settings-nav-item ${section === k ? 'active' : ''}"
      data-action="settings-section" data-section="${k}">${label}</button>`).join('');
  const on = (v) => v ? '开启' : '关闭';
  let body = '';
  if (section === 'appearance') {
    body = `<div class="card"><h3>外观</h3>
      <div class="settings-row"><span>主题</span>
        ${['system', 'light', 'dark'].map((t) =>
          `<button class="btn small ${p.theme === t ? 'primary' : ''}" data-action="set-theme" data-theme="${t}">${t === 'system' ? '跟随系统' : t === 'light' ? '浅色' : '深色'}</button>`).join('')}
      </div>
      ${appearanceHtml(p)}
      <div class="settings-row"><span>字号</span>
        ${[['1', '标准'], ['1.1', '较大'], ['0.92', '较小']].map(([v, l]) =>
          `<button class="btn small ${String(p.fontScale) === v ? 'primary' : ''}" data-action="set-font" data-scale="${v}">${l}</button>`).join('')}
      </div></div>`;
  } else if (section === 'chat') {
    body = `<div class="card"><h3>聊天操作</h3>
      <div class="settings-row"><span>流式回复</span><button class="btn small" data-action="toggle-pref" data-key="streaming">${on(s.streaming === 'on')}</button></div>
      <div class="settings-row"><span>发送键</span>
        <button class="btn small ${s.send_key !== 'ctrl_enter' ? 'primary' : ''}" data-action="set-send-key" data-value="enter">Enter 发送</button>
        <button class="btn small ${s.send_key === 'ctrl_enter' ? 'primary' : ''}" data-action="set-send-key" data-value="ctrl_enter">Ctrl+Enter 发送</button></div>
      <div class="settings-row"><span>跟随新回复</span><button class="btn small" data-action="toggle-pref" data-key="followNew">${on(p.followNew)}</button></div>
      <div class="settings-row"><span>启动恢复上次会话</span><button class="btn small" data-action="toggle-pref" data-key="restoreLast">${on(p.restoreLast)}</button></div>
      <div class="settings-row"><span>显示用量</span><button class="btn small" data-action="toggle-pref" data-key="showUsage">${on(p.showUsage)}</button></div>
      <div class="settings-row"><span>项目提醒</span><button class="btn small" data-action="toggle-pref" data-key="projectReminders"
        aria-pressed="${Boolean(p.projectReminders)}">${on(p.projectReminders)}</button>
        <span class="small-text muted">应用运行时提醒当前项目的到期和阻塞任务</span></div>
    </div>`;
  } else if (section === 'persona') {
    const tones = [['natural', '自然'], ['relaxed', '轻松'], ['professional', '专业']];
    const verbs = [['adaptive', '自适应'], ['concise', '简洁'], ['detailed', '详细']];
    body = `<div class="card"><h3>回复个性化</h3>
      <label class="field"><span>称呼（可空）</span><input type="text" id="settings-nickname" maxlength="40" value="${esc(s.nickname || '')}"></label>
      <div class="settings-row"><span>语气</span>${tones.map(([v, l]) =>
        `<button class="btn small ${s.tone === v ? 'primary' : ''}" data-action="set-tone" data-value="${v}">${l}</button>`).join('')}</div>
      <div class="settings-row"><span>详略</span>${verbs.map(([v, l]) =>
        `<button class="btn small ${s.verbosity === v ? 'primary' : ''}" data-action="set-verbosity" data-value="${v}">${l}</button>`).join('')}</div>
      <div class="config-actions"><button class="btn primary" data-action="save-persona">保存偏好</button></div>
      <p class="small-text muted">本轮明确要求优先于偏好；偏好以设置保存为准。</p>
    </div>`;
  } else if (section === 'memory') {
    body = `<div class="card"><h3>记忆</h3>
      <div class="settings-row"><span>自动学习</span><button class="btn small" data-action="toggle-setting" data-key="auto_learn">${on(s.auto_learn !== false)}</button></div>
      <div class="settings-row"><span>回复使用个人画像</span><button class="btn small" data-action="toggle-setting" data-key="use_profile">${on(s.use_profile !== false)}</button></div>
      <div class="settings-row"><span>审核模式</span>
        <button class="btn small ${s.review_mode !== 'manual' ? 'primary' : ''}" data-action="set-review-mode" data-value="auto">自动（可靠写入）</button>
        <button class="btn small ${s.review_mode === 'manual' ? 'primary' : ''}" data-action="set-review-mode" data-value="manual">全人工审核</button></div>
      <div class="settings-row"><span>提取模式</span>
        <button class="btn small ${s.extraction_mode !== 'sync_fallback' ? 'primary' : ''}" data-action="set-extraction-mode" data-value="async">异步（推荐）</button>
        <button class="btn small ${s.extraction_mode === 'sync_fallback' ? 'primary' : ''}" data-action="set-extraction-mode" data-value="sync_fallback">同步回退</button></div>
      <div class="config-actions"><button class="btn small" data-action="nav" data-view="memory">打开长期记忆页</button></div>
    </div>`;
  } else if (section === 'model') {
    const providers = state.providers || [];
    const options = [];
    for (const pr of providers) {
      for (const m of (pr.models || [])) {
        options.push({ value: `${pr.id}|${m.id}`, label: `${pr.name} / ${m.name || m.id}` });
      }
    }
    const activeVal = state.activeModel
      ? `${state.activeModel.provider_id}|${state.activeModel.model_id}` : '';
    const modelOptions = (selected) => options.map((o) =>
      `<option value="${esc(o.value)}" ${o.value === selected ? 'selected' : ''}>${esc(o.label)}</option>`).join('');
    const roles = ['reply', 'judge', 'report_evidence', 'report_draft'];
    const roleRows = roles.map((r) => {
      const sel = (state.roles || {})[r];
      const cur = sel ? `${sel.provider_id}|${sel.model_id}` : '';
      return `<div class="settings-row"><span>${esc(ROLE_ZH[r] || r)}</span>
        <select data-change="settings-role" data-role="${r}">
          <option value="">继承默认回复模型</option>${modelOptions(cur)}
        </select></div>`;
    }).join('');
    const providerRows = providers.map((pr) => `
      <div class="settings-row"><span>${esc(pr.name)}</span>
        <span class="small-text muted">${esc(pr.key_masked || '未配置密钥')} · ${(pr.models || []).length} 个模型</span>
        <span class="badge ${pr.enabled ? 'green' : 'gray'}">${pr.enabled ? '启用' : '禁用'}</span>
        <button class="btn small" data-action="provider-toggle" data-id="${esc(pr.id)}">${pr.enabled ? '禁用' : '启用'}</button>
        <button class="btn small" data-action="nav" data-view="config">编辑</button>
      </div>`).join('');
    body = `<div class="card"><h3>模型与服务</h3>
      <div class="settings-row"><span>当前模型（全应用）</span>
        <select data-change="settings-default-model">${modelOptions(activeVal) || '<option value="">未配置</option>'}</select></div>
      <div class="settings-row"><span>思考程度</span>
        <span class="small-text muted">${esc(thinkingLabel().replace('思考 · ', ''))}（聊天输入区可切换，下一轮生效）</span></div>
      ${roleRows ? `<div class="small-text muted">旧版角色覆盖已保留为兼容配置，执行统一使用当前模型。</div>` : ''}
      <div class="settings-subtitle">服务商</div>
      ${providerRows || '<div class="small-text muted">尚未配置服务商。</div>'}
      <div class="config-actions">
        <button class="btn" data-action="nav" data-view="config">服务商管理</button>
        <button class="btn" data-action="nav" data-view="model">连接诊断</button>
      </div>
      <p class="small-text muted">聊天、记忆提取、历史重分析与周报生成共用这一当前模型。</p>
    </div>`;
  } else if (section === 'usage') {
    const u = state.usage || { calls: [], model: [] };
    const calls = u.calls || [];
    const totalTokens = calls.reduce((n, c) => n + (c.total_tokens || 0), 0);
    const totalCalls = calls.length;
    const modelRows = (u.model || []).slice(0, 6).map((m) =>
      `<div class="settings-row"><span>${esc(m.model || m.provider || '')}</span>
        <span class="small-text muted">${fmtNum(m.calls || 0)} 次 · ${fmtNum(m.total_tokens || 0)} tok</span></div>`).join('');
    const callRows = calls.slice(0, 8).map((c) =>
      `<div class="settings-row"><span>${esc(fmtTime(c.created_at))}</span>
        <span class="small-text muted">${esc(c.role || '')} · ${esc(c.provider_id || '')}/${esc(c.model || '')} · ${fmtNum(c.total_tokens || 0)} tok</span></div>`).join('');
    body = `<div class="card"><h3>用量与费用</h3>
      <div class="learning-stats"><span>调用 <strong>${fmtNum(totalCalls)}</strong></span>
        <span>合计 <strong>${fmtNum(totalTokens)}</strong> tok</span>
        <span>缓存命中率 <strong>${(() => {
          const hit = (u.day || []).reduce((s, b) => s + (b.cache_hit_tokens || 0), 0);
          const prompt = (u.day || []).reduce((s, b) => s + (b.cache_prompt_tokens || 0), 0);
          return prompt ? (hit / prompt * 100).toFixed(1) + '%' : '未报告';
        })()}</strong></span></div>
      ${modelRows ? `<div class="settings-subtitle">按模型</div>${modelRows}` : ''}
      ${callRows ? `<div class="settings-subtitle">最近调用</div>${callRows}` : '<div class="small-text muted">暂无调用记录。</div>'}
      <div class="config-actions"><button class="btn" data-action="nav" data-view="usage">打开完整计量与单价设置</button></div>
    </div>`;
  } else if (section === 'report') {
    const mem = state.memories;
    const personal = mem && mem.personal_report_preference;
    const effective = mem && mem.effective_report_preference;
    const prefText = effective ? valueSummary('report_preference', effective.value) : '已完成、阻塞、下一步（系统默认）';
    const source = effective
      ? (effective.project_id == null ? '个人默认' : '当前项目覆盖') : '系统默认';
    body = `<div class="card"><h3>周报与导出</h3>
      <div class="settings-row"><span>生效栏目</span><span class="small-text">${esc(prefText)}</span></div>
      <div class="settings-row"><span>生效来源</span><span class="badge blue">${esc(source)}</span></div>
      <div class="settings-row"><span>个人默认偏好</span>
        <span class="small-text muted">${personal ? esc(valueSummary('report_preference', personal.value)) : '未设置'}</span>
        ${personal ? `<button class="btn small" data-action="mem-edit" data-item-id="${esc(personal.id)}">编辑个人默认</button>` : ''}</div>
      <div class="config-actions">
        <button class="btn" data-action="nav" data-view="memory">打开项目记忆</button>
        <button class="btn" data-action="open-exports">打开导出目录</button>
        <button class="btn" data-action="nav" data-view="report">去生成周报</button>
      </div>
      <p class="small-text muted">项目覆盖优先于个人默认；未设置时使用系统栏目。</p>
    </div>`;
  } else {
    body = `<div class="card"><h3>应用与诊断</h3>
      <div class="kv"><span class="k">版本</span><span class="v">${esc(s.version || '0.2.1')}</span></div>
      <div class="kv"><span class="k">后端状态</span><span class="v">${state.backendAlive ? '在线' : '离线'}</span></div>
      <div class="kv"><span class="k">数据目录</span><span class="v mono">${esc(s.data_dir || '')}</span></div>
      <div class="config-actions"><button class="btn" data-action="open-data">打开数据目录</button></div>
    </div>`;
  }
  const previousFocus = root.contains(document.activeElement) ? document.activeElement : null;
  root.innerHTML = `<div class="page-head"><h2>设置</h2><span class="spacer"></span></div>
    <div class="settings-layout"><div class="settings-nav">${nav}</div>
    <div class="settings-body" data-section="${esc(section)}" tabindex="0" aria-label="设置内容">${body}</div></div>`;
  root.querySelector('.settings-body').scrollTop = scrollTop;
  if (previousFocus?.classList.contains('settings-nav-item')) {
    root.querySelector('.settings-nav-item.active')?.focus({preventScroll:true});
  }
}


const POPOVER_ACTIONS = new Set(['chat-overflow', 'plus-menu', 'popup-menu']);

const actions = {
  'report-history': () => {
    const list = document.querySelector('#view-report .run-list');
    pushModal('历史周报', '<div class="report-history-body">' + list.innerHTML + '</div>');
    const menu = document.querySelector('.report-history-body');
    menu.querySelectorAll('.run-more,h3').forEach(node => node.remove());
    menu.closest('.modal-card').classList.add('history-drawer');
    menu.closest('.modal-body').scrollTop = reportPositions.get(state.projectId + ':history') || 0;
    menu.querySelector('.run-select[aria-pressed=true]')?.focus({preventScroll:true});
  },
  'toggle-scheme': el => changeAppearance({
    theme: document.documentElement.style.colorScheme === 'dark' ? 'light' : 'dark'
  }, el),
  'project-brief': async () => {
    const pid = state.projectId;
    if (!pid) return;
    try {
      if (!state.memories) await loadMemories();
      if (pid === state.projectId) openProjectBrief();
    } catch (err) { handleApiError(err); }
  },
  'brief-review': () => { closeAllModals(); openReviewQueue(); },
  'snooze-project-reminder': () => snoozeProjectReminder(),
  'nav': (el) => { switchView(el.dataset.view); if (document.body.classList.contains('narrow')) { state.sidebarOpen = false; applyResponsive(); } },
  'open-model-settings': () => {
    state.settingsSection = 'model';
    switchView('settings');
    if (document.body.classList.contains('narrow')) { state.sidebarOpen = false; applyResponsive(); }
  },
  'modal-close': () => document.getElementById('mem-add') ? closeMemoryEditor() : closeAllModals(),
  'modal-back': () => popModal(),
  'add-project': () => openAddProject(),
  'choose-dir': () => chooseDirectory(),
  'submit-project': () => submitProject(),
  'toggle-sidebar': () => {
    if (state.focusMode) { toggleReading(); return; }
    changeLayout(() => {
      state.sidebarOpen = !state.sidebarOpen;
      if (document.body.classList.contains('narrow') && state.sidebarOpen) state.detailsOpen = false;
      applyResponsive();
    });
    if (document.body.classList.contains('sidebar-open')) document.querySelector('#sidebar button:enabled')?.focus();
    else (document.querySelector('#view-chat:not(.hidden) .sidebar-trigger') ||
      document.querySelector('#titlebar [data-action="toggle-sidebar"]'))?.focus();
  },
  'popup-menu': (el) => {
    if (BRIDGE && BRIDGE.popupMenu) BRIDGE.popupMenu(el.dataset.menu);
    else toast('菜单仅在桌面应用内可用', 'error');
  },
  'chat-overflow': (el) => showPopover(el, [
    { label: '重命名当前会话', action: 'rename-thread', data: { id: state.threadId }, icon: icon('doc', 14) },
    { label: '删除当前会话', action: 'delete-thread', data: { id: state.threadId }, icon: icon('x', 14) },
    { label: '刷新会话', action: 'refresh-thread', icon: icon('refresh', 14) },
    { label: '打开项目记忆', action: 'nav', view: 'memory', icon: icon('db', 14) },
    { label: '生成周报', action: 'nav', view: 'report', icon: icon('doc', 14) },
    { label: '模型状态', action: 'nav', view: 'model', icon: icon('target', 14) },
  ]),
  'choose-composer-files': () => document.getElementById('composer-file-picker')?.click(),
  'remove-composer-file': (el) => {
    const key = draftKey();
    const next = (composerFiles.get(key) || []).filter((file, index) => index !== Number(el.dataset.index));
    if (next.length) composerFiles.set(key, next);
    else composerFiles.delete(key);
    state.composerFocused = true;
    renderChat();
  },
  'toggle-turn-memory': () => {
    if (composerFiles.get(draftKey())?.length) { toast('移除全部附件后可切换记忆'); return; }
    state.skipTurnMemory = !state.skipTurnMemory;
    state.composerFocused = true;
    renderChat();
  },
  'plus-menu': (el) => showPopover(el, [
    ...(document.getElementById('chat-page').classList.contains('mini')
      ? [{label:'思考程度 · ' + thinkingLabel(), action:'thinking-open'}] : []),
    { label: '添加文本附件', action: 'choose-composer-files', icon: icon('doc', 14) },
    ...(!composerFiles.get(draftKey())?.length ? [{
      label: state.skipTurnMemory ? '恢复本轮记忆写入' : '本轮不写入长期记忆',
      action: 'toggle-turn-memory', icon: icon('db', 14) }] : []),
    { label: '打开项目记忆', action: 'nav', view: 'memory', icon: icon('db', 14) },
    { label: '生成周报', action: 'nav', view: 'report', icon: icon('doc', 14) },
    { label: '添加项目', action: 'add-project', icon: icon('addproj', 14) },
  ]),
  'refresh-thread': async () => {
    try { await refreshThread(); await loadThreads(); toast('会话已刷新', 'success'); }
    catch (err) { handleApiError(err); }
  },
  'toggle-details': toggleProjectPanel,
  'reading-mode': toggleReading,
  'pin-details': el => {
    const pinned = state.prefs.panelPinned = !state.prefs.panelPinned;
    el.setAttribute('aria-pressed', String(pinned));
    el.textContent = pinned ? '取消固定' : '固定面板';
    persistPrefs();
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
    if (el.getAttribute('aria-expanded') === 'true') {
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
    const text = el.closest('.code-block')?.querySelector('pre code')?.textContent || '';
    toast(await copyText(text) ? '已复制代码' : '复制失败', 'success');
  },
  'copy-message': async (el) => {
    const m = state.messages.find((x) => x.id === Number(el.dataset.messageId));
    if (!m) return;
    toast(await copyText(m.content) ? '已复制回复' : '复制失败', 'success');
  },
  'msg-source': (el) => {
    const item = threadEventDetails().find(({ event }) => event.id === Number(el.dataset.eventId));
    if (item) pushModal('事件详情与来源', eventDetailStaticHtml(item));
  },
  'locate-event': (el) => locateEvent(Number(el.dataset.eventId)),
  'ws-search-toggle': () => openWorkspaceSearch(currentProject()),
  'regenerate-message': (el) => {
    const original = state.messages.find(m => m.id === Number(el.dataset.messageId) && m.role === 'user');
    if (original) sendChat(original.content, { skipMemory:true });
  },
  'revise-message': (el) => {
    const original = state.messages.find(m => m.id === Number(el.dataset.messageId) && m.role === 'user');
    if (!original) return;
    state.composerDraft = [state.composerDraft, original.content].filter(Boolean).join('\n\n');
    const event = state.events.find(e => e.source_message_id === original.id);
    if (event?.skip_memory) state.skipTurnMemory = true;
    saveDraft(state.composerDraft);
    state.composerFocused = true;
    renderChat();
  },
  'quote-message': (el) => {
    const message = state.messages.find(m => m.id === Number(el.dataset.messageId));
    if (!message) return;
    const quoted = message.content.split('\n').map(line => '> ' + line).join('\n');
    state.composerDraft = [state.composerDraft, quoted].filter(Boolean).join('\n\n') + '\n\n';
    saveDraft(state.composerDraft);
    state.composerFocused = true;
    renderChat();
  },
  'task-followup': el => {
    const task = projectTasks(state.memories).find(t => String(t.id) === el.dataset.id && t.value.status === 'blocked');
    if (!task) return;
    if (document.querySelector('.overlay-open')) toggleProjectPanel();
    actions['quick-prompt']({dataset:{prompt:'帮我起草一条消息，跟进「' + task.value.title + '」的阻塞原因和预计解决时间。'}});
  },
  'quick-prompt': (el) => {
    const input = document.getElementById('composer-input');
    if (!input) return;
    const prompt = el.dataset.prompt;
    input.value = input.value ? input.value + '\n' + prompt : prompt;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
  },
  'select-project-tree': async (el) => {
    const pid = Number(el.dataset.id);
    if (state.view !== 'chat') switchView('chat');
    if (pid === state.projectId) {
      state.expandedProjectId = state.expandedProjectId === pid ? null : pid;
      renderSidebar();
      return;
    }
    try {
      await selectProject(pid);
      if (state.projectId === pid) renderSidebar();
    } catch (err) { handleApiError(err); }
    if (document.body.classList.contains('narrow')) { state.sidebarOpen = false; applyResponsive(); }
  },
  'new-thread': async () => {
    if (!state.projectId) return;
    try {
      switchView('chat');
      const t = await createThread();
      if (state.threadId !== t.id) return;
      if (document.body.classList.contains('narrow')) { state.sidebarOpen = false; applyResponsive(); }
      state.expandedProjectId = state.projectId;
      state.threadModelPref = null;
      state.chatTab = 'chat';
      state.composerFocused = true;
      renderSidebar();
      if (state.view === 'chat') renderChat();
      toast('已新建会话', 'success');
    } catch (err) { handleApiError(err); }
  },
  'select-thread': async (el) => {
    try {
      if (state.view !== 'chat') switchView('chat');
      state.expandedProjectId = state.projectId;
      await selectThread(Number(el.dataset.id));
      if (document.body.classList.contains('narrow')) { state.sidebarOpen = false; applyResponsive(); }
    } catch (err) { handleApiError(err); }
  },
  'thread-more': (el) => showPopover(el, [
    { label: '重命名', action: 'rename-thread', data: { id: el.dataset.id }, icon: icon('doc', 14) },
    { label: '删除会话', action: 'delete-thread', data: { id: el.dataset.id }, icon: icon('x', 14) },
  ]),
  'project-more': (el) => showPopover(el, [
    { label: '删除项目', action: 'delete-project', data: { id: el.dataset.id }, icon: icon('x', 14) },
  ]),
  'delete-project': (el) => confirmDeleteProject(Number(el.dataset.id)),
  'delete-project-confirm': () => doDeleteProject(),
  'rename-thread': (el) => openThreadRename(Number(el.dataset.id)),
  'rename-thread-submit': () => submitThreadRename(),
  'delete-thread': (el) => confirmDeleteThread(Number(el.dataset.id)),
  'delete-thread-confirm': () => doDeleteThread(),
  'locate-report-source': (el) => {
    const ref = el.dataset.sourceId;
    if (!state.runDetail?.source_refs?.some(item => (item.id || item.ref) === ref)) return;
    const links = Array.from(document.querySelectorAll('#view-report .cite-link'));
    state.reportReturn = { runId: state.selectedRunId, ref, index: links.indexOf(el),
      scroll: document.querySelector('#view-report .page-scroll').scrollTop };
    state.reportFocusRef = ref;
    renderReport();
  },
  'report-return': () => {
    const target = state.reportReturn;
    if (!target || target.runId !== state.selectedRunId) return;
    state.reportReturn = null;
    renderReport();
    document.querySelector('#view-report .page-scroll').scrollTop = target.scroll;
    document.querySelectorAll('#view-report .cite-link')[target.index]?.focus({ preventScroll: true });
  },
  'undo-memory-receipt': (el) => undoMemoryReceipt(el),
  'receipt-open': (el) => openReceipt(Number(el.dataset.turnId), Number(el.dataset.index)),
  'stop-generation': () => stopGeneration(),
  'nav-settings': () => switchView('settings'),
  'send-message': () => {
    const input = document.getElementById('composer-input');
    const content = input ? input.value : state.composerDraft;
    sendChat(content, {useAttachments:true});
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
  'mem-refresh': () => {
    if (state.view === 'memory' && state.memView === 'graph') loadMemoryGraph();
    else if (state.memView === 'review') loadReview();
    else if (state.memView === 'profile') loadProfile();
    else loadMemories().catch(handleApiError);
  },
  'open-project-tasks': (el) => openProjectTasks(el.dataset.filter || 'all'),
  'task-filter': (el) => {
    state.taskFilter = el.dataset.filter;
    renderMemory();
    document.querySelector(`.task-filters [data-filter="${state.taskFilter}"]`)?.focus();
  },
  'task-change': (el) => changeTaskStatus(Number(el.dataset.id)),
  'mem-view': (el) => {
    state.memView = el.dataset.view;
    state.memViewByProject[state.projectId] = state.memView;
    try { localStorage.setItem('annie.memoryViews', JSON.stringify(state.memViewByProject)); }
    catch (_) { /* 仍可使用本次会话的选择 */ }
    state.reviewTarget = null;
    if (state.memView === 'review') state.reviewScope = state.projectId ? 'project' : 'personal';
    renderMemory();
    document.querySelector(`.memory-nav [data-view="${state.memView}"]`)?.focus();
    if (state.memView === 'graph') loadMemoryGraph();
    if (state.memView === 'review' || state.memView === 'list') loadReview();
    if (state.memView === 'profile') loadProfile();
  },
  'mem-scope': (el) => {
    state.memScope = el.dataset.scope;
    state.graphFocus = null;
    state.graph = null;
    state.graphKind = '';
    loadMemoryGraph();
  },
  'graph-kind': (el) => { state.graphKind = el.dataset.kind; loadMemoryGraph(); },
  'graph-status': (el) => { state.graphStatus = el.dataset.status; loadMemoryGraph(); },
  'graph-refresh': () => loadMemoryGraph(),
  'graph-fit': () => { state.graphView = { x: 0, y: 0, k: 1 }; applyGraphTransform(); },
  'graph-zoom': (el) => {
    const k = Math.max(0.4, Math.min(2.4,
      state.graphView.k + Number(el.dataset.delta)));
    state.graphView = { ...state.graphView, k };
    applyGraphTransform();
  },
  'graph-node': (el) => {
    state.graphFocus = el.dataset.nodeId;
    renderMemory();
    document.querySelector(`.graph-node[data-node-id="${CSS.escape(state.graphFocus)}"]`)?.focus({ preventScroll: true });
  },
  'graph-expand-focus': () => loadMemoryGraph(),
  'graph-clear-focus': () => { state.graphFocus = null; loadMemoryGraph(); },
  'graph-edge': (el) => {
    const edge = (state.graph?.edges || []).find((e) => e.id === el.dataset.edgeId);
    if (!edge) return;
    if (edge.type === 'manual') {
      pushModal('手动关联', `<p>${esc(edge.note || '无备注')}</p>`,
        `<button class="btn" data-action="modal-close">关闭</button>
         <button class="btn danger" data-action="graph-relation-remove" data-relation-id="${esc(edge.relation_id)}">移除关联</button>`);
    } else {
      toast(`系统关联：${edge.label || edge.type}`, 'info');
    }
  },
  'graph-add-relation': () => openGraphRelationModal(),
  'graph-relation-submit': () => submitGraphRelation(),
  'graph-relation-remove': (el) => removeGraphRelation(Number(el.dataset.relationId)),
  'graph-locate': (el) => {
    closeAllModals();
    const type = el.dataset.type;
    state.memScope = el.dataset.scope === 'personal' ? 'personal' : 'project';
    state.memView = 'graph';
    state.graph = null;
    state.graphQuery = '';
    state.graphKind = '';
    state.graphStatus = 'active';
    state.graphFocus = `${type}:${el.dataset.id}`;
    switchView('memory');
  },
  'mem-filter': (el) => {
    state.memFilter = el.dataset.filter;
    if (state.memFilter === 'archived' && !state.memoriesArchived) loadArchivedMemories();
    else renderMemory();
  },
  'mem-add-focus': el => {
    if (el.closest('#details-drawer')) {
      openProjectTasks('all');
      el = document.querySelector('#view-memory [data-action="mem-add-focus"]');
    }
    if (el) openMemoryEditor(el);
  },
  'mem-add-cancel': () => closeMemoryEditor(),
  'mem-add-discard': () => closeMemoryEditor(true),
  'mem-add-scope': (el) => { state.memAdd.scope = el.dataset.scope; renderMemoryEditor(); },
  'mem-add-kind': (el) => { state.memAdd.kind = el.dataset.kind; renderMemoryEditor(); },
  'mem-add-dimension': (el) => { state.memAdd.dimension = el.dataset.dimension; renderMemoryEditor(); },
  'mem-add-submit': () => submitAddMemory(),
  'mem-add-check': () => checkMemoryAdd(),
  'goto-source-message': (el) => gotoSourceMessage(Number(el.dataset.messageId)),
  'report-generate': () => generateReport(),
  'report-preview': () => previewReportSources(),
  'report-preset': (el) => {
    [state.reportStart, state.reportEnd] = reportRange(el.dataset.range);
    state.reportPreview = null;
    renderReport();
    document.querySelector(`[data-action="report-preset"][data-range="${el.dataset.range}"]`)?.focus();
  },
  'report-copy': async (el) => {
    const content = el.dataset.format === 'markdown' ? state.runFile?.markdown :
      document.querySelector('#view-report .md-preview')?.innerText;
    if (content && await copyText(content)) toast('已复制周报', 'success');
    else toast('无法复制周报', 'error');
  },
  'report-select-run': el => {
    const history = el.closest('.report-history-body');
    if (history) {
      reportPositions.set(state.projectId + ':history', history.closest('.modal-body').scrollTop);
      closeAllModals();
    }
    selectRun(Number(el.dataset.id)).catch(handleApiError);
    if (history) document.querySelector('#view-report .run-detail')?.focus({preventScroll:true});
  },
  'report-retry': (el) => retryRun(Number(el.dataset.runId)),
  'report-open-file': () => openReportFile(),
  'report-show-folder': () => showReportInFolder(),
  'report-refresh': () => loadRuns().catch(handleApiError),
  'report-reload-file': () => { if (runSelection) loadRunFile(runSelection); },
  'run-more': (el) => showPopover(el, [
    { label: '重命名运行', action: 'run-rename', data: { id: el.dataset.runId }, icon: icon('doc', 14) },
    { label: '编辑报告正文', action: 'run-edit', data: { id: el.dataset.runId }, icon: '✎' },
    { label: '删除运行', action: 'run-delete', data: { id: el.dataset.runId }, icon: icon('x', 14) },
  ]),
  'run-rename': (el) => openRunRename(Number(el.dataset.id)),
  'run-rename-submit': () => submitRunRename(),
  'run-edit': (el) => openRunEdit(Number(el.dataset.id)),
  'run-edit-submit': () => submitRunEdit(),
  'run-delete': (el) => confirmDeleteRun(Number(el.dataset.id)),
  'run-delete-confirm': () => doDeleteRun(),
  'model-check': () => runModelCheck(),
  'model-refresh': () => { loadModelStatus().catch(handleApiError); loadProviders(); },
  'mem-review-all': () => openReviewQueue(),
  'review-scope': (el) => openReviewQueue(el.dataset.scope),
  'review-show-all': () => openReviewQueue(state.reviewScope),
  'review-approve': (el) => decideReview(Number(el.dataset.id), 'approve'),
  'review-reject': (el) => decideReview(Number(el.dataset.id), 'reject'),
  'review-edit': (el) => openReviewEdit(Number(el.dataset.id)),
  'review-edit-submit': () => submitReviewEdit(),
  'profile-edit': (el) => openProfileEdit(Number(el.dataset.id)),
  'profile-history': (el) => openProfileHistory(Number(el.dataset.id)),
  'profile-archive': (el) => archiveProfile(Number(el.dataset.id)),
  'profile-edit-submit': () => submitProfileEdit(),
  'profile-edit-reload': () => reloadProfileLatest(),
  'retry-extraction': async (el) => {
    const selection = threadSelection;
    const id = Number(el.dataset.eventId);
    const item = threadEventDetails().find(({ event }) => event.id === id);
    if (item?.phase !== 'extraction_failed') return;
    el.disabled = true;
    try {
      await api(`/api/events/${id}/retry-extraction`, { method: 'POST' });
    } catch (err) {
      if (selection === threadSelection && err.code !== 'invalid_state') handleApiError(err);
    } finally {
      await refreshChatStatus(selection);
      el.disabled = false;
    }
  },
  'ctx-refresh': () => loadContextMonitor(),
  'settings-section': (el) => { state.settingsSection = el.dataset.section; renderSettings(); },
  'set-theme': el => changeAppearance({theme:el.dataset.theme}, el),
  'set-font': el => changeAppearance({fontScale:Number(el.dataset.scale)}, el),
  'set-palette': el => changeAppearance({palette:el.dataset.palette}, el),
  'reduce-motion': el => changeAppearance({reduceMotion:!state.prefs.reduceMotion}, el),
  'reset-appearance': el => changeAppearance({theme:'system',palette:'violet',fontScale:1,reduceMotion:false}, el),
  'toggle-pref': (el) => {
    const k = el.dataset.key;
    if (k === 'streaming') {
      saveBackendSetting({ streaming: state.settings.streaming === 'on' ? 'off' : 'on' });
      return;
    }
    state.prefs[k] = !state.prefs[k];
    persistPrefs(); applyPrefs(); renderSettings();
    if (state.view === 'chat') renderChat();
  },
  'toggle-setting': (el) => saveBackendSetting({ [el.dataset.key]: !state.settings[el.dataset.key] }),
  'set-send-key': (el) => saveBackendSetting({ send_key: el.dataset.value }),
  'set-tone': (el) => saveBackendSetting({ tone: el.dataset.value }),
  'set-verbosity': (el) => saveBackendSetting({ verbosity: el.dataset.value }),
  'set-review-mode': (el) => saveBackendSetting({ review_mode: el.dataset.value }),
  'set-extraction-mode': (el) => saveBackendSetting({ extraction_mode: el.dataset.value }),
  'save-persona': () => {
    const nick = document.getElementById('settings-nickname');
    saveBackendSetting({ nickname: nick ? nick.value.trim() : '' });
  },
  'open-exports': () => { if (BRIDGE && BRIDGE.openPath) BRIDGE.openPath(state.settings.exports_dir); },
  'open-data': () => { if (BRIDGE && BRIDGE.openPath) BRIDGE.openPath(state.settings.data_dir); },
  'learning-refresh': () => loadLearning().catch(handleApiError),
  'learning-project': () => startLearning('project'),
  'learning-all': () => startLearning('all'),
  'learning-retry': (el) => retryLearning(Number(el.dataset.id)),
  'onboarding-settings': () => { state.onboardingDismissed = true; switchView('settings'); },
  'picker-open': (el) => showGlobalModelPicker(el),
  'thinking-open': el => showThinkingPicker(el.isConnected ? el : document.querySelector('.plus-btn')),
  'thinking-select': (el) => { setThinking(el.dataset.level); closePopover(); },
  'picker-select': (el) => { closePopover(); chooseGlobalModel(el.dataset.provider, el.dataset.model); },
  'provider-new': () => openProviderVendorPicker(),
  'vendor-pick': (el) => {
    closeAllModals();
    const tpl = el.dataset.template;
    openProviderForm(null);
    const t = (state.templates || {})[tpl];
    if (t) state.providerForm.id = tpl;
    if (tpl === 'custom') {
      state.providerForm.template = '';
      state.providerForm.name = '';
      state.providerForm.base_url = '';
      state.providerForm.models = [{ id: '', name: '', context_window: null }];
    } else if (t) {
      state.providerForm.template = tpl;
      state.providerForm.name = t.name;
      state.providerForm.base_url = t.base_url;
      state.providerForm.models = (t.models || []).map((id) => ({ id, name: '', context_window: null }));
    }
    renderConfig();
  },
  'provider-edit': (el) => openProviderForm((state.providers || []).find((p) => p.id === el.dataset.id)),
  'provider-save': () => saveProvider(),
  'provider-cancel': () => { state.providerForm = null; renderConfig(); },
  'provider-delete': (el) => deleteProvider(el.dataset.id),
  'provider-test': (el) => testProvider(el.dataset.id),
  'provider-toggle': (el) => toggleProvider(el.dataset.id),
  'provider-import-env': () => importEnvProviders(),
  'provider-model-add': () => {
    readProviderForm();
    if (state.providerForm.models.length >= 200) return;
    state.providerForm.models.push({ id: '', name: '', context_window: null });
    renderConfig();
    const rows = document.querySelectorAll('#view-config .model-row');
    rows[rows.length - 1]?.querySelector('input')?.focus();
  },
  'provider-model-remove': (el) => {
    readProviderForm();
    if (state.providerForm.models.length <= 1) return;
    const index = Number(el.dataset.index);
    state.providerForm.models.splice(index, 1);
    renderConfig();
    const rows = document.querySelectorAll('#view-config .model-row');
    rows[Math.min(index, rows.length-1)]?.querySelector('input')?.focus();
  },
  'usage-refresh': () => loadUsage(),
  'usage-toggle-calls': () => { state.usage.showCalls = !state.usage.showCalls; renderUsage(); },
  'usage-save-prices': () => savePrices(),
  'onboarding-save': () => onboardingSave(),
  'onboarding-skip': () => { state.onboardingDismissed = true; state.onboarding = null; renderChat(); },
  'onboarding-retry': () => { state.providersError = ''; loadProviders(); },
};

document.addEventListener('keydown', e => {
  if (e.key !== 'Escape' || e.isComposing || modalStack.length || popoverOpen()) return;
  const menu = document.querySelector('.thread-menu[open]');
  if (menu) {
    e.stopImmediatePropagation();
    e.preventDefault();
    menu.open = false;
    menu.querySelector('summary').focus();
  }
},true);

document.addEventListener('click', (e) => {
  if (popoverOpen() && !e.target.closest('.popover') && !e.target.closest('[data-popover]')) closePopover();
  const el = e.target.closest('[data-action]');
  const menu = document.querySelector('.thread-menu[open]');
  if (menu && (!menu.contains(e.target) || el) && el?.dataset.action !== 'chat-overflow') menu.open = false;
  if (!el || el.disabled) return;
  const fn = actions[el.dataset.action];
  if (fn) {
    e.preventDefault();
    if (!POPOVER_ACTIONS.has(el.dataset.action)) closePopover();
    fn(el);
  }
});

document.getElementById('modal-root').addEventListener('click', (e) => {
  if (e.target.id === 'modal-root') actions['modal-close']();
});

document.addEventListener('change', (e) => {
  const el = e.target;
  const kind = el.dataset && el.dataset.change;
  if (el.id === 'composer-file-picker') {
    const files = Array.from(el.files || []);
    el.value = '';
    addComposerFiles(files);
  } else if (kind === 'report-start' || kind === 'report-end') {
    state[kind === 'report-start' ? 'reportStart' : 'reportEnd'] = el.value;
    state.reportPreview = null;
    el.closest('.report-controls').querySelector('.report-preview-counts')?.remove();
    const previewButton = el.closest('.report-controls').querySelector('[data-action="report-preview"]');
    if (previewButton) previewButton.disabled = false;
  } else if (kind === 'settings-review_mode') {
    saveSettings({ review_mode: el.value });
  } else if (kind === 'settings-extraction_mode') {
    saveSettings({ extraction_mode: el.value });
  } else if (kind === 'settings-default-model') {
    const [pid, mid] = (el.value || '').split('|');
    if (pid && mid) {
      api('/api/models/active', { method: 'PUT', body: { provider_id: pid, model_id: mid } })
        .then((res) => {
          state.activeModel = res.active || { provider_id: pid, model_id: mid };
          state.modelConfigRevision++;
          toast('默认回复模型已切换', 'success');
          loadModelStatus().catch(() => {});
          renderSettings();
        }).catch(handleApiError);
    }
  } else if (kind === 'settings-role') {
    const role = el.dataset.role;
    const v = el.value;
    let body = { role };
    if (v) {
      const [pid, mid] = v.split('|');
      body = { role, provider_id: pid, model_id: mid };
    }
    api('/api/models/roles', { method: 'PUT', body })
      .then((res) => { state.roles = res.roles || {}; toast('角色模型已更新', 'success'); renderSettings(); })
      .catch(handleApiError);
  } else if (kind === 'role-set') {
    setRole(el.dataset.role, el.value);
  } else if (kind === 'provider-template') {
    readProviderForm();
    const t = (state.templates || {})[el.value];
    state.providerForm.template = el.value;
    if (t) {
      state.providerForm.base_url = t.base_url;
      state.providerForm.models = t.models.map((id) => ({ id, name: '', context_window: null }));
      if (!state.providerForm.name) state.providerForm.name = t.name;
      if (!state.providerForm.id) state.providerForm.id = el.value;
    }
    renderConfig();
  } else if (kind === 'onboard-template') {
    document.getElementById('ob-key').value = '';
    state.onboarding = onboardingDefaults(el.value);
    renderChat();
  } else if (kind === 'usage-from') {
    state.usage.from = el.value; loadUsage();
  } else if (kind === 'usage-to') {
    state.usage.to = el.value; loadUsage();
  }
});

document.addEventListener('input', (e) => {
  if (e.target.matches('#mem-add input, #mem-add select')) {
    const key = memoryDraftKey();
    const draft = memoryDrafts.get(key) || {};
    draft[e.target.id] = e.target.value;
    memoryDrafts.set(key, draft);
  } else if (e.target.id === 'ob-url' || e.target.id === 'ob-model') {
    const ob = state.onboarding ||= onboardingDefaults();
    ob[e.target.id === 'ob-url' ? 'base_url' : 'model_id'] = e.target.value;
  } else if (e.target.id === 'composer-input') {
    state.composerDraft = e.target.value;
    saveDraft(e.target.value);
    autosizeComposer(e.target);
    updateComposerControls();
  } else if (e.target.id === 'mem-query') {
    state.memQuery = e.target.value;
    const pos = e.target.selectionStart;
    renderMemory();
    const el = document.getElementById('mem-query');
    if (el) { el.focus(); el.setSelectionRange(pos, pos); }
  } else if (e.target.id === 'graph-query') {
    if (!e.isComposing) queueGraphSearch(e.target);
  } else if (e.target.dataset && e.target.dataset.modelField) {
    readProviderForm(); // 同步模型行输入到表单状态（不重渲染，保持焦点）
  }
});

function queueGraphSearch(input) {
  state.graphQuery = input.value;
  state.graphFocus = null;
  graphRequest++;
  clearTimeout(graphSearchTimer);
  graphSearchTimer = setTimeout(() => {
    if (input.isConnected && state.view === 'memory' && state.memView === 'graph') loadMemoryGraph();
  }, 260);
}

document.addEventListener('dragover', e => {
  if (e.dataTransfer?.types.includes('Files')) {
    e.preventDefault();
    e.dataTransfer.dropEffect = e.target.closest('.composer') ? 'copy' : 'none';
  }
});

document.addEventListener('drop', e => {
  if (!e.dataTransfer?.types.includes('Files')) return;
  e.preventDefault();
  if (e.target.closest('.composer')) addComposerFiles(e.dataTransfer.files);
});

document.addEventListener('compositionstart', e => {
  if (e.target.id === 'graph-query') {
    clearTimeout(graphSearchTimer);
    graphRequest++;
  }
});
document.addEventListener('compositionend', e => {
  if (e.target.id === 'graph-query') queueGraphSearch(e.target);
});

document.addEventListener('focusin', (e) => {
  if (e.target.id === 'composer-input') state.composerFocused = true;
});
document.addEventListener('focusout', (e) => {
  if (e.target.id === 'composer-input') state.composerFocused = false;
});

document.addEventListener('keydown', (e) => {
  if (document.getElementById('workspace-search').open) return;
  if (e.isComposing || e.keyCode === 229) return;
  trapPanelKeys(e);
  if (popoverOpen() && ['ArrowDown','ArrowUp','Tab'].includes(e.key)) {
    e.preventDefault();
    const choices = [...document.querySelectorAll('#popover-root button:enabled')];
    const delta = e.key === 'ArrowUp' || e.shiftKey ? -1 : 1;
    choices[(choices.indexOf(document.activeElement) + delta + choices.length) % choices.length]?.focus();
    return;
  }
  if (e.key === 'Escape' && popoverOpen()) {
    closePopover();
    popoverTrigger?.focus();
    e.preventDefault();
    return;
  }
  if (modalStack.length && e.key === 'Escape') {
    if (modalStack.length > 1) popModal();
    else actions['modal-close']();
    e.preventDefault();
    return;
  }
  if (modalStack.length && e.key === 'Tab') {
    const controls = [...document.querySelectorAll('#modal-root :is(button, input, select, textarea, a[href],summary):not([disabled])')]
      .filter(el => el.getClientRects().length);
    const first = controls[0], last = controls.at(-1);
    if (first && (!controls.includes(document.activeElement) ||
        (e.shiftKey ? document.activeElement === first : document.activeElement === last))) {
      e.preventDefault();
      (e.shiftKey ? last : first).focus();
    }
    return;
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && !e.isComposing && !modalStack.length) {
    e.preventDefault();
    closePopover();
    openWorkspaceSearch(currentProject());
    return;
  }
  if (e.target.id === 'composer-input' && e.key === 'Enter' && !e.shiftKey
      && !e.isComposing && e.keyCode !== 229) {
    const ctrl = state.settings.send_key === 'ctrl_enter';
    if (ctrl && !(e.ctrlKey || e.metaKey)) return; // Ctrl+Enter 模式：Enter 换行
    e.preventDefault();
    if (!state.sending && !state.activeTurn) sendChat(e.target.value, {useAttachments:true});
    return;
  }
  if ((e.target.classList && e.target.classList.contains('tree-session')) && (e.key === 'Enter' || e.key === ' ')) {
    e.preventDefault();
    actions['select-thread'](e.target);
    return;
  }
  if ((e.target.classList && e.target.classList.contains('tree-project-row'))
      && (e.key === 'Enter' || e.key === ' ')) {
    e.preventDefault();
    actions['select-project-tree'](e.target);
    return;
  }
  if (e.key === 'Escape') {
    if (state.view === 'memory' && document.querySelector('.graph-options[open]')) {
      const filters = document.querySelector('.graph-options[open]');
      filters.open = false;
      filters.querySelector('summary').focus();
      return;
    }
    if (document.body.classList.contains('sidebar-open')) { actions['toggle-sidebar'](); return; }
    if (state.view === 'chat' && state.focusMode && document.getElementById('reading-toggle')) {
      toggleReading();
      document.querySelector('.thread-menu summary')?.focus({preventScroll:true});
      return;
    }
    if (state.view === 'chat' && state.detailsOpen && document.getElementById('details-toggle')) { toggleProjectPanel(); return; }
    if (modalStack.length) closeAllModals();
  }
});

// 消息区滚动：上翻保留阅读位置，回底部恢复跟随
document.addEventListener('scroll', (e) => {
  if (e.target.id === 'messages' && e.target.isConnected && e.target.dataset.thread === String(state.threadId)) {
    const box = e.target;
    const follow = box.scrollTop + box.clientHeight >= box.scrollHeight - 48;
    state.followBottom = follow;
    if (state.threadId && threadSelection.loaded) {
      try {
        const key = `annie.readPosition.${state.threadId}`;
        if (follow) localStorage.removeItem(key);
        else localStorage.setItem(key, String(box.scrollTop));
      } catch (_) { /* 存储不可用 */ }
    }
    const jump = document.getElementById('new-msg-jump');
    if (jump) jump.classList.toggle('hidden', follow);
  } else if (e.target.id === 'trace-list') {
    state.traceScrollTop = e.target.scrollTop;
  }
}, true);

document.addEventListener('toggle', e => {
  if (e.target.matches('.chat-progress') && e.target.isConnected) threadSelection.progressOpen = e.target.open;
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
const INITIAL_VIEW_MAP = { chat: 'chat', memory: 'memory', reports: 'report', report: 'report', model: 'model', config: 'config', usage: 'usage' };
const requestedInitialView = INITIAL_VIEW_MAP[
  new URLSearchParams(window.location.search).get('continuumView') || 'chat'] || 'chat';

async function init() {
  applyResponsive();
  restoreDrafts();
  loadPrefs();
  loadThinking();
  applyPrefs();
  if (BRIDGE && BRIDGE.getPreferences) {
    const prefs = await BRIDGE.getPreferences().catch(() => null);
    if (prefs) { state.prefs = { ...state.prefs, ...prefs }; applyPrefs(); }
  }
  try {
    state.detailsOpen = state.prefs.panelPinned && !document.body.classList.contains('narrow');
    await loadProjects();
    try { state.memViewByProject = JSON.parse(localStorage.getItem('annie.memoryViews') || '{}') || {}; }
    catch (_) { state.memViewByProject = {}; }
    state.memView = rememberedMemoryView(state.projectId);
    loadDraft();
    if (state.projectId) await loadThreads({ restore: state.prefs.restoreLast !== false });
  } catch (err) {
    toast('初始化失败：' + (err.message || '无法连接本地后端'), 'error');
  }
  loadModelStatus().catch(() => {});
  loadModelConfig();
  loadProviders();
  loadCatalog();
  loadSettings().then(() => { if (state.view === 'settings') renderSettings(); });
  loadReview();
  loadLearning().catch(() => {});
  renderCurrentView();
  if (requestedInitialView !== 'chat') switchView(requestedInitialView);
}

init();
window.setInterval(updateProjectReminder, 60000);
