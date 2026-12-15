'use strict';

function fixture() {
  const projects = [{id: 1, name: '安妮桌面助手'}, {id: 2, name: '学习计划'}];
  const threads = [{id: 5, title: '讨论新版交互'}, {id: 3, title: '搜索功能验收'}];
  const tasks = ['确认搜索范围', '实现消息定位', '补充测试'].map((title, i) => ({
    id: i+1, kind: 'task', value: {title, status: ['done','doing','blocked'][i]},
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
exerciseWorkspace().then(() => document.body.dataset.check = 'passed')
  .catch(err => { document.body.dataset.check = 'failed ' + err.message; });
