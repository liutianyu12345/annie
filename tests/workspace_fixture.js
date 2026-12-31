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
let rendererError;
window.addEventListener('error', event => { rendererError = event.error || new Error(event.message); });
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
  if (['proof-config','proof-form','config-narrow','config-behavior','config-edit','config-empty','config-vendors'].includes(view)) {
    state.providers = [];
    switchView('config');
    await pause(120);
    state.providers = [
      {id:'openai',name:'OpenAI',enabled:true,has_key:true,key_masked:'sk-****91ad',base_url:'https://api.openai.com/v1',
        models:[{id:'gpt-4o'},{id:'gpt-4o-mini'}]},
      {id:'team',name:'团队推理服务',enabled:true,has_key:true,key_masked:'sk-****4d90',base_url:'https://models.example.com/v1',
        models:[{id:'deepseek-chat'},{id:'deepseek-reasoner'}]}
    ];
    state.activeModel={provider_id:'openai',model_id:'gpt-4o'};
    state.providersError='';
    state.providerForm=null;
    renderConfig();
    const page = document.getElementById('view-config');
    const click = action => page.querySelector('[data-action="'+action+'"]').click();
    check(page.querySelectorAll('.provider-row').length===2 && page.querySelectorAll('[data-role]').length===4,'服务配置与角色');
    if (view==='proof-config') return;
    if (view==='config-empty') {
      state.activeModel = null;
      state.providers = [];
      renderConfig();
      check(page.querySelector('.provider-empty') && !page.querySelector('.provider-row'),'无模型服务');
      return;
    }
    if (view==='config-edit') {
      state.prefs.theme='dark';
      state.prefs.palette='teal';
      applyPrefs();
      click('provider-edit');
      check(page.querySelectorAll('.model-row').length===2 && page.querySelector('#pv-id').disabled,'深色编辑模型');
      return;
    }
    click('provider-new');
    const vendor = document.querySelector('#modal-root [data-template="custom"]');
    check(vendor,'自定义服务入口');
    if (view==='config-vendors') {
      check(document.querySelectorAll('.vendor-grid button').length===6,'模型服务模板列表');
      return;
    }
    vendor.click();
    await pause(100);
    check(page.querySelector('#pv-key')?.type==='password' && !modalStack.length,'创建服务表单');
    const editor = page.querySelector('.service-editor .page-scroll');
    const template = page.querySelector('[data-change=provider-template]');
    const card = template.closest('section');
    check(editor.scrollWidth <= editor.clientWidth+1 && template.getBoundingClientRect().right <= card.getBoundingClientRect().right-12,'服务模板与表单不得水平溢出');
    const footer = page.querySelector('.provider-footer');
    check(footer.getBoundingClientRect().bottom <= innerHeight+1,'底部保存按钮可达');
    if (view==='config-behavior') {
      click('provider-save');
      check(page.querySelector('[role=alert]'),'缺少字段校验');
      page.querySelector('#pv-key').value='test-secret';
      click('provider-model-add');
      check(page.querySelectorAll('.model-row').length===2 && page.querySelector('#pv-key').value==='test-secret' &&
        !page.innerHTML.includes('test-secret'),'添加模型不丢失密钥');
      click('provider-model-remove');
      check(page.querySelectorAll('.model-row').length===1,'移除模型');
      click('provider-cancel');
      click('provider-edit');
      check(page.querySelector('#pv-id').disabled && !page.querySelector('#pv-key').value,'编辑时不回填真实密钥');
      // 只拦截本场景的请求，确认编辑时密钥留空不会覆盖服务端的值。
      const originalFetch = window.fetch;
      const submitted = [];
      const services = state.providers;
      window.fetch = async (url, init) => {
        const path = new URL(url).pathname;
        if (path.startsWith('/api/providers') && init.method !== 'GET') {
          submitted.push({path,method:init.method,payload:JSON.parse(init.body)});
          return new Response(JSON.stringify({id:'test'}));
        }
        if (path==='/api/providers') return new Response(JSON.stringify({providers:services,active:state.activeModel}));
        return originalFetch(url,init);
      };
      try {
        click('provider-save');
        await pause(75);
        check(submitted.length===1 && submitted[0].method==='PUT' && !('api_key' in submitted[0].payload) &&
          submitted[0].payload.models.length===2,'编辑保留原密钥与模型');
        click('provider-new');
        document.querySelector('#modal-root [data-template="custom"]').click();
        for (const [selector,value] of Object.entries({'#pv-id':'local-server','#pv-name':'本地服务','#pv-key':'fake-example',
          '#pv-url':'http://127.0.0.1:1234/v1','[data-model-field=id]':'local-model'})) page.querySelector(selector).value=value;
        click('provider-save');
        await pause(75);
        check(submitted.length===2 && submitted[1].method==='POST' && submitted[1].payload.api_key==='fake-example' &&
          submitted[1].payload.models[0].id==='local-model' && !state.providerForm,'新建自定义模型并保存');
      } finally {
        window.fetch=originalFetch;
      }
    }
    return;
  }
  if (view.startsWith('proof-')) {
    const drawer = view === 'proof-panel';
    const reading = view === 'proof-reading';
    state.prefs.palette = drawer ? 'teal' : 'violet';
    state.prefs.theme = drawer ? 'dark' : 'light';
    state.prefs.fontScale = 1;
    state.sidebarOpen = !drawer;
    state.focusMode = reading;
    state.detailsOpen = drawer;
    state.projects = [{id:1,name:'拾光笔记'}];
    state.threads = [{id:3,title:'周五发布计划'},{id:5,title:'搜索体验优化'}];
    state.memories = {items:['确认签名证书','安装与升级验证','修复搜索结果排序','整理本周更新说明',
      '回归测试','整理需求','完成导航','确认版本'].map((title,i)=>({
        id:i+1,kind:'task',version:1,valid_from:100-i,value:{title,status:i===0?'blocked':i===1?'todo':'done',
          due_on:i<2?fmtDateInput(new Date(Date.now()+i*86400000)):null}
      }))};
    const time = new Date().setHours(10,26,0,0);
    state.messages = [{id:1,role:'user',content:'按现在的进度，周五能发布吗？',created_at:time},
      {id:2,role:'assistant',created_at:time,content:'**有机会按时发布。** 关键是今天拿到签名证书，给明天的安装验证留出时间。\n\n- 今天 确认签名证书的交付时间\n- 明早 验证全新安装和旧版升级'}];
    state.turns = [{reply_message_id:2,receipts:['周五发布约定','安装包签名','安装验证'].map((text,i)=>({type:'memory',text,item_id:i+1,kind:'task'}))}];
    state.activeModel = null;
    state.composerDraft = '';
    applyPrefs();
    renderSidebar();
    renderChat();
    await pause(420);
    const rect = sel => document.querySelector(sel).getBoundingClientRect();
    const box = rect('.composer');
    const title = document.querySelector('.thread-menu summary');
    title.click();
    check(title.parentElement.open && document.getElementById('reading-toggle') &&
      document.querySelector('[data-tab="trace"]') && document.querySelector('[data-action="chat-overflow"]'),'标题菜单保留会话操作、处理记录和专注入口');
    document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
    check(!title.parentElement.open && document.activeElement === title,'标题菜单可退出且焦点归还');
    title.blur();
    const question = rect('.msg.user');
    check(question.top >= rect('.chat-head').bottom - 1 && box.bottom <= innerHeight && document.body.scrollWidth <= innerWidth,'单轮会话完整可读');
    if (reading) {
      check(Math.abs(box.width-innerWidth*.685)<4 && Math.abs(box.left-(innerWidth-box.width)/2)<4 && rect('.reply-context').height > 42,
        '专注模式居中宽度与展开记录 ' + [innerWidth,document.querySelector('#sidebar').clientWidth,document.querySelector('.composer').clientWidth,document.querySelector('#details-drawer').clientWidth]);
    } else if (drawer) {
      check(Math.abs(rect('#sidebar').width-innerWidth*.064)<2 && Math.abs(rect('#details-drawer').width-278)<2 &&
        Math.abs(box.width-(innerWidth-rect('#sidebar').width-rect('#details-drawer').width-2*innerWidth*.027))<4 && document.querySelectorAll('.progress-segments .filled').length===6,'分栏与分段进度 ' + [innerWidth,document.querySelector('#sidebar').clientWidth,document.querySelector('.composer').clientWidth,document.querySelector('#details-drawer').clientWidth]);
    } else {
      check(Math.abs(box.width-Math.min(1000,innerWidth*.664))<4 && Math.abs(rect('#sidebar').width-Math.min(300,innerWidth*.198))<2,'双栏对话 ' + [innerWidth,document.querySelector('#sidebar').clientWidth,document.querySelector('.composer').clientWidth,document.querySelector('#details-drawer').clientWidth]);
    }
    check(document.querySelector('.reply-context') && document.querySelectorAll('.dated-line').length===2,'任务与记录');
    check(!drawer || document.querySelector('.details-drawer').getBoundingClientRect().right<=innerWidth+1,'进度面板');
    return;
  }
  if (view === 'dark' || view === 'start') return;
  if (view === 'benchmark' || view === 'long-chat') {
    state.messages = Array.from({length:300}, (_, i) => ({
      id:i+1, role:i%2 ? 'assistant':'user', created_at:1700000000+i,
      content:i%2 ? '已核对发布记录。\n\n- 验证安装与升级\n- 排查阻塞任务\n\n' + '项目进展与资料来源。'.repeat(8) : '本周任务如何安排？'
    }));
    state.streaming = {turnId:1,attemptId:'bench',seq:0,text:''};
    state.activeTurn = {turn_id:1,attempt_id:'bench'};
    state.followBottom = true;
    renderChat();
    const original = document.getElementById('msg-1');
    if (view === 'long-chat') {
      const box = document.getElementById('messages');
      box.scrollTop = Math.round(box.scrollHeight / 2);
      const anchor = [...box.querySelectorAll('.msg')].find(m =>
        m.getBoundingClientRect().bottom > box.getBoundingClientRect().top);
      const offset = () => anchor.getBoundingClientRect().top - box.getBoundingClientRect().top;
      const before = offset();
      const field = document.getElementById('composer-input');
      field.value = '保留阅读位置和草稿';
      field.dispatchEvent(new Event('input',{bubbles:true}));
      field.setSelectionRange(1, 4);
      for (const action of ['toggle-details','pin-details','reading-mode','reading-mode']) {
        document.querySelector('[data-action="'+action+'"]').click();
        check(Math.abs(offset()-before) < 3 && field.selectionStart===1 && field.selectionEnd===4 &&
          field.value==='保留阅读位置和草稿', '长会话锚点与草稿 '+action);
      }
      state.followBottom = false;
      // Edge 虚拟时钟在截图前只提交少数帧，逐步驱动模拟帧以覆盖所有语法切换。
      const schedule = window.requestAnimationFrame;
      let paint;
      window.requestAnimationFrame = callback => { paint = callback; return 1; };
      try {
        for (const text of ['普通正文','## 项目进度','- 完成任务','**核对来源**','1. 安装','> 记录','<img onerror=alert(1)>']) {
          state.streaming.text = text;
          queueStreamPaint(threadSelection);
          paint(performance.now());
          const body = document.getElementById('msg-streaming').querySelector('.md-body');
          check(body.innerHTML === mdToHtml(text) && Math.abs(offset()-before) < 3 &&
            original === document.getElementById('msg-1'), '上翻期间增量更新 '+text);
        }
      } finally {
        window.requestAnimationFrame = schedule;
      }
      return;
    }
    const run = () => {
      const start = performance.now();
      for (let i=0; i<30; i++) {
        state.streaming.text += '第' + i + '条任务进度，核对来源。';
        queueStreamPaint(threadSelection);
      }
      return new Promise(resolve => requestAnimationFrame(() => {
        const live = document.querySelector('#msg-streaming .md-body');
        check(live && live.textContent.includes('第29条') && original && document.getElementById('msg-1') === original, '流式更新节点与内容');
        live.getBoundingClientRect();
        resolve(performance.now() - start);
      }));
    };
    // 保留单帧批处理测量，同时跨 30 帧检查连续增量和绘制后的回调。
    window.measureFrames = async () => {
      state.streaming.text = '';
      const live = document.getElementById('msg-streaming').querySelector('.md-body');
      live.replaceChildren();
      await new Promise(resolve => requestAnimationFrame(resolve));
      const start = performance.now();
      for (let i = 0; i < 30; i++) {
        state.streaming.text += '第' + i + '条任务进度，核对来源。';
        queueStreamPaint(threadSelection);
        await new Promise(resolve => requestAnimationFrame(resolve));
        check(live.textContent.includes('第' + i + '条') && original &&
          document.getElementById('msg-1') === original, '连续帧增量更新');
      }
      await new Promise(resolve => requestAnimationFrame(resolve));
      return performance.now() - start;
    };
    window.measureTurn = async () => {
      state.streaming.text = '';
      const live = document.querySelector('#msg-streaming .md-body');
      live.replaceChildren();
      live.getBoundingClientRect();
      await new Promise(resolve => requestAnimationFrame(resolve));
      return run();
    };
    return;
  }
  if (view === 'draft' || view === 'chat-review') {
    state.messages = [{id:1, role:'user', content:'周五能按时发布吗？', created_at:1700000000},
      {id:2,role:'assistant',content:'**目前还有一项阻塞。** 建议今天完成安装验证，给周五的回归测试留出时间。\n\n- 今天确认依赖版本，完成签名\n- 明天验证安装和升级流程',created_at:1700000030}];
    renderChat();
    const field = document.getElementById('composer-input');
    field.value = '今天确认依赖';
    field.dispatchEvent(new Event('input',{bubbles:true}));
    if (view === 'chat-review') return;
    document.getElementById('details-toggle').click();
    const extra = document.querySelector('details.project-tools');
    extra.querySelector('summary').click();
    const draft = extra.querySelector('[data-action=task-followup]');
    check(draft.getClientRects().length,'更多操作可展开并操作');
    draft.click();
    check(!state.sending && state.composerDraft.startsWith('今天确认依赖') && state.composerDraft.includes('补充测试'), '催办只追加草稿');
    check(!document.querySelector('.overlay-open'), '窄窗返回输入区');
    return;
  }
  if (view === 'meter') {
    state.view = 'usage';
    state.usage = {day:[{calls:2,total:2360,seconds:3.2,input:1200,cached:0,output:1160}],model:[],calls:[],prices:{},loaded:true};
    document.querySelector('#view-chat').classList.add('hidden');
    document.querySelector('#view-usage').classList.remove('hidden');
    renderUsage();
    check(document.querySelectorAll('.usage-overview dd').length===4, '用量汇总');
    check(document.querySelector('.usage-overview').textContent.includes('无法估算'), '费用未上报');
    return;
  }
  if (['edge859','edge860','edge1179','edge1180','small','large','violet','teal','blue','violet-dark','teal-dark','blue-dark'].includes(view)) {
    const [palette, dark] = view.split('-');
    if (Object.hasOwn(annieTheme.palettes, palette)) {
      state.prefs.palette = palette;
      state.prefs.theme = dark ? 'dark':'light';
    }
    if (view === 'small') state.prefs.fontScale = 0.92;
    if (view === 'large') state.prefs.fontScale = 1.1;
    applyPrefs();
    const width = Math.round(innerWidth / state.prefs.fontScale);
    check(document.body.classList.contains('narrow') === (width < 860),'窄窗切换');
    if (width >= 860) check(document.querySelector('#sidebar').clientWidth + 1 === (width >= 1180 ? Math.round(Math.min(300,width*.198)) : 216),'导航宽度 ' + [innerWidth,document.querySelector('#sidebar').clientWidth,document.querySelector('.composer').clientWidth,document.querySelector('#details-drawer').clientWidth]);
    for (const node of document.querySelectorAll('.chat-head,.composer-bar,.composer,.start-actions,.main')) {
      check(node.scrollWidth <= node.clientWidth + 2,'布局溢出 ' + node.className);
    }
    if (width < 860) {
      document.querySelector('[data-action=toggle-sidebar]').click();
      check(document.getElementById('main').inert,'背景焦点隔离');
      document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
      check(!document.getElementById('main').inert,'侧栏退出');
    }
    return;
  }
  if (['desk','reading','drawer','palette','rail','phone','zoom','classic'].includes(view)) {
    const click = selector => {
      const btn = document.querySelector(selector);
      check(btn, selector);
      btn.click();
      if (rendererError) throw rendererError;
    };
    const act = a => click('[data-action="' + a + '"]');
    const page = document.querySelector('#chat-page');
    const input = document.getElementById('composer-input');
    input.value = '明天安排安装验证';
    input.dispatchEvent(new Event('input', {bubbles:true}));
    input.setSelectionRange(2,5);
    if (view === 'palette') {
      switchView('settings');
      for (const theme of ['dark','light']) {
        for (const palette of Object.keys(annieTheme.palettes)) {
          click('[data-action=set-theme][data-theme=' + theme + ']');
          click('[data-action=set-palette][data-palette=' + palette + ']');
          check(getComputedStyle(document.body).getPropertyValue('--primary').trim() ===
            annieTheme.colors(palette, theme === 'dark').primary, '主题同步');
        }
      }
      act('reduce-motion');
      check(document.documentElement.classList.contains('reduce-motion'), '减少动效');
      act('reset-appearance');
      check(state.prefs.palette === 'violet' && state.prefs.fontScale === 1, '外观重置');
      return;
    }
    if (view === 'classic') {
      openWorkspaceSearch(currentProject());
      check(document.querySelectorAll('#workspace-search .search-item').length === 3,'快捷命令');
      return;
    }
    if (view === 'rail') act('toggle-sidebar');
    if (view === 'zoom') { state.prefs.fontScale = 1.1; applyPrefs(); }
    act('toggle-details');
    await pause(80);
    let drawer = document.getElementById('details-drawer');
    check(!drawer.inert && drawer.querySelector('.panel-task'), '任务列表');
    check(page.classList.contains('docked') === (page.clientWidth >= 880 && !document.body.classList.contains('narrow')), '抽屉宽度');
    check(document.body.scrollWidth <= innerWidth + 1, '工作区横向滚动');
    check(input === document.getElementById('composer-input') && input.selectionStart === 2 && input.selectionEnd === 5, '保留选区');
    if (view === 'phone' || view === 'drawer') {
      check(drawer.contains(document.activeElement) && document.querySelector('.chat-body').inert, '覆盖层焦点 ' + document.activeElement.outerHTML.slice(0,100));
    }
    if (view === 'reading') {
      act('reading-mode');
      check(document.body.classList.contains('reading') && drawer.inert, '专注布局');
      document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
      check(!document.body.classList.contains('reading') && !drawer.inert,'专注模式退出');
      act('reading-mode');
    }
    if (view === 'desk') {
      act('pin-details');
      check(state.prefs.panelPinned,'固定进度');
      click('[data-action=toggle-details][aria-label="关闭详情"]');
      drawer = document.getElementById('details-drawer');
      check(drawer.inert && !state.prefs.panelPinned, '关闭并取消固定 ' + [drawer.inert,state.detailsOpen,state.prefs.panelPinned]);
      act('toggle-details');
    }
    check(!drawer.closest('#chat-page').scrollLeft, '面板打开横向滚动');
    const inputBox = input.getBoundingClientRect();
    const bounds = page.getBoundingClientRect();
    check(inputBox.left >= bounds.left && inputBox.right <= bounds.right + 1,'输入框超出主区域');
    check(inputBox.bottom <= innerHeight && inputBox.width > 200,'输入框尺寸');
    check(document.querySelector('.chat-head').scrollWidth <= document.querySelector('.chat-head').clientWidth + 1, '会话标题横向溢出');
    return;
  }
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
exerciseWorkspace().then(() => {
  if (rendererError) throw rendererError;
  document.body.dataset.check = 'passed';
})
  .catch(err => { document.body.dataset.check = 'failed ' + err.stack; });
