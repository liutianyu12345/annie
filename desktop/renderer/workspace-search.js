'use strict';

// 弹窗独立于会话树和 SSE 渲染，输入法组合期间保持输入节点不变。
function createWorkspaceSearch({ dialog, api, esc, icon, navigate }) {
  let timer, request;
  let selected = 0;
  let results = [];
  let projectId = null;
  let input, list, project;

  function cancel() {
    clearTimeout(timer);
    request?.abort();
    request = null;
  }

  function highlight(value, query) {
    if (!query) return esc(value);
    const literal = query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return String(value).split(new RegExp(`(${literal})`, 'ig'))
      .map((part, i) => i % 2 ? `<mark>${esc(part)}</mark>` : esc(part)).join('');
  }

  function select(index) {
    if (!results.length) return;
    selected = (index + results.length) % results.length;
    const id = `search-option-${selected}`;
    input.setAttribute('aria-activedescendant', id);
    list.querySelectorAll('[role="option"]').forEach((el) =>
      el.setAttribute('aria-selected', String(el.id === id)));
    document.getElementById(id)?.scrollIntoView({ block: 'nearest' });
  }

  function show(items, q) {
    results = items;
    list.innerHTML = items.map((item, index) => `
      <button class="search-item" role="option" id="search-option-${index}" data-index="${index}" tabindex="-1">
        ${icon(item.threadId ? 'chat' : 'folder', 18)}
        <span class="search-main"><span class="search-title">${highlight(item.name, q)}</span>
        ${item.snippet ? `<span class="search-snippet">${highlight(item.snippet, q)}</span>` : ''}</span>
        <span class="search-context">${esc(item.context)}</span>
      </button>`).join('') || '<div class="tree-empty">没有找到匹配的内容，试试其他关键词。</div>';
    list.scrollTop = 0;
    select(0);
  }

  async function search(q) {
    const controller = new AbortController();
    request = controller;
    const params = new URLSearchParams({ q, limit: 20 });
    if (projectId) params.set('project_id', projectId);
    try {
      const data = await api(`/api/search?${params}`, { signal: controller.signal });
      if (controller !== request) return;
      show([
        ...data.projects.map(p => ({ projectId: p.id, name: p.name, context: '项目' })),
        ...data.threads.map(t => ({
          threadId: t.id, projectId: t.project_id, messageId: t.message_id,
          name: t.title || t.preview || `会话 #${t.id}`, context: t.project_name,
          snippet: t.snippet,
        })),
      ], q);
    } catch (err) {
      if (controller !== request) return;
      list.innerHTML = `<div class="tree-empty">${esc(err.message)} <button class="btn small" data-retry>重试</button></div>`;
    }
  }

  function update(composing = false) {
    cancel();
    results = [];
    input.removeAttribute('aria-activedescendant');
    const q = input.value.trim();
    list.innerHTML = `<div class="tree-empty">${q ? '正在搜索…' : '输入项目名、会话标题或消息内容'}</div>`;
    if (!q && !composing) {
      show([{ name:'新会话', command:'new-thread', context:'快捷操作' },
        { name:'打开项目记忆', command:'memory', context:'快捷操作' },
        { name:'打开项目周报', command:'report', context:'快捷操作' }].filter(item => project || item.command === 'memory'), '');
      return;
    }
    if (q && !composing) timer = setTimeout(() => search(q), 180);
  }

  function choose(index) {
    const result = results[index];
    if (!result) return;
    dialog.close();
    if (result.command === 'new-thread') actions['new-thread']();
    else if (result.command) actions.nav({dataset:{view:result.command}});
    else navigate(result);
  }

  dialog.addEventListener('close', cancel);
  dialog.addEventListener('click', e => {
    if (e.target === dialog || e.target.closest('[data-close]')) dialog.close();
    const option = e.target.closest('[data-index]');
    if (option) choose(Number(option.dataset.index));
    if (e.target.closest('[data-retry]')) update();
    const scope = e.target.closest('[data-scope]');
    if (scope) {
      projectId = Number(scope.dataset.scope) || null;
      dialog.querySelectorAll('[data-scope]').forEach(b => b.setAttribute('aria-pressed', b === scope));
      update();
      input.focus();
    }
  });

  return function open(current) {
    project = current;
    if (dialog.open) { input.focus(); return; }
    projectId = null;
    dialog.innerHTML = `<div class="search-inner">
      <div class="search-field">${icon('search', 20)}
        <input id="ws-search-input" placeholder="搜索项目、会话或消息" aria-label="关键词" role="combobox"
          aria-controls="search-list" aria-expanded="true" autocomplete="off" autofocus>
        <button data-close aria-label="关闭搜索">Esc</button>
      </div>
      <div class="search-scopes">
        <button data-scope="" aria-pressed="true">全部项目</button>
        ${project ? `<button data-scope="${esc(project.id)}" aria-pressed="false">仅当前项目 · ${esc(project.name)}</button>` : ''}
      </div>
      <div class="search-results" id="search-list" role="listbox" aria-label="搜索结果"></div>
      <div class="search-help">↑ ↓ 选择　 Enter 打开　 Esc 关闭</div>
    </div>`;
    input = dialog.querySelector('input');
    list = dialog.querySelector('.search-results');
    input.addEventListener('input', e => update(e.isComposing));
    input.addEventListener('compositionend', () => update());
    input.addEventListener('keydown', e => {
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        select(selected + (e.key === 'ArrowDown' ? 1 : -1));
      } else if (e.key === 'Enter') {
        e.preventDefault();
        choose(selected);
      }
    });
    update();
    dialog.showModal();
  };
}
