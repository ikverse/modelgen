// The live link to the ModelGen engine. It opens the websocket, passes every studio snapshot
// to applyState(), loads the page data into MG.app.loadData(), hands chat messages to the chat
// panel (js/chat.js, window.MGChat), and sends what the person does (answers, accept, the next
// version, stop, delete, settings, exports) back to the engine. The chat panel sends its own
// messages. demo.js is the stand-in when the page runs without the engine (?demo=1).
window.MG = window.MG || {};
(function () {
  'use strict';
  const app = () => MG.app;
  // The page opens on the model you had open last (kept in this browser), else the newest one.
  let last = null;
  try { last = JSON.parse(localStorage.getItem('mg-last-project') || 'null'); } catch (e) { /* storage blocked */ }
  const state = { project: last, version: null, socket: null, retry: 0, loaded: false, refreshTimer: null, lastProject: null, userProject: !!last };

  async function call(path, options) {
    const res = await fetch(path, options);
    let body = null;
    try { body = await res.json(); } catch (e) { body = null; }
    if (!res.ok) throw new Error((body && body.detail) || res.statusText || 'request failed');
    return body;
  }
  const post = (path, body) => call(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });

  // ---- page data ------------------------------------------------------------------------
  async function refresh() {
    const q = new URLSearchParams();
    if (state.project) q.set('project', state.project);
    const m = app().data.model;
    const keep = m && m.project === state.project && m.userPicked ? m.selected : state.version;
    if (keep) q.set('version', keep);
    let d;
    try { d = await call('/api/page?' + q); } catch (e) { app().toast('Could not load the page data: ' + e.message); return; }
    state.project = d.project;
    state.version = null;
    if (d.model && m && m.project === d.model.project && m.userPicked) d.model.userPicked = true;
    app().viewerAvailable = d.viewer;
    app().loadData(d);   // the whole page: the chat panel reads threads, asks and chat from it
  }
  function refreshSoon(ms) {
    clearTimeout(state.refreshTimer);
    state.refreshTimer = setTimeout(refresh, ms || 400);
  }

  // ---- the websocket --------------------------------------------------------------------
  function setSource(s) { app().source = s; window.applyState(MG.state || {}); }

  function connect() {
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = new WebSocket(`${proto}//${location.host}/ws`);
    state.socket = ws;
    ws.addEventListener('open', () => {
      state.retry = 0;
      setSource('Live');
      refresh();
      state.loaded = true;
      call('/api/update').then(u => app().setUpdate(u)).catch(() => {});
    });
    ws.addEventListener('message', ev => {
      let msg;
      try { msg = JSON.parse(ev.data); } catch (e) { return; }
      if (msg.type === 'studio') onSnapshot(msg.snapshot);
      else if (msg.type === 'event') onEvent(msg.item);
      else if (msg.type === 'error') app().toast(msg.text);
      else if (msg.type === 'update') app().setUpdate(msg.update);
    });
    ws.addEventListener('close', () => {
      state.socket = null;
      setSource('Reconnecting');
      state.retry = Math.min(state.retry + 1, 6);
      setTimeout(connect, 500 * Math.pow(2, state.retry - 1));
    });
  }

  function onSnapshot(snap) {
    window.applyState(snap);
    // A build started on another model: follow it, even when the person had picked a model
    // themselves, and offer the way back. Picking a model again while it builds is not undone.
    if (snap.project && snap.project !== state.lastProject) {
      const run = (snap.runs || [])[0];
      const building = !!(run && run.busy && run.project === snap.project);
      const followed = !state.userProject || building;   // the last model you opened stays open
      state.lastProject = snap.project;
      if (followed && snap.project !== state.project) {
        const back = state.userProject ? state.project : null;
        const backName = back && app().data.model && app().data.model.project === back ? app().data.model.name : back;
        state.project = snap.project; state.version = null; state.userProject = false;
        refreshSoon(50);
        if (back) app().toast(`Showing ${run.model || 'the new model'} while the team builds it`, 'Back to ' + backName, () => app().selectProject(back), 'hange');
      }
    }
  }

  const REFRESH_KINDS = new Set(['project_created', 'build_started', 'version_started', 'version_done', 'version_failed',
    'finished', 'accepted', 'reverted', 'version_deleted', 'limit_raised', 'phase', 'live_model']);

  function onEvent(item) {
    if (!item) return;
    if (item.kind === 'message') return onMessage(item.data, item.project);
    if (REFRESH_KINDS.has(item.kind)) refreshSoon(item.kind === 'phase' ? 800 : 300);
    if (item.kind === 'version_done' && item.data) {
      if (app().versionDone) app().versionDone(item.project, item.data);
      const words = `v${item.data.version} scored ${(item.data.score / 10).toFixed(1)} / 10${item.data.passed ? ' and passed' : ''}`;
      app().toast(words, 'Open', () => app().selectProject(item.project, 'v' + item.data.version), 'annie');
      const known = (app().data.models || []).find(m => m.project === item.project);
      app().notify((known ? known.name : item.project || 'A model') + ' is ready', words);
    }
    if (item.kind === 'tool_done' && item.data && item.data.tool === 'add_part') refreshSoon(500);
  }

  // A chat message from the engine: the chat panel shows it (it keeps one thread per model).
  function onMessage(m, project) {
    if (!m) return;
    if (!m.project && project) m = Object.assign({}, m, { project });
    if (window.MGChat) window.MGChat.onMessage(m);
  }
  const prefill = text => { if (window.MGChat) window.MGChat.prefill(text); };

  // ---- what the person does --------------------------------------------------------------
  const handlers = {
    async chat(detail) {
      try { await post(`/api/agents/${encodeURIComponent(detail.agent)}/chat`, { text: detail.text }); }
      catch (e) { app().toast('Not sent: ' + e.message); }
    },
    async answer(detail) {
      try {
        const r = await post('/api/answer', { project: detail.project || null, qid: detail.qid || null, agent: detail.agent || null, choice: detail.choice });
        if (r.action === 'compose') prefill(r.prefill || 'Change: ');
        else if (r.action === 'accepted') { app().toast(`Accepted v${r.version}. Its files are in Export.`); refreshSoon(50); }
        else app().toast('Sent: ' + detail.choice);
        if (state.socket && state.socket.readyState === WebSocket.OPEN) state.socket.send(JSON.stringify({ type: 'snapshot' }));
      } catch (e) { app().toast('Not sent: ' + e.message); }
    },
    async accept(project, number) {
      await post(`/api/projects/${encodeURIComponent(project)}/accept`, { version: number });
      refreshSoon(50);
    },
    async stop(project, queue) {
      await post(`/api/projects/${encodeURIComponent(project)}/stop`, { queue: queue === 'drop' ? 'drop' : 'keep' });
      refreshSoon(50);
    },
    // the next version, with the review's changes that are ticked (their numbers) and your own words
    async next(project, items, comments) {
      const body = {};
      if (items) body.items = items;
      if (comments) body.comments = comments;
      const r = await post(`/api/projects/${encodeURIComponent(project)}/next`, body);
      refreshSoon(50);
      return r;
    },
    async retry(project) {
      await post(`/api/projects/${encodeURIComponent(project)}/retry`, {});
      refreshSoon(50);
    },
    async deleteModel(project) {
      await post(`/api/projects/${encodeURIComponent(project)}/delete`, {});
      // the page falls back to the most recent model left; follow it from now on
      if (state.project === project) { state.project = null; state.version = null; state.userProject = false; }
      refresh();
    },
    async revert(project, number) {
      await post(`/api/projects/${encodeURIComponent(project)}/revert`, { version: number });
      refreshSoon(50);
    },
    // Delete waits a few seconds on the engine; Undo in that time brings the version back.
    async deleteVersion(project, number) {
      const r = await post(`/api/projects/${encodeURIComponent(project)}/versions/${number}/delete`, {});
      const m = app().data.model;  // stop asking the page for the version that is gone
      if (m && m.project === project && m.selected === `v${number}`) m.userPicked = false;
      if (String(state.version || '').replace(/^v/, '') === String(number)) state.version = null;
      refreshSoon(((r && r.undo_seconds) || 8) * 1000 + 500);
      return r;
    },
    async undoVersion(project, number) {
      const r = await post(`/api/projects/${encodeURIComponent(project)}/versions/${number}/undo`, {});
      refreshSoon(50);
      return r;
    },
    health() { return call('/api/health'); },
    reconnect() { return post('/api/health/reconnect', {}); },
    selectProject(project, version) {
      state.userProject = true;
      state.project = project;
      state.version = version || null;
      if (app().data.model && app().data.model.project !== project) app().data.model.userPicked = false;
      refresh().then(() => {
        const m = app().data.model;
        if (m && version) { m.selected = version; m.userPicked = true; app().renderWorkspace(); }
      });
    },
    saveSettings(change) { return post('/api/settings', change); },
    updateCheck() { return post('/api/update/check'); },
    updateInstall(force) { return post('/api/update/install', { force: !!force }); },
    restart(force) { return post('/api/restart', { force: !!force }); },
    loadActivity(agent) { return call('/api/activity' + (agent ? '?agent=' + encodeURIComponent(agent) : '')); },
    loadShots() { return call('/api/shots'); },
    exportPresets() { return call('/api/export/presets'); },
    exportVersion(project, number, options) { return post(`/api/projects/${encodeURIComponent(project)}/versions/${number}/export`, options); },
    listExports(project) { return call(`/api/projects/${encodeURIComponent(project)}/exports`); },
    sendExport(project, id) { return post(`/api/projects/${encodeURIComponent(project)}/exports/${encodeURIComponent(id)}/send`, {}); },
    async mountViewer(el) {
      if (app().viewerAvailable === false) throw new Error('the viewer library is not installed (run Setup-ModelGen.bat)');
      const mod = await import('/static/viewer.js?v=23');  // bump with index.html so a cached copy is not used
      return mod.createViewer(el);
    }
  };

  function start() {
    Object.assign(app().handlers, handlers);
    app().source = 'Connecting';
    connect();
  }

  if (MG.app && MG.app.studio) start();
  else document.addEventListener('mg:ready', start);
})();
