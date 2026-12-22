'use strict';

function fixture() {
  const projects = [{id: 1, name: '安妮桌面助手'}, {id: 2, name: '学习计划'}];
  const threads = [{id: 5, title: '讨论新版交互'}, {id: 3, title: '搜索功能验收'}];
  const tasks = ['确认搜索范围', '实现消息定位', '补充测试'].map((title, i) => ({
    id: i+1, version: 1, kind: 'task', value: {title, status: ['done','doing','blocked'][i]},
  }));
  localStorage.setItem('annie.prefs', JSON.stringify({restoreLast: location.hash !== '#fresh'}));
  localStorage.setItem('annie.lastProject', '1');
  localStorage.setItem('annie.lastThread', '3');
  localStorage.removeItem('annie.lastThread.1');
  localStorage.removeItem('annie.drafts');
  window.EventSource = class {
    constructor() { this.events = {}; }
    addEventListener(type, fn) { this.events[type] = fn; }
    close() {}
  };
  window.fetch = async url => {
    const endpoint = new URL(url);
    const route = endpoint.pathname;
    if (route === '/api/search' && endpoint.searchParams.get('project_id') === '1') {
      return new Response(JSON.stringify({projects:[],threads:[]}));
    }
    const data = {
      '/api/projects': { projects },
      '/api/projects/1/threads': { threads },
      '/api/projects/2/threads': { threads: [{ id: 8, title: '课程设计' }] },
      '/api/projects/1/memories': { items: [...tasks, {id: 4, kind: 'focus', value: {task_id: 2}}] },
      '/api/projects/2/memories': {items: []},
      '/api/threads/3/messages': {thread: {id: 3}, messages: []},
      '/api/threads/5/messages': {thread: {id: 5}, messages: []},
      '/api/threads/8/messages': {thread: {id: 8}, messages: [
        {id: 9, role:'user',content:'请检查课程设计的进度。',created_at:Date.now()},
        {id: 10, role:'assistant',content:'已完成数据清洗。下一步可以整理 **数据分析** 结果。',created_at:Date.now()},
      ]},
      '/api/search': {projects:[],threads:[{id:8, project_id:2,project_name:'学习计划',
        title:'课程设计',snippet:'已完成数据清洗。下一步可以整理数据分析结果。',message_id:10}]},
      '/api/providers': {providers:[{id:'demo',enabled:true,has_key:true,name:'本地模型'}],
        active:{provider_id:'demo',model_id:'Qwen'}},
    };
    return new Response(JSON.stringify(data[route] || {}));
  };
}


fixture();


// 无需联网或模型。首次渲染结束后按用户操作顺序检查各入口。
async function exerciseWorkspace() {
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  const check = (ok, label) => { if (!ok) throw new Error(label); };
  const view = location.hash.slice(1);
  await pause(150);
  if (view === 'dark') { state.prefs.fontScale = 1.1; applyPrefs(); }
  if (view !== 'dark') {
    state.prefs.theme = 'light';
    applyPrefs();
  }
  if (['tasks', 'reports', 'settings', 'graph', 'graph-compact', 'connection', 'attachments'].includes(view)) {
    await exerciseOptimization(view, check, pause);
    return;
  }
  if (view === 'fresh') {
    check(!state.threadId && state.threads.length === 2 && document.querySelector('.start-session'),
      '关闭恢复后展示空会话并保留会话树');
    return;
  }
  if (view === 'onboard') {
    state.providers = [];
    state.modelStatus = null;
    renderSidebar();
    renderChat();
    check(document.getElementById('ob-key')?.type === 'password', '密钥输入框');
    return;
  }
  if (view === 'welcome') {
    state.projects = [];
    state.projectId = null;
    renderSidebar();
    renderChat();
    check(document.querySelector('.welcome [data-action=add-project]'), '首次添加项目');
    return;
  }
  check(state.threadId === 3, '恢复历史会话');
  check(document.querySelectorAll('.start-actions button').length === 3, '快速操作');
  check(document.querySelector('.project-progress progress')?.value === 1, '完成数');
  check(document.body.scrollWidth <= innerWidth &&
    document.querySelector('.composer').getBoundingClientRect().bottom <= innerHeight, '输入区可见');
  if (view === 'dark' || view === 'start') return;
  document.querySelector('[data-action=quick-prompt]').click();
  check(state.composerDraft === '今天的进展是：', '预填草稿');
  document.dispatchEvent(new KeyboardEvent('keydown', {key:'k', ctrlKey:true}));
  const input = document.getElementById('ws-search-input');
  input.value = '数据';
  input.dispatchEvent(new Event('input'));
  await pause(240);
  check(document.querySelectorAll('.search-results mark').length === 2, '高亮');
  if (view === 'search') return;
  document.querySelector('[data-scope="1"]').click();
  await pause(240);
  check(!document.querySelector('.search-item'), '仅当前项目');
  document.querySelector('[data-scope=""]').click();
  await pause(240);
  input.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter'}));
  await pause(100);
  check(state.threadId === 8 && document.querySelector('#msg-10.flash'), '跨项目定位');
  if (view === 'chat') return;
  const stream = threadSelection.stream;
  await selectProject(1);
  check(state.threadId === 3 && state.composerDraft === '今天的进展是：', '恢复项目和草稿');
  const delta = {data:JSON.stringify({turn_id:12,attempt_id:'one',text:'回复',seq:1})};
  stream.events.delta(delta);
  check(!state.streaming, '丢弃旧会话增量');
  state.activeTurn = {turn_id:12,attempt_id:'one'};
  state.streaming = {turnId:12,attemptId:'one',seq:0,text:''};
  renderChat();
  const composer = document.getElementById('composer-input');
  composer.value = '';
  composer.dispatchEvent(new Event('input',{bubbles:true}));
  check(!document.querySelector('.send-btn.stop').disabled, '可以停止生成');
  const original = window.requestAnimationFrame;
  const queued = [];
  window.requestAnimationFrame = cb => queued.push(cb);
  try {
    const events = threadSelection.stream.events;
    events.delta(delta);
    events.delta(delta);
    events.delta({data:JSON.stringify({turn_id:12,attempt_id:'one',text:'结束',seq:2})});
    check(queued.length === 1, '增量按帧合并');
    queued[0]();
    check(document.querySelector('#msg-streaming .md-body').textContent === '回复结束', '增量去重');
    check(composer === document.getElementById('composer-input'), '流式期间保留输入节点');
  } finally { window.requestAnimationFrame = original; }
  await openWorkspaceResult({projectId:2,threadId:8});
  await pause(50);
  check(!state.activeTurn && !state.streaming, '切换时重置流式状态');

  const fetchData = window.fetch;
  let complete;
  window.fetch = (url, options) => {
    if (options?.method !== 'POST') return fetchData(url, options);
    const { request_id } = JSON.parse(options.body);
    return new Promise(resolve => {
      complete = () => resolve(new Response(JSON.stringify({
        event: {request_id}, streaming:true, turn_id:87, attempt_id:'late',
      })));
    });
  };
  const pending = sendChat('测试迟到的回执');
  await selectProject(1);
  complete();
  await pending;
  check(state.threadId === 3 && !state.activeTurn && !state.streaming, '迟到的回执不能启动其他会话的生成状态');

  // 首次从记忆回执进入关系图，只应发起一次聚焦请求。
  const graphRequests = [];
  window.fetch = (url, options) => {
    const endpoint = new URL(url);
    if (endpoint.pathname !== '/api/memory/graph') return fetchData(url, options);
    graphRequests.push(endpoint.searchParams.get('focus'));
    return new Response(JSON.stringify({
      nodes: [{id:'memory:2', type:'memory', kind:'task', status:'active',
        title:'实现消息定位', meta:{item_id:2}}], edges:[],
    }));
  };
  state.turns = [{id:88, receipts:[{type:'memory', item_id:2, text:'实现消息定位'}]}];
  await openReceipt(88, 0);
  document.querySelector('[data-action="graph-locate"]').click();
  await pause(50);
  check(graphRequests.length === 1 && graphRequests[0] === 'memory:2', '关系图仅请求一次');
  check(document.querySelector('.graph-detail h3')?.textContent === '实现消息定位', '回执定位记忆节点');
  document.querySelector('[data-action="graph-refresh"]').click();
  await pause(50);
  check(graphRequests.length === 2, '仍可手动刷新关系图');
}

async function exerciseOptimization(view, check, pause) {
  const fetchData = window.fetch;
  const reply = (data, status = 200) => new Response(JSON.stringify(data), { status });
  const click = selector => document.querySelector(selector).click();

  if (view === 'attachments') {
    const file = new File(['附件示例'], '验收.md', {type:'text/markdown'});
    await addComposerFiles([file]);
    check(document.querySelector('.composer-files').textContent.includes('验收.md'), '显示附件名称');
    click('[data-action=remove-composer-file]');
    check(!document.querySelector('.composer-files'), '附件可移除');
    await addComposerFiles([file]);
    let payload;
    window.fetch = async (url, opt) => {
      if (new URL(url).pathname === '/api/threads/3/messages' && opt.method === 'POST') {
        payload = JSON.parse(opt.body);
        return reply({event:{request_id:payload.request_id},streaming:true,turn_id:10,attempt_id:'test'});
      }
      return fetchData(url, opt);
    };
    await sendChat('请总结这份文件', {useAttachments:true});
    check(payload.content === '请总结这份文件\n\n附件 验收.md\n附件示例' &&
      payload.skip_memory === true && !document.querySelector('.composer-files'), '按确认发送附件并暂停该轮记忆');
    return;
  }
  if (view === 'settings') {
    switchView('settings');
    check(document.querySelector('.settings-body')?.dataset.section === 'appearance', '首次打开设置正常渲染');
    await pause(30);
    state.usage.model = Array.from({ length: 6 }, (_, i) => ({model: `测试模型 ${i}`}));
    state.usage.calls = Array.from({ length: 8 }, (_, i) => ({model: `测试调用 ${i}`, created_at: Date.now()}));
    state.view = 'settings';
    state.settingsSection = 'usage';
    document.getElementById('view-chat').classList.add('hidden');
    document.getElementById('view-settings').classList.remove('hidden');
    state.prefs.fontScale = 1.1;
    applyPrefs();
    renderSettings();
    const content = document.querySelector('.settings-body');
    check(content.scrollHeight > content.clientHeight, '设置正文存在滚动范围');
    const last = content.querySelector('button:last-child');
    last.focus();
    check(content.scrollTop > 0 && last.getBoundingClientRect().bottom <= content.getBoundingClientRect().bottom,
      '通过键盘可以到达设置页底部');
    return;
  }
  if (view === 'connection') {
    let active = null, saved = false, failure = 'auth_error', hold = false, releaseCheck;
    window.fetch = async (url, opt) => {
      const {pathname} = new URL(url);
      if (pathname === '/api/providers' && (!opt || opt.method === 'GET')) {
        return reply({providers: saved ? [{id:'custom', name:'自定义', enabled:true, has_key:true}] : [], active});
      }
      if (['/api/providers','/api/providers/custom'].includes(pathname)) {
        const body = JSON.parse(opt.body);
        check(body.models[0].id === 'test-model', '保存用户填写的模型 ID');
        saved = true;
        active ||= {provider_id:'custom', model_id:'test-model'};
        return reply({});
      }
      if (pathname === '/api/providers/custom/test') {
        check(JSON.parse(opt.body).model_id === 'test-model', '测试所填的模型');
        if (hold) return new Promise(resolve => { releaseCheck = () => resolve(reply({ok:true})); });
        return reply(failure ? {ok:false,error:{code:failure}} : {ok:true});
      }
      if (pathname === '/api/models/active') return reply({active});
      return fetchData(url, opt);
    };
    await loadProviders();
    document.getElementById('ob-url').value = 'https://example.invalid/v1';
    document.getElementById('ob-model').value = 'test-model';
    document.getElementById('ob-key').value = 'test-placeholder';
    await onboardingSave();
    check(document.getElementById('ob-model')?.value === 'test-model', '连接失败后仍可修改');
    check(document.querySelector('.m-state').textContent === '连接失败', '正确显示连接失败');
    check(!document.getElementById('view-chat').innerHTML.includes('test-placeholder'), '密钥未进入页面 HTML');
    for (const code of ['model_not_found', 'timeout']) {
      failure = code;
      await onboardingSave();
      check(document.querySelector('.onboard-card [role=alert]') &&
        document.querySelector('.m-state').textContent === '连接失败', `${code} 可重试`);
    }
    hold = true;
    const delayed = onboardingSave();
    await pause(40);
    state.modelConfigRevision++;
    releaseCheck();
    await delayed;
    check(document.querySelector('.onboard-card [role=alert]').textContent.includes('配置已变化'),
      '旧诊断结果不能覆盖新配置');
    hold = false;
    failure = null;
    await onboardingSave();
    check(!document.getElementById('ob-model') && document.querySelector('.m-state').textContent === '已连接',
      '复用已保存凭据并确认连接成功');
    return;
  }
  if (view === 'reports') {
    const run = {id:21, project_id:1, status:'succeeded', title:'项目 A 周报',
      start_date:'2026-12-14', end_date:'2026-12-21', created_at:Date.now(),
      source_refs:[{id:'ev1',ref:'验收.md#L1-L2',type:'note',excerpt:'验收记录'}]};
    const file = {markdown:'项目 A 正文（来源：ev1）', path:'exports/a.md'};
    let complete, delay = '';
    const deferred = data => new Promise(resolve => { complete = () => resolve(reply(data)); });
    window.fetch = async (url, opt) => {
      const {pathname} = new URL(url);
      if (pathname === '/api/projects/1/reports') {
        if (opt.method === 'POST') return deferred(run);
        return reply({runs:[run]});
      }
      if (pathname === '/api/projects/2/reports') return reply({runs:[]});
      if (pathname === '/api/projects/1/reports/preview') {
        check(new URL(url).searchParams.get('end_date') === addDays(state.reportEnd, 1), '资料预览也包含结束当天');
        return reply({active_tasks:2, completed_in_range:1, notes:3, commits:4, gaps:[]});
      }
      if (pathname === '/api/runs/21') {
        return delay === 'detail' || delay === 'poll' ? deferred(run) :
          reply(delay === 'events' ? {...run,status:'running',steps:[]} : run);
      }
      if (pathname === '/api/runs/21/file') return delay === 'file' ? deferred(file) : reply(file);
      return fetchData(url, opt);
    };
    switchView('report');
    const assertOtherProject = label => check(!state.runDetail && !state.runFile &&
      !document.querySelector('.md-preview, [data-action=report-open-file]'), label);
    for (let attempt = 0; attempt < 10; attempt++) {
      const pending = generateReport();
      await selectProject(2);
      complete();
      await pending;
      assertOtherProject('迟到提交不会跳到其他项目');
      await selectProject(1);
      for (const stage of ['detail', 'file', 'events', 'poll']) {
        complete = null;
        delay = stage === 'poll' ? 'events' : stage;
        const pendingDetail = selectRun(21);
        let lateDone;
        if (stage === 'file') await Promise.resolve().then(() => pause(1));
        if (stage === 'events' || stage === 'poll') {
          await pendingDetail;
          if (stage === 'events') {
            const stream = runStream;
            lateDone = () => stream.events.done({data:JSON.stringify({run})});
          } else {
            delay = 'poll';
            const timer = window.setTimeout;
            let startPoll;
            window.setTimeout = (fn, delay) => { startPoll = fn; return -1; };
            try { runStream.onerror(); } finally { window.setTimeout = timer; }
            startPoll();
          }
        }
        await selectProject(2);
        if (lateDone) lateDone();
        else {
          check(complete, `等待中的周报请求 ${stage}`);
          complete();
        }
        await pendingDetail;
        await pause(1);
        assertOtherProject(`迟到的周报回调不能更新其他项目 ${stage}`);
        await selectProject(1);
      }
    }
    delay = '';
    await selectRun(21);
    check(state.runFile.markdown === file.markdown, '返回原项目后可以查看周报');
    click('[data-action=report-preset][data-range=last-week]');
    check(state.reportStart === addDays(defaultWeek()[0], -7), '上周日期范围');
    await previewReportSources();
    check(document.querySelector('.report-preview-counts').textContent.includes('笔记 3'), '显示资料预览数量');
    click('.cite-link');
    check(document.activeElement.dataset.refId === 'ev1', '引用定位到同一份报告证据');
    click('[data-action=report-return]');
    check(document.activeElement.matches('.cite-link'), '从证据回到正文引用');
    return;
  }
  if (view === 'graph' || view === 'graph-compact') {
    const nodes = Array.from({ length: 24 }, (_, i) => ({
      id: `memory:${i+1}`, title: `节点 ${i + 1}`, type: i < 12 ? 'memory' : 'message',
      kind: i < 12 ? 'task' : undefined, status:'active', meta:{item_id:i+1},
    }));
    const queries = [];
    window.fetch = async (url, opt) => {
      const u = new URL(url);
      if (u.pathname !== '/api/memory/graph') return fetchData(url, opt);
      queries.push(u.searchParams.get('q'));
      return reply({nodes,edges:[{id:'source',type:'source',source:'memory:1',target:'memory:13'}]});
    };
    state.memView = 'graph';
    switchView('memory');
    await pause(50);
    const rects = [...document.querySelectorAll('.graph-node rect')].map(el => el.getBoundingClientRect());
    check(rects.length === 24 && rects.every((a, i) => rects.slice(i+1).every(b =>
      a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top)), '关系图节点不重叠');
    const input = document.getElementById('graph-query');
    input.focus();
    input.dispatchEvent(new CompositionEvent('compositionstart', {bubbles:true}));
    input.value = 'jie';
    input.dispatchEvent(new InputEvent('input', {bubbles:true, isComposing:true}));
    await pause(450);
    check(queries.length === 1, '中文组词期间不请求');
    input.value = '节点';
    input.dispatchEvent(new CompositionEvent('compositionend', {bubbles:true}));
    await pause(450);
    check(queries.at(-1) === '节点' && document.activeElement === input, '异步查询保留原输入框与焦点');
    click('[data-action=mem-add-focus]');
    check(document.activeElement.id === 'mem-add-title', '图谱添加记忆可用并聚焦输入');
    click('[data-action=mem-add-cancel]');
    if (view === 'graph-compact') {
      const node = document.querySelector('.graph-node');
      node.focus();
      node.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter',bubbles:true}));
      check(document.querySelectorAll('.graph-node').length === 2 &&
        document.querySelector('.graph-detail h3').textContent === '节点 1', '窄窗键盘打开节点和直接关系');
      click('[data-action=graph-clear-focus]');
      await pause(50);
      check(document.querySelectorAll('.graph-node').length === 24, '返回全部关系');
    }
    return;
  }

  const original = await fetchData(`${BASE}/api/projects/1/memories`).then(r => r.json());
  const tasks = original.items;
  let additions = 0;
  const candidate = { id: 21, project_id: 1, status: 'pending',
    payload: {scope:'project',kind:'task',value:{title:'审核示例',status:'todo'}}, evidence:[] };
  window.fetch = async (url, opt) => {
    const u = new URL(url);
    if (u.pathname === '/api/projects/1/memories') {
      if (opt.method === 'POST') {
        const {kind,value} = JSON.parse(opt.body);
        additions++;
        tasks.push({id:8,kind,value,version:1});
        return reply({item:{item_id:8}});
      }
      return reply({items:tasks});
    }
    if (/^\/api\/memories\/[23]$/.test(u.pathname)) {
      const task = tasks.find(t => t.id === Number(u.pathname.split('/').at(-1)));
      const body = JSON.parse(opt.body);
      check(body.expected_version === task.version, '任务修改提交当前版本');
      Object.assign(task.value, body.value);
      task.version++;
      const applied = [{item_id:task.id, value:task.value,version:task.version}];
      const priority = tasks.find(item => item.kind === 'focus');
      if (task.value.status === 'done' && priority.value.task_id === task.id) {
        priority.value.task_id = null;
        priority.version = 2;
        applied.push({item_id:priority.id, value:priority.value, version:priority.version});
        check(task.value.completed_on === fmtDateInput(new Date()), '完成日期取本地当天');
      }
      return reply({result:{status:'applied',applied}});
    }
    if (u.pathname === '/api/review') return reply({
      items: u.searchParams.get('project_id') === '1' && candidate.status === 'pending' ? [candidate] : [],
      pending: u.searchParams.get('project_id') === '1' && candidate.status === 'pending' ? 1 : 0,
    });
    if (u.pathname === '/api/review/21/decide') { candidate.status = 'approved'; return reply({}); }
    if (u.pathname === '/api/review/21') return reply(candidate);
    return fetchData(url, opt);
  };
  click('.progress-blocked');
  click('.task-change');
  await pause(60);
  check(!document.querySelector('.project-task'), '两步解除阻塞，阻塞筛选即时更新');
  click('.empty-tip [data-action=task-filter]');
  click('.task-change[data-id="2"]');
  await pause(60);
  check(document.querySelector('.task-count').textContent.includes('2 / 3') &&
    !document.querySelector('[data-task-id="2"]').textContent.includes('当前优先事项'), '完成更新进度和优先事项');
  click('.task-change[data-id="2"]');
  await pause(60);
  check(document.querySelector('.task-count').textContent.includes('1 / 3') &&
    tasks.find(task => task.id === 2).value.completed_on === null, '重新打开清除完成日期');
  click('[data-action=mem-add-focus]');
  let input = document.getElementById('mem-add-title');
  input.value = '未提交的标题';
  input.dispatchEvent(new Event('input', {bubbles:true}));
  await selectProject(2);
  click('[data-action=mem-add-focus]');
  check(!document.getElementById('mem-add-title').value, '其他项目没有此草稿');
  await selectProject(1);
  click('[data-action=mem-add-focus]');
  check(document.getElementById('mem-add-title').value === '未提交的标题', '返回原项目草稿仍在');
  click('[data-action=mem-add-submit]');
  click('[data-action=mem-add-submit]');
  await pause(80);
  check(additions === 1 && document.querySelector('[data-task-id="8"]'), '防连点并定位新任务');
  openReviewQueue('project', 21);
  await pause(70);
  check(document.querySelector('[data-review-id="21"]'), '待审核直达目标');
  click('[data-action=review-approve]');
  await pause(90);
  check(document.querySelector('[data-review-id="21"]').textContent.includes('已批准') &&
    !document.querySelector('[data-action=review-approve]'), '再次打开已处理候选时不可重复写入');
  state.memories.items.find(t => t.id === 2).value.due_on = fmtDateInput(new Date());
  const reminderCount = () => [...document.querySelectorAll('.toast')].filter(el => el.textContent.includes('项到期')).length;
  state.prefs.projectReminders = false;
  updateProjectReminder();
  check(reminderCount() === 0, '默认关闭提醒');
  state.prefs.projectReminders = true;
  updateProjectReminder();
  updateProjectReminder();
  check(reminderCount() === 1, '同项目同日去重');
  snoozeProjectReminder();
  updateProjectReminder();
  check(reminderCount() === 1, '暂缓后不立即提醒');
  state.prefs.projectReminders = false;
  persistPrefs();
  openProjectTasks('all');
}
exerciseWorkspace().then(() => document.body.dataset.check = 'passed')
  .catch(err => { document.body.dataset.check = 'failed ' + err.stack; });
