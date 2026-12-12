'use strict';

// ---------- 侧栏：品牌 / 新会话 / 导航 / 工作区树 / 底部状态 ----------

function renderSidebar() {
  const root = document.getElementById('sidebar');
  const scroll = root.querySelector('.ws-tree')?.scrollTop || 0;
  const expandedId = state.expandedProjectId;
  const tree = state.projects.map((p) => {
    const expanded = p.id === expandedId;
    let sessions = '';
    if (expanded) {
      const threads = state.threads;
      const rows = threads.map((t) => `
        <div class="tree-session ${t.id === state.threadId ? 'active' : ''}" data-action="select-thread" data-id="${esc(t.id)}" role="button" tabindex="0" title="${esc(t.title || t.preview || '新会话')}">
          <span class="t">${esc(t.title || t.preview || '新会话')}</span>
          <span class="tree-time">${esc(fmtRelative(t.last_message_at || t.created_at))}</span>
          <button class="thread-more" data-action="thread-more" data-id="${esc(t.id)}" data-popover aria-label="会话操作" title="会话操作">⋯</button>
        </div>`).join('');
      sessions = `<div class="tree-sessions">${rows || '<div class="tree-empty">暂无会话</div>'}</div>`;
    }
    return `<div class="tree-project">
      <div class="tree-project-head">
        <button class="tree-project-row ${expanded ? 'expanded' : ''}" data-action="select-project-tree" data-id="${esc(p.id)}" aria-expanded="${expanded}">
          ${icon('folder', 15)}<span class="p-name">${esc(p.name)}</span><span class="chev">${icon('chev', 12)}</span>
        </button>
        <button class="project-more" data-action="project-more" data-id="${esc(p.id)}" data-popover aria-label="项目操作" title="项目操作">⋯</button>
      </div>${sessions}</div>`;
  }).join('');
  const configured = state.providers?.some(p => p.enabled && p.has_key) || (state.modelConfig && state.modelConfig.configured) || (state.modelStatus && state.modelStatus.configured);
  root.innerHTML = `
    <div class="brand"><img src="${MASCOT}" alt=""><span class="brand-name">安妮 <small>ANNIE</small></span></div>
    <button class="new-thread-btn" data-action="new-thread" ${state.projectId ? '' : 'disabled'}>${icon('plus', 15)} 新会话</button>
    <nav class="side-nav" aria-label="功能导航">
      <button class="side-nav-item" data-action="ws-search-toggle" aria-keyshortcuts="Control+k">${icon('search', 16)} 搜索工作区 <kbd>Ctrl K</kbd></button>
      <button class="side-nav-item ${state.view === 'memory' ? 'active' : ''}" data-action="nav" data-view="memory" data-nav-view="memory">${icon('db', 15)} 项目记忆${state.reviewPending ? `<span class="badge amber nav-badge">${state.reviewPending}</span>` : ''}</button>
      <button class="side-nav-item ${state.view === 'report' ? 'active' : ''}" data-action="nav" data-view="report" data-nav-view="report">${icon('doc', 15)} 周报任务</button>
      <button class="side-nav-item ${state.view === 'usage' ? 'active' : ''}" data-action="nav" data-view="usage" data-nav-view="usage">${icon('chart', 15)} 用量统计</button>
    </nav>
    <div class="ws-head"><span class="ws-title">工作区</span>
      <button class="ws-icon-btn" data-action="add-project" aria-label="添加项目" title="添加项目">${icon('addproj', 15)}</button>
    </div>
    <div class="ws-tree">${tree || '<div class="tree-empty">添加项目后，会话会显示在这里。</div>'}</div>
    <div class="ws-foot">
      <div class="backend-line"><span class="dot ${state.backendAlive && !state.backendRestarting ? '' : 'bad'}"></span>${state.backendRestarting ? '本地后端重启中' : state.backendAlive ? '本地后端在线' : '本地后端离线'}</div>
      <button class="model-entry ${state.view === 'settings' ? 'active' : ''}" data-action="nav" data-view="settings">
        ${icon('settings', 15)} 设置
      </button>
      <button class="model-entry ${state.view === 'model' || state.view === 'config' ? 'active' : ''}" data-action="nav" data-view="model" data-nav-view="model">
        ${icon('target', 14)} 模型状态<span class="m-state">${configured ? '已配置' : '未配置'}</span>
      </button>
    </div>`;
  root.querySelector('.ws-tree').scrollTop = scroll;
}

function welcomeHtml() {
  return `<div class="welcome">
    <div class="wordmark-box"><img src="${WORDMARK}" alt="安妮 ANNIE"></div>
    <h1>从一个本地项目开始</h1>
    <p>选择项目文件夹，和安妮一起梳理任务、记录决定，<br>再用笔记和 Git 提交整理每周进展。</p>
    <button class="btn-primary-big" data-action="add-project">${icon('addproj', 18)} 添加项目</button>
  </div>`;
}

function startConversationHtml(memories) {
  const items = memories?.items || [];
  const tasks = items.filter(item => item.kind === 'task' && item.value.status !== 'cancelled');
  const done = tasks.filter(t => t.value.status === 'done').length;
  const blocked = tasks.filter(t => t.value.status === 'blocked').length;
  const focusId = items.find(i => i.kind === 'focus')?.value.task_id;
  const focus = tasks.find(t => t.id === focusId);
  const progress = tasks.length ? `已完成 ${done} / ${tasks.length} 项${blocked ? ` · ${blocked} 项阻塞` : ''}` : '';
  return `<section class="start-session">
    <div class="orbit"><img src="${MASCOT}" alt="">${icon('star', 15)}${icon('star', 9)}</div>
    <h2>今天想推进什么？</h2>
    ${tasks.length ? `<button class="project-progress" data-action="nav" data-view="memory">
      ${focus ? `<span>优先处理 · ${esc(focus.value.title)}</span>` : ''}
      <progress value="${done}" max="${tasks.length}" aria-label="项目进度"></progress>
      ${progress} ${icon('chev', 12)}</button>`
      : '<p>从一条进展开始，安妮会把任务和决定留在项目记忆里。</p>'}
    <div class="start-actions">
      <button data-action="quick-prompt" data-prompt="今天的进展是：">${icon('edit', 19)}<strong>记录进展</strong><span>补充今天完成的工作</span></button>
      <button data-action="quick-prompt" data-prompt="请结合项目记忆，列出当前未完成的任务和阻塞项，建议我下一步优先做什么。">${icon('plan', 19)}<strong>规划下一步</strong><span>梳理待办和阻塞项</span></button>
      <button data-action="nav" data-view="report">${icon('doc', 19)}<strong>整理周报</strong><span>选择日期，查看记录</span></button>
    </div>
  </section>`;
}
