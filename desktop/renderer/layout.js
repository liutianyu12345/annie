'use strict';

const desktopScheme = matchMedia('(prefers-color-scheme: dark)');
desktopScheme.addEventListener('change', () => applyColors(state.prefs));

function applyColors(prefs) {
  const dark = prefs.theme === 'dark' || (prefs.theme === 'system' && desktopScheme.matches);
  const root = document.documentElement;
  root.style.colorScheme = dark ? 'dark' : 'light';
  root.dataset.palette = prefs.palette;
  root.classList.toggle('reduce-motion', prefs.reduceMotion);
  for (const [key, value] of Object.entries(annieTheme.colors(prefs.palette, dark))) {
    root.style.setProperty('--' + key, value);
  }
}

function appearanceHtml(p) {
  return `<div class="settings-row"><span>配色</span>
    ${Object.entries(annieTheme.palettes).map(([name, [label]]) =>
      `<button class="btn small swatch" data-action="set-palette" data-palette="${name}"
       aria-pressed="${name === p.palette}" style="--sample:${annieTheme.colors(name, false).primary}">${label}</button>`).join('')}
    </div>
    <div class="settings-row"><span>减少动效</span>
      <button class="btn small" data-action="reduce-motion" aria-pressed="${p.reduceMotion}">${p.reduceMotion ? '开启' : '跟随系统'}</button>
    </div>
    <div class="settings-row"><button class="link-btn" data-action="reset-appearance">恢复默认外观</button></div>`;
}

function changeAppearance(patch, trigger) {
  Object.assign(state.prefs, patch);
  applyPrefs();
  persistPrefs();
  if (state.view === 'settings') {
    renderSettings();
    const buttons = document.querySelectorAll('.settings-body [data-action]');
    [...buttons].find(b => b.dataset.action === trigger.dataset.action &&
      b.dataset.palette === trigger.dataset.palette && b.dataset.theme === trigger.dataset.theme &&
      b.dataset.scale === trigger.dataset.scale)?.focus({preventScroll:true});
  }
}

function taskPanelHtml() {
  const tasks = projectTasks(state.memories);
  const done = tasks.filter(t => t.value.status === 'done');
  const open = tasks.filter(t => t.value.status !== 'done');
  const blocked = open.filter(t => t.value.status === 'blocked');
  const priority = state.memories?.items.find(t => t.kind === 'focus')?.value.task_id;
  const list = items => items.map(t =>
    `<button class="panel-task" data-action="mem-source" data-item-id="${esc(t.id)}">
      <span>${priority === t.id ? '★ ' : ''}${esc(t.value.title)}</span><small class="${t.value.status === 'blocked' ? 'blocked' : ''}">${esc(TASK_STATUS_ZH[t.value.status] || '待办')}${t.value.due_on ? ' · ' + esc(t.value.due_on) : ''}</small>
    </button>`).join('');
  if (!state.memories || state.taskLoadError) return taskListHtml();
  return `<section class="drawer-section">
    ${tasks.length ? `<div class="panel-ratio"><strong>${Math.round(100 * done.length / tasks.length)}%</strong> 已完成 ${done.length} / ${tasks.length} 项</div>
      <progress aria-label="任务完成进度" value="${done.length}" max="${tasks.length}"></progress>
      ${blocked.length ? `<button class="link-btn blocked" data-action="open-project-tasks" data-filter="blocked">⚠ ${blocked.length} 项阻塞</button>` : ''}
      ${blocked.length && state.chatTab === 'chat' ? `<button class="link-btn panel-prompt" data-action="task-followup" data-id="${esc(blocked[0].id)}">起草跟进消息 ↵</button>` : ''}
      <h4>剩余任务</h4>${list([...blocked,...open.filter(t => t.value.status !== 'blocked')].slice(0,5)) || '全部完成'}
      <button class="link-btn" data-action="open-project-tasks" data-filter="all">查看全部任务 →</button>
      ${done.length ? '<h4>最近完成</h4>' + list(done.sort((a,b) => b.valid_from-a.valid_from).slice(0,3)) : ''}`
      : '<button class="btn" data-action="mem-add-focus" data-kind="task">添加任务</button>'}
      <button class="btn panel-report" data-action="nav" data-view="report">查看项目周报 ↗</button>
    </section>`;
}

function syncLayout() {
  const body = document.body;
  const page = document.getElementById('chat-page');
  const narrow = body.classList.contains('narrow');
  const sidebar = document.getElementById('sidebar');
  const appMain = document.getElementById('main');
  const focus = state.view === 'chat' && state.focusMode && !!page;
  body.classList.toggle('reading', focus);
  sidebar.inert = focus || (narrow && !state.sidebarOpen);
  const sidebarButton = document.querySelector('[data-action="toggle-sidebar"]');
  sidebarButton.setAttribute('aria-expanded', String(state.sidebarOpen && !focus));
  appMain.inert = narrow && state.sidebarOpen && !focus;
  const title = document.getElementById('titlebar');
  title.inert = false;
  if (!page || state.view !== 'chat') return;
  const open = state.detailsOpen && !focus && !(narrow && state.sidebarOpen);
  const drawer = document.getElementById('details-drawer');
  if (open && !drawer.querySelector('.drawer-body').childElementCount) {
    drawer.querySelector('.drawer-body').innerHTML = drawerHtml();
  }
  document.getElementById('reading-toggle').setAttribute('aria-pressed', String(focus));
  const width = page.clientWidth;
  const docked = open && !narrow && width >= 880;
  drawer.querySelector('[data-action="pin-details"]').hidden = !docked;
  page.classList.toggle('docked', docked);
  page.classList.toggle('overlay-open', open && !docked);
  const remaining = width - (docked ? 320 : 0);
  page.classList.toggle('tight', remaining < 560);
  page.classList.toggle('mini', remaining < 520);
  sidebar.inert = sidebar.inert || (open && !docked);
  title.inert = open && !docked;
  page.classList.toggle('compact', remaining < 826);
  drawer.classList.toggle('open', open);
  drawer.setAttribute('aria-hidden', String(!open));
  drawer.inert = !open;
  drawer.setAttribute('role', docked ? 'complementary' : 'dialog');
  if (open && !docked) drawer.setAttribute('aria-modal', 'true');
  else drawer.removeAttribute('aria-modal');
  document.getElementById('details-toggle').setAttribute('aria-expanded', String(open));
  for (const child of page.children) {
    if (child !== drawer && !child.classList.contains('drawer-shade')) child.inert = open && !docked;
  }
  if (open && !docked && !modalStack.length && !document.querySelector('dialog[open]') && !drawer.contains(document.activeElement)) drawer.querySelector('button')?.focus();
}

function changeLayout(change) {
  const box = state.view === 'chat' && document.getElementById('messages');
  const end = box && box.scrollHeight - box.scrollTop - box.clientHeight < 48;
  const top = box?.getBoundingClientRect().top;
  const anchor = box && [...box.querySelectorAll('.msg')].find(m => m.getBoundingClientRect().bottom > top);
  const offset = anchor?.getBoundingClientRect().top - top;
  change();
  syncLayout();
  if (box && end) box.scrollTop = box.scrollHeight;
  else if (anchor) box.scrollTop += anchor.getBoundingClientRect().top - box.getBoundingClientRect().top - offset;
}

function toggleReading() {
  changeLayout(() => {
    state.focusMode = !state.focusMode;
    document.getElementById('reading-toggle').textContent = state.focusMode ? '退出专注' : '专注';
  });
}

function toggleProjectPanel() {
  const drawer = document.getElementById('details-drawer');
  if (!drawer) return;
  changeLayout(() => {
    if (state.focusMode) {
      state.focusMode = false;
      document.getElementById('reading-toggle').textContent = '专注';
      state.detailsOpen = true;
    } else state.detailsOpen = !state.detailsOpen;
    if (state.detailsOpen) {
      drawer.querySelector('.drawer-body').innerHTML = drawerHtml();
      const pin = drawer.querySelector('[data-action="pin-details"]');
      pin.setAttribute('aria-pressed', String(state.prefs.panelPinned));
      pin.textContent = state.prefs.panelPinned ? '取消固定' : '固定面板';
      if (document.body.classList.contains('narrow')) {
        state.sidebarOpen = false;
        applyResponsive();
      }
    } else if (state.prefs.panelPinned) {
      state.prefs.panelPinned = false;
      persistPrefs();
    }
  });
  if (state.detailsOpen) {
    drawer.querySelector('[aria-label="关闭详情"]')?.focus({preventScroll:true});
    loadContextMonitor();
  }
  else document.getElementById('details-toggle')?.focus({preventScroll:true});
}

function trapPanelKeys(e) {
  const overlay = document.querySelector('body.sidebar-open .sidebar, #view-chat:not(.hidden) .overlay-open .details-drawer');
  if (!overlay || modalStack.length || popoverOpen()) return;
  if (e.key === 'Tab') {
    const controls = [...overlay.querySelectorAll('button:enabled,[tabindex="0"],summary,input:enabled,a[href]')]
      .filter(node => node.getClientRects().length);
    const from = e.shiftKey ? controls[0] : controls.at(-1);
    if (!overlay.contains(document.activeElement) || document.activeElement === from) {
      e.preventDefault();
      (e.shiftKey ? controls.at(-1) : controls[0])?.focus();
    }
  }
}

// 仅保留当前窗口的阅读位置，切项目时用复合键隔离。
const reportPositions = new Map();
function rememberReportPosition(root) {
  const list = root.querySelector('.run-list');
  if (!list) return;
  const key = list.dataset.project;
  const body = root.querySelector('.page-scroll');
  reportPositions.set(key + ':list', list.scrollTop);
  if (list.dataset.ready === 'yes') reportPositions.set(key + ':' + list.dataset.run, body.scrollTop);
}

function restoreReportPosition(root, project, run) {
  const list = root.querySelector('.run-list');
  list.dataset.run = String(run);
  list.dataset.ready = state.runFile?.markdown != null ? 'yes' : 'no';
  list.scrollTop = reportPositions.get(project + ':list') || 0;
  root.querySelector('.page-scroll').scrollTop = list.dataset.ready === 'yes' ? reportPositions.get(project + ':' + run) || 0 : 0;
}

function usageOverview(totals, hitRate, coverage) {
  const figures = [
    ['调用次数', fmtNum(totals.calls)],
    ['Token 合计', fmtNum(totals.total)],
    ['总耗时', totals.seconds.toFixed(1) + ' 秒'],
    ['估算费用', totals.hasCost ? '¥' + totals.cost.toFixed(4) : '无法估算'],
  ];
  return `<dl class="usage-overview">${figures.map(([label, value]) =>
    `<div><dt>${label}</dt><dd>${esc(value)}</dd></div>`).join('')}</dl>
    <span class="small-text muted">输入缓存命中率 ${hitRate == null ? '未报告' : hitRate + '%'} · 计量覆盖 ${coverage}%</span>`;
}
