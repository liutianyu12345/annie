"""GUI 业务回归：真实 Electron + 真实后端 + 本地 mock 模型服务（HTTP 全链路）。

前置：tests/mock_model_server.py 已在 127.0.0.1:8799 运行；tests/seed_demo.py 已种子。
用法：G:\\anaconda3\\python.exe tests/gui_regression.py
每步启动一次 Electron（dev-only 截图钩子），执行页内脚本断言并截图存档。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "desktop"
ELECTRON = DESKTOP / "node_modules" / "electron" / "dist" / "electron.exe"
ASSETS = ROOT / "docs" / "assets"

STUB_ENV = {
    "PERSONAL_AGENT_BASE_URL": "http://127.0.0.1:8799/v1",
    "PERSONAL_AGENT_API_KEY": "sk-stub-key",
    "PERSONAL_AGENT_MODEL": "stub-model",
    "PERSONAL_AGENT_PYTHON": r"G:\anaconda3\python.exe",
    "PERSONAL_AGENT_DATA_DIR": str(ROOT / "tests" / ".regress-data"),
    "CONTINUUM_IGNORE_DOTENV": "1",
}

FIND_SESSION = """
const base = window.continuum.backendUrl;
const ps = (await (await fetch(base + '/api/projects')).json()).projects;
const proj = ps.find(p => p.name === 'Continuum');
const ts = (await (await fetch(base + `/api/projects/${proj.id}/threads`)).json()).threads;
let target = null;
for (const t of ts) {
  const ms = (await (await fetch(base + `/api/threads/${t.id}/messages`)).json()).messages;
  if (ms.length && ms[0].content === '按文档实施本地Agent助手项目') { target = {proj, t, ms}; break; }
}
"""

WAIT_FOR = """
async function waitFor(check, label) {
  const deadline = Date.now() + 12000;
  while (Date.now() < deadline) {
    const value = await check();
    if (value) return value;
    await new Promise(resolve => setTimeout(resolve, 50));
  }
  throw new Error('等待超时：' + label);
}
"""

CHAT_CONTROLS = """
const base = window.continuum.backendUrl;
""" + WAIT_FOR + """
async function newChat() {
  const previous = state.threadId;
  document.querySelector('[data-action="new-thread"]').click();
  return waitFor(() => state.threadId && state.threadId !== previous && state.threadId, '新会话');
}
function send(content) {
  const ta = document.getElementById('composer-input');
  ta.value = content;
  ta.dispatchEvent(new Event('input', {bubbles: true}));
  document.querySelector('[data-action="send-message"]').click();
}
async function get(path) {
  return (await (await fetch(base + path)).json());
}
function watchFalseFailure() {
  let failed = false;
  const watch = new MutationObserver(() => {
    failed ||= !!document.querySelector('.toast.error, .panel-row.failed, [data-action="retry-chat"]');
  });
  watch.observe(document.getElementById('view-chat'), {childList: true, subtree: true});
  watch.observe(document.getElementById('toast-root'), {childList: true});
  return () => { watch.disconnect(); return failed; };
}
"""

STEPS = [
    ("R1-chat-initial", "chat", """
        (async () => {
          """ + FIND_SESSION + """
          if (state.threadId !== target.t.id) {
            await selectThread(target.t.id);
            await new Promise(r => setTimeout(r, 1200));
          }
          const opts = [...document.querySelectorAll('[data-action="clarify-option"]')].map(b => b.dataset.label);
          return {options: opts,
                  question: document.body.innerText.includes('接下来做 CSV 导出，还是 PDF 导出？')};
        })()
    """, lambda r: r["options"] == ["CSV 导出", "PDF 导出"] and r["question"]),
    ("R2-clarify-reply", "chat", """
        (async () => {
          """ + FIND_SESSION + """
          document.querySelector('[data-action="clarify-option"][data-label="CSV 导出"]').click();
          await new Promise(r => setTimeout(r, 6000));
          const mem = await (await fetch(base + `/api/projects/${target.proj.id}/memories`)).json();
          const focus = mem.items.find(i => i.kind === 'focus');
          const csv = mem.items.find(i => i.item_key === 'csv-export');
          const evs = (await (await fetch(base + `/api/threads/${target.t.id}/messages`)).json()).events;
          const orig = evs.find(e => e.status === 'resolved');
          return {focusIsCsv: focus.value.task_id === csv.id,
                  origResolved: !!orig,
                  replyLinked: focus.source.reply_to_event_id === (orig && orig.id)};
        })()
    """, lambda r: all(r.values())),
    ("R3-trace-tab", "chat", """
        (async () => {
          document.querySelector('[data-action="chat-tab"][data-tab="trace"]').click();
          await new Promise(r => setTimeout(r, 400));
          return {traceEntries: document.querySelectorAll('[data-action="toggle-trace"]').length};
        })()
    """, lambda r: r["traceEntries"] >= 3),
    ("R4-details-drawer", "chat", """
        (async () => {
          document.querySelector('[data-action="chat-tab"][data-tab="chat"]').click();
          await new Promise(r => setTimeout(r, 200));
          document.getElementById('details-toggle').click();
          await new Promise(r => setTimeout(r, 400));
          const t = document.body.innerText;
          return {drawerFocus: t.includes('当前优先事项') && t.includes('CSV 导出')};
        })()
    """, lambda r: r["drawerFocus"]),
    ("R5-memory-view", "memory", """
        (async () => {
          document.querySelector('[data-action="mem-view"][data-view="list"]').click();
          await new Promise(r => setTimeout(r, 400));
          const rows = document.querySelectorAll('[data-action="mem-edit"]').length;
          document.querySelector('[data-action="mem-history"]').click();
          await new Promise(r => setTimeout(r, 400));
          return {rows, historyOpen: document.body.innerText.includes('版本')};
        })()
    """, lambda r: r["rows"] >= 3 and r["historyOpen"]),
    ("R6-report-generate", "report", WAIT_FOR + """
        (async () => {
          const retry = document.querySelector('[data-action="report-retry"]');
          (retry || document.querySelector('[data-action="report-generate"]')).click();
          // 报告状态与引用正文分两次返回，等两项都可见再断言。
          await waitFor(() => {
            const text = document.body.innerText;
            return text.includes('已成功') && text.includes('来源：');
          }, '报告正文和引用');
          const t = document.body.innerText;
          return {succeeded: t.includes('已成功'),
                  citations: t.includes('来源：'),
                  reusedRun: !!retry};
        })()
    """, lambda r: r["succeeded"] and r["citations"]),
    ("R7-model-check", "model", """
        (async () => {
          document.querySelector('[data-action="model-check"]').click();
          await new Promise(r => setTimeout(r, 4500));
          const t = document.body.innerText;
          return {showsModel: t.includes('stub-model'), checkFinished:
                  !document.querySelector('[data-action="model-check"]').disabled,
                  okShown: t.includes('连接正常')};
        })()
    """, lambda r: r["showsModel"] and r["checkFinished"] and r["okShown"]),
    ("R8-retry-same-request", "chat", """
        (async () => {
          """ + FIND_SESSION + WAIT_FOR + """
          await fetch(base + '/api/settings', {method: 'PUT',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({streaming: 'off'})});
          const ta = document.getElementById('composer-input');
          const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
          const content = '限流演示：建一个任务 ' + Date.now();
          setter.call(ta, content);
          ta.dispatchEvent(new Event('input', {bubbles: true}));
          await new Promise(r => setTimeout(r, 200));
          document.querySelector('[data-action="send-message"]').click();
          const path = base + `/api/threads/${target.t.id}/messages`;
          await waitFor(() => {
            const user = state.messages.find(m => m.content === content);
            const event = state.events.find(e => e.source_message_id === user?.id);
            return document.querySelector(`[data-action="retry-chat"][data-event-id="${event?.id}"]`);
          }, '回复失败的重试入口');
          const first = await (await fetch(path)).json();
          const user = first.messages.find(m => m.content === content);
          const event = first.events.find(e => e.source_message_id === user?.id);
          const retryBtn = document.querySelector(`[data-action="retry-chat"][data-event-id="${event?.id}"]`);
          const failed = event?.result?.last_error?.stage === 'reply';
          if (!retryBtn) {
            await fetch(base + '/api/settings', {method: 'PUT',
              headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({streaming: 'on'})});
            return {failed, retried: false};
          }
          const anchored = retryBtn.closest('.panel-row').previousElementSibling?.id === `msg-${user.id}`;
          retryBtn.click();
          await waitFor(() => state.events.some(e => e.id === event.id && e.status === 'applied'), '原请求重试完成');
          const after = await (await fetch(path)).json();
          const demo = after.events.filter(e => e.source_message_id === user.id);
          const mem = await (await fetch(base + `/api/projects/${target.proj.id}/memories`)).json();
          const item = mem.items.find(i => i.item_key === 'rate-demo');
          const vers = item ? (await (await fetch(base + `/api/memories/${item.id}/versions`)).json()).versions : [];
          await fetch(base + '/api/settings', {method: 'PUT',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({streaming: 'on'})});
          return {failed, retried: true, anchored, appliedOnce: vers.length === 1,
                  sameRequest: demo.length === 1 && demo[0].id === event.id &&
                               demo[0].request_id === event.request_id && demo[0].status === 'applied'};
        })()
    """, lambda r: all(r.values())),
    ("R9-empty-extraction", "chat", """
        (async () => {
          """ + CHAT_CONTROLS + """
          const tid = await newChat();
          const path = `/api/threads/${tid}/messages`;
          const observedFailure = watchFalseFailure();
          const originalFetch = window.fetch;
          let posted = false;
          let refreshFailed = false;
          window.fetch = async (url, init) => {
            if (url === base + path && init?.method === 'GET' && posted && !refreshFailed) {
              refreshFailed = true;
              throw new TypeError('模拟发送成功后的刷新故障');
            }
            const response = await originalFetch(url, init);
            if (url === base + path && init?.method === 'POST') posted = response.ok;
            return response;
          };
          send('你好');
          const reply = await waitFor(() => document.querySelector('.msg.assistant:not(.streaming)'), '助手回复');
          const processing = document.querySelector('.panel-summary')?.textContent.includes('正在提取记忆');
          const hasUsage = reply.querySelector('.msg-usage')?.textContent.includes('tok');
          const hasSource = !!reply.querySelector('[data-action="msg-source"]');
          await waitFor(() => state.events.some(e => e.status === 'noop'), '提取收尾');
          window.fetch = originalFetch;
          document.querySelector('[data-action="chat-tab"][data-tab="trace"]').click();
          const trace = document.querySelector('.t-sum').textContent;
          const data = await get(path);
          return {processing, hasUsage, hasSource, refreshFailed, noFailure: !observedFailure(),
                  noopTrace: trace.includes('本次没有项目记忆变更'),
                  persisted: data.events[0].status === 'noop' && data.turns[0].status === 'judged'};
        })()
    """, lambda r: all(r.values()) and len(r) == 7),
    ("R10-retry-extraction", "chat", """
        (async () => {
          """ + CHAT_CONTROLS + """
          const previous = state.threadId;
          const tid = await newChat();
          const path = `/api/threads/${tid}/messages`;
          send('提取重试演示 ' + Date.now());
          await waitFor(() => document.querySelector('[data-action="retry-extraction"]'), '提取失败');
          const before = await get(path);
          const replyId = before.turns[0].reply_message_id;
          await selectThread(previous);
          await selectThread(tid);
          const retry = await waitFor(() => document.querySelector('[data-action="retry-extraction"]'), '重开后的提取失败');
          const anchored = retry.closest('.panel-row').previousElementSibling?.id === `msg-${replyId}`;
          const onlyExtraction = !document.querySelector('[data-action="retry-chat"]');
          retry.click();
          await waitFor(() => state.events[0]?.status === 'noop', '提取重试成功');
          const after = await get(path);
          const calls = (await get(`/api/usage/calls?thread_id=${tid}`)).calls;
          return {anchored, onlyExtraction,
                  sameMessages: JSON.stringify(before.messages) === JSON.stringify(after.messages),
                  errorCleared: !after.events[0].result.last_error,
                  calls: calls.map(c => c.role).sort().join(',') === 'judge,judge,reply'};
        })()
    """, lambda r: all(r.values())),
    ("R11-lost-response-and-switch", "chat", """
        (async () => {
          """ + CHAT_CONTROLS + """
          const previous = state.threadId;
          const tid = await newChat();
          const selection = threadSelection;
          const path = `/api/threads/${tid}/messages`;
          const observedFailure = watchFalseFailure();
          const originalFetch = window.fetch;
          let dropped = false;
          window.fetch = async (url, init) => {
            const response = await originalFetch(url, init);
            if (url === base + path && init?.method === 'POST' && !dropped) {
              dropped = true;
              await response.arrayBuffer();
              throw new TypeError('模拟响应丢失');
            }
            return response;
          };
          selection.stream.close();
          selection.stream.onerror();
          send('你好');
          await waitFor(() => document.querySelector('.msg.assistant'), '按原请求查到回复');
          const noResend = !document.querySelector('[data-action="retry-pending-send"]');
          await waitFor(() => state.events[0]?.status === 'noop', '断线轮询恢复');

          let resume;
          let received = false;
          const hold = new Promise(resolve => { resume = resolve; });
          window.fetch = async (url, init) => {
            const response = await originalFetch(url, init);
            if (url === base + path && init?.method === 'GET' && threadSelection === selection) {
              received = true;
              await hold;
            }
            return response;
          };
          const oldRefresh = refreshThread(selection);
          await waitFor(() => received, '旧快照已发出');
          await selectThread(previous);
          await selectThread(tid);
          await waitFor(() => threadSelection.stream.readyState === EventSource.OPEN, '重新订阅');
          send('第二次问候');
          await waitFor(() => state.events.length === 2 && state.events.every(e => e.status === 'noop'), '当前快照');
          resume();
          await oldRefresh;
          window.fetch = originalFetch;
          const calls = (await get(`/api/usage/calls?thread_id=${tid}`)).calls;
          return {dropped, noResend, noFailure: !observedFailure(),
                  latest: state.threadId === tid && document.querySelectorAll('.msg.assistant').length === 2,
                  calls: calls.map(c => c.role).sort().join(',') === 'judge,judge,reply,reply'};
        })()
    """, lambda r: all(r.values())),
    ("R12-review-and-delete-thread", "chat", """
        (async () => {
          """ + CHAT_CONTROLS + """
          const tid = await newChat();
          send('待审演示 ' + Date.now());
          const receipt = await waitFor(() => {
            const row = document.querySelector('.receipt-chip.review');
            if (row) row.closest('details').open = true;
            return row;
          }, '待审核回执');
          receipt.click();
          const approve = await waitFor(() => document.querySelector('.review-section [data-action="review-approve"]'),
            '直接定位审核项');
          const section = !!document.querySelector('.review-section');
          const selected = approve.dataset.id;
          approve.click();
          await waitFor(() => document.querySelector(`[data-review-id="${selected}"]`)?.textContent.includes('已批准'),
            '批准生效');
          switchView('chat');
          state.expandedProjectId = state.projectId;
          await loadThreads();
          renderSidebar();
          document.querySelector(`[data-action="thread-more"][data-id="${tid}"]`).click();
          await new Promise(r => setTimeout(r, 200));
          const del = document.querySelector('[data-action="delete-thread"]');
          if (!del) return {section, approved: false, deleted: false, menu: false};
          del.click();
          await new Promise(r => setTimeout(r, 200));
          const confirm = document.querySelector('[data-action="delete-thread-confirm"]');
          if (!confirm) return {section, approved: true, deleted: false, menu: true};
          confirm.click();
          await waitFor(async () => (await get(`/api/threads/${tid}/messages`)).error, '删除生效');
          await new Promise(r => setTimeout(r, 400));
          const noErrorToast = !document.querySelector('.toast.error');
          const goneFromTree = !document.querySelector(`[data-action="select-thread"][data-id="${tid}"]`);
          return {section, approved: true, deleted: true, menu: true,
                  noErrorToast, goneFromTree};
        })()
    """, lambda r: all(r.values())),
    ("R13-memory-settings-search-cite", "chat", """
        (async () => {
          """ + CHAT_CONTROLS + """
          switchView('memory');
          document.querySelector('[data-action="mem-view"][data-view="list"]').click();
          await loadReview(); await loadMemories(); await loadProfile(); renderMemory();
          await new Promise(r => setTimeout(r, 300));
          const filters = document.querySelectorAll('[data-action="mem-filter"]').length;
          document.querySelector('[data-action="mem-add-focus"]').click();
          const addForm = !!document.getElementById('mem-add');
          const title = '回归任务 ' + Date.now();
          document.getElementById('mem-add-title').value = title;
          document.querySelector('[data-action="mem-add-submit"]').click();
          await waitFor(() => [...document.querySelectorAll('.mem-item .mem-summary')]
            .some(e => e.textContent.includes('回归任务')), '面板添加任务');
          document.querySelector('[data-action="mem-filter"][data-filter="archived"]').click();
          await new Promise(r => setTimeout(r, 500));
          const archived = document.querySelector('.mem-filters .chip.active')?.textContent.trim() === '已归档';
          switchView('settings');
          state.settingsSection = 'model'; renderSettings();
          await new Promise(r => setTimeout(r, 200));
          const modelInline = document.querySelectorAll('#view-settings select').length >= 1
            && document.getElementById('view-settings').innerText.includes('当前模型');
          state.settingsSection = 'usage'; renderSettings();
          const usageInline = document.querySelectorAll('#view-settings .settings-row').length >= 3;
          state.settingsSection = 'report'; renderSettings();
          const reportInline = document.getElementById('view-settings').innerText.includes('生效栏目');
          document.querySelector('[data-action="ws-search-toggle"]').click();
          const input = document.getElementById('ws-search-input');
          input.value = '导出'; input.dispatchEvent(new Event('input', {bubbles: true}));
          await waitFor(() => document.querySelectorAll('.search-results mark').length > 0, '搜索高亮');
          const highlight = document.querySelectorAll('.search-results mark').length > 0;
          const crossProject = document.querySelectorAll('.search-results .search-item').length > 0;
          document.getElementById('workspace-search').close();
          state.runDetail = {id: 1, status: 'succeeded', steps: [], start_date: '2026-12-01',
            end_date: '2026-12-08', source_refs: [{ref: 'ev1', type: 'note', date: '2026-12-02', excerpt: '完成登录'}]};
          state.runFile = {path: 'x.md', markdown: '## 已完成\\n\\n- 完成登录（来源：ev1）'};
          switchView('report'); renderReport();
          const cite = document.querySelector('[data-action="locate-report-source"][data-source-id="ev1"]');
          const citeButton = !!cite;
          if (cite) cite.click();
          await new Promise(r => setTimeout(r, 250));
          const focused = !!document.querySelector('.ref-item.focused');
          return {filters, addForm, archived, modelInline, usageInline, reportInline,
                  highlight, crossProject, citeButton, focused};
        })()
    """, lambda r: all(r.values())),
    ("R14-delete-project", "chat", """
        (async () => {
          """ + CHAT_CONTROLS + """
          const created = await (await fetch(base + '/api/projects', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({name: '待删项目', root_path: 'G:/Continuum/tests'})})).json();
          await loadProjects();
          renderSidebar();
          const more = document.querySelector(`[data-action="project-more"][data-id="${created.id}"]`);
          if (!more) return {created: false};
          more.click();
          await new Promise(r => setTimeout(r, 200));
          const del = document.querySelector('[data-action="delete-project"]');
          if (!del) return {created: true, menu: false};
          del.click();
          await new Promise(r => setTimeout(r, 200));
          const confirm = document.querySelector('[data-action="delete-project-confirm"]');
          if (!confirm) return {created: true, menu: true, confirm: false};
          confirm.click();
          await waitFor(async () => !(await get('/api/projects')).projects.some(p => p.id === created.id), '项目删除');
          await new Promise(r => setTimeout(r, 500));
          return {created: true, menu: true, confirm: true,
                  noErrorToast: !document.querySelector('.toast.error'),
                  goneFromTree: !document.querySelector(`[data-action="select-project-tree"][data-id="${created.id}"]`)};
        })()
    """, lambda r: all(r.values())),
    ("R15-graph-thinking-run-edit", "chat", """
        (async () => {
          """ + CHAT_CONTROLS + """
          const projs = (await get('/api/projects')).projects;
          const mainProj = projs.find(p => p.name === 'Continuum') || projs[0];
          if (mainProj && state.projectId !== mainProj.id) await selectProject(mainProj.id);
          // 关系图
          switchView('memory');
          document.querySelector('[data-action="mem-view"][data-view="graph"]').click();
          await waitFor(() => document.querySelectorAll('.graph-node').length > 0, '关系图节点');
          const nodes = document.querySelectorAll('.graph-node').length;
          const taskNode = document.querySelector('.graph-node.task') || document.querySelector('.graph-node');
          taskNode.dispatchEvent(new MouseEvent('click', {bubbles: true}));
          await new Promise(r => setTimeout(r, 300));
          const nodeDetail = !!document.querySelector('.graph-detail h3');
          document.querySelector('[data-action="graph-add-relation"]').click();
          await new Promise(r => setTimeout(r, 250));
          const target = document.getElementById('relation-target');
          const canRelate = !!target && target.options.length > 0;
          let relationAdded = false;
          if (canRelate) {
            target.selectedIndex = target.options.length - 1;
            document.querySelector('[data-action="graph-relation-submit"]').click();
            relationAdded = await waitFor(() => document.querySelectorAll('.graph-edge.manual').length > 0, '手动关联');
          }
          const manualEdge = document.querySelector('.graph-edge.manual');
          let relationRemoved = false;
          if (manualEdge) {
            manualEdge.dispatchEvent(new MouseEvent('click', {bubbles: true}));
            await new Promise(r => setTimeout(r, 250));
            const rm = document.querySelector('[data-action="graph-relation-remove"]');
            if (rm) {
              rm.click();
              relationRemoved = await waitFor(() => document.querySelectorAll('.graph-edge.manual').length === 0, '移除关联');
            }
          }
          // 统一模型 + 思考档位展示
          switchView('chat');
          await new Promise(r => setTimeout(r, 250));
          const thinkingBtn = document.querySelector('[data-action="thinking-open"]');
          const thinkingDefault = !!thinkingBtn && thinkingBtn.textContent.includes('思考');
          document.querySelector('[data-action="picker-open"]').click();
          await new Promise(r => setTimeout(r, 200));
          const modelPicker = !!document.querySelector('#popover-root .popover');
          document.body.click();
          // 项目工作区折叠/展开
          state.expandedProjectId = state.projectId;
          renderSidebar();
          const row = document.querySelector('.tree-project-row');
          row.click();
          await new Promise(r => setTimeout(r, 250));
          const collapsed = document.querySelectorAll('.tree-session').length === 0;
          document.querySelector('.tree-project-row').click();
          await new Promise(r => setTimeout(r, 250));
          const expandedAgain = document.querySelectorAll('.tree-session').length > 0;
          // 周报运行重命名 / 编辑正文 / 删除
          switchView('report');
          await waitFor(() => state.runs.length > 0, '运行记录');
          const run = state.runs.find(r => r.status === 'succeeded');
          if (!run) return {nodes, nodeDetail, canRelate, relationAdded, relationRemoved,
                            thinkingDefault, modelPicker, runsMenu: false};
          const more = document.querySelector(`[data-action="run-more"][data-run-id="${run.id}"]`);
          if (!more) return {nodes, nodeDetail, canRelate, relationAdded, relationRemoved,
                            thinkingDefault, modelPicker, runsMenu: false};
          more.click();
          await new Promise(r => setTimeout(r, 200));
          document.querySelector('[data-action="run-rename"]').click();
          await new Promise(r => setTimeout(r, 200));
          document.getElementById('run-title').value = '回归运行';
          document.querySelector('[data-action="run-rename-submit"]').click();
          const renamed = await waitFor(async () => {
            const rs = (await get(`/api/projects/${state.projectId}/reports`)).runs;
            return rs.some(r => r.id === run.id && r.title === '回归运行');
          }, '运行重命名');
          const more2 = document.querySelector(`[data-action="run-more"][data-run-id="${run.id}"]`);
          more2.click();
          await new Promise(r => setTimeout(r, 200));
          document.querySelector('[data-action="run-edit"]').click();
          await new Promise(r => setTimeout(r, 500));
          const ta = document.getElementById('run-markdown');
          if (!ta) return {nodes, nodeDetail, canRelate, relationAdded, relationRemoved,
                          thinkingDefault, modelPicker, runsMenu: true, renamed, edited: false, deleted: false};
          ta.value = ta.value + '\\n\\n回归编辑标记';
          document.querySelector('[data-action="run-edit-submit"]').click();
          const edited = await waitFor(async () => {
            const f = await get(`/api/runs/${run.id}/file`);
            return (f.markdown || '').includes('回归编辑标记');
          }, '报告正文保存');
          const more3 = document.querySelector(`[data-action="run-more"][data-run-id="${run.id}"]`);
          more3.click();
          await new Promise(r => setTimeout(r, 200));
          document.querySelector('[data-action="run-delete"]').click();
          await new Promise(r => setTimeout(r, 250));
          document.querySelector('[data-action="run-delete-confirm"]').click();
          const deleted = await waitFor(async () => {
            const res = await fetch(base + `/api/runs/${run.id}`);
            return res.status === 404;
          }, '删除运行');
          return {nodes, nodeDetail, canRelate, relationAdded, relationRemoved,
                  thinkingDefault, modelPicker, collapsed, expandedAgain,
                  runsMenu: true, renamed: !!renamed,
                  edited: !!edited, deleted: !!deleted};
        })()
    """, lambda r: all(r.values())),
]


def run_step(name: str, view: str, js: str, check) -> bool:
    shot = ASSETS / f"regress-{name}.png"
    result = ASSETS / f"regress-{name}.json"
    for p in (shot, result):
        if p.exists():
            p.unlink()
    env = {k: v for k, v in os.environ.items() if k != "ELECTRON_RUN_AS_NODE"}
    env.update(STUB_ENV)
    env.update({
        "CONTINUUM_WINDOW_SIZE": "1280x860",
        "CONTINUUM_INITIAL_VIEW": view,
        "CONTINUUM_SCREENSHOT": str(shot),
        "CONTINUUM_SCREENSHOT_DELAY": "3500",
        "CONTINUUM_EVAL_JS": js,
        "CONTINUUM_EVAL_DELAY": "500",
        "CONTINUUM_EVAL_RESULT": str(result),
    })
    proc = subprocess.Popen([str(ELECTRON), "."], cwd=str(DESKTOP), env=env)
    deadline = time.time() + 120
    while time.time() < deadline and proc.poll() is None:
        time.sleep(0.5)
    if proc.poll() is None:
        proc.kill()
        print(f"{name}: TIMEOUT")
        return False
    if not result.exists():
        print(f"{name}: 无断言结果文件")
        return False
    data = json.loads(result.read_text(encoding="utf-8"))
    ok = bool(check(data))
    print(f"{name}: {'PASS' if ok else 'FAIL'} {json.dumps(data, ensure_ascii=False)[:220]}")
    return ok


def main():
    data_dir = Path(STUB_ENV["PERSONAL_AGENT_DATA_DIR"])
    if data_dir.exists():
        import shutil
        shutil.rmtree(data_dir)
    subprocess.run([sys.executable, str(ROOT / "tests" / "seed_demo.py"),
                    "--data-dir", str(data_dir)], check=True,
                   cwd=str(ROOT), capture_output=True)
    steps = STEPS
    if len(sys.argv) > 1:
        steps = [s for s in STEPS if s[0].startswith(sys.argv[1])]
    results = [run_step(n, v, j, c) for n, v, j, c in steps]
    print(f"\nGUI 回归：{sum(results)}/{len(results)} 通过")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
