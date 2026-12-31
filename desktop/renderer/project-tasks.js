'use strict';

const taskChanges = new Map();
const taskActions = {
  todo: { status: 'doing', label: '开始处理' },
  doing: { status: 'done', label: '标记完成' },
  blocked: { status: 'doing', label: '解除阻塞' },
  done: { status: 'doing', label: '重新打开' },
};

function projectTasks(memories) {
  return (memories?.items || []).filter(item =>
    item.kind === 'task' && !item.is_archived && item.value.status !== 'cancelled');
}

function projectBrief(memories) {
  const tasks = projectTasks(memories);
  const today = fmtDateInput(new Date());
  const byDate = task => Boolean(task.value.due_on && task.value.due_on <= today);
  const open = tasks.filter(task => task.value.status !== 'done');
  const priority = memories?.items.find(item => item.kind === 'focus')?.value.task_id;
  return {
    due: open.filter(byDate),
    blocked: open.filter(task => task.value.status === 'blocked'),
    completed: tasks.filter(task => task.value.status === 'done' && task.value.completed_on === today),
    priority: open.find(task => task.id === priority),
  };
}

function openProjectBrief() {
  const project = currentProject();
  if (!project) return;
  const brief = projectBrief(state.memories);
  const section = (title, tasks) => tasks.length ? `<section class="brief-section">
    <h4>${title}</h4><ul>${tasks.map(task => `<li>
      <button class="link-btn" data-action="mem-source" data-item-id="${esc(task.id)}">${esc(task.value.title)}</button>
      ${task.value.due_on ? `<span class="muted"> · 截止 ${esc(task.value.due_on)}</span>` : ''}
    </li>`).join('')}</ul></section>` : '';
  pushModal(`今日项目简报 · ${project.name}`, `
    ${!state.memories ? '<p class="muted">项目任务尚未加载。</p>' : ''}
    ${section('当前优先事项', brief.priority ? [brief.priority] : [])}
    ${section('今日到期与逾期', brief.due)}
    ${section('阻塞', brief.blocked)}
    ${section('今日完成', brief.completed)}
    <button class="link-btn" data-action="brief-review">查看待审核（${state.reviewPending}）</button>`, `
      ${state.prefs.projectReminders && (brief.due.length || brief.blocked.length)
        ? '<button class="btn" data-action="snooze-project-reminder">一小时后提醒</button>' : ''}
      <button class="btn primary" data-action="modal-close">完成</button>`);
  document.querySelector('#modal-root .modal-body button')?.focus();
}

function updateProjectReminder() {
  if (!state.prefs.projectReminders || !state.projectId || !state.memories) return;
  const today = fmtDateInput(new Date());
  const records = state.prefs.reminderRecords || {};
  const prior = records[state.projectId];
  if (prior?.day === today && (!prior.snoozedUntil || prior.snoozedUntil > Date.now())) return;
  const {due, blocked} = projectBrief(state.memories);
  if (!due.length && !blocked.length) return;
  state.prefs.reminderRecords = { ...records, [state.projectId]: {day:today} };
  persistPrefs();
  toast(`${currentProject()?.name || '当前项目'}有 ${due.length} 项到期、${blocked.length} 项阻塞。可打开今日简报查看。`);
}

function snoozeProjectReminder() {
  if (!state.prefs.projectReminders || !state.projectId) return;
  state.prefs.reminderRecords = {
    ...state.prefs.reminderRecords,
    [state.projectId]: { day: fmtDateInput(new Date()), snoozedUntil: Date.now() + 3600000 },
  };
  persistPrefs();
  closeAllModals();
  toast('已暂缓一小时');
}

function openProjectTasks(filter) {
  state.taskFilter = filter;
  state.memView = 'tasks';
  if (document.body.classList.contains('narrow')) {
    state.sidebarOpen = false;
    applyResponsive();
  }
  switchView('memory');
  document.getElementById('memory-task-heading')?.focus({ preventScroll: true });
}

function taskListHtml() {
  if (!state.projectId) return '<div class="empty-tip">添加项目后即可管理任务。</div>';
  if (state.taskLoadError) return `<div class="empty-tip" role="alert">${esc(state.taskLoadError)}
    <button class="btn small" data-action="mem-refresh">重新加载</button></div>`;
  if (!state.memories) return '<div class="empty-tip" role="status">正在加载任务…</div>';
  const tasks = projectTasks(state.memories);
  const focusId = state.memories.items.find(i => i.kind === 'focus')?.value.task_id;
  const blocked = tasks.filter(t => t.value.status === 'blocked');
  const done = tasks.filter(t => t.value.status === 'done').length;
  const rank = t => t.id === focusId ? 0 : t.value.status === 'done' ? 2 : 1;
  const visible = (state.taskFilter === 'all' ? [...tasks] : tasks.filter(t => state.taskFilter === 'open' ? t.value.status !== 'done' : t.value.status === state.taskFilter)).sort((a, b) =>
    rank(a) - rank(b) || (b.valid_from || 0) - (a.valid_from || 0));
  const rows = visible.map(task => {
    const { status, title, due_on, completed_on } = task.value;
    const action = taskActions[status];
    const busy = taskChanges.get(task.id)?.busy;
    const info = [
      task.id === focusId && '当前优先事项',
      due_on && `截止 ${due_on}`,
      status === 'done' && completed_on && `完成于 ${completed_on}`,
    ].filter(Boolean).join(' · ');
    return `<li class="project-task" data-task-id="${esc(task.id)}">
      <div class="task-info">
        <div class="task-title">
          <strong>${esc(title)}</strong>
          <span class="badge ${status === 'done' ? 'green' : status === 'blocked' ? 'amber' : 'blue'}">${esc(TASK_STATUS_ZH[status] || status)}</span>
        </div>
        <div class="task-meta">
          ${info ? `<span>${esc(info)}</span>` : ''}
          <button class="link-btn" data-action="mem-source" data-item-id="${esc(task.id)}">查看来源</button>
          <button class="link-btn" data-action="mem-edit" data-item-id="${esc(task.id)}">编辑</button>
        </div>
      </div>
      ${action ? `<button class="btn task-change" data-action="task-change" data-id="${esc(task.id)}"
        aria-label="${esc(action.label + ' · ' + title)}" ${busy ? 'disabled' : ''}>${busy ? '正在保存…' : action.label}</button>` : ''}
    </li>`;
  }).join('');
  return `<section class="card project-tasks" aria-labelledby="memory-task-heading">
    <div class="task-progress">
      <h3 id="memory-task-heading" tabindex="-1">项目进度</h3>
      <span class="task-count" role="status">已完成 ${done} / ${tasks.length} 项</span>
      ${tasks.length ? `<progress value="${done}" max="${tasks.length}" aria-label="任务完成进度"></progress>` : ''}
    </div>
    <div class="task-filters" aria-label="筛选任务">
      <button class="chip" data-action="task-filter" data-filter="all" aria-pressed="${state.taskFilter === 'all'}">全部任务 <span>${tasks.length}</span></button>
      <button class="chip" data-action="task-filter" data-filter="open" aria-pressed="${state.taskFilter === 'open'}">剩余任务 <span>${tasks.length - done}</span></button>
      ${['todo','doing','done'].map(status => `<button class="chip" data-action="task-filter" data-filter="${status}"
        aria-pressed="${state.taskFilter === status}">${esc(TASK_STATUS_ZH[status])} <span>${tasks.filter(t => t.value.status === status).length}</span></button>`).join('')}
      <button class="chip" data-action="task-filter" data-filter="blocked" aria-pressed="${state.taskFilter === 'blocked'}">阻塞 <span>${blocked.length}</span></button>
    </div>
    ${rows ? `<ul class="task-list">${rows}</ul>` : `<div class="empty-tip">${state.taskFilter !== 'all'
      ? '当前筛选下没有任务。 <button class="link-btn" data-action="task-filter" data-filter="all">查看全部任务</button>'
      : '还没有任务。 <button class="link-btn" data-action="mem-add-focus" data-kind="task">添加任务</button>'}</div>`}
  </section>`;
}

async function changeTaskStatus(itemId) {
  const pid = state.projectId;
  const task = projectTasks(state.memories).find(t => t.id === itemId);
  const action = task && taskActions[task.value.status];
  const previous = taskChanges.get(itemId);
  if (!action || previous?.busy) return;
  const payload = previous && previous.payload.expected_version === task.version ? previous.payload : {
    request_id: crypto.randomUUID(),
    expected_version: task.version,
    value: { status: action.status, completed_on: action.status === 'done' ? fmtDateInput(new Date()) : null },
  };
  const change = { payload, busy: true };
  taskChanges.set(itemId, change);
  const active = () => state.projectId === pid && state.view === 'memory' && state.memView === 'tasks';
  if (active()) renderMemory();
  try {
    const { result } = await api(`/api/memories/${itemId}`, { method: 'PATCH', body: payload });
    taskChanges.delete(itemId);
    if (pid !== state.projectId) return;
    const updates = result.applied || [];
    if (state.memories && updates.length) {
      state.memories.items = state.memories.items.map(item => {
        const updated = updates.find(it => it.item_id === item.id && it.version > item.version);
        return updated ? { ...item, version: updated.version, value: updated.value,
          valid_from: Date.now(), source: { source: 'panel' } } : item;
      });
    }
    if (active()) {
      if (result.status === 'conflict') toast('任务已有更新，正在刷新最新状态。', 'error');
      else toast(`任务已更新为「${TASK_STATUS_ZH[action.status]}」`, 'success');
    }
    invalidateMemories({ keepCurrent: true });
    await loadMemories();
  } catch (err) {
    if (err instanceof ApiError) taskChanges.delete(itemId);
    if (active()) {
      if (err instanceof ApiError) handleApiError(err);
      else toast('保存结果待确认，重试将沿用本次请求。', 'error');
    }
  } finally {
    change.busy = false;
    if (active()) {
      renderMemory();
      if (document.activeElement === document.body) {
        const next = document.querySelector(`.task-change[data-id="${itemId}"]`) || document.getElementById('memory-task-heading');
        next?.focus({ preventScroll: true });
      }
    }
  }
}
