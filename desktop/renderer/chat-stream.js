'use strict';

// 一帧内合并相邻增量，首个气泡创建后仅更新正在输出的正文。
function queueStreamPaint(selection) {
  if (selection.paint) return;
  selection.paint = requestAnimationFrame(() => {
    selection.paint = null;
    if (selection !== threadSelection || !state.streaming
        || state.view !== 'chat' || state.chatTab !== 'chat') return;
    const body = document.querySelector('#msg-streaming .md-body');
    if (!body) { renderChat(); return; }
    body.innerHTML = mdToHtml(state.streaming.text);
    const box = document.getElementById('messages');
    if (box && state.followBottom && state.prefs.followNew) box.scrollTop = box.scrollHeight;
    else if (box && box.scrollTop + box.clientHeight < box.scrollHeight - 48) {
      document.getElementById('new-msg-jump')?.classList.remove('hidden');
    }
  });
}

function openThreadStream(selection) {
  const stream = new EventSource(`${BASE}/api/threads/${selection.id}/events`);
  selection.stream = stream;
  const refresh = () => refreshChatStatus(selection);
  const onResult = (e) => {
    if (selection !== threadSelection) return;
    if (e.type === 'snapshot') {
      clearTimeout(selection.pollTimer);
      selection.pollTimer = null;
    }
    try {
      const payload = JSON.parse(e.data);
      const pending = payload.review_pending ?? payload.pending;
      if (typeof pending === 'number') {
        state.reviewPending = pending;
        renderSidebar();
        if (state.view === 'memory' && state.memTab === 'review') loadReview();
      }
      if (payload.applied || (e.type === 'snapshot' && selection.connected)) invalidateMemories();
      if (e.type === 'snapshot') selection.connected = true;
      if (payload.profile && state.view === 'memory' && state.memTab === 'profile') loadProfile();
    } catch (_) { /* 由消息接口核对持久化状态 */ }
    refresh().then(() => {
      if (selection === threadSelection && state.detailsOpen) loadContextMonitor();
    });
  };
  stream.addEventListener('delta', (e) => {
    if (selection !== threadSelection) return;
    let delta;
    try { delta = JSON.parse(e.data); } catch (_) { return; }
    if (!delta.turn_id || !delta.text) return;
    if (state.activeTurn && (delta.turn_id !== state.activeTurn.turn_id
        || delta.attempt_id !== state.activeTurn.attempt_id)) return;
    const previous = state.streaming;
    const same = previous?.turnId === delta.turn_id && previous?.attemptId === delta.attempt_id;
    if (same && delta.seq && delta.seq <= previous.seq) return;
    state.streaming = { turnId: delta.turn_id, attemptId: delta.attempt_id, seq: delta.seq,
      text: (same ? previous.text : '') + delta.text };
    selection.lastDelta = Date.now();
    queueStreamPaint(selection);
  });

  for (const type of ['replied', 'stopped', 'reply_failed']) {
    stream.addEventListener(type, (e) => {
      if (selection !== threadSelection) return;
      let result;
      try { result = JSON.parse(e.data); } catch (_) { refresh(); return; }
      if (!state.activeTurn || result.turn_id === state.activeTurn.turn_id) {
        state.streaming = null;
        state.activeTurn = null;
      }
      refresh();
      if (type === 'stopped') toast('已停止生成，可复制已生成片段或重试原请求', 'info');
      loadThreads().catch(() => {});
    });
  }
  for (const type of ['replying', 'judging', 'judge_failed']) stream.addEventListener(type, refresh);
  for (const type of ['snapshot', 'judged', 'review']) stream.addEventListener(type, (e) => {
    if (selection !== threadSelection) return;
    if (e.type === 'snapshot') {
      try {
        const d = JSON.parse(e.data);
        if (d.active && d.active.attempt_id) {
          state.activeTurn = { turn_id: d.active.turn_id || d.turns?.[0]?.id, attempt_id: d.active.attempt_id };
          state.streaming = { turnId: d.active.turn_id || d.turns?.[0]?.id, attemptId: d.active.attempt_id,
                              seq: d.active.seq, text: d.active.partial || '' };
        }
      } catch (_) { /* 忽略 */ }
    }
    onResult(e);
  });
  stream.onerror = () => scheduleThreadPoll(selection);
}
