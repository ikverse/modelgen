// The app shell: one top bar (Library / model switcher, the model's Review · Build · Export, search,
// Inbox, health dot, Settings, New), the Studio (picture rail, the 3D view with its tools and the
// versions row, the Review / Build / Export panel, a bar while a build runs) and the Library
// (Models, Parts, Shots), plus the Inbox and Settings drawers, Ctrl K, the shortcuts list, menus,
// popovers and toasts. The chat with Hange lives in js/chat.js (window.MGChat); every call to it
// is guarded, so the page works without it.
// applyState(snapshot) is the entry point the engine calls with the studio's state; loadData(page)
// fills everything else. Talking back to the engine goes through MG.app.handlers, which live.js
// sets (demo.js sets canned ones); a missing handler means that action is not available.
window.MG = window.MG || {};
(function () {
  'use strict';
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => [...(r || document).querySelectorAll(s)];
  const byId = id => document.getElementById(id);
  const esc = s => MG.esc(s);

  MG.icon = (name, cls) => `<svg class="ic${cls ? ' ' + cls : ''}" aria-hidden="true"><use href="#i-${name}"/></svg>`;

  // Small flat drawings of models for thumbnails (demo data has no renders).
  MG.thumb = function (kind, w) {
    const h = Math.round(w * .62);
    const k = {
      chair: '<path d="M18 100 Q100 126 182 100" fill="none" stroke="#8A5A35" stroke-width="6" stroke-linecap="round"/><path d="M62 110 L62 62 M138 110 L148 16 M56 62 L146 64 M62 62 L62 42 M58 42 L140 42 M141 50 L100 52" fill="none" stroke="#9C6A42" stroke-width="6" stroke-linecap="round"/><path d="M108 22 L112 62 M124 20 L127 63" stroke="#B5824E" stroke-width="4"/>',
      lamp: '<rect x="70" y="104" width="60" height="10" rx="3" fill="#3A3D42"/><path d="M100 104 L84 60 L120 26" fill="none" stroke="#5B6168" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/><path d="M108 16 L146 26 L136 46 L104 36 Z" fill="#D9A33A"/><circle cx="84" cy="60" r="5" fill="#3A3D42"/>',
      mug: '<rect x="60" y="30" width="62" height="78" rx="10" fill="#E3DCCB" stroke="#B9AE98" stroke-width="2"/><path d="M122 48 Q150 48 150 68 Q150 90 122 90" fill="none" stroke="#B9AE98" stroke-width="9"/><rect x="60" y="30" width="62" height="12" rx="6" fill="#4F6B7C"/>',
      shelf: '<rect x="64" y="8" width="72" height="110" fill="#8A6A4C"/><rect x="70" y="14" width="60" height="98" fill="#5E4630"/>' + [38, 62, 86, 110].map(y => `<rect x="70" y="${y}" width="60" height="4" fill="#8A6A4C"/><rect x="74" y="${y - 18}" width="7" height="18" fill="#7C9CB5"/><rect x="83" y="${y - 15}" width="6" height="15" fill="#C98A5A"/><rect x="104" y="${y - 18}" width="8" height="18" fill="#6E9A6A"/>`).join(''),
      table: '<path d="M26 54 L174 54" stroke="#6B4A34" stroke-width="10" stroke-linecap="round"/><path d="M44 58 L52 112 M156 58 L148 112 M48 88 H152" stroke="#7A5A40" stroke-width="5" stroke-linecap="round"/>'
    }[kind] || '';
    return `<svg width="${w}" height="${h}" viewBox="0 0 200 124" role="img" aria-label="${kind}">${k}</svg>`;
  };
  // A thumbnail: the real render when there is one, the drawing for demo data, else an empty tile.
  MG.pic = function (item, w, fallbackKind) {
    const url = item && (item.thumb || item.url);
    if (url) return `<img class="pic" src="${esc(url)}" alt="" loading="lazy" draggable="false">`;
    const kind = (item && item.kind) || fallbackKind;
    if (kind && /^(chair|lamp|mug|shelf|table)$/.test(kind)) return MG.thumb(kind, w);
    return `<span class="nopic">${MG.icon('box')}</span>`;
  };

  // Plain text with light formatting: **bold**, `code`, bullet and numbered lists, line breaks.
  MG.md = function (text) {
    const inline = s => esc(s).replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/`([^`]+)`/g, '<code>$1</code>');
    const out = [];
    let list = null;
    String(text || '').split(/\r?\n/).forEach(line => {
      const m = line.match(/^\s*(?:[-*•]|(\d+)[.)])\s+(.*)$/);
      if (m) {
        const tag = m[1] ? 'ol' : 'ul';
        if (!list || list.tag !== tag) { if (list) out.push(`</${list.tag}>`); list = { tag }; out.push(`<${tag}>`); }
        out.push(`<li>${inline(m[2])}</li>`);
        return;
      }
      if (list) { out.push(`</${list.tag}>`); list = null; }
      out.push(line.trim() ? `<p>${inline(line)}</p>` : '');
    });
    if (list) out.push(`</${list.tag}>`);
    return out.join('');
  };

  const app = MG.app = {
    data: { model: null, chat: [], models: [], parts: [], activity: [], settings: {}, limits: {}, threads: [], asks: [], health: null },
    source: 'Waiting for data',
    commands: [],
    handlers: {},
    feed: [],
    prev: {},
    view: 'studio',       // studio | library
    mode: 'review',       // the open model's mode: review | build | export
    modes: {},            // the mode each model was last left on
    auto: {},             // what autoMode saw last, to notice a build starting, a score, an accept
    draft: false,         // a new-model conversation is open: the viewer waits, empty
    pic: null,            // a picture of the selected version shown large in the viewer, else null
    cmp: null,            // the compare wipe: { a, b, f } two version ids and where the line is
    lib: { tab: 'models', q: '', kind: 'All', sort: 'newest' },
    inboxTab: 'needs', setSec: 'General', grid: { filter: 'all', version: null },
    finished: [],         // versions finished while this page was open, for the Inbox
    hidden: new Set(),    // versions deleted a moment ago, kept for Undo
    ticks: {}, mine: [],  // the next version's unticked items and your own changes
    layers: [],           // the open menus, popovers, drawers and modals, newest last
    exports: {}           // the export options and past exports of each model
  };
  // The chat, when js/chat.js loaded. Every call is guarded: a broken chat never stops the page.
  function chatCall(fn, ...args) {
    const c = window.MGChat;
    if (!(c && typeof c[fn] === 'function')) return undefined;
    try { return c[fn](...args); } catch (e) { console.warn('chat.' + fn + ':', e); return undefined; }
  }
  const chatOpen = () => !!chatCall('isOpen');

  // Small helpers that never fail on an element that is not on the page.
  const isOn = sel => { const e = typeof sel === 'string' ? $(sel) : sel; return !!(e && e.classList.contains('on')); };
  const toggleOn = (sel, v) => { const e = typeof sel === 'string' ? $(sel) : sel; if (e) e.classList.toggle('on', !!v); };
  const setText = (sel, t) => { const e = $(sel); if (e) e.textContent = t; };
  // Set an element's HTML only when it changed, so scroll, focus and open menus survive redraws.
  function setHtml(el, html) {
    if (!el || el._html === html) return;
    el.innerHTML = html; el._html = html;
  }

  // ---------------------------------------------------------------------------------
  function initTheme() {
    let t = null;
    try { t = localStorage.getItem('mg-theme'); } catch (e) { /* storage blocked */ }
    if (t !== 'light' && t !== 'dark') t = 'dark';   // dark the first time
    setTheme(t);
  }
  function setTheme(t) {
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem('mg-theme', t); } catch (e) { /* storage blocked */ }
    if (isOn('#settings')) renderSettings();
    if (app.viewer && app.viewer.refreshBackground) requestAnimationFrame(() => app.viewer.refreshBackground());
  }
  app.setTheme = setTheme;

  // ---- layers: menus, popovers, drawers, modals ------------------------------------------------
  // Drawers and modals (Inbox, Settings, shortcuts, the picture grid, Ctrl K) sit over a scrim and
  // replace each other; menus and popovers close when anything else opens. Escape closes the newest.
  const MODAL = ['inbox', 'settings', 'keys', 'lb', 'cmdk'];
  function openLayer(id, anchor) {
    const el = byId(id);
    if (!el) return;
    closeMenus(id);
    if (MODAL.includes(id)) MODAL.forEach(k => { if (k !== id) closeLayer(k); });
    el.classList.add('on');
    app.layers = app.layers.filter(l => l.id !== id).concat({ id, anchor: anchor || null });
    if (anchor) anchor.setAttribute('aria-expanded', 'true');
    syncScrim();
  }
  function closeLayer(id) {
    const el = byId(id), l = app.layers.find(x => x.id === id);
    if (el) el.classList.remove('on');
    if (l && l.anchor) l.anchor.setAttribute('aria-expanded', 'false');
    app.layers = app.layers.filter(x => x.id !== id);
    if (id === 'mmenu') app.delAsk = false;
    syncScrim();
  }
  function toggleLayer(id, anchor) { isOn('#' + id) ? closeLayer(id) : openLayer(id, anchor); }
  function closeMenus(except) {
    app.layers.filter(l => l.id !== except && !MODAL.includes(l.id) && l.id !== 'lightbox').forEach(l => closeLayer(l.id));
  }
  function syncScrim() { toggleOn('#scrim', app.layers.some(l => MODAL.includes(l.id))); }
  // Put a menu or popover under (or above) the button that opened it, inside its positioned parent.
  function placeAt(el, anchor, how) {
    if (!el || !anchor || !el.offsetParent) return;
    const p = el.offsetParent.getBoundingClientRect(), a = anchor.getBoundingClientRect();
    el.style.top = el.style.bottom = el.style.left = el.style.right = '';
    if (how === 'above') el.style.bottom = Math.round(p.bottom - a.top + 8) + 'px';
    else el.style.top = Math.round(a.bottom - p.top + 6) + 'px';
    if (how === 'right') el.style.right = Math.max(8, Math.round(p.right - a.right)) + 'px';
    else el.style.left = Math.max(8, Math.min(Math.round(a.left - p.left), Math.round(p.width - el.offsetWidth - 8))) + 'px';
  }
  function openMenu(id, anchor, how, render) {
    if (isOn('#' + id)) { closeLayer(id); return; }
    if (render) render();
    openLayer(id, anchor);
    placeAt(byId(id), anchor, how);
  }

  // ---- views: the Studio and the Library -------------------------------------------------------
  function showView(view) {
    app.view = view === 'library' ? 'library' : 'studio';
    $$('.view').forEach(v => v.classList.toggle('on', v.id === 'v-' + app.view));
    if (app.view === 'library') { setDraft(false); renderLibrary(); }
    closeMenus();
    renderCrumb();
    if (app.view === 'studio') requestAnimationFrame(relayout);
  }
  app.show = v => showView(v === 'library' || v === 'models' || v === 'parts' || v === 'shots' ? 'library' : 'studio');
  function openLibrary(tab) { if (tab) app.lib.tab = tab; showView('library'); }

  // A new model starts as a conversation: the viewer waits empty until the model exists.
  function setDraft(on) {
    if (app.draft === !!on) return;
    app.draft = !!on;
    renderStage(); renderCrumb();
  }
  function newModel() {
    closeMenus(); MODAL.forEach(closeLayer);
    if (!window.MGChat) { toast('The chat did not load, so a new model cannot be started here. Reload the page.'); return; }
    showView('studio');
    setDraft(true);
    chatCall('newDraft');
  }
  app.newModel = newModel;

  function selectedVersion() {
    const m = app.data.model;
    const list = visibleVersions(m);
    if (!list.length) return null;
    return list.find(v => v.id === m.selected) || list[0];
  }
  app.selectedVersion = selectedVersion;
  // The versions the page shows: a version deleted a moment ago waits hidden for Undo.
  function visibleVersions(m) {
    return ((m && m.versions) || []).filter(v => !v.pending_delete && !app.hidden.has((m.project || '') + '/' + v.number));
  }

  // ---- the top bar ------------------------------------------------------------------------------
  // "Library / model ▾" says where you are and switches models; the pill is the model's status.
  function statusPill(m) {
    const bv = buildingVersion(m);
    if (m.running || bv) return ['b', ((bv && bv.id) || '') + ' building'];
    const acc = acceptedId(m);
    if (acc) return ['ok', acc + ' accepted'];
    return { failed: ['bad', 'build failed'], stopped: ['bad', 'stopped'], interrupted: ['bad', 'interrupted'],
             needs_changes: ['', 'needs changes'], done: ['', 'ready for review'] }[m.status] || ['', visibleVersions(m).length ? 'ready for review' : 'new'];
  }
  const modelThumb = m => { const v = visibleVersions(m).find(x => x.thumb); return v ? v.thumb : null; };
  function renderCrumb() {
    const m = app.data.model, studio = app.view === 'studio';
    const shown = studio && (app.draft || !!m);
    const lib = byId('crLib');
    if (lib) lib.classList.toggle('cur', !shown);
    ['crSl', 'crModel'].forEach(id => { const e = byId(id); if (e) e.hidden = !shown; });
    const pill = byId('crPill'), dots = byId('crDots'), modes = byId('modes');
    if (dots) dots.hidden = !shown || app.draft || !m;
    if (modes) modes.style.visibility = shown && !app.draft && m ? '' : 'hidden';
    const btn = byId('crModel');
    if (btn) setHtml(btn, app.draft ? `New model${MG.icon('chevron-down', 'sm')}`
      : m ? `${modelThumb(m) ? `<img src="${esc(modelThumb(m))}" alt="">` : ''}<span class="ell">${esc(m.name)}</span>${MG.icon('chevron-down', 'sm')}` : '');
    if (pill) {
      const p = shown && m && !app.draft ? statusPill(m) : null;
      pill.hidden = !p;
      if (p) { pill.className = 'pill' + (p[0] ? ' ' + p[0] : ''); pill.textContent = p[1]; }
    }
  }
  // The switcher: the recent models and the way to all of them.
  function renderSwitcher() {
    const m = app.data.model, list = app.data.models || [];
    const ver = x => (String(x.meta || '').match(/\bv\d+\b/) || [''])[0];
    setHtml(byId('mswitch'), `<div class="mh">Recent</div>${list.slice(0, 8).map(x => `<button class="menu-i${m && x.project === m.project && !app.draft ? ' on' : ''}" role="menuitem" data-act="open-model" data-project="${esc(x.project || '')}">${x.thumb ? `<img class="mthumb-s" src="${esc(x.thumb)}" alt="">` : `<span class="mthumb-s">${MG.icon('box')}</span>`}<span class="grow ell">${esc(x.name)}</span><span class="k">${esc(ver(x))}</span></button>`).join('') || '<div class="mh">No models yet</div>'}
      <button class="menu-i" role="menuitem" data-go="library"><span class="grow">All models…</span><span class="k">L</span></button>`);
  }
  // The model's own actions: what the old header row held.
  function renderModelMenu() {
    const m = app.data.model;
    if (!m) { setHtml(byId('mmenu'), ''); return; }
    const stuck = !m.running && STUCK.includes(m.status);
    const h = app.handlers;
    const rows = [
      `<div class="mh">This model</div>`,
      stuck && h.retry ? `<button class="menu-i" role="menuitem" data-act="retry-build">Try the last build again</button>` : '',
      m.running && h.stop ? `<button class="menu-i" role="menuitem" data-act="stop-build">Stop the build</button>` : '',
      `<button class="menu-i" role="menuitem" data-act="about">Source and licence</button>`,
      h.deleteModel && !m.running ? (app.delAsk
        ? `<div class="confirm" role="alert"><div>Delete <b>${esc(m.name)}</b> and all its versions? This cannot be undone.</div><div class="row"><button class="bt sm danger" data-act="delete-model-ok">Delete</button><button class="bt sm" data-act="delete-model-no">Cancel</button></div></div>`
        : `<button class="menu-i danger" role="menuitem" data-act="delete-model">Delete this model…</button>`) : ''
    ];
    setHtml(byId('mmenu'), rows.join(''));
  }

  // ---- health: the dot replaces the status bar ----------------------------------------------------
  function healthWords() {
    const h = app.data.health || {}, live = app.source === 'Live' || app.source === 'Demo data';
    const bad = ['blender', 'claudein'].filter(k => h[k] && h[k].ok === false);
    const unknown = ['blender', 'claudein'].some(k => !h[k] || h[k].ok == null);
    return { state: !live ? 'or' : bad.length ? 'rd' : unknown ? 'gy' : 'gr', bad, h, live };
  }
  function renderHealthDot() {
    const w = healthWords(), d = byId('hdot'), b = byId('healthBtn');
    if (d) d.className = 'hdot ' + w.state;
    if (b) { const t = w.state === 'gr' ? 'Connection and health: all good' : w.state === 'gy' ? 'Connection and health: not checked yet' : w.state === 'or' ? 'Reconnecting to ModelGen' : 'Something needs fixing'; b.title = t; b.setAttribute('aria-label', t); }
  }
  function renderHealth() {
    const w = healthWords(), h = w.h, money = n => '$' + Number(n || 0).toFixed(2);
    const line = (ok, text) => `<span class="${ok == null ? '' : ok ? 'gd' : 'bd'}">${ok == null ? '' : '● '}${esc(text)}</span>`;
    const sp = h.spend || {};
    const ver = h.version || app.data.version;
    const rows = [
      ['ModelGen', line(w.live, (w.live ? 'Connected' : app.source === 'Waiting for data' ? 'Connecting' : 'Reconnecting') + (ver ? ' · v' + String(ver).replace(/^v/, '') : ''))],
      ['Blender', h.blender ? line(h.blender.ok, h.blender.text || (h.blender.ok ? 'Ready' : 'Not found')) : line(null, app.data.blender || 'Not checked yet')],
      ['ClaudeIn', h.claudein ? line(h.claudein.ok, h.claudein.text || (h.claudein.ok ? 'Answering' : 'Not answering')) : line(null, 'Not checked yet')],
      ['This model', esc(sp.model != null ? money(sp.model) + ' so far' : (app.data.spend || '—'))],
      ['Today', esc(sp.today != null ? money(sp.today) + ' of ' + money(sp.daily_limit) : (app.data.budget || '—'))]
    ];
    const head = w.state === 'gr' ? 'All good' : w.state === 'gy' ? 'Not checked yet' : w.state === 'or' ? 'Reconnecting…' : 'Something needs fixing';
    const reconnect = h.claudein && h.claudein.ok === false && app.handlers.reconnect;
    setHtml(byId('health'), `<h3>${head}</h3><div class="kvg">${rows.map(r => `<span>${r[0]}</span><span>${r[1]}</span>`).join('')}</div>
      <p class="help">The dot turns orange while reconnecting and red when something needs fixing. Problems also land in the Inbox.</p>
      <div class="row" style="margin-top:12px">${reconnect ? '<button class="bt sm p" data-act="reconnect">Reconnect ClaudeIn</button>' : ''}${app.handlers.health ? '<button class="bt sm" data-act="health-check">Check again</button>' : ''}</div>`);
  }
  async function checkHealth(quiet) {
    if (!app.handlers.health) return;
    try { app.data.health = app.probed = await app.handlers.health(); renderHealth(); renderHealthDot(); renderInboxDot(); if (isOn('#inbox')) renderInbox(); }
    catch (e) { if (!quiet) toast('Could not check: ' + e.message); }
  }
  async function reconnect() {
    if (!app.handlers.reconnect) return;
    toast('Reconnecting ClaudeIn…');
    try {
      app.data.health = app.probed = await app.handlers.reconnect();
      const ok = app.data.health && app.data.health.claudein && app.data.health.claudein.ok;
      toast(ok ? 'ClaudeIn is answering again' : 'ClaudeIn still does not answer: ' + ((app.data.health.claudein || {}).text || 'try again later'));
    } catch (e) { toast('Could not reconnect: ' + e.message); }
    renderHealth(); renderHealthDot(); renderInbox(); renderInboxDot();
  }

  // ---- Inbox: what needs you, and the activity grouped by model -----------------------------------
  const modelName = p => { const k = (app.data.models || []).find(x => x.project === p); return k ? k.name : (app.data.model && app.data.model.project === p ? app.data.model.name : p || 'A model'); };
  function needsList() {
    const asks = app.data.asks || [];
    const models = app.data.models || [];
    const fin = app.finished.filter(f => !models.some(x => x.project === f.project && new RegExp('\\bv' + f.version + ' accepted').test(x.meta || '')));
    const u = app.update, update = !!(u && u.installed && u.available);
    const w = healthWords();
    return { asks, fin, update, bad: w.live ? w.bad : [], count: asks.length + fin.length + (update ? 1 : 0) + (w.live ? w.bad.length : 0) };
  }
  function renderInboxDot() {
    const n = needsList().count, d = byId('inboxDot');
    if (d) { d.hidden = !n; d.textContent = n; }
    const m = app.data.model, b = byId('bubbleDot');   // the bubble counts the open model's questions; the Inbox counts all
    const asks = (app.data.asks || []).filter(q => (m && !app.draft ? q.project === m.project : !q.project)).length;
    if (b) { b.hidden = !asks; b.textContent = asks; }
  }
  const castOf = role => (MG.roleCast && MG.roleCast[String(role || 'director').split('-')[0]]) || 'hange';
  function renderInbox() {
    const tabs = byId('itabs');
    if (!tabs) return;
    const n = needsList();
    setHtml(tabs, `<button class="${app.inboxTab === 'needs' ? 'on' : ''}" role="tab" data-act="inbox-tab" data-tab="needs">Needs you · ${n.count}</button><button class="${app.inboxTab === 'act' ? 'on' : ''}" role="tab" data-act="inbox-tab" data-tab="act">Activity</button>`);
    const filter = byId('ifilter');
    if (filter) filter.hidden = app.inboxTab !== 'act';
    if (app.inboxTab === 'act') { renderInboxActivity(); return; }
    const ago = t => {   // 5 min, 3 h, then the date
      const s = (Date.now() - Date.parse(t)) / 1000;
      if (!t || isNaN(s)) return '';
      return s < 3600 ? Math.max(1, Math.round(s / 60)) + ' min' : s < 86400 ? Math.round(s / 3600) + ' h' : esc(new Date(t).toLocaleDateString([], { month: 'short', day: 'numeric' }));
    };
    const ask = q => `<div class="it"><div class="av">${MG.portrait(castOf(q.agent), 40)}</div><div class="tt"><b>${esc(MG.cast[castOf(q.agent)] ? MG.cast[castOf(q.agent)].name : 'Hange')} asks about ${esc(modelName(q.project))}</b><span dir="auto">${esc(q.text)}</span>
      <div class="acts">${(q.options || []).slice(0, 4).map(o => `<button class="bt sm${/^accept\b/i.test(o) ? ' p' : ''}" data-act="inbox-answer" data-project="${esc(q.project || '')}" data-qid="${esc(q.qid)}" data-agent="${esc(q.agent || '')}" data-choice="${esc(o)}">${esc(o)}</button>`).join('')}<button class="bt sm" data-act="inbox-chat" data-project="${esc(q.project || '')}">Open the chat</button></div></div><span class="tm">${ago(q.created)}</span></div>`;
    const fin = f => `<div class="it"><div class="av ok">${MG.icon('check')}</div><div class="tt"><b>${esc(modelName(f.project))} v${esc(f.version)} is ready</b><span>Scored ${esc(f.score)}${f.passed ? ' and passed' : ''}</span>
      <div class="acts">${app.handlers.accept ? `<button class="bt p sm" data-act="inbox-accept" data-project="${esc(f.project)}" data-n="${esc(f.version)}">Accept v${esc(f.version)}</button>` : ''}<button class="bt sm" data-act="open-version" data-project="${esc(f.project)}" data-v="v${esc(f.version)}" data-mode="review">Open the review</button></div></div><span class="tm">${esc(MG.clock(f.at))}</span></div>`;
    const u = app.update;
    const upd = n.update ? `<div class="it"><div class="av">${MG.icon('download')}</div><div class="tt"><b>ModelGen ${esc(u.latest)} is ready</b><span>Updating keeps your models, parts library and settings.</span><div class="acts"><button class="bt p sm" data-act="update-now">Update now</button></div></div></div>` : '';
    const h = healthWords().h;
    const bad = n.bad.map(k => `<div class="it"><div class="av bad">!</div><div class="tt"><b>${k === 'claudein' ? 'ClaudeIn does not answer' : 'Blender is not ready'}</b><span dir="auto">${esc((h[k] && h[k].text) || (k === 'claudein' ? 'Builds wait until it is back.' : 'Builds need Blender.'))}</span>${k === 'claudein' && app.handlers.reconnect ? '<div class="acts"><button class="bt sm" data-act="reconnect">Reconnect</button></div>' : k === 'blender' ? '<div class="acts"><button class="bt sm" data-act="settings" data-sec="Blender">Open Blender settings</button></div>' : ''}</div></div>`).join('');
    setHtml(byId('ilist'), (n.asks.map(ask).join('') + n.fin.map(fin).join('') + upd + bad) || '<div class="empty">Nothing needs you right now.</div>');
  }
  async function renderInboxActivity() {
    const list = byId('ilist'), sel = byId('f-agent');
    if (!list) return;
    const who = sel ? sel.value : '';
    let rows;
    if (app.handlers.loadActivity) {
      if (!list._act) setHtml(list, '<div class="empty">Loading…</div>');
      try { rows = await app.handlers.loadActivity(who); } catch (e) { setHtml(list, `<div class="empty">Could not load the activity: ${esc(e.message)}</div>`); return; }
      if (app.inboxTab !== 'act' || (sel && sel.value !== who)) return;
    } else rows = allEvents().concat(app.data.activity || []).filter(e => !who || e.cast === who);
    const groups = [];
    rows.slice(0, 150).forEach(r => {
      const key = r.project || '';
      let g = groups.find(x => x.key === key);
      if (!g) groups.push(g = { key, rows: [] });
      g.rows.push(r);
    });
    list._act = true;
    setHtml(list, groups.map(g => `<div class="ig">${esc(g.key ? modelName(g.key) : 'The studio')}</div>${g.rows.map(r => `<div class="it sm">${r.cast ? MG.portrait(r.cast, 26) : '<span class="pt-blank"></span>'}<div class="tt"><b dir="auto" class="${r.ok === false ? 'bd' : ''}">${esc(r.text || '')}</b>${r.tool ? `<span class="tool">${esc(r.tool)}</span>` : ''}</div><span class="tm">${esc(MG.clock(r.at))}</span></div>`).join('')}`).join('') || '<div class="empty">Nothing yet.</div>');
  }
  function openInbox(tab) {
    if (tab) app.inboxTab = tab;
    renderInbox();
    openLayer('inbox');
  }
  app.openInbox = openInbox;
  async function answerAsk(b) {
    const d = { project: b.dataset.project || null, qid: b.dataset.qid, choice: b.dataset.choice, agent: b.dataset.agent || null };
    if (!app.handlers.answer) { toast('Answering needs the engine running'); return; }
    app.data.asks = (app.data.asks || []).filter(q => q.qid !== d.qid);
    renderInbox(); renderInboxDot();
    await app.handlers.answer(d);
  }

  // ---- Settings: a drawer with sections ------------------------------------------------------------
  const SECTIONS = ['General', 'Budget', 'Blender', 'Exports', 'Updates', 'ModelGen'];
  function secDot(k) {
    const s = app.data.settings || {}, h = (app.data.health || {}), u = app.update;
    if (k === 'Blender') return s.blender_found == null ? '' : s.blender_found ? 'gr' : 'rd';
    if (k === 'Updates') return !u ? '' : u.error ? 'rd' : u.available ? 'or' : 'gr';
    if (k === 'ModelGen') return h.claudein ? (h.claudein.ok ? 'gr' : 'rd') : '';
    return '';
  }
  const tog = (key, onv, label) => `<button class="tog${onv ? '' : ' off'}" role="switch" aria-checked="${!!onv}" aria-label="${esc(label)}" data-act="set-toggle" data-key="${key}"></button>`;
  function renderSettings() {
    const nav = byId('setnav'), body = byId('setb');
    if (!nav || !body) return;
    const s = app.data.settings || {}, editable = !!app.handlers.saveSettings, dis = editable ? '' : ' disabled';
    setHtml(nav, SECTIONS.map(k => `<button class="${k === app.setSec ? 'on' : ''}" data-act="set-sec" data-sec="${k}">${k}${secDot(k) ? `<i class="sd ${secDot(k)}"></i>` : ''}</button>`).join(''));
    const theme = document.documentElement.dataset.theme || 'dark';
    const perm = 'Notification' in window ? Notification.permission : 'unsupported';
    const permWords = { granted: 'Allowed in this browser', denied: 'Blocked in the browser settings', default: 'The browser asks on your next click', unsupported: 'Not available in this browser' }[perm];
    const money = v => (v != null ? Number(v).toFixed(2) : '');
    const u = app.update, busy = !!(u && (u.state === 'downloading' || u.state === 'installing'));
    let upd = 'Not checked yet';
    if (u) {
      upd = busy ? `${u.state === 'downloading' ? 'Downloading' : 'Installing'} ${u.latest}…` : u.error ? u.error : u.available ? `Version ${u.latest} is ready` : u.checked_at ? 'Up to date' : '';
      if (!u.installed) upd += (upd ? ' · ' : '') + 'running from the source folder, so it is not updated automatically';
    }
    const h = app.data.health || {};
    const dot = (cls, text) => `<span class="${cls === 'gr' ? 'gd' : cls === 'rd' ? 'bd' : cls === 'or' ? 'od' : 'mu'}">${cls ? '● ' : ''}${esc(text)}</span>`;
    const S = {
      General: `<h4>General</h4>
        <div class="fl"><span>Theme</span><div class="seg"><button class="${theme === 'dark' ? 'on' : ''}" data-act="set-theme" data-theme="dark">Dark</button><button class="${theme === 'light' ? 'on' : ''}" data-act="set-theme" data-theme="light">Light</button></div></div>
        <div class="fl"><span>Open on the last model<small>Off: ModelGen opens on the Library</small></span>${tog('open_last', s.open_last !== false, 'Open on the last model')}</div>
        <div class="fl"><span>Windows notification when a version is ready or a question waits<small>${esc(permWords)}. Only while this page is open and you are in another window.</small></span>${tog('notifications', s.notifications !== false, 'Windows notifications')}</div>`,
      Budget: `<h4>Budget</h4>
        <div class="fl"><span>Daily limit ($)</span><input type="number" id="set-daily" min="0" step="0.5" value="${money(s.daily_usd)}" aria-label="Daily limit in dollars"${dis}></div>
        <div class="fl"><span>Per model ($)</span><input type="number" id="set-model" min="0" step="0.5" value="${money(s.per_model_usd)}" aria-label="Per model limit in dollars"${dis}></div>
        <p class="help">Hange asks before a run goes over either limit. A model's own budget, set when you start it, replaces the per-model limit for that model.</p>`,
      Blender: `<h4>Blender</h4>
        <div class="fl"><span>Status</span>${s.blender_found == null ? dot('', 'Not checked yet') : s.blender_found ? dot('gr', `Blender ${s.blender_version || ''} found`) : dot('rd', 'Not found')}</div>
        <div class="fl"><span>Path</span><input type="text" id="set-blender-path" value="${esc(s.blender_path || '')}" placeholder="${esc(s.blender_in_use ? 'Found automatically: ' + s.blender_in_use : 'Found automatically')}" aria-label="Blender path"${dis}></div>
        <p class="help">${s.blender_found === false && s.install ? `Install it with <code>${esc(s.install)}</code>. ` : ''}Leave the path empty to use the newest Blender installed.</p>`,
      Exports: `<h4>Exports</h4>
        <div class="fl"><span>Send-to folder</span><input type="text" id="set-export-folder" value="${esc(s.export_folder || '')}" placeholder="C:\\Game\\Assets" aria-label="Send-to folder"${dis}></div>
        <p class="help">"Send to folder" in a model's Export copies the export here.</p>`,
      Updates: `<h4>Updates</h4>
        <div class="fl"><span>Version ${esc((u && u.version) || app.data.version || '')}</span>${dot(secDot('Updates'), upd)}</div>
        <div class="fl"><span>Check for updates</span>${tog('auto_update', !u || u.enabled !== false, 'Check for updates')}</div>
        <div class="row" style="margin-top:12px"><button class="bt sm" data-act="update-check">Check now</button>${u && u.installed && u.available && !busy ? '<button class="bt sm p" data-act="update-now">Update now</button>' : ''}</div>
        <p class="help">ModelGen asks GitHub for its newest release when it starts and every few hours. Only the version number is read. Updating keeps your models, parts library and settings.</p>`,
      ModelGen: `<h4>ModelGen</h4>
        <div class="fl"><span>ClaudeIn</span>${h.claudein ? dot(h.claudein.ok ? 'gr' : 'rd', h.claudein.text || (h.claudein.ok ? 'Connected' : 'Not answering')) : dot('', 'Not checked yet')}</div>
        <div class="row" style="margin-top:12px">${h.claudein && !h.claudein.ok && app.handlers.reconnect ? '<button class="bt sm p" data-act="reconnect">Reconnect</button>' : ''}<button class="bt sm" data-act="restart">Restart ModelGen</button></div>
        <p class="help">Starts ModelGen fresh; this page reconnects by itself. ModelGen also stops by itself a little after you close its page, once no build is running.</p>`
    };
    setHtml(body, S[app.setSec] || S.General);
  }
  function openSettings(sec) {
    if (sec && SECTIONS.includes(sec)) app.setSec = sec;
    renderSettings();
    openLayer('settings');
  }

  // ---- Library: Models, Parts and Shots ---------------------------------------------------------
  const KIND_HIDE = k => !k || /:/.test(k);    // internal kinds such as remix:car stay out of the menu
  const SORTS = { newest: 'Newest', oldest: 'Oldest', name: 'Name' };
  function libDot(m) {
    if (m.status === 'working') return 'pu';
    if (m.status === 'failed') return 'rd';
    return /accepted/.test(m.meta || '') ? 'gr' : 'or';
  }
  function renderLibrary() {
    const L = app.lib, models = app.data.models || [], parts = app.data.parts || [];
    const shotsN = app.shotsAll ? app.shotsAll.reduce((n, md) => n + md.versions.reduce((k, v) => k + (v.pictures || []).length, 0), 0) : null;
    setHtml(byId('ltabs'), [['models', 'Models', models.length], ['parts', 'Parts', parts.length], ['shots', 'Shots', shotsN]]
      .map(([k, l, n]) => `<button class="${L.tab === k ? 'on' : ''}" role="tab" aria-selected="${L.tab === k}" data-act="lib-tab" data-tab="${k}">${l}${n != null ? `<span>${Number(n).toLocaleString()}</span>` : ''}</button>`).join(''));
    const q = byId('lib-q');
    if (q) { q.placeholder = 'Search ' + L.tab; if (document.activeElement !== q) q.value = L.q; }
    const kinds = ['All', ...new Set(models.map(m => m.kind).filter(k => !KIND_HIDE(k)))];
    if (!kinds.includes(L.kind)) L.kind = 'All';
    const kb = byId('lib-kind'), sb = byId('lib-sort');
    if (kb) { kb.hidden = L.tab !== 'models'; setHtml(kb, `${esc(L.kind === 'All' ? 'All kinds' : MG.cap(L.kind))}${MG.icon('chevron-down', 'sm')}`); }
    if (sb) { sb.hidden = L.tab === 'shots'; setHtml(sb, `${SORTS[L.sort]}${MG.icon('chevron-down', 'sm')}`); }
    setHtml(byId('kindmenu'), kinds.map(k => `<button class="menu-i${L.kind === k ? ' on' : ''}" role="menuitem" data-act="lib-kind-pick" data-kind="${esc(k)}">${esc(k === 'All' ? 'All kinds' : MG.cap(k))}</button>`).join(''));
    setHtml(byId('sortmenu'), Object.entries(SORTS).map(([k, l]) => `<button class="menu-i${L.sort === k ? ' on' : ''}" role="menuitem" data-act="lib-sort-pick" data-sort="${k}">${l}</button>`).join(''));
    const body = byId('lib-body');
    if (!body) return;
    const qq = L.q.trim().toLowerCase();
    const sort = (list, name, at) => list.slice().sort((a, b) => L.sort === 'name' ? String(name(a)).localeCompare(name(b)) : (L.sort === 'oldest' ? 1 : -1) * String(at(a) || '').localeCompare(String(at(b) || '')));
    if (L.tab === 'models') {
      const list = sort(models.filter(m => (L.kind === 'All' || m.kind === L.kind) && (!qq || m.name.toLowerCase().includes(qq))), m => m.name, m => m.created);
      let last = null;
      try { last = JSON.parse(localStorage.getItem('mg-last-project') || 'null'); } catch (e) { /* storage blocked */ }
      const cm = models.find(m => m.project === last) || (app.data.model && models.find(m => m.project === app.data.model.project));
      const cont = cm && !qq ? `<div class="contin">${cm.thumb ? `<img src="${esc(cm.thumb)}" alt="">` : `<span class="noimg">${MG.icon('box')}</span>`}<div class="grow"><div class="cl1">Continue where you left off</div><b>${esc(cm.name)}</b><div class="mu">${esc(cm.meta || '')}</div></div><button class="bt p" data-act="open-model" data-project="${esc(cm.project)}">Open</button></div>` : '';
      setHtml(body, cont + (list.length ? `<div class="mg">${list.map(m => `<button class="mc" data-act="open-model" data-project="${esc(m.project || '')}">${m.thumb ? `<img src="${esc(m.thumb)}" alt="" loading="lazy">` : `<span class="noimg">${MG.icon('box')}</span>`}<span class="mt"><b class="ell">${esc(m.name)}</b><span><i class="sd ${libDot(m)}"></i><span class="ell">${esc([m.kind && !KIND_HIDE(m.kind) ? MG.cap(m.kind) : '', m.meta].filter(Boolean).join(' · '))}</span></span></span></button>`).join('')}</div>`
        : `<div class="empty">${models.length ? 'No model matches.' : 'No models yet. Press New and describe one to Hange.'}</div>`));
    } else if (L.tab === 'parts') {
      const list = sort(parts.filter(p => !qq || (p.name + ' ' + (p.description || '')).toLowerCase().includes(qq)), p => p.name, p => p.saved_at);
      setHtml(body, list.length ? `<div class="mg">${list.map(p => `<div class="mc" title="${esc(p.description || '')}">${p.thumb ? `<img src="${esc(p.thumb)}" alt="" loading="lazy">` : `<span class="noimg">${MG.icon('parts')}</span>`}<span class="mt"><b class="ell">${esc(p.name)}</b><span class="ell">${p.kind === 'material' ? 'Material · ' : ''}From ${esc(p.from)} · used ${p.uses || 0}×</span><span class="ell">Saved by Historia · ${esc(p.saved)}</span></span></div>`).join('')}</div>`
        : `<div class="empty">${parts.length ? 'No part matches.' : 'Historia saves reusable parts here.'}</div>`);
    } else renderLibShots(body, qq);
  }
  async function renderLibShots(body, qq) {
    if (!app.shotsAll && app.handlers.loadShots) {
      setHtml(body, '<div class="empty">Loading…</div>');
      try { app.shotsAll = await app.handlers.loadShots(); } catch (e) { setHtml(body, `<div class="empty">Could not load the shots: ${esc(e.message)}</div>`); return; }
      if (app.lib.tab !== 'shots') return;
      renderLibrary();
      return;
    }
    const models = (app.shotsAll || (app.data.model ? [{ project: app.data.model.project, name: app.data.model.name, versions: app.data.model.versions }] : []))
      .filter(md => !qq || md.name.toLowerCase().includes(qq));
    const all = [];
    models.forEach(md => all.push(...shotsOf(md, md.versions || [])));
    app.shotList = all;
    let html = '';
    models.forEach(md => {
      const mine = all.map((s, i) => [s, i]).filter(([s]) => s.project === md.project);
      if (mine.length) html += `<div class="sg-h"><b>${esc(md.name)}</b><span class="mu">${mine.length}</span><span class="grow"></span><button class="lnk" data-act="open-model" data-project="${esc(md.project)}">Open model</button></div><div class="thumbs">${mine.map(([s, i]) => shotFig(s, i, s.version + ' · ' + s.name)).join('')}</div>`;
    });
    setHtml(body, html || '<div class="empty">No pictures yet. Annie\'s renders of every version show here.</div>');
  }
  const shotFig = (s, i, label) => `<figure><button data-act="shot-open" data-i="${i}" title="${esc(s.model + ' · ' + s.version + ' · ' + s.name)}">${s.pair ? `<span class="pair">${s.pair.map(u => `<img src="${esc(u)}" alt="" loading="lazy">`).join('')}</span>` : `<img src="${esc(s.url)}" alt="" loading="lazy">`}</button><figcaption class="ell">${esc(label || s.name)}</figcaption></figure>`;

  // ---- toasts: one line at the bottom, with an action such as Undo ------------------------------
  function toast(text, action, onAction, agent, ms) {
    const box = byId('toasts');
    if (!box) { console.log('toast:', text); return null; }
    const t = document.createElement('div');
    t.className = 'toast';
    t.innerHTML = `${agent ? MG.portrait(agent, 24) : ''}<span dir="auto">${esc(text)}</span>${action ? `<button class="bt sm">${esc(action)}</button>` : ''}`;
    const gone = () => { t.classList.remove('on'); setTimeout(() => t.remove(), 250); };
    if (action) t.querySelector('button').onclick = () => { gone(); if (onAction) onAction(); };
    box.appendChild(t);
    while (box.children.length > 3) box.firstChild.remove();
    requestAnimationFrame(() => t.classList.add('on'));
    t._timer = setTimeout(gone, ms || (action ? 7000 : 5200));
    return t;
  }
  app.toast = toast;

  // ---- the Studio's stage: empty, a draft, or a model -----------------------------------------
  function renderStage() {
    const vp = byId('vp'), m = app.data.model;
    if (!vp) return;
    const empty = app.draft || !m;
    vp.classList.toggle('empty', empty);
    toggleOn('#stageEmpty', empty);
    const rail = byId('rail');
    if (rail) rail.hidden = empty || !railPics().length;
    setText('#seT', app.draft ? 'Your new model will appear here' : 'No model is open');
    setText('#seS', app.draft ? 'Describe it to Hange on the right. It asks at most two questions.' : 'Press New and describe one to Hange, or open one from the Library.');
    const hint = byId('hint');
    if (hint) hint.hidden = empty || !has3d() || !!loadPref('hint-off', false) || !!app.cmp;
  }

  // ---- the picture rail and the picture grid ------------------------------------------------------
  // The rail shows six pictures of the selected version; "+N" opens all of them in a grid, with
  // filters and the picture actions (copy, download, attach to the chat).
  function railPics() {
    const sel = app.data.model && !app.draft && selectedVersion();
    return (sel && sel.pictures) || [];
  }
  function renderRail() {
    const el = byId('rail');
    if (!el) return;
    const pics = railPics(), sel = selectedVersion(), m = app.data.model;
    const all = m && sel ? shotsOf(m, visibleVersions(m)).filter(s => s.version === sel.id) : [];
    setHtml(el, pics.length ? `<div class="rh">${esc(sel.id)} shots</div><div class="rlist" id="rlist">${pics.map((p, i) => `<button class="rpic${spShot() && spShot().url === p.url ? ' on' : ''}" data-act="rail-pic" data-i="${i}" title="${esc(p.name)}"><img src="${esc(p.url)}" alt="${esc(p.name)}" loading="lazy"></button>`).join('')}</div>
      <button class="more" id="rail-more" data-act="grid" data-total="${all.length}" title="Every picture of ${esc(sel.id)}">All</button>` : '');
    renderStage();
    requestAnimationFrame(countRail);
  }
  // The rail shows the pictures that fit whole (the rest wrap out of sight); "+N" counts the others.
  function countRail() {
    const list = byId('rlist'), more = byId('rail-more');
    if (!list || !more) return;
    const shown = [...(list.children || [])].filter(c => c.offsetHeight > 1 && c.offsetTop + c.offsetHeight <= list.clientHeight + 1).length;
    const rest = (+more.dataset.total || 0) - shown;
    more.textContent = rest > 0 ? '+' + rest : 'All';
  }
  const GRID_KINDS = { all: 'All', render: 'Turntable', close: 'Close-ups', compare: 'Before / after' };
  function openGrid(version) {
    app.grid.version = version || (selectedVersion() || {}).id || null;
    renderGrid();
    openLayer('lb');
  }
  function renderGrid() {
    const m = app.data.model, lb = byId('lb');
    if (!lb || !m) return;
    const v = app.grid.version, f = app.grid.filter;
    const all = shotsOf(m, visibleVersions(m)).filter(s => s.version === v);
    app.shotList = all;
    const list = all.map((s, i) => [s, i]).filter(([s]) => f === 'all' || s.kind === f);
    setHtml(lb, `<div class="dh"><b>Shots of ${esc(v || '')} · ${all.length}</b><div class="seg">${Object.entries(GRID_KINDS).map(([k, l]) => `<button class="${f === k ? 'on' : ''}" data-act="grid-filter" data-kind="${k}">${l}</button>`).join('')}</div><button class="ib" data-act="close-layer" aria-label="Close">${MG.icon('x')}</button></div>
      <div class="thumbs">${list.map(([s, i]) => shotFig(s, i, s.name)).join('') || `<div class="empty">${all.length ? 'No pictures of this kind.' : 'No pictures yet. Annie\'s renders show here once a version is reviewed.'}</div>`}</div>`);
  }

  // ---- resizable panels: the picture rail, the right panel and the chat -----------------------------
  // A drag sets one width per screen frame and rebuilds nothing: what is inside each panel follows by
  // its own CSS. Widths are kept in this browser; double-click a handle for the default width.
  const PANELS = {
    rail: { v: '--rail-w', def: () => 92, min: 72, max: () => Math.min(260, studioW() - panelW('side') - 420) },
    side: { v: '--side-w', def: () => ((window.innerWidth || 1440) < 1400 ? 380 : 420), min: 320, max: () => studioW() - panelW('rail') - chatRoom() - 420 },
    chat: { v: '--chat-w', def: () => 380, min: 320, max: () => Math.min(760, studioW() - panelW('rail') - (app.sideOpen ? panelW('side') : 0) - 360) },
  };
  const chatRoom = () => (chatOpen() ? panelW('chat') : 0);
  function studioW() { const s = byId('v-studio'); return (s && s.clientWidth) || window.innerWidth || 1440; }
  // app.widths: the widths you chose (kept); app.shown: what the window lets each panel have now
  function wantW(k) { const w = (app.widths || {})[k]; return w != null ? w : PANELS[k].def(); }
  function panelW(k) { const w = (app.shown || {})[k]; return w != null ? w : wantW(k); }
  function clampW(k, w) { const p = PANELS[k]; return Math.round(Math.max(p.min, Math.min(Math.max(p.min, p.max()), w))); }
  function showW(k, w) {
    const v = clampW(k, w), s = byId('v-studio');
    app.shown = Object.assign({}, app.shown, { [k]: v });
    if (s && s.style && s.style.setProperty) s.style.setProperty(PANELS[k].v, v + 'px');
    const h = document.querySelector(`.rz[data-rz="${k}"]`);
    if (h && h.setAttribute) h.setAttribute('aria-valuenow', String(v));
    return v;
  }
  // you set a width: it is shown (within the limits) and kept as your choice
  function setW(k, w) { const v = showW(k, w); app.widths = Object.assign({}, app.widths, { [k]: v }); return v; }
  // the window changed: every panel goes back toward your width as far as the window allows
  function applyWidths() { ['side', 'rail', 'chat'].forEach(k => showW(k, wantW(k))); }
  // after a resize ends: the rail recounts, the studio floor fits once more, the width is kept
  function resized() {
    savePref('widths', app.widths);
    countRail();
    if (app.studio && app.studio.fitted) app.studio.fit();
  }
  // the chat's widen button: your width, or the widest it can be
  app.toggleChatWide = () => {
    const max = clampW('chat', 9999);
    if (panelW('chat') < max) { app.chatNarrow = panelW('chat'); setW('chat', max); }
    else setW('chat', app.chatNarrow && app.chatNarrow < max ? app.chatNarrow : PANELS.chat.def());
    resized();
    return panelW('chat') >= max;
  };
  function bindResize() {
    const studio = byId('v-studio');
    app.widths = loadPref('widths', {}) || {};
    applyWidths();
    if (!studio || !studio.addEventListener) return;
    let drag = null, raf = 0;
    const frame = () => { raf = 0; if (drag) setW(drag.k, drag.want); };
    studio.addEventListener('pointerdown', ev => {
      const h = ev.target.closest && ev.target.closest('.rz');
      if (!h || ev.button) return;
      const k = h.dataset.rz;
      drag = { k, h, dir: k === 'rail' ? 1 : -1, x: ev.clientX, w: panelW(k), want: panelW(k) };
      if (h.setPointerCapture) h.setPointerCapture(ev.pointerId);
      document.body.classList.add('resizing');
      h.classList.add('on');
      ev.preventDefault();
    });
    studio.addEventListener('pointermove', ev => {
      if (!drag) return;
      drag.want = drag.w + (ev.clientX - drag.x) * drag.dir;
      if (!raf) raf = requestAnimationFrame(frame);
    });
    const end = () => {
      if (!drag) return;
      if (raf) { cancelAnimationFrame(raf); raf = 0; }
      setW(drag.k, drag.want);
      document.body.classList.remove('resizing');
      drag.h.classList.remove('on');
      drag = null;
      resized();
    };
    studio.addEventListener('pointerup', end);
    studio.addEventListener('pointercancel', end);
    studio.addEventListener('lostpointercapture', end);
    // double-click: back to the default width, the one animated step
    studio.addEventListener('dblclick', ev => {
      const h = ev.target.closest && ev.target.closest('.rz');
      if (!h) return;
      studio.classList.add('rz-anim');
      setW(h.dataset.rz, PANELS[h.dataset.rz].def());
      setTimeout(() => { studio.classList.remove('rz-anim'); resized(); }, 200);
    });
    // a handle with keyboard focus: the arrows move it 16px
    studio.addEventListener('keydown', ev => {
      const h = ev.target.closest && ev.target.closest('.rz');
      if (!h || (ev.key !== 'ArrowLeft' && ev.key !== 'ArrowRight')) return;
      ev.preventDefault(); ev.stopPropagation();
      const k = h.dataset.rz, d = (ev.key === 'ArrowRight' ? 16 : -16) * (k === 'rail' ? 1 : -1);
      setW(k, panelW(k) + d);
      resized();
    });
    // a smaller window: the panels shrink to fit, once per frame
    let wraf = 0;
    if (window.addEventListener) window.addEventListener('resize', () => {
      if (!wraf) wraf = requestAnimationFrame(() => { wraf = 0; applyWidths(); countRail(); });
    });
  }

  // ---- the shot popup: one picture over the model, with zoom, stepping and the picture actions ----
  // list: the pictures to step through ({url, name, version} or a before/after {pair}); i: the first.
  function openShotPop(list, i) {
    const items = (list || []).filter(x => x && (x.url || x.pair));
    const el = byId('shotpop');
    if (!items.length || !el) return;
    app.sp = { list: items, i: Math.max(0, Math.min(+i || 0, items.length - 1)), z: 1, x: 0, y: 0 };
    el.classList.add('on');
    renderShotPop(); renderRail();
  }
  function closeShotPop() {
    if (!app.sp) return;
    app.sp = null;
    const el = byId('shotpop');
    if (el) { el.classList.remove('on'); el.innerHTML = ''; }
    renderRail();
  }
  function spShot() { return app.sp ? app.sp.list[app.sp.i] : null; }
  function stepShot(d) {
    if (!app.sp || app.sp.list.length < 2) return;
    const n = app.sp.list.length;
    Object.assign(app.sp, { i: (app.sp.i + d + n) % n, z: 1, x: 0, y: 0 });
    renderShotPop(); renderRail();
  }
  function renderShotPop() {
    const el = byId('shotpop'), s = spShot();
    if (!el || !s) return;
    const n = app.sp.list.length;
    const t = (a, icon, label) => `<button class="ib" data-act="${a}" title="${label}" aria-label="${label}">${MG.icon(icon)}</button>`;
    const link = (href, icon, label, extra) => `<a class="ib" href="${esc(href)}" title="${label}" aria-label="${label}"${extra}>${MG.icon(icon)}</a>`;
    el.innerHTML = `<div class="sp-card" role="dialog" aria-modal="true" aria-label="${esc(s.name || 'Picture')}">
      <div class="sp-bar">
        <div class="sp-cap"><b class="ell" dir="auto">${esc(s.name || 'Picture')}</b><span>${esc(s.version || '')}${n > 1 ? ` · ${app.sp.i + 1} of ${n}` : ''}</span></div>
        <div class="sp-tools">
          ${t('sp-out', 'minus', 'Zoom out (−)')}<button class="bt sm sp-pct" data-act="sp-fit" id="sp-pct" title="Fit to window (0)">Fit</button>${t('sp-in', 'plus', 'Zoom in (+)')}
          <button class="bt sm" data-act="sp-one" title="Actual size (1)">100%</button>
          ${s.pair ? '' : `<span class="sep"></span>${t('sp-copy', 'copy', 'Copy picture')}${link(s.url, 'download', 'Download', ' download')}${window.MGChat ? t('sp-attach', 'paperclip', 'Attach to chat') : ''}${link(s.url, 'expand', 'Open full size in a new tab', ' target="_blank" rel="noopener"')}`}
          <span class="sep"></span>${t('sp-close', 'x', 'Close (Esc)')}
        </div>
      </div>
      <div class="sp-stage" id="sp-stage">
        <div class="sp-pic${s.pair ? ' pair' : ''}" id="sp-pic">${(s.pair || [s.url]).map(u => `<img src="${esc(u)}" alt="" draggable="false">`).join('')}</div>
        ${n > 1 ? `<button class="sp-nav l" data-act="sp-prev" title="Previous shot (←)" aria-label="Previous shot">${MG.icon('chevron-right')}</button><button class="sp-nav r" data-act="sp-next" title="Next shot (→)" aria-label="Next shot">${MG.icon('chevron-right')}</button>` : ''}
      </div>
    </div>`;
    const img = el.querySelector('#sp-pic img');
    if (img && img.addEventListener) img.addEventListener('load', spApply);
    spApply();
  }
  // how large the fitted picture is against its own pixels (1: shown at full size)
  function spFit() {
    const img = document.querySelector('#sp-pic img');
    return img && img.naturalWidth && img.clientWidth ? img.clientWidth / img.naturalWidth : 1;
  }
  function spMax() { return Math.max(8, 2 / spFit()); }
  function spApply() {
    const sp = app.sp, pic = byId('sp-pic'), stage = byId('sp-stage'), pct = byId('sp-pct');
    if (!sp || !pic) return;
    if (sp.z <= 1) { sp.z = 1; sp.x = 0; sp.y = 0; }
    pic.style.transform = `translate(${sp.x}px, ${sp.y}px) scale(${sp.z})`;
    if (stage && stage.classList) stage.classList.toggle('zoomed', sp.z > 1);
    if (pct) pct.textContent = sp.z === 1 ? 'Fit' : Math.round(sp.z * spFit() * 100) + '%';
  }
  // zoom to z around a point given from the stage's centre (cx, cy)
  function spZoomTo(z, cx, cy) {
    const sp = app.sp;
    if (!sp) return;
    const nz = Math.max(1, Math.min(spMax(), z)), k = nz / sp.z;
    sp.x = (cx || 0) - ((cx || 0) - sp.x) * k;
    sp.y = (cy || 0) - ((cy || 0) - sp.y) * k;
    sp.z = nz;
    spApply();
  }
  function spCentre(ev) {
    const st = byId('sp-stage'), r = st && st.getBoundingClientRect ? st.getBoundingClientRect() : null;
    return r ? [ev.clientX - r.left - r.width / 2, ev.clientY - r.top - r.height / 2] : [0, 0];
  }
  async function spAct(a) {
    const s = spShot(), sp = app.sp;
    if (!s) return;
    if (a === 'sp-close') closeShotPop();
    else if (a === 'sp-prev') stepShot(-1);
    else if (a === 'sp-next') stepShot(1);
    else if (a === 'sp-in') spZoomTo(sp.z * 1.4, 0, 0);
    else if (a === 'sp-out') spZoomTo(sp.z / 1.4, 0, 0);
    else if (a === 'sp-fit') spZoomTo(1, 0, 0);
    else if (a === 'sp-one') spZoomTo(1 / spFit(), 0, 0);
    else if (a === 'sp-copy') {
      try {
        const blob = await (await fetch(s.url)).blob();
        await navigator.clipboard.write([new ClipboardItem({ [blob.type]: blob })]);
        toast('Copied the picture');
      } catch (e) { toast('Could not copy: ' + e.message); }
    } else if (a === 'sp-attach') {
      closeShotPop();
      chatCall('open');
      try {
        const blob = await (await fetch(s.url)).blob();
        chatCall('attach', [new File([blob], fileOf(s.url) || 'render.png', { type: blob.type || 'image/png' })]);
      } catch (e) { toast('Could not attach: ' + e.message); }
    }
  }
  // wheel zoom around the cursor, drag to move a zoomed picture, double-click to zoom in and back
  function bindShotPop() {
    const el = byId('shotpop');
    if (!el || !el.addEventListener) return;
    el.addEventListener('wheel', ev => {
      if (!app.sp || !ev.target.closest('#sp-stage')) return;
      ev.preventDefault();
      const [cx, cy] = spCentre(ev);
      spZoomTo(app.sp.z * (ev.deltaY < 0 ? 1.2 : 1 / 1.2), cx, cy);
    }, { passive: false });
    el.addEventListener('dblclick', ev => {
      if (!app.sp || !ev.target.closest('#sp-pic')) return;
      const [cx, cy] = spCentre(ev);
      spZoomTo(app.sp.z > 1 ? 1 : 2.5, cx, cy);
    });
    let drag = null;
    el.addEventListener('pointerdown', ev => {
      if (!app.sp || app.sp.z <= 1 || !ev.target.closest('#sp-stage') || ev.target.closest('button')) return;
      drag = { x: ev.clientX - app.sp.x, y: ev.clientY - app.sp.y };
      const stage = byId('sp-stage');   // captured on the stage: the click a drag ends with is not a click outside
      if (stage && stage.setPointerCapture) stage.setPointerCapture(ev.pointerId);
      ev.preventDefault();
    });
    el.addEventListener('pointermove', ev => { if (drag && app.sp) { app.sp.x = ev.clientX - drag.x; app.sp.y = ev.clientY - drag.y; spApply(); } });
    const end = () => { if (drag) app.spDragEnd = Date.now(); drag = null; };
    el.addEventListener('pointerup', end);
    el.addEventListener('pointercancel', end);
  }
  // the pictures of the selected version, for a close-up opened from the review
  function openPicture(url, name) {
    const pics = railPics(), i = pics.findIndex(p => p.url === url), sel = selectedVersion();
    const list = pics.map(p => ({ ...p, version: sel ? sel.id : '' }));
    if (i >= 0) openShotPop(list, i);
    else openShotPop([{ url, name, version: sel ? sel.id : '' }], 0);
  }

  // ---- the compare wipe: the same review picture of two versions, a slider between them ----------
  function comparePair(aId, bId) {
    const m = app.data.model;
    if (!m) return null;
    const vs2 = visibleVersions(m), a = vs2.find(v => v.id === aId), b = vs2.find(v => v.id === bId);
    if (!a || !b) return null;
    const pb = samePic(b, 'turntable_00.png'), pa = pb && samePic(a, fileOf(pb.url));
    return pa && pb ? { a, b, pa, pb } : null;
  }
  // Compare the selected version with another (the one before it when none is named).
  function setCompare(other, f) {
    const m = app.data.model, sel = selectedVersion();
    if (other === null || !m || !sel) { app.cmp = null; renderCompare(); return false; }
    let a = other;
    if (!a) { const prev = prevVersion(m, sel); a = prev && prev.id; }
    if (!a || a === sel.id) { toast(sel.id + ' has no other version with pictures to compare with'); return false; }
    // the older version goes on the left
    const order = id => visibleVersions(m).findIndex(v => v.id === id);
    const [left, right] = order(a) > order(sel.id) ? [a, sel.id] : [sel.id, a];
    if (!comparePair(left, right)) { toast('These two versions have no pictures to compare'); return false; }
    app.cmp = { a: left, b: right, f: f != null ? f : .5 };
    renderCompare();
    return true;
  }
  function renderCompare() {
    const w = byId('cmpw'), bar = byId('cmpbar'), vp = byId('vp');
    const pair = app.cmp && comparePair(app.cmp.a, app.cmp.b);
    if (app.cmp && !pair) app.cmp = null;
    toggleOn(w, !!pair); toggleOn(bar, !!pair);
    if (vp) vp.classList.toggle('comparing', !!pair);
    pressed('v-compare', !!pair);
    // the Compare tool shows only when the version before this one has pictures to wipe against
    const cb = $('#viewer .viewer-tools [data-act="v-compare"]');
    if (cb) {
      const m = app.data.model, sel = selectedVersion(), prev = m && sel ? prevVersion(m, sel) : null;
      cb.hidden = !pair && !(prev && comparePair(prev.id, sel.id));
    }
    if (!pair) { if (w) w.innerHTML = ''; if (bar) bar.innerHTML = ''; renderStage(); return; }
    const sc = v => (v.score != null ? ' · ' + Number(v.score).toFixed(1) : '');
    const key = pair.pa.url + '|' + pair.pb.url;
    if (w && w._key !== key) {
      w._key = key;
      w.innerHTML = `<img class="cmp-b" src="${esc(pair.pb.url)}" alt="${esc(pair.b.id)}"><img class="cmp-a" src="${esc(pair.pa.url)}" alt="${esc(pair.a.id)}"><span class="ln"></span><span class="lb2 l">${esc(pair.a.id)} picture${esc(sc(pair.a))}</span><span class="lb2 r">${esc(pair.b.id)} picture${esc(sc(pair.b))}</span>`;
    }
    const sel = selectedVersion(), other = pair.a.id === sel.id ? pair.b.id : pair.a.id;
    const options = visibleVersions(app.data.model).filter(v => v.id !== sel.id && ((v.pictures || []).length || v.thumb));
    setHtml(bar, `<b>${esc(pair.a.id)}</b><input type="range" id="cmpR" min="0" max="100" value="${Math.round(app.cmp.f * 100)}" aria-label="Compare ${esc(pair.a.id)} and ${esc(pair.b.id)}"><b>${esc(pair.b.id)}</b>
      <select id="cmpWith" aria-label="Compare with">${options.map(v => `<option value="${esc(v.id)}"${v.id === other ? ' selected' : ''}>${esc(v.id)}</option>`).join('')}</select>
      <button class="ib sm" data-act="cmp-off" aria-label="Stop comparing" title="Stop comparing">${MG.icon('x')}</button>`);
    wipeTo(app.cmp.f);
    renderStage();
  }
  function wipeTo(f) {
    if (!app.cmp) return;
    app.cmp.f = Math.min(1, Math.max(0, f));
    const w = byId('cmpw'), a = w && w.querySelector('.cmp-a'), ln = w && w.querySelector('.ln'), r = byId('cmpR');
    if (a) a.style.clipPath = `inset(0 ${100 - app.cmp.f * 100}% 0 0)`;
    if (ln) ln.style.left = `calc(${app.cmp.f * 100}% - 1px)`;
    if (r && document.activeElement !== r) r.value = Math.round(app.cmp.f * 100);
  }

  // ---- the versions row: a tick on the accepted one; ⋯ holds build from, compare, shots, delete ---
  function renderVers() {
    const el = byId('vers'), m = app.data.model;
    if (!el) return;
    if (!m || app.draft) { setHtml(el, ''); return; }
    const sel = selectedVersion(), list = visibleVersions(m).slice().reverse();
    const sc = v => (v.state === 'building' ? '<span class="live-dot" aria-hidden="true"></span>' : v.score != null ? esc(Number(v.score).toFixed(1)) : v.state === 'failed' ? '×' : '—');
    setHtml(el, list.length ? list.map(v => `<div class="ver${sel && v.id === sel.id ? ' on' : ''}${v.state === 'building' ? ' bld' : ''}"><button class="vpick" data-act="pick-version" data-v="${esc(v.id)}" aria-pressed="${!!(sel && v.id === sel.id)}" title="${esc(v.meta || v.id)}">${v.thumb ? `<img src="${esc(v.thumb)}" alt="">` : `<span class="noimg">${MG.icon('box')}</span>`}<span class="vn">${esc(v.id)}</span><span class="sc">${sc(v)}</span>${v.accepted ? `<span class="ok" title="Accepted">${MG.icon('check')}</span>` : ''}</button><button class="dots" data-act="ver-menu" data-v="${esc(v.id)}" aria-haspopup="true" aria-expanded="false" aria-label="${esc(v.id)} actions">${MG.icon('dots')}</button></div>`).join('')
      + (list.length > 1 ? '<span class="nx"><kbd>,</kbd> <kbd>.</kbd> switch version</span>' : '')
      : `<div class="ver none" dir="auto">${!m.running && STUCK.includes(m.status) ? 'The build stopped before v1' + (m.error ? ': ' + esc(m.error.slice(0, 160)) : '.') : 'No version yet. The first one shows here when it is built.'}</div>`);
  }
  function renderVerMenu(id) {
    const m = app.data.model, v = m && visibleVersions(m).find(x => x.id === id), sel = selectedVersion();
    if (!v) return;
    const h = app.handlers;
    const other = sel && sel.id !== v.id ? sel : prevVersion(m, v);
    setHtml(byId('vermenu'), [
      h.revert && v.state === 'scored' && !m.running ? `<button class="menu-i" role="menuitem" data-act="base-version" data-v="${esc(v.id)}">Build changes from this version</button>` : '',
      other ? `<button class="menu-i" role="menuitem" data-act="cmp-pair" data-v="${esc(v.id)}" data-w="${esc(other.id)}">Compare with ${esc(other.id)}</button>` : '',
      (v.pictures || []).length ? `<button class="menu-i" role="menuitem" data-act="grid" data-v="${esc(v.id)}">Open its shots</button>` : '',
      h.deleteVersion && !m.running && v.state !== 'building' ? `<button class="menu-i danger" role="menuitem" data-act="delete-version" data-v="${esc(v.id)}">Delete version</button>` : ''
    ].join('') || '<div class="mh">Nothing to do with this version yet</div>');
  }
  // Delete hides the version at once; Undo in the toast brings it back before it is removed.
  async function deleteVersion(id) {
    const m = app.data.model, v = m && visibleVersions(m).find(x => x.id === id);
    if (!v || !app.handlers.deleteVersion) return;
    const key = m.project + '/' + v.number;
    let r;
    try { r = await app.handlers.deleteVersion(m.project, v.number); } catch (e) { toast('Could not delete: ' + e.message); return; }
    app.hidden.add(key);
    if (m.selected === v.id) { m.userPicked = false; const left = visibleVersions(m); m.selected = left.length ? left[0].id : null; }
    renderWorkspace(); renderCrumb();
    const secs = (r && r.undo_seconds) || 8;
    const undo = app.handlers.undoVersion ? async () => {
      try { await app.handlers.undoVersion(m.project, v.number); app.hidden.delete(key); if (app.data.model === m) { m.selected = v.id; m.userPicked = true; } renderWorkspace(); renderCrumb(); toast('Brought back ' + v.id); }
      catch (e) { toast('Too late to bring it back: ' + e.message); }
    } : null;
    toast('Deleted ' + v.id, undo ? 'Undo' : null, undo, null, secs * 1000);
    setTimeout(() => app.hidden.delete(key), secs * 1000 + 4000);   // by then the page data has it gone
  }

  // ---- About this model: what was the Brief tab --------------------------------------------------
  const PATHS = {
    library: ['Ready-made', 'Made from a free ready-made model, with no build team'],
    remix: ['Car generator', 'Made by the car generator from a free base car'],
    shell: ['Car body', 'The team shapes the car as one body from a sheet'],
    character: ['Character', 'Built as a rigged, animated person from a character sheet, with no build team'],
    team: ['Team build, part by part', 'The team builds it part by part']
  };
  const TARGET_NAMES = { Unity: 'Unity', Unreal: 'Unreal', Godot: 'Godot', Web: 'Web', '3D print': '3D print', unsure: 'Not sure yet' };
  const DETAIL_NAMES = { low: 'Low · about 5k triangles', game: 'Game · about 20k triangles', high: 'High · about 60k triangles' };
  const lines = (label, items) => ((items || []).length ? `<div class="lbl">${esc(label)}</div><ul class="plain">${items.map(i => `<li dir="auto">${esc(typeof i === 'string' ? i : i.name || i.id || JSON.stringify(i))}</li>`).join('')}</ul>` : '');
  const dimsText = d => (d && (d.width || d.depth || d.height) ? ['width', 'depth', 'height'].filter(k => d[k]).map(k => Number(d[k]).toFixed(2)).join(' × ') + ' m' : '');
  const shotRow = (list, label) => ((list || []).length ? `<div class="lbl">${esc(label)}</div><div class="shots">${list.map(u => `<button class="shot" data-act="lightbox" data-src="${esc(u)}" aria-label="Open the image"><img src="${esc(u)}" alt="" loading="lazy"></button>`).join('')}</div>` : '');
  function renderAbout() {
    const m = app.data.model, el = byId('about');
    if (!el) return;
    if (!m) { setHtml(el, ''); return; }
    const sel = selectedVersion(), b = m.brief || {}, spec = b.spec, res = b.research, as = b.asset, g = sel && sel.game;
    const size = g && g.size ? g.size.map(n => Number(n).toFixed(2)).join(' × ') + ' m'
      : b.size ? ['width', 'depth', 'height'].filter(k => b.size[k]).map(k => b.size[k]).join(' × ') + ' ' + (b.size.unit || 'cm') : spec && dimsText(spec.dimensions);
    const tris = g && g.triangles && g.triangles.game != null ? num(g.triangles.game) : null;
    const path = PATHS[(sel && sel.path) || b.path];
    const o = m.options || {};
    const target = o.target || o.detail ? esc([TARGET_NAMES[o.target] || o.target, DETAIL_NAMES[o.detail] || o.detail].filter(Boolean).join(' · ')) : 'Not set yet · <button class="lnk" data-act="mode" data-mode="export">choose in Export</button>';
    const source = as ? [as.source, as.licence || as.license].filter(Boolean).join(' · ') || as.name : path && /^(library|remix)$/.test(b.path) ? '' : 'Built from scratch · yours to use';
    const sp = (app.data.health || {}).spend;
    const cost = sp && sp.model != null ? '$' + Number(sp.model).toFixed(2) + ' so far' : (app.data.spend || '').replace(' this model', ' so far');
    const rows = [['Size', size], ['Triangles', tris], ['Family', spec && [spec.family || spec.category, spec.use].filter(Boolean).map(MG.cap).join(' · ')], ['Built by', path && path[0]],
                  ['Base', as && as.base], ['Cost', cost], ['Budget', b.budget != null ? '$' + Number(b.budget).toFixed(2) : null]].filter(r => r[1]);
    const specHtml = spec ? `<dl class="kvs">${[['Object', spec.object], ['Style', spec.style], ['Size', dimsText(spec.dimensions)], ['Parts', spec.parts || null], ['Motion', spec.motion ? 'Yes, it moves' : null]].filter(r => r[1]).map(r => `<dt>${r[0]}</dt><dd dir="auto">${esc(r[1])}</dd>`).join('')}</dl>${spec.summary ? `<p dir="auto">${esc(spec.summary)}</p>` : ''}${Array.isArray(spec.materials) ? lines('Materials', spec.materials) : ''}`
      : `<p>${m.running ? 'Armin is writing the spec.' : 'No spec yet: Armin writes it when the build starts.'}</p>`;
    const resHtml = res ? `${dimsText(res.dimensions) ? `<dl class="kvs"><dt>Real size</dt><dd>${esc(dimsText(res.dimensions))}</dd></dl>` : ''}${lines('Proportions', res.proportions)}${lines('Features every version needs', res.features)}${lines('Colours', res.colours)}${lines('Guessed, not known', res.unverified)}` : '';
    setHtml(el, `<h3 dir="auto">${esc(m.name)}</h3><div class="req" dir="auto">${esc(b.request || m.request || 'Described in the chat.')}</div>
      <div class="kvg">${rows.map(r => `<span>${r[0]}</span><span dir="auto">${esc(r[1])}</span>`).join('')}<span>For</span><span>${target}</span>${source ? `<span>Source</span><span dir="auto">${esc(source)}</span>` : ''}</div>
      ${as && as.note ? `<p class="help" dir="auto">${esc(as.note)}</p>` : ''}${b.candidates > 1 ? `<p class="help">${b.candidates - 1} other ready-made candidate${b.candidates > 2 ? 's' : ''}: building the next version tries the next one.</p>` : ''}
      ${shotRow(b.references, 'Your reference pictures')}
      ${fold('about-spec', 'Research and spec', 'what the team worked from', resHtml + shotRow(b.found, 'Photos the research kept') + '<div class="lbl">Spec</div>' + specHtml)}`);
  }

  // ---- folds: a heading that opens its body; which ones are open survives redraws -----------------
  const openFolds = new Set(['steps']);
  const fold = (key, title, right, body, cls) => `<div class="fold${openFolds.has(key) ? ' open' : ''}${cls ? ' ' + cls : ''}" data-fold="${esc(key)}"><button data-act="fold" aria-expanded="${openFolds.has(key)}">${MG.icon('chevron-right', 'chev')}<span class="grow">${title}</span>${right ? `<span class="r">${right}</span>` : ''}</button><div class="fb">${body}</div></div>`;
  function toggleFold(b) {
    const f = b.closest('.fold');
    if (!f) return;
    const open = !f.classList.contains('open');
    f.classList.toggle('open', open);
    b.setAttribute('aria-expanded', String(open));
    const k = f.dataset.fold;
    if (k) open ? openFolds.add(k) : openFolds.delete(k);
    const host = f.parentElement && f.parentElement.closest('[id]');
    if (host) host._html = null;   // the next redraw draws it as it is now
  }

  // ---- Review in plain words ----------------------------------------------------------------
  // model.versions[i].plain (from the server): the score against the real pass rule and the two
  // other rules, the trend, one sentence, what got better, what the next version can fix, what
  // asking won't fix, what the next version will ask for (tick boxes), and the details folded.
  // An old review without `plain` still shows, in the same shape, from the fields it has.
  const tickKey = (sel, i) => (sel ? sel.id : '') + ':' + i;
  function nextItems(sel) {
    const n = sel && sel.plain && sel.plain.next;
    return (n && n.items) || [];
  }
  const ticked = sel => nextItems(sel).filter(it => app.ticks[tickKey(sel, it.i)] !== false);
  function annieHead(sel, r) {
    return `<div class="who">${MG.portrait('annie', 40)}<div class="grow"><b>Annie checked ${esc(sel.id)}</b><div class="sub">The critic${sel.created ? ' · ' + esc(MG.clock(sel.created)) : ''}</div></div><button class="lnk" data-act="ask-annie">Ask her</button></div>`;
  }
  function trendLine(p, sel) {
    const t = (p.trend || []).filter(x => x.score != null);
    if (t.length < 2) return '';
    const last = t[t.length - 1], prev = t[t.length - 2], d = last.score - prev.score;
    const word = Math.abs(d) < .3 ? `about the same as v${prev.version}` : d > 0 ? `better than v${prev.version}` : `lower than v${prev.version}`;
    return `<div class="trend2">${t.map(x => x.version === sel.number ? `<b>v${x.version} ${x.score}</b>` : `v${x.version} ${x.score}`).join(' → ')} · ${word}</div>`;
  }
  function plainReview(m, sel, p) {
    const rules = p.rules || [];
    const failing = rules.filter(r => !r.ok);
    const scoreOk = (rules.find(r => r.key === 'score') || {}).ok;
    const extra = r => (r.failed || r.missing || []).length ? `<small dir="auto">${esc((r.failed || r.missing).join(', '))}</small>` : '';
    const meter = `<div class="meter"><div class="mtop"><span class="bigscore">${esc(p.score)}</span><span class="mt2">out of 10 · <b>${p.passed ? 'passes' : 'needs ' + esc(p.pass) + ' to pass'}</b></span></div>
      <div class="mbar"><i class="${p.passed ? 'gr' : ''}" style="width:${Math.max(0, Math.min(100, p.score * 10))}%"></i><span class="pass" style="left:${Math.min(100, p.pass * 10)}%" title="Needs ${esc(p.pass)}"></span></div>
      ${trendLine(p, sel)}
      <div class="topass">${rules.map(r => `<div><i class="${r.ok ? 'y' : 'n'}">${r.ok ? '✓' : '✕'}</i><span>${esc(r.text)}${r.ok ? '' : extra(r)}</span></div>`).join('')}</div>
      ${scoreOk && !p.passed && failing.length ? `<div class="why2">The score clears ${esc(p.pass)}, but it does not pass yet: ${esc(failing.map(r => r.text.charAt(0).toLowerCase() + r.text.slice(1)).join(' and '))} is not met.</div>` : ''}</div>`;
    const say = p.sentence ? `<p class="say" dir="auto">${esc(p.sentence)}</p>` : '';
    const why = p.why ? `<p class="clamp" dir="auto">${esc(p.why)}</p>` : '';
    const better = p.better && (p.better.items || []).length ? `<h4 class="rh2"><span class="ok2">✓</span>Better than v${esc(p.better.base)}</h4><ul class="rl">${p.better.items.map(t => `<li dir="auto">${esc(t)}</li>`).join('')}</ul>` : '';
    const nv = (p.next && p.next.version) || sel.number + 1;
    const asked = n => (n > 0 ? `<em class="tag rep">${n > 1 ? `Asked ${n} times before, still missing` : 'Asked before, still missing'}</em>` : '');
    const fix = (p.fixable || []).length ? `<h4 class="rh2"><span class="bad2">!</span>Wrong, and v${esc(nv)} can fix it</h4><ul class="rl fix">${p.fixable.map(f => `<li${f.picture ? ` data-act="fix-pic" data-src="${esc(f.picture)}" data-name="${esc(f.short || f.target)}" title="Show the close-up large"` : ''}>${f.picture ? `<img src="${esc(f.picture)}" alt="" loading="lazy">` : ''}<span dir="auto" title="${esc(f.text || '')}"><b>${esc(f.short || f.target)}.</b>${asked(f.asked)}${f.sent === false ? `<em class="tag nosend">v${esc(nv)} can’t send this yet: no team member takes “${esc(f.target)}” changes</em>` : ''}</span></li>`).join('')}</ul>` : '';
    const lim = (p.limits || []).length ? `<h4 class="rh2"><span class="lim2">–</span>Wrong, but asking won’t fix it</h4><p class="lim-note">The builder can’t make these shapes yet, so they are not added to v${esc(nv)}. They are saved as builder limits for a ModelGen update.</p><ul class="rl lim">${p.limits.map(l => `<li dir="auto">${esc(l.text || l.short)}</li>`).join('')}</ul>` : '';
    const d = p.details || {};
    const checks = d.checks || [], passedN = checks.filter(c => c.ok).length;
    const folds = ((d.scores || []).length ? fold('rv-scores', `How the ${esc(p.score)} is made`, `${d.scores.length} parts`, `<div class="bars">${d.scores.map(s => `<div class="bar"><span>${esc(s.name)}</span><span class="tr"><i class="${s.value >= 7 ? 'gr' : 'or'}" style="width:${Math.max(0, Math.min(100, s.value * 10))}%"></i></span><span>${esc(s.value)}</span></div>`).join('')}</div>`) : '')
      + (checks.length ? fold('rv-checks', 'Automatic checks', `<span class="${passedN === checks.length ? 'gd' : 'od'}">${passedN === checks.length ? `all ${checks.length} passed` : `${passedN} of ${checks.length} passed`}</span>`,
        `<ul class="cks">${checks.slice().sort((a, b) => a.ok - b.ok).map(c => `<li class="${c.ok ? 'y' : 'n'}"><i>${c.ok ? '✓' : '✕'}</i><span dir="auto">${esc(c.name)}${!c.ok && c.text ? `<small>${esc(c.text)}</small>` : ''}</span></li>`).join('')}</ul>`) : '')
      + (d.notes ? fold('rv-notes', 'Annie’s full notes', 'for the team', `<div class="md notes" dir="auto">${MG.md(d.notes)}</div>`) : '');
    return annieHead(sel) + meter + say + why + better + fix + lim + nextBox(m, sel, p) + folds;
  }
  // "v4 will ask for": the next version's changes with tick boxes, and your own.
  function nextBox(m, sel, p) {
    const n = p.next;
    if (!n || m.running || sel.state !== 'scored') return '';
    const items = n.items || [];
    const mine = app.mine.map((t, k) => `<label class="chg mine"><input type="checkbox" checked data-act="mine-del" data-i="${k}" aria-label="Keep your change"><span dir="auto"><b>${esc(t)}</b>You · just now</span></label>`).join('');
    const add = app.addMine ? `<div class="mychange"><input id="my-change" dir="auto" placeholder="Describe your change" aria-label="Your own change"><button class="bt sm" data-act="mine-add">Add</button></div>` : `<button class="lnk" data-act="mine-open">+ Add your own change</button>`;
    return `<div class="nextbox"><h4 class="rh2">v${esc(n.version)} will ask for</h4>${items.map(it => `<label class="chg" title="${esc(it.text || '')}"><input type="checkbox" data-tick="${esc(tickKey(sel, it.i))}"${app.ticks[tickKey(sel, it.i)] === false ? '' : ' checked'}><span dir="auto"><b>${esc(it.short || it.target)}</b>${it.auto ? 'found by the checks' : ''}</span></label>`).join('')
      || '<p class="lim-note">Annie asked for nothing more. Add your own change, or accept it as it is.</p>'}${mine}${add}</div>`;
  }
  // The same layout from an old review's own fields.
  function oldReview(m, sel, r) {
    const crit = (r.criteria || []);
    const pass = r.pass != null ? r.pass : null;
    return annieHead(sel) + `<div class="meter"><div class="mtop"><span class="bigscore">${esc(r.score)}</span><span class="mt2">out of 10${r.passed != null ? ` · <b>${r.passed ? 'passed' : 'did not pass yet'}</b>` : ''}</span></div>
        <div class="mbar"><i class="${r.passed ? 'gr' : ''}" style="width:${Math.max(0, Math.min(100, r.score * 10))}%"></i>${pass != null ? `<span class="pass" style="left:${pass * 10}%"></span>` : ''}</div>
        ${(r.gates || []).length ? `<div class="topass">${r.gates.map(g => `<div><i class="${g.pass ? 'y' : 'n'}">${g.pass ? '✓' : '✕'}</i><span title="${esc(g.detail || '')}">${esc(g.name)}</span></div>`).join('')}</div>` : ''}</div>
      ${r.summary ? `<p class="say" dir="auto">${esc(r.summary)}</p>` : ''}
      ${r.verdict && !r.verdict.passed && r.verdict.why ? `<p class="clamp" dir="auto">${esc(r.verdict.why)}</p>` : ''}
      ${(r.changes || []).length ? `<h4 class="rh2"><span class="bad2">!</span>What Annie asked for</h4><ul class="rl">${r.changes.map(c => `<li dir="auto">${esc(c)}</li>`).join('')}</ul>` : ''}
      ${r.verdict && (r.verdict.kit_gaps || []).length ? `<h4 class="rh2"><span class="lim2">–</span>Wrong, but asking won’t fix it</h4><ul class="rl lim">${r.verdict.kit_gaps.map(g => `<li dir="auto">${esc(g)}</li>`).join('')}</ul>` : ''}
      ${crit.length ? fold('rv-scores', `How the ${esc(r.score)} is made`, `${crit.length} parts`, `<div class="bars">${crit.map(c => `<div class="bar"><span>${esc(c.name)}</span><span class="tr"><i class="${c.score >= 7 ? 'gr' : 'or'}" style="width:${c.score * 10}%"></i></span><span>${esc(c.score)}</span></div>`).join('')}</div>`) : ''}`;
  }
  function renderReview() {
    const m = app.data.model, body = byId('rv-body');
    if (!body) return;
    if (!m) { setHtml(body, '<div class="empty">Open a model from the Library, or press New.</div>'); setHtml(byId('decide'), ''); return; }
    const sel = selectedVersion(), r = reviewOf(m, sel);
    const html = sel && sel.plain ? plainReview(m, sel, sel.plain)
      : r ? oldReview(m, sel, r)
      : sel && sel.state === 'failed' ? `<p class="mu" dir="auto">${esc(sel.id)} did not build${sel.note ? ': ' + esc(sel.note.slice(0, 220)) : '.'}</p>`
      : sel && sel.state === 'building' ? `<p class="mu">Annie reviews ${esc(sel.id)} when it is built and rendered. Build shows the team at work.</p>`
      : sel ? `<p class="mu" dir="auto">${esc(sel.id)} has no review${sel.note ? ': ' + esc(sel.note) : '.'}</p>`
      : '<p class="mu">The review shows here once a version is built.</p>';
    setHtml(body, html);
    renderDecide();
  }
  // Accept, or build the next version with what is ticked.
  function renderDecide() {
    const m = app.data.model, el = byId('decide');
    if (!el) return;
    const sel = m && selectedVersion();
    if (!sel || sel.state === 'building') { setHtml(el, ''); return; }
    const n = sel.plain && sel.plain.next ? ticked(sel).length + app.mine.length : null;
    const nv = (sel.plain && sel.plain.next && sel.plain.next.version) || Math.max(...m.versions.map(v => v.number)) + 1;
    const canAccept = sel.state === 'scored' && !sel.accepted;
    const canBuild = sel.state === 'scored' && !m.running && !!app.handlers.next;
    setHtml(el, `<button class="bt" data-act="accept"${canAccept ? '' : ' disabled'}>${sel.accepted ? 'Accepted ' + esc(sel.id) : 'Accept ' + esc(sel.id) + ' as it is'}</button>`
      + `<button class="bt p" data-act="build-next" data-from="review"${canBuild ? '' : ' disabled'} title="${m.running ? 'A build is running; changes you send in the chat are queued for after it' : ''}">${m.running ? 'Building…' : `Build v${esc(nv)}${n != null ? ` with ${n} fix${n === 1 ? '' : 'es'}` : ''}`}</button>`);
  }

  // ---- Build: last-build summary, steps, live step picker, studio floor, log ----------------------
  function stepRow(s) {
    const names = (Array.isArray(s.agent) ? s.agent : [s.agent]).map(a => { const w = app.studio && app.studio.find(a); return w ? w.castId : null; }).filter(Boolean);
    const who = names.map(n => MG.cast[n].name).filter((v, i, l) => l.indexOf(v) === i).join(', ');
    const st = s.state || 'todo';
    return `<div class="step st-${st}"><span class="c">${st === 'done' ? MG.icon('check') : st === 'failed' ? '×' : ''}</span><span class="t"><span class="sl">${esc(s.label)}</span>${who ? ` <span>· ${esc(who)}</span>` : ''}${s.note ? `<small dir="auto">${esc(s.note)}</small>` : ''}</span><span class="tm">${esc(s.at ? MG.clock(s.at) : st === 'active' ? 'now' : st === 'waiting' ? 'needs you' : st === 'failed' ? 'failed' : '')}</span></div>`;
  }
  function minutes(a, b) {
    const t = (Date.parse(b) - Date.parse(a)) / 60000;
    return isNaN(t) || t < 0 ? '' : t < 1 ? 'under a minute' : Math.round(t) + ' min';
  }
  function renderBuild() {
    const box = byId('run'), foot = byId('build-foot');
    if (!box) return;
    const m = app.data.model, run = currentRun(), mine = runOf(m), bv = buildingVersion(m);
    const other = run && run.busy && m && run.project && run.project !== m.project;
    let html = '';
    if (mine) {
      const p = runProgress(mine), failed = mine.steps.find(s => s.state === 'failed');
      const end = mine.steps.map(s => s.at).filter(Boolean).sort().pop();
      const head = mine.busy ? `Building ${esc((bv && bv.id) || mine.round || '')}` : `Last build · ${esc(mine.round || ((visibleVersions(m)[0] || {}).id || ''))}`;
      const line = mine.busy ? [mine.current || 'Getting ready', `step ${p.pos} of ${p.n}`, p.eta].filter(Boolean).join(' · ')
        : failed ? `Stopped at ${failed.label}${failed.note ? ': ' + failed.note : ''}` : `${mine.finished ? 'Finished' : 'Stopped'}${end ? ' ' + MG.clock(end) : ''} · nothing is building now`;
      const dur = minutes(mine.started, mine.busy ? new Date().toISOString() : end);
      html = `<b class="ph">${head}</b><div class="mu" dir="auto">${esc(line)}</div>
        ${other ? `<div class="mu">Another model is building · <button class="lnk" data-act="open-run" data-project="${esc(run.project)}">Open it</button></div>` : ''}
        ${mine.busy ? `<div class="prog"><i style="width:${p.percent}%"></i></div>` : ''}
        <div class="sumrow"><div><b>${p.done} / ${p.n}</b><span>steps done</span></div><div><b>${esc(dur || '—')}</b><span>build time</span></div><div><b>${mine.cost != null ? '$' + Number(mine.cost).toFixed(2) : '—'}</b><span>${mine.busy ? 'so far' : 'this build'}</span></div></div>
        ${livePicker(bv)}
        ${fold('steps', 'Steps', '', `<div class="steps">${mine.steps.map(stepRow).join('')}</div>`)}`;
    } else if (m) {
      const last = visibleVersions(m)[0];
      html = `<b class="ph">${last ? 'Last build · ' + esc(last.id) : 'No build yet'}</b><div class="mu">${last ? esc(last.meta || '') + ' · nothing is building now' : m.running ? 'Starting…' : 'Nothing is building.'}</div>
        ${other ? `<div class="mu other">Another model is building · <button class="lnk" data-act="open-run" data-project="${esc(run.project)}">Open it</button></div>` : ''}
        ${!m.running && STUCK.includes(m.status) && m.error ? `<p class="bd" dir="auto">${esc(m.error.slice(0, 240))}</p>` : ''}
        ${fold('steps', 'Steps', '', '<p class="mu">The steps of a build show here while it runs.</p>')}`;
    } else html = '<div class="empty">No model is open. Press New and describe one to Hange.</div>';
    setHtml(box, html);
    setText('#log-n', allEvents().length ? Math.min(allEvents().length, 24) + ' entries' : '');
    if (!foot) return;
    const stuck = m && !m.running && STUCK.includes(m.status);
    const base = m && (visibleVersions(m).find(v => v.base) || selectedVersion());
    setHtml(foot, !m ? '' : m.running ? (app.handlers.stop ? stopButtons('bt') : '')
      : `${stuck && app.handlers.retry ? '<button class="bt" data-act="retry-build">Try again</button>' : ''}${base && base.state === 'scored' && app.handlers.next ? `<button class="bt p" data-act="build-next">Build next version from ${esc(base.id)}</button>` : ''}`);
  }
  // Stop: with changes queued for after this build, it asks whether to keep or drop them.
  function stopButtons(cls) {
    const m = app.data.model, q = (m && m.queue) || [];
    if (app.stopAsk && q.length) return `<span class="qask">${q.length} change${q.length > 1 ? 's' : ''} queued</span><button class="${cls} sm" data-act="stop-keep">Stop, keep ${q.length > 1 ? 'them' : 'it'}</button><button class="${cls} sm" data-act="stop-drop">Stop, drop ${q.length > 1 ? 'them' : 'it'}</button><button class="${cls} sm" data-act="stop-no">Cancel</button>`;
    return `<button class="${cls}${cls === 'bt' ? '' : ' sm'}" data-act="stop-build">Stop the build</button>`;
  }
  function livePicker(bv) {
    const L = bv && bv.live;
    if (!L || !L.steps || !L.steps.length) return '';
    return `<div class="opt live"><span><span class="live-dot" aria-hidden="true"></span> Live preview</span><select data-vlive aria-label="Build step to show in the viewer">
      <option value=""${vs.livePin ? '' : ' selected'}>Newest · ${esc(L.latest.label)}</option>${L.steps.slice().reverse().map(s => `<option value="${esc(s.key)}"${vs.livePin === s.key ? ' selected' : ''}>${esc(s.label)}</option>`).join('')}</select></div>`;
  }

  // The bar under the viewer while a build runs, this model's or another's.
  function renderRunbar() {
    const el = byId('runbar'), run = currentRun(), m = app.data.model;
    if (!el) return;
    const busy = !!(run && run.busy);
    toggleOn(el, busy && app.view === 'studio');
    const vp = byId('vp');
    if (vp) vp.classList.toggle('running', busy);
    if (!busy) { setHtml(el, ''); return; }
    const p = runProgress(run), mineRun = m && (!run.project || run.project === m.project) && !app.draft;
    const bv = mineRun ? buildingVersion(m) : null;
    setHtml(el, `<span class="live-dot" aria-hidden="true"></span><b class="ell">${esc(run.model || run.title)}${bv ? ' · ' + esc(bv.id) : run.round ? ' · ' + esc(run.round) : ''}</b><span class="prog"><i style="width:${p.percent}%"></i></span><span class="mu ell">${esc(mineRun ? [run.current || 'Getting ready', `step ${p.pos} of ${p.n}`].join(' · ') : 'another model is building')}</span><span class="grow"></span>`
      + (mineRun ? (app.handlers.stop ? stopButtons('bt') : '') : `<button class="bt sm" data-act="open-run" data-project="${esc(run.project || '')}">Open it</button>`));
  }

  // ---- the open model's mode: Review, Build, Export ------------------------------------------------
  const MODES = ['review', 'build', 'export'];
  const MODE_NAMES = { review: 'Review', build: 'Build', export: 'Export' };
  // Layout A: the panel sits between the viewer and the chat column, and closes. A mode picked by
  // you, by a chat card or by the build opens it; switching models keeps it as it was.
  function setSide(open) {
    open = !!open;
    const st = byId('v-studio');
    if (st && st.classList) st.classList.toggle('side-off', !open);
    if (app.sideOpen !== open) {
      app.sideOpen = open;
      savePref('side-open', open);
      applyWidths();
      if (app.studio && app.studio.fitted) requestAnimationFrame(() => app.studio.fit());
    }
    renderPanels();
  }
  app.setSide = setSide;
  // The chat column showed or hid (Ctrl \ or its own hide button)
  app.chatShown = on => { savePref('chat-shown', !!on); applyWidths(); renderPanels(); };
  // The strip under the chat header: one chip per mode, with the mode's state, plus Shots and About.
  function modeState(mode, m) {
    if (!m) return '';
    const run = runOf(m), busy = !!(run && run.busy);
    const asks = (app.data.asks || []).filter(q => q.project === m.project).length;
    if (mode === 'build') return busy ? 'work' : !m.running && ['failed', 'stopped', 'interrupted'].includes(m.status) ? 'fail' : '';
    if (mode === 'review') return asks ? 'wait' : acceptedId(m) ? 'done' : '';
    return acceptedId(m) ? 'done' : '';
  }
  function renderPanels() {
    const el = byId('cpPanels'), m = app.data.model;
    if (!el) return;
    if (!m || app.draft) { setHtml(el, ''); return; }
    const chip = mode => { const on = app.sideOpen && app.mode === mode, st = modeState(mode, m);
      return `<button class="cp-pchip${on ? ' on' : ''}" data-act="panel" data-mode="${mode}" aria-pressed="${on}" title="${on ? 'Close' : 'Open'} ${MODE_NAMES[mode]}">${st ? `<i class="${st}" aria-hidden="true"></i>` : ''}${MODE_NAMES[mode]}</button>`; };
    const sel = selectedVersion();
    setHtml(el, MODES.map(chip).join('') + (sel ? `<button class="cp-pchip" data-act="grid" data-v="${esc(sel.id)}" title="Every picture of ${esc(sel.id)}">Shots</button>` : '') + '<button class="cp-pchip" data-act="about" title="About this model">About</button>');
  }
  function setMode(mode, opts) {
    if (!MODES.includes(mode)) return;
    app.mode = mode;
    if (!opts || opts.open !== false) setSide(true);
    const st = byId('sideTitle');
    if (st) st.textContent = MODE_NAMES[mode];
    const m = app.data.model, key = modelKey(m);
    if (key) { app.modes[key] = mode; savePref('modes', app.modes); }
    $$('#modes [data-mode]').forEach(b => { const o = b.dataset.mode === mode; b.classList.toggle('on', o); b.setAttribute('aria-selected', String(o)); });
    $$('#side .pane').forEach(p => p.classList.toggle('on', p.dataset.pane === mode));
    if (mode !== 'build' && app.panel && app.panel.isOpen()) app.studio.select(null);
    if (mode !== 'build' && floorIsBig()) floorBig(false);
    renderBuild(); placeViewer();
    if (mode === 'export') renderExport();
    if (m) syncViewer(shownVersion(), m);
    if (mode === 'build') requestAnimationFrame(relayout);
  }
  app.setMode = app.setTab = setMode;
  // The mode follows the model by itself: a build that starts opens Build, a new score opens
  // Review, accepting opens Export. A mode you pick stays until the next of those. Another model
  // opens on the mode it was last left on.
  function autoMode() {
    const m = app.data.model, a = app.auto, key = modelKey(m);
    const run = runOf(m), busy = !!(run && run.busy);
    const scored = m ? m.versions.filter(v => v.state === 'scored').map(v => v.id) : [];
    const accepted = acceptedId(m);
    const was = { key: a.key, busy: a.busy, scored: a.scored || [], accepted: a.accepted };
    Object.assign(a, { key, busy, scored, accepted });
    if (key !== was.key) {
      setMode(!m ? 'review' : busy ? 'build' : app.modes[key] || (visibleVersions(m).length ? 'review' : 'build'), { open: false });
      return;
    }
    if (!m) return;
    if (accepted && accepted !== was.accepted) setMode('export');
    else if (scored.some(id => !was.scored.includes(id))) setMode('review');
    else if (busy && !was.busy) setMode('build');
  }

  // ---- Export: six presets and a one-line summary; every option under "Change the details" -----
  const FILES = [['glb', 'GLB', 'Viewers and game engines · carries the motion'], ['fbx', 'FBX', 'Game engines · carries the motion'],
                 ['obj', 'OBJ', 'Any 3D app · no motion'], ['stl', 'STL', '3D printing · the shape only'], ['blend', '.blend', 'The Blender file, with its shader patterns']];
  function fileRow(url, name, note, extra) {
    const body = `<span class="dl-name b5">${esc(name)}</span><span class="mu grow ell">${esc(note)}</span>${extra || ''}${MG.icon('download', 'mu')}`;
    return url && url !== '#' ? `<a class="dl-row" href="${esc(url)}" download>${body}</a>` : `<span class="dl-row off" title="Not in the demo">${body}</span>`;
  }
  const EX_KEYS = ['formats', 'unit', 'up', 'pivot', 'parts', 'lods', 'collision', 'motion', 'materials', 'texture', 'thumbnail', 'renders', 'name'];
  const LOD_TRI = [1, .5, .2, .08];
  function exState(m) {
    const key = modelKey(m);
    let s = app.exports[key];
    if (!s) {
      s = app.exports[key] = { opts: null, list: null, busy: false, saving: false };
      loadExports(m);
    }
    if (!s.opts && app.presets) {
      const t = m.options && m.options.target;
      s.opts = presetOpts(app.presets.builtin[t] ? t : 'Unity');
    }
    return s;
  }
  function presetOpts(name) {
    const p = (app.presets && (app.presets.builtin[name] || app.presets.saved[name])) || null;
    return p ? JSON.parse(JSON.stringify({ ...p, preset: name })) : null;
  }
  async function loadPresets() {
    if (app.presets || !app.handlers.exportPresets) return;
    try { app.presets = await app.handlers.exportPresets(); renderExport(); } catch (e) { console.warn('presets:', e); }
  }
  async function loadExports(m) {
    if (!m || !m.project || !app.handlers.listExports) return;
    try { exState(m).list = await app.handlers.listExports(m.project); renderExport(); } catch (e) { console.warn('exports:', e); }
  }
  function exFiles(o, m) {
    const base = (o.name || '{model}_{lod}').split('{model}').join(m.project || 'model');
    const nm = l => base.split('{lod}').join('LOD' + l);
    const out = [];
    o.formats.forEach(f => (['stl', 'blend'].includes(f) ? [0] : o.lods).forEach(l => out.push(nm(l) + '.' + f)));
    if (o.collision !== 'none') o.formats.filter(f => ['glb', 'fbx', 'obj'].includes(f)).forEach(f => out.push((m.project || 'model') + '_collision.' + f));
    if (o.materials === 'baked') ['basecolor', 'normal', 'roughness'].forEach(k => out.push(`tex/${m.project || 'model'}_${k}_${o.texture}.png`));
    if (o.thumbnail) out.push('thumbnail.png');
    if (o.renders) out.push('renders/ (every render)');
    return out;
  }
  const kb = b => (b >= 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB');
  async function runExport() {
    const m = app.data.model, sel = selectedVersion();
    if (!m || !sel || sel.number == null) return;
    const s = exState(m);
    const body = {};
    EX_KEYS.forEach(k => { body[k] = s.opts[k]; });
    body.preset = s.opts.preset || 'custom';
    if (body.preset !== 'custom' && !(app.presets.builtin[body.preset] || (app.presets.saved || {})[body.preset])) body.preset = 'custom';
    s.busy = true; renderExport();
    try {
      const r = await app.handlers.exportVersion(m.project, sel.number, body);
      toast(`Export built: ${r.files.length} files for ${r.preset}`);
      notify('Export ready', `${m.name} ${sel.id} · ${r.preset}`);
      s.list = [r].concat(s.list || []);
      s.busy = false; renderExport();
      return r;
    } catch (e) { toast('Not exported: ' + e.message); }
    s.busy = false;
    renderExport();
    return null;
  }
  function exportAct(a, b) {
    const m = app.data.model;
    if (!m) return;
    const s = exState(m), o = s.opts;
    if (a === 'ex-opt' && o) {
      const k = b.dataset.key;
      let v = b.dataset.val;
      if (k === 'preset') { s.opts = presetOpts(v) || o; renderExport(); return; }
      if (k === 'lods') v = +v; else if (k === 'texture') v = +v;
      if (b.dataset.multi) {
        const i = o[k].indexOf(v);
        if (i >= 0) { if (o[k].length > 1) o[k].splice(i, 1); } else { o[k].push(v); o[k].sort(); }
      } else o[k] = v;
      o.preset = 'custom';
    } else if (a === 'ex-flag' && o) { o[b.dataset.key] = b.dataset.val != null ? b.dataset.val === '1' : !o[b.dataset.key]; o.preset = 'custom'; }
    else if (a === 'ex-run') { runExport(); return; }
    else if (a === 'ex-save') s.saving = !s.saving;
    else if (a === 'ex-save-ok') {
      const name = ($('#ex-preset-name').value || '').trim();
      if (!name) { toast('Name the preset first'); return; }
      const saved = { ...(app.presets.saved || {}) };
      const keep = {}; EX_KEYS.forEach(k => { keep[k] = o[k]; });
      saved[name] = { ...keep, preset: name };
      saveSettings({ export_presets: saved }).then(() => { app.presets.saved = saved; o.preset = name; s.saving = false; renderExport(); });
      return;
    }
    else if (a === 'ex-send') {
      app.handlers.sendExport(m.project, b.dataset.id).then(r => toast('Copied to ' + r.path)).catch(e => toast(e.message));
      return;
    }
    renderExport();
  }
  const UNIT_WORDS = { m: 'metres', cm: 'centimetres', mm: 'millimetres' };
  const MAT_WORDS = { plain: 'Plain colours', baked: 'Baked', procedural: 'Procedural', none: 'No materials' };
  const texWord = t => (t >= 1024 ? (t / 1024) + 'K' : String(t));
  function lodWord(l) { const s = l.slice().sort(); return s.length === 1 ? 'LOD' + s[0] + ' only' : s.every((x, i) => i === 0 || x === s[i - 1] + 1) ? `LOD${s[0]}–${s[s.length - 1]}` : s.map(x => 'LOD' + x).join(', '); }
  function recipe(o) {
    return [['File', o.formats.map(f => f === 'blend' ? '.blend' : f.toUpperCase()).join(' + ')],
            ['Scale', `${UNIT_WORDS[o.unit] || o.unit}, ${o.up} up`],
            ['Levels', lodWord(o.lods) + (o.collision && o.collision !== 'none' ? ` · ${o.collision === 'hulls' ? 'convex' : o.collision} collision` : '')],
            ['Surface', (MAT_WORDS[o.materials] || o.materials) + (o.materials === 'baked' ? ' ' + texWord(o.texture) : '')]];
  }
  function exportDetails(m, sel, s, o) {
    const opt = (key, vals, multi) => `<span class="o">${vals.map(([v, label]) => { const on = multi ? o[key].includes(v) : String(o[key]) === String(v); return `<button class="${on ? 'on' : ''}" data-act="ex-opt" data-key="${key}" data-val="${esc(String(v))}"${multi ? ' data-multi="1"' : ''}>${esc(label)}</button>`; }).join('')}</span>`;
    const flag = (key, label) => `<button class="${o[key] ? 'on' : ''}" data-act="ex-flag" data-key="${key}">${esc(label)}</button>`;
    const tri = sel.game && sel.game.triangles && sel.game.triangles.game;
    const saved = Object.keys(app.presets.saved || {});
    const files = exFiles(o, m);
    return `<div class="opt"><span>Format</span>${opt('formats', [['glb', 'GLB'], ['fbx', 'FBX'], ['obj', 'OBJ'], ['stl', 'STL'], ['blend', '.blend']], true)}</div>
      <div class="opt"><span>Units</span>${opt('unit', [['m', 'm'], ['cm', 'cm'], ['mm', 'mm']])}</div>
      <div class="opt"><span>Up axis</span>${opt('up', [['Y', 'Y'], ['Z', 'Z']])}</div>
      <div class="opt"><span>Pivot</span>${opt('pivot', [['base', 'Base centre'], ['centre', 'Centre'], ['origin', 'Origin']])}</div>
      <div class="opt"><span>Parts</span>${opt('parts', [['one', 'One mesh'], ['separate', 'Separate']])}</div>
      <div class="opt"><span>Motion</span><span class="o"><button class="${o.motion ? 'on' : ''}" data-act="ex-flag" data-key="motion" data-val="1">Keep</button><button class="${o.motion ? '' : 'on'}" data-act="ex-flag" data-key="motion" data-val="0">Leave out</button></span></div>
      <div class="opt"><span>Materials</span>${opt('materials', [['plain', 'Plain'], ['baked', 'Baked'], ['procedural', 'Procedural'], ['none', 'None']])}</div>
      <div class="opt"><span>Textures</span>${opt('texture', [[512, '512'], [1024, '1K'], [2048, '2K'], [4096, '4K']])}</div>
      <div class="opt"><span>Detail levels</span>${opt('lods', LOD_TRI.map((r, l) => [l, 'LOD' + l + (tri ? ' · ' + num(Math.round(tri * r)) : '')]), true)}</div>
      <div class="opt"><span>Collision</span>${opt('collision', [['none', 'None'], ['box', 'Box'], ['hulls', 'Convex']])}</div>
      <div class="opt"><span>File name</span><span class="o"><input type="text" id="ex-name" value="${esc(o.name || '{model}_{lod}')}" spellcheck="false" aria-label="File name pattern, with {model} and {lod}"></span></div>
      <div class="opt"><span>Also include</span><span class="o">${flag('thumbnail', 'Thumbnail')}${flag('renders', 'Review renders')}</span></div>
      ${saved.length ? `<div class="opt"><span>My presets</span>${opt('preset', saved.map(p => [p, p]))}</div>` : ''}
      <p class="help">Baked draws brick, grain and wear into picture files, so they show in any engine. It runs Blender and takes a minute or more on a big model.</p>
      <div class="lbl">You get · ${files.length} file${files.length === 1 ? '' : 's'}</div><div class="xfiles">${files.map(f => `<div><span>${esc(f)}</span><span></span></div>`).join('')}</div>
      ${s.saving ? `<div class="mychange"><input id="ex-preset-name" maxlength="40" placeholder="Name this preset" aria-label="Preset name"><button class="bt sm p" data-act="ex-save-ok">Save</button><button class="bt sm" data-act="ex-save">Cancel</button></div>` : '<button class="bt sm" data-act="ex-save" style="margin-top:8px">Save as my preset</button>'}`;
  }
  function renderExport() {
    const m = app.data.model, el = byId('ex-side'), foot = byId('ex-foot');
    if (!el) return;
    const sel = m && selectedVersion();
    if (!m || !sel) { setHtml(el, `<div class="empty">${m ? 'Nothing to export yet. The files show here when the first version is built.' : ''}</div>`); setHtml(foot, ''); return; }
    if (app.mode !== 'export') return;   // drawn when Export opens; the options are kept meanwhile
    loadPresets();
    const d = sel.downloads || {}, g = sel.game, t = (g && g.triangles) || {};
    const std = FILES.filter(f => d[f[0]]).map(f => fileRow(d[f[0]], f[1], f[2])).join('');
    const tri = n => (n != null ? num(n) + ' triangles' : '');
    const game = g ? [['game', 'Game GLB', [tri(t.game), g.budget ? 'limit ' + num(g.budget) : ''].filter(Boolean).join(' · ')], ['lod1', 'LOD1', tri(t.LOD1) || 'Half the detail'],
                      ['lod2', 'LOD2', tri(t.LOD2) || 'A fifth of the detail'], ['collision', 'Collision', 'One box']].filter(f => g.files[f[0]]).map(f => fileRow(g.files[f[0]], f[1], f[2])).join('') : '';
    const size = g && g.size ? g.size.map(n => Number(n).toFixed(2)).join(' × ') + ' m' : '';
    const nReady = Object.keys(d).length + (g ? Object.keys(g.files).length : 0);
    const ready = fold('ex-ready', 'Made with every build', `${nReady} file${nReady === 1 ? '' : 's'}`, `${std || '<p class="mu">This version has no files yet.</p>'}
        ${d.glb ? `<button class="dl-row" data-act="v-dl-paint"><span class="dl-name b5">Recoloured</span><span class="mu grow ell">GLB with the colours you set in the view</span>${MG.icon('download', 'mu')}</button>` : ''}
        ${game ? game + `<p class="help">${[size, 'pivot at the centre of the base', 'real-world scale'].filter(Boolean).join(' · ')}${g.reduced ? ' · detail was reduced to fit the limit' : ''}.</p>` : ''}
        ${sel.export && std ? `<a class="bt sm" href="${esc(sel.export)}" download>${MG.icon('download')}All of it · zip</a>` : ''}`);
    const head = `<b class="ph">Export ${esc(sel.id)}</b><div class="mu">${sel.state === 'scored' ? 'Pick where it is going. Everything else is set for you.' : sel.state === 'building' ? 'Still building: the files come when it is done.' : 'This version did not build.'}</div>`;
    if (sel.state !== 'scored' || !app.handlers.exportVersion) {
      setHtml(el, head + (sel.state === 'scored' ? '<p class="mu">Export with options needs the engine running.</p>' : '') + ready);
      setHtml(foot, '');
      return;
    }
    const s = exState(m), o = s.opts;
    if (!o) { setHtml(el, head + '<p class="mu">Loading the presets…</p>' + ready); setHtml(foot, ''); return; }
    const builtin = Object.keys(app.presets.builtin || {});
    const fmt = p => { const x = app.presets.builtin[p]; return x && x.formats ? x.formats.map(f => f === 'blend' ? '.blend' : f.toUpperCase()).join(' + ') : ''; };
    const past = s.list || [];
    setHtml(el, head + `<div class="presets">${builtin.map(p => `<button class="${o.preset === p ? 'on' : ''}" data-act="ex-opt" data-key="preset" data-val="${esc(p)}">${esc(p)}<span>${esc(fmt(p))}</span></button>`).join('')}</div>
      <div class="recipe">${recipe(o).map(r => `<div class="rr"><span>${r[0]}</span><span>${esc(r[1])}</span></div>`).join('')}${o.preset === 'custom' ? '<div class="rr"><span>Preset</span><span>Custom</span></div>' : !builtin.includes(o.preset) ? `<div class="rr"><span>Preset</span><span>${esc(o.preset)}</span></div>` : ''}</div>
      ${s.busy ? '<div class="xbusy"><span class="live-dot" aria-hidden="true"></span>Blender is making the files. You can keep working.</div>' : ''}
      ${fold('ex-custom', 'Change the details', 'files, levels, surface', exportDetails(m, sel, s, o))}
      ${fold('ex-past', 'Earlier exports', s.list == null ? '…' : String(past.length), s.list == null ? '<p class="mu">Loading…</p>' : past.length ? past.map(r => `<div class="xrec"><div class="row between"><b>${esc(r.version ? 'v' + String(r.version).replace(/^v/, '') : '')} · ${esc(r.preset)}</b><span class="mu">${esc(MG.clock ? MG.clock(r.created) : r.created)}</span></div>
          <div class="xfiles">${(r.files || []).map(f => `<a href="${esc(f.url)}" download><span>${esc(f.name)}</span><span>${kb(f.bytes || 0)}</span></a>`).join('')}</div>
          <div class="row"><a class="bt sm" href="${esc(r.zip)}" download>${MG.icon('download')}Zip</a><button class="bt sm" data-act="ex-send" data-id="${esc(r.id)}">${MG.icon('folder')}Send to folder</button></div></div>`).join('') : '<p class="mu">None yet. Each export you build is kept here.</p>')}
      ${ready}`);
    setHtml(foot, `<button class="bt" data-act="ex-send-now"${s.busy ? ' disabled' : ''}>${MG.icon('folder')}Send to folder</button><button class="bt p" data-act="ex-download"${s.busy ? ' disabled' : ''}>${MG.icon('download')}${s.busy ? 'Exporting…' : 'Download'}</button>`);
  }
  // Open Export, with a preset picked when one is named (the chat's /export Unity).
  function openExport(target) {
    showView('studio');
    setMode('export');
    const m = app.data.model;
    if (target && m && app.presets) {
      const name = Object.keys(Object.assign({}, app.presets.builtin, app.presets.saved)).find(k => k.toLowerCase() === String(target).toLowerCase());
      if (name) { exState(m).opts = presetOpts(name); renderExport(); }
    }
    return true;
  }
  app.openExport = openExport;

  const SHOT_KINDS = { all: 'All', render: 'Renders', close: 'Close-ups', compare: 'Before / after' };
  function shotsOf(model, versions) {
    const out = [];
    versions.forEach((v, i) => {
      (v.pictures || []).forEach(p => out.push({ ...p, version: v.id, project: model.project, model: model.name, created: v.created }));
      const older = versions.slice(i + 1).find(x => (x.pictures || []).length || x.thumb);
      const b = samePic(v, 'turntable_00.png'), a = older && samePic(older, b ? fileOf(b.url) : 'turntable_00.png');
      if (a && b) out.push({ kind: 'compare', name: older.id + ' → ' + v.id, version: v.id, project: model.project, model: model.name, pair: [a.url, b.url], created: v.created });
    });
    return out;
  }
  function openShot(i) {
    const s = (app.shotList || [])[i];
    if (!s) return;
    const lb = byId('lightbox');
    if (!lb) return;
    const words = { render: 'Review render', close: 'Close-up', compare: 'Before / after' };
    lb.innerHTML = `<div class="lb-wrap"><div class="lb-pic${s.pair ? ' pair' : ''}">${(s.pair || [s.url]).map(u => `<img src="${esc(u)}" alt="">`).join('')}</div>
      <aside><div class="h" dir="auto">${esc(s.name)}</div><dl class="kvs"><dt>Model</dt><dd>${esc(s.model)}</dd><dt>Version</dt><dd>${esc(s.version)}</dd><dt>Kind</dt><dd>${esc(words[s.kind] || s.kind)}</dd>${s.created ? `<dt>Made</dt><dd>${esc(String(s.created).slice(0, 16).replace('T', ' '))}</dd>` : ''}</dl>
        <button class="bt p" data-act="open-version" data-project="${esc(s.project || '')}" data-v="${esc(s.version)}">Open ${esc(s.version)} in the viewer</button>
        ${s.pair ? '' : `<button class="bt" data-act="shot-copy" data-i="${i}">${MG.icon('copy')}Copy picture</button><a class="bt" href="${esc(s.url)}" download>${MG.icon('download')}Download</a>${window.MGChat ? `<button class="bt" data-act="shot-attach" data-i="${i}">${MG.icon('paperclip')}Attach to chat</button>` : ''}`}
        <span class="grow"></span><button class="bt" data-act="lb-close">Close</button></aside></div>`;
    openLayer('lightbox');
  }
  async function shotAct(a, b) {
    const s = (app.shotList || [])[+b.dataset.i];
    if (!s) return;
    if (a === 'shot-copy') {
      try {
        const blob = await (await fetch(s.url)).blob();
        await navigator.clipboard.write([new ClipboardItem({ [blob.type]: blob })]);
        toast('Copied the picture');
      } catch (e) { toast('Could not copy: ' + e.message); }
    } else if (a === 'shot-attach') {
      // the picture goes up as a reference image, as if you had attached it yourself
      closeLayer('lightbox'); MODAL.forEach(closeLayer);
      showView('studio');
      chatCall('open');
      try {
        const blob = await (await fetch(s.url)).blob();
        const file = new File([blob], fileOf(s.url) || 'render.png', { type: blob.type || 'image/png' });
        chatCall('attach', [file]);
      } catch (e) { toast('Could not attach: ' + e.message); }
    }
  }

  // ---- the studio floor: folded in Build; it can cover the whole studio -------------------------
  function relayout() {
    if (!app.studio) return;
    app.studio.setInsets(floorIsBig() ? { l: 12, r: 12, t: 52, b: 52 } : { l: 6, r: 6, t: 6, b: 44 });
  }
  const floorIsBig = () => { const f = byId('floor'); return !!(f && f.classList.contains('big')); };
  const floorOpen = () => isOn('#fold-floor') || floorIsBig();
  function showFloor(open) {
    const f = byId('fold-floor');
    if (!f) return;
    f.classList.toggle('open', !!open);
    const b = byId('floor-tog');
    if (b) b.setAttribute('aria-expanded', String(!!open));
    if (!open && floorIsBig()) floorBig(false);
    savePref('floor', !!open);
    if (open && app.studio) requestAnimationFrame(() => { relayout(); app.studio.fit(); });
  }
  function floorBig(big) {
    const f = byId('floor');
    if (!f) return;
    big = big == null ? !f.classList.contains('big') : big;
    if (big) {
      showView('studio');
      if (app.mode !== 'build') setMode('build');
      const host = byId('v-studio');
      if (host && f.parentElement !== host) host.appendChild(f);
    } else {
      const home = $('#fold-floor .fb');
      if (home && f.parentElement !== home) home.appendChild(f);
    }
    f.classList.toggle('big', big);
    const btn = byId('floor-big-btn');
    if (btn) { btn.innerHTML = MG.icon(big ? 'collapse' : 'expand'); btn.title = big ? 'Back to the panel' : 'The studio floor over the whole studio'; btn.setAttribute('aria-label', btn.title); }
    if (app.studio) requestAnimationFrame(() => { relayout(); app.studio.fit(); });
  }
  app.relayout = relayout;

  // How far a run is, in words: "step 2 of 9 · 18% · ~4 min left", and how it ended.
  function etaWords(s) {
    if (s == null) return '';
    if (s < 60) return 'under a minute left';
    const m = Math.round(s / 60);
    return m < 60 ? `~${m} min left` : `~${Math.floor(m / 60)} h ${m % 60} min left`;
  }
  function runProgress(run) {
    const n = run.steps.length, done = run.steps.filter(s => s.state === 'done').length;
    const failed = run.steps.find(s => s.state === 'failed');
    const pos = Math.min(done + (run.current ? 1 : 0), n) || 1;
    const percent = run.percent != null ? run.percent : Math.round(100 * done / Math.max(n, 1));
    const outcome = failed ? 'failed at ' + failed.label : run.finished ? 'done' : run.busy ? (run.current || 'working') : 'interrupted';
    const parts = run.busy ? [run.round, `step ${pos} of ${n}`, percent + '%', etaWords(run.eta_s)] : [run.round, `${done} of ${n} steps`];
    return { pos, n, done, percent, outcome, eta: run.busy ? etaWords(run.eta_s) : '', line: parts.filter(Boolean).join(' · ') };
  }
  function currentRun() { return MG.state && MG.state.runs && MG.state.runs[0] || null; }
  app.currentRun = currentRun;

  function allEvents() {
    const ev = [];
    if (app.studio) app.studio.agents().forEach(w => (w.data.calls || []).forEach(c => ev.push({ at: c.at, cast: w.castId, tool: c.tool, text: c.text, ok: c.ok, live: w.state === 'working' && c === w.data.calls[w.data.calls.length - 1], need: c.tool === 'ask_human' && w.state === 'waiting' })));
    app.feed.forEach(f => ev.push(f));
    return ev.sort((a, b) => String(b.at).localeCompare(String(a.at)));
  }
  function eventRow(e) {
    const tag = e.need ? '<span class="xs st st-waiting">needs you</span>' : e.ok === false ? '<span class="xs st st-failed">failed</span>' : e.live ? '<span class="xs st st-working">live</span>' : e.kind === 'handoff' ? MG.icon('arrow-right', 'mu') : MG.icon('check', 'mu');
    return `<div class="ev">${e.cast ? MG.portrait(e.cast, 22) : '<span class="pt-blank"></span>'}<span class="xs mu tm">${MG.clock(e.at)}</span>${e.tool ? `<code>${esc(e.tool)}</code>` : ''}<span class="grow ell" dir="auto" title="${esc(e.text || '')}">${esc(e.text || '')}</span>${tag}</div>`;
  }
  function renderActivity() { setHtml(byId('activity'), `<div class="evs">${allEvents().slice(0, 24).map(eventRow).join('') || '<div class="empty">Tool calls from every team member stream in here.</div>'}</div>`); }

  function renderStatus() {
    const ws = app.studio ? app.studio.agents() : [];
    const builders = ws.filter(w => w.role === 'builder' && w.state === 'working').length;
    const live = app.source === 'Live';
    const run = currentRun(), busy = !!(run && run.busy);
    const chip = byId('st-chip');
    if (chip) chip.innerHTML = `<span class="sq ${live ? 's-done' : 's-working'}"></span>${live ? 'live' : app.source === 'Demo data' ? 'demo' : esc(app.source.toLowerCase())}${busy ? ' · building ' + esc(run.model || run.title) : builders ? ' · ' + builders + (builders > 1 ? ' builders' : ' builder') + ' running' : ''}`;
    renderHealthDot(); renderInboxDot();
    if (isOn('#health')) renderHealth();
  }

  // Announce what matters to you, once. A question shows a dot and a toast; nothing opens over your work.
  function transitions() {
    if (!app.studio) return;
    app.studio.agents().forEach(w => {
      const before = app.prev[w.id];
      if (before && before !== w.state) {
        const name = MG.displayName(app.studio, w);
        if (w.state === 'waiting' && w.data.question) {
          if (!window.MGChat) toast(name + ' needs your answer', 'Answer', () => openInbox('needs'), w.castId);
          notify(w.role === 'director' ? 'Hange needs your decision' : name + ' needs your answer', firstSentence(w.data.question.text));
        }
        else if (w.state === 'waiting') toast(name + ' needs you', 'Answer', () => openAgent(w.id), w.castId);
        else if (w.state === 'failed') toast(name + ' failed: ' + (w.data.doing || 'see details'), 'Details', () => openAgent(w.id), w.castId);
        else if (w.state === 'done' && w.role === 'critic') toast(name + ' finished the review', 'View review', () => { showView('studio'); setMode('review'); }, w.castId);
      }
      app.prev[w.id] = w.state;
    });
  }
  const firstSentence = text => (String(text || '').split(/(?<=[.?!])\s/)[0] || '').replace(/[.]$/, '');

  function openAgent(id) {
    const w = app.studio.find(id);
    if (!w) return;
    if (w.role === 'director') { chatCall('open'); return; }
    showFloor(true);
    floorBig(true);
    app.studio.select(w.id);
    app.panel.open(w.id);
  }
  app.openAgent = openAgent;

  // ---- Windows notifications: a version is ready, or a question waits ---------------------
  // Only while this page is open, only when you are looking at another window, and only when
  // the setting is on. The browser asks for permission once, on the first click in the page.
  const notifyOn = () => !app.data.settings || app.data.settings.notifications !== false;
  function askNotifyPermission() {
    if (!('Notification' in window) || Notification.permission !== 'default' || !notifyOn()) return;
    try { Notification.requestPermission().then(renderNotifyState); } catch (e) { /* not available */ }
  }
  function notify(title, body) {
    if (!('Notification' in window) || Notification.permission !== 'granted' || !notifyOn()) return;
    if (document.visibilityState === 'visible' && document.hasFocus()) return;
    try {
      const n = new Notification(title, { body: body || '', tag: 'modelgen-' + title });
      n.onclick = () => { window.focus(); n.close(); };
    } catch (e) { /* not available */ }
  }
  app.notify = notify;
  function renderNotifyState() {
    const line = $('#set-notify-state'), sq = $('#set-notify-sq');
    if (!line) return;
    const p = 'Notification' in window ? Notification.permission : 'unsupported';
    line.textContent = { granted: 'Allowed', denied: 'Blocked in the browser settings', default: 'Asks on your next click', unsupported: 'Not available in this browser' }[p];
    sq.className = 'sq ' + (p === 'granted' ? 's-done' : p === 'denied' ? 's-failed' : 's-idle');
  }

  // ---- the workspace -------------------------------------------------------------------------
  // The viewer element is made once and kept, so the 3D view survives every redraw. It fills the
  // studio's centre and moves over the whole studio for the large view (V), or full screen.
  const VIEW_HINT = '';
  const STUCK = ['failed', 'stopped', 'interrupted'];
  const modelKey = m => (m ? m.project || m.name : null);
  const buildingVersion = m => visibleVersions(m).find(v => v.state === 'building') || null;
  const acceptedId = m => (m ? m.accepted || ((m.versions || []).find(v => v.accepted) || {}).id || null : null);
  // The open model's run, when the engine's current run is this model's.
  function runOf(m) {
    const run = currentRun();
    return run && m && (!run.project || !m.project || run.project === m.project) ? run : null;
  }
  // The version the 3D view shows: the one being built while Build is open, else the selected one.
  function shownVersion() {
    const m = app.data.model;
    if (!m) return null;
    return (app.mode === 'build' && buildingVersion(m)) || selectedVersion();
  }

  function viewerSkeleton() {
    if (byId('viewer') || !byId('viewer-slot')) return;
    // the label hides when the view is narrow (CSS), so each button also carries its name as aria-label
    const tool = (act, icon, label, extra) => `<button data-act="${act}" aria-label="${label}"${extra || ''}>${MG.icon(icon)}<span class="tl">${label}</span></button>`;
    byId('viewer-slot').innerHTML = `<div class="viewer" id="viewer"><div class="viewer-mount" id="viewer-mount"></div><div class="viewer-still" id="viewer-still"></div>
          <div class="tools viewer-tools" role="toolbar" aria-label="Viewer">
            ${tool('v-pop', 'cube', 'Views', ' data-vpop="views" aria-haspopup="true" aria-expanded="false" title="Camera views (1 to 6)"')}
            ${tool('v-pop', 'shading', 'Display', ' data-vpop="display" aria-haspopup="true" aria-expanded="false" title="Shaded, clay, wireframe, X-ray"')}
            ${tool('v-pop', 'sun', 'Lighting', ' data-vpop="scene" aria-haspopup="true" aria-expanded="false" title="Light, brightness and background"')}
            ${tool('v-measure', 'measure', 'Measure', ' aria-pressed="false" title="Click two points on the model"')}
            ${tool('v-compare', 'split', 'Compare', ' aria-pressed="false" title="Wipe between the pictures of this version and the one before"')}
            ${tool('v-shot', 'camera', 'Snapshot', ' title="Save a picture of the view"')}
            <span class="sep"></span>
            ${tool('v-pop', 'dots', 'More', ' data-vpop="more" aria-haspopup="true" aria-expanded="false" title="More viewer tools"')}
          </div>
          <div class="vpop" id="vpop" role="dialog" aria-label="View options"></div>
          <aside class="viewer-drawer" id="viewer-drawer" aria-label="Model and parts"></aside>
          <div class="viewer-sel" id="viewer-sel"></div>
          <div class="viewer-foot"><div id="viewer-live"></div><div id="viewer-readout"></div><span class="viewer-hint" id="viewer-hint"></span></div>
        </div>`;
    bindViewerUi();
  }
  function placeViewer() {
    const v = byId('viewer');
    if (!v || vs.big || isFull()) return;
    const host = byId('viewer-slot');
    if (host && v.parentElement !== host) { closePop(); host.appendChild(v); }
  }
  const fileOf = url => String(url || '').split('?')[0].split('/').pop();
  function prevVersion(m, sel) {
    const list = (m.versions || []).filter(v => (v.pictures || []).length || v.thumb);
    const i = list.findIndex(v => v.id === sel.id);
    return i >= 0 ? list[i + 1] || null : null;   // newest first: the next one is older
  }
  // The same render of another version: matched by file name, else its first turntable view.
  function samePic(v, name) {
    const pics = (v && v.pictures) || [];
    return pics.find(p => fileOf(p.url) === name) || pics.find(p => p.kind === 'render') || (v && v.thumb ? { url: v.thumb, name: 'turntable' } : null);
  }
  function pairOf(m, sel, name) {
    const prev = prevVersion(m, sel);
    if (!prev) return null;
    const b = samePic(sel, name), a = samePic(prev, b ? fileOf(b.url) : name);
    return a && b ? { a: { ...a, version: prev.id }, b: { ...b, version: sel.id } } : null;
  }
  function reviewOf(m, sel) {
    if (sel && sel.review) return sel.review;
    if (m.review && (!sel || m.review.version === sel.id)) return m.review;   // demo data
    return null;
  }

  function renderWorkspace() {
    viewerSkeleton();
    const m = app.data.model;
    autoMode();
    // a picture or compare belongs to one version: another version or model goes back to 3D
    const picKey = m ? modelKey(m) + '/' + ((selectedVersion() || {}).id || '') : '';
    if (picKey !== app.picKey) { app.picKey = picKey; if (app.sp) closeShotPop(); if (app.cmp) setCompare(null); }
    renderRail(); renderVers(); renderAbout(); renderBuild(); renderReview(); renderExport(); renderRunbar(); renderStage(); renderCompare();
    if (isOn('#lb')) renderGrid();
    if (!m) { setBig(false); placeViewer(); syncViewer(null); return; }
    placeViewer();
    const shown = shownVersion(), bv = buildingVersion(m);
    syncViewer(shown, m);
    if (shown && bv && bv.id !== shown.id) setText('#viewer-hint', bv.id + ' is building · showing ' + shown.id);
  }
  app.renderInspector = app.renderWorkspace = renderWorkspace;

  let viewerUrl = null;
  let viewerLiveOf = null;     // the version whose Live step the viewer shows, else null
  let viewerMounting = null;   // shared, so renders that overlap while it starts make one viewer, not two
  // While a version builds, Live shows the newest step the team built in Blender (a part on its
  // own, the assembly, or the model with its materials), or the step picked in the live chip.
  function liveStep(sel) {
    const L = sel && sel.state === 'building' ? sel.live : null;
    if (vs.liveFor !== (sel && sel.id)) { vs.liveFor = sel && sel.id; vs.livePin = null; }
    if (!L || !vs.live) return null;
    return (vs.livePin && L.steps.find(s => s.key === vs.livePin)) || L.latest;
  }
  function renderLiveChip(sel, step) {
    const el = $('#viewer-live');
    if (!el) return;
    const L = sel && sel.state === 'building' ? sel.live : null;
    const html = step && L ? `<div class="vchip row live-chip"><span class="live-dot" aria-hidden="true"></span><span class="b5">Live</span>
      <select class="live-pick xs" data-vlive aria-label="Build step to show">
        <option value=""${vs.livePin ? '' : ' selected'}>Newest · ${esc(L.latest.label)}</option>
        ${L.steps.slice().reverse().map(s => `<option value="${esc(s.key)}"${vs.livePin === s.key ? ' selected' : ''}>${esc(s.label)}</option>`).join('')}
      </select></div>` : '';
    if (el.innerHTML !== html) el.innerHTML = html;   // unchanged: leave it, so an open picker stays open
  }

  async function syncViewer(sel, m) {
    const still = $('#viewer-still'), hint = $('#viewer-hint');
    if (!still) return;
    const building = !!(sel && sel.state === 'building');
    $('#viewer').classList.toggle('building', building);
    pressed('v-live', vs.live);
    const step = liveStep(sel);
    renderLiveChip(sel, step);
    const glb = step ? step.url : sel && sel.glb;
    if (glb && app.handlers.mountViewer && !app.viewerFailed) {
      try {
        if (!app.viewer) app.viewer = await (viewerMounting = viewerMounting || app.handlers.mountViewer($('#viewer-mount')).then(v => { wireViewer(v); return v; }));
        if (viewerUrl !== glb) {
          // the step after a Live step of this same version keeps the camera the person set
          const keepView = !!(viewerLiveOf && viewerLiveOf === sel.id);
          viewerUrl = glb; viewerLiveOf = step ? sel.id : null;
          still.innerHTML = ''; still.classList.add('loading');
          app.viewer.setColourContext([m && m.name, m && m.kind, m && m.project].filter(Boolean).join(' '));
          vs.colourFor = null;
          await app.viewer.load(glb, { keepView });
          if (!step) loadColours(m, sel, glb);
        }
        still.classList.remove('loading');
        $('#viewer').classList.add('has-3d');
        hint.textContent = VIEW_HINT;
        return;
      } catch (e) {
        console.warn('viewer:', e);
        app.viewerFailed = true;
        viewerUrl = null;
      }
    }
    $('#viewer').classList.remove('has-3d');
    if (app.viewer) { app.viewer.clear(); viewerUrl = null; }
    if (vs.stats || vs.measure) {
      if (vs.measure && app.viewer) app.viewer.setMeasure(false);
      Object.assign(vs, { stats: null, parts: [], sel: null, isolated: null, measure: false, reading: null });
      closePop();
      renderViewerUi();
    }
    still.classList.remove('loading');
    still.innerHTML = sel ? MG.pic(sel, 300, m && m.kind) : '';
    hint.textContent = !sel ? '' : building ? (!vs.live ? 'Live is off · the 3D model appears when this version is built'
      : app.viewerFailed ? 'The 3D viewer could not start' : 'Live · the first part shows here as soon as a builder finishes it') : sel.thumb ? (app.viewerFailed ? 'The 3D viewer could not start · showing a render' : 'No 3D file for this version · showing a render') : '';
  }

  // ---- 3D view tools: views, display, lighting, dimensions, measure, parts, spin, screenshot,
  // the large view and full screen. vs mirrors what the viewer is doing. bg 'theme' is the page
  // theme's own backdrop until Dark or Light is picked.
  const vs = { mode: 'shaded', ortho: false, lighting: 'studio', exposure: 1, bg: 'theme', grid: true,
               dims: false, measure: false, spin: false, motion: false, play: false,
               live: loadPref('live', true), livePin: null, liveFor: null,
               big: false, drawer: false, pop: null, stats: null, parts: [], sel: null, isolated: null, reading: null, filter: '',
               paint: null, types: [], painting: false, colourFor: null };
  const has3d = () => !!(app.viewer && $('#viewer') && $('#viewer').classList.contains('has-3d'));
  const num = n => Number(n || 0).toLocaleString();
  const isFull = () => !!document.fullscreenElement && document.fullscreenElement === $('#viewer');
  const drawerShown = () => vs.drawer && (vs.big || isFull());

  function wireViewer(v) {
    v.on('load', d => {
      Object.assign(vs, { stats: d.stats, parts: d.parts, sel: null, isolated: null, reading: null,
                          motion: !!d.motion, play: !!d.playing });
      vs.paint = null; vs.types = v.getColourTypes();
      if (vs.pop === 'paint') closePop();
      renderViewerUi();
      if (drawerShown()) buildDrawer();
    });
    v.on('select', p => { vs.sel = p; renderViewerUi(); });
    v.on('paint', p => {
      vs.paint = p;
      if (!p && vs.pop === 'paint') closePop();   // nothing selected any more: the popover goes too
      renderSelChip();
      if (vs.pop === 'paint' && !vs.painting) renderPop();
    });
    v.on('colours', e => {
      vs.types = v.getColourTypes(); vs.parts = v.getParts();
      if (drawerShown()) renderPartList();
      if (e.user) saveColoursSoon(e.colours);
    });
    v.on('parts', list => { vs.parts = list; vs.isolated = v.getIsolated(); if (vs.sel) vs.sel = list[vs.sel.id] || null; renderViewerUi(); });
    v.on('measure', r => { vs.reading = r; renderReadout(); });
  }

  function pressed(act, on) {
    const b = $(`#viewer .viewer-tools [data-act="${act}"]`);
    if (b) { b.classList.toggle('on', !!on); b.setAttribute('aria-pressed', String(!!on)); }
  }
  function renderViewerUi() {
    const v = $('#viewer');
    if (!v) return;
    pressed('v-dims', vs.dims); pressed('v-measure', vs.measure); pressed('v-orbit', vs.spin); pressed('v-parts', drawerShown()); pressed('v-live', vs.live);
    v.classList.toggle('has-motion', vs.motion);
    const play = $('#viewer [data-act="v-play"]');
    if (play) { play.innerHTML = MG.icon(vs.play ? 'pause' : 'play'); play.title = vs.play ? 'Pause the motion' : 'Play the motion'; play.setAttribute('aria-label', play.title); play.setAttribute('aria-pressed', String(vs.play)); }
    const big = $('#v-big-btn');
    if (big) { big.innerHTML = MG.icon(vs.big ? 'collapse' : 'expand'); big.title = vs.big ? 'Back to the panel (V)' : 'Large view (V)'; big.setAttribute('aria-label', big.title); }
    const full = $('#v-full-btn');
    if (full) { full.classList.toggle('on', isFull()); full.title = isFull() ? 'Leave full screen' : 'Full screen'; full.setAttribute('aria-label', full.title); }
    v.classList.toggle('drawer-open', drawerShown());
    renderSelChip(); renderReadout();
    if (vs.pop === 'more') renderPop();
    if (drawerShown()) { if (!$('#vd-list')) buildDrawer(); else renderDrawerBody(); }
  }

  // The floating chip by the clicked part: colour, isolate, hide, ask the chat about it.
  function renderSelChip() {
    const el = $('#viewer-sel'), p = vs.sel, c = vs.paint;
    if (!el) return;
    if (app.cmp || (!p && !c)) { el.innerHTML = ''; el.hidden = true; return; }
    el.hidden = false;
    const at = vs.at || { x: el.parentElement ? el.parentElement.clientWidth / 2 : 300, y: 120 };
    el.style.left = at.x + 'px'; el.style.top = at.y + 'px';
    const name = c ? c.label : p.name;
    el.innerHTML = `<b class="ell">${esc(name)}</b>
      <button class="bt sm${vs.pop === 'paint' ? ' on' : ''}" data-act="v-pop" data-vpop="paint" aria-haspopup="true" aria-expanded="${vs.pop === 'paint'}" title="Colour what is selected">${c ? `<span class="sw-dot" style="--sw:${swatchBg(c.colour)}"></span>` : ''}Colour</button>
      ${p ? `<button class="bt sm" data-act="v-iso" data-part="${p.id}">${vs.isolated === p.id ? 'Show all' : 'Isolate'}</button>
      <button class="bt sm" data-act="v-eye" data-part="${p.id}">${p.visible ? 'Hide' : 'Show'}</button>` : ''}
      ${window.MGChat ? `<button class="bt sm p" data-act="v-ask" data-name="${esc(name)}">Ask about this</button>` : ''}
      <button class="ib sm" data-act="v-unselect" title="Clear the selection" aria-label="Clear the selection">${MG.icon('x')}</button>`;
  }
  function renderReadout() {
    const el = $('#viewer-readout');
    if (!el) return;
    if (!vs.measure) { el.innerHTML = ''; return; }
    const r = vs.reading;
    const text = !r || !r.points ? 'Click a point on the model' : r.points === 1 ? 'Click a second point' : `<b>${esc(r.text)}</b><span class="mu">· click to measure again</span>`;
    el.innerHTML = `<div class="vchip row">${MG.icon('measure', 'mu')}<span class="row">${text}</span><button class="icon-btn sm" data-act="v-measure" title="Stop measuring" aria-label="Stop measuring">${MG.icon('x')}</button></div>`;
  }

  // ---- the popovers under the toolbar --------------------------------------------------
  function openPop(kind, btn) {
    if (vs.pop === kind) { closePop(); return; }
    vs.pop = kind;
    if (app.viewer) app.viewer.setHighlightStyle(kind === 'paint' ? 'edges' : 'fill');
    const pop = $('#vpop');
    const vr = $('#viewer').getBoundingClientRect(), br = (btn && btn.isConnected ? btn : $('#viewer .viewer-tools') || $('#viewer')).getBoundingClientRect();
    renderPop();
    pop.classList.add('on');
    $$('#viewer [data-vpop]').forEach(b => b.setAttribute('aria-expanded', String(b.dataset.vpop === kind)));
    // under the button: the toolbar sits at the top of the view
    pop.style.bottom = 'auto'; pop.style.top = Math.max(8, br.bottom - vr.top + 6) + 'px';
    pop.style.left = Math.max(8, Math.min(br.left - vr.left, vr.width - pop.offsetWidth - 8)) + 'px';
    renderViewerUi();
  }
  function closePop() {
    if (vs.pop === 'paint' && app.viewer) app.viewer.setHighlightStyle('fill');
    vs.pop = null;
    const pop = $('#vpop');
    if (pop) pop.classList.remove('on');
    $$('#viewer [data-vpop]').forEach(b => b.setAttribute('aria-expanded', 'false'));
  }
  const seg = (key, cur, opts) => `<div class="vp-seg">${opts.map(([val, label, title]) => `<button class="${String(cur) === String(val) ? 'on' : ''}" data-act="v-set" data-key="${key}" data-val="${val}"${title ? ` title="${title}"` : ''}>${label}</button>`).join('')}</div>`;
  const check = (key, on, label) => `<label class="vp-check"><input type="checkbox" data-vin="${key}"${on ? ' checked' : ''}><span>${label}</span></label>`;
  const slider = (key, val, min, max, step, label, shown) => `<label class="vp-slider"><span class="row between"><span>${label}</span><span class="mu" id="vin-${key}">${shown}</span></span><input type="range" data-vin="${key}" min="${min}" max="${max}" step="${step}" value="${val}"></label>`;
  function statsHtml(s) {
    // the three sides in one unit, picked by the longest (as the dimension labels in the view)
    const u = Math.max(s.size.x, s.size.y, s.size.z) < 1 ? 'mm' : 'm';
    const f = app.viewer ? (x => app.viewer.formatLength(x, u)) : (x => x.toFixed(2) + ' m');
    return `<dl class="vstats"><dt>Triangles</dt><dd>${num(s.triangles)}</dd><dt>Vertices</dt><dd>${num(s.vertices)}</dd><dt>Parts</dt><dd>${num(s.parts)}</dd><dt>Meshes</dt><dd>${num(s.meshes)}</dd><dt>Materials</dt><dd>${num(s.materials)}</dd>
      <dt>Width</dt><dd>${f(s.size.x)}</dd><dt>Depth</dt><dd>${f(s.size.z)}</dd><dt>Height</dt><dd>${f(s.size.y)}</dd></dl>`;
  }
  function renderPop() {
    const pop = $('#vpop');
    if (!pop || !vs.pop) return;
    const k = vs.pop;
    if (k === 'views') {
      pop.innerHTML = `<div class="vp-h">View</div><div class="vp-grid">${[['front', 'Front', 1], ['back', 'Back', 2], ['left', 'Left', 3], ['right', 'Right', 4], ['top', 'Top', 5], ['iso', '3/4', 6]].map(([v, l, n]) => `<button class="vp-b" data-act="v-view" data-view="${v}"><span>${l}</span><kbd>${n}</kbd></button>`).join('')}</div>
        ${check('ortho', vs.ortho, 'Orthographic (no perspective)')}
        <div class="row vp-row"><button class="btn sm grow" data-act="v-fit">Fit to model</button></div>`;
    } else if (k === 'display') {
      pop.innerHTML = `<div class="vp-h">Display</div>${[['shaded', 'Shaded', 'Materials and colours'], ['clay', 'Clay', 'Plain grey, to judge the shape'], ['wire-shaded', 'Wireframe', 'The surface with the edges of every face'], ['xray', 'X-ray', 'See through to the inside']].map(([v, l, d]) => `<button class="menu-i${vs.mode === v ? ' on' : ''}" data-act="v-set" data-key="mode" data-val="${v}"><span class="vp-tick">${vs.mode === v ? MG.icon('check') : ''}</span><span class="grow"><span class="block">${l}</span><span class="xs mu">${d}</span></span></button>`).join('')}`;
    } else if (k === 'scene') {
      const shownBg = vs.bg === 'theme' ? themeBg() : vs.bg;
      pop.innerHTML = `<div class="vp-h">Light</div>${seg('lighting', vs.lighting, [['studio', 'Studio', 'Soft studio lamps, as the renders'], ['daylight', 'Daylight', 'Sun and blue sky'], ['dramatic', 'Dramatic', 'One strong lamp, deep shadows']])}
        ${slider('exposure', vs.exposure, 0.5, 2, 0.05, 'Brightness', Math.round(vs.exposure * 100) + '%')}
        <div class="vp-h">Background</div>${seg('bg', shownBg, [['dark', 'Dark'], ['light', 'Light']])}`;
    } else if (k === 'paint') {
      pop.innerHTML = paintPopHtml();
    } else if (k === 'more') {
      // a toggle carries a tick when it is on, so what it changed can be seen
      const it = (act, label, key, extra, on) => `<button class="menu-i${on ? ' on' : ''}" data-act="${act}"${extra || ''}${on == null ? '' : ` role="menuitemcheckbox" aria-checked="${!!on}"`}><span class="vp-tick">${on ? MG.icon('check') : ''}</span><span class="grow">${label}</span>${key ? `<span class="k">${key}</span>` : ''}</button>`;
      pop.innerHTML = `<div class="mh">Show</div>${it('v-grid', 'Grid', 'G', '', vs.grid)}${it('v-dims', 'Dimensions', '', '', vs.dims)}${it('v-parts', 'Parts list', '', '', drawerShown())}
        <div class="mh">Motion</div>${it('v-orbit', 'Spin', 'Space', '', vs.spin)}${vs.motion ? it('v-play', 'Play the motion', '', '', vs.play) : ''}${buildingVersion(app.data.model) ? it('v-live', 'Live build steps', '', '', vs.live) : ''}
        <div class="mh">Window</div>${it('v-big', 'Large view', 'V', '', vs.big)}${it('v-full', 'Full screen', 'F', '', isFull())}`;
    }
  }
  // the backdrop the page theme gives the view: dark or light
  function themeBg() {
    const el = $('#viewer-mount') || $('#viewer');
    const hex = el ? getComputedStyle(el).getPropertyValue('--viewer-bg').trim() : '';
    const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})/i.exec(hex);
    if (!m) return 'light';
    const [r, g, b] = m.slice(1).map(h => parseInt(h, 16));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b < 128 ? 'dark' : 'light';
  }
  function applySetting(key, val) {
    const v = app.viewer;
    if (!v) return;
    if (key === 'mode') { vs.mode = v.setDisplayMode(val); closePop(); }
    else if (key === 'lighting') vs.lighting = v.setLighting(val);
    else if (key === 'bg') vs.bg = v.setBackground(val);
    renderPop();
    renderViewerUi();
  }
  function applyInput(key, el) {
    const v = app.viewer;
    if (!v) return;
    const shown = $('#vin-' + key);
    if (key === 'ortho') vs.ortho = v.setOrtho(el.checked);
    else if (key === 'exposure') { vs.exposure = v.setExposure(+el.value); if (shown) shown.textContent = Math.round(vs.exposure * 100) + '%'; }
  }

  // ---- colouring: the popover, saving per version, the recoloured GLB -------------------
  const MIXED = 'conic-gradient(#e5675c, #f6c700, #7dbb4a, #4c7df7, #e5675c)';
  const swatchBg = hex => (hex && /^#[0-9a-f]{6}$/i.test(hex) ? hex : MIXED);
  function paintPopHtml() {
    const p = vs.paint, v = app.viewer;
    const head = `<div class="vp-head row between"><span class="vp-h">Colour</span><button class="icon-btn sm" data-act="v-pop-close" title="Close (Esc)" aria-label="Close the colour options">${MG.icon('x')}</button></div>`;
    const sw = (hex, title) => `<button class="vp-sw${p && p.colour === hex ? ' on' : ''}" data-act="v-paint" data-hex="${hex}" style="--sw:${hex}" title="${title || hex}" aria-label="Colour ${hex}"></button>`;
    const chips = vs.types.map(t => {
      const on = p && p.whole && p.types.length === 1 && p.types[0] === t.type && p.groups.length === t.count;
      return `<button class="vp-chip${on ? ' on' : ''}" data-act="v-paint-type" data-type="${esc(t.type)}" title="Select all of the ${esc(t.label.toLowerCase())}"><span class="sw-dot" style="--sw:${swatchBg(t.colour)}"></span>${esc(t.label)}</button>`;
    }).join('');
    const tip = '<div class="xs mu vp-tip">Click: its whole colour group · Alt+click: one piece · Ctrl+click: add more</div>';
    if (!p) return `${head}<div class="vp-chips">${chips}</div><div class="xs mu vp-tip">Click a part of the model, or a group above.</div>${tip}`;
    const own = p.suggestions.slice(0, p.groups.length);
    return `${head}<div class="vp-chips">${chips}</div>
      <div class="vp-sel row between"><span class="b5 ell">${esc(p.label)}</span><span class="xs mu">${p.pieces} piece${p.pieces === 1 ? '' : 's'}</span></div>
      <div class="vp-h">Suggested</div><div class="vp-sws">${p.suggestions.map(h => sw(h, own.includes(h) ? h + ' · its own colour' : h)).join('')}</div>
      <div class="vp-h">This model</div><div class="vp-sws">${v.getModelPalette().map(h => sw(h)).join('')}</div>
      <div class="vp-h">Custom</div><div class="row vp-custom"><input type="color" id="vp-picker" data-vpaint="picker" value="${p.colour || '#888888'}" aria-label="Pick any colour"><input class="vp-hex" id="vp-hex" data-vpaint="hex" value="${p.colour || ''}" placeholder="#rrggbb" maxlength="7" spellcheck="false" aria-label="Colour as hex"></div>
      <div class="row vp-row"><button class="btn sm grow" data-act="v-paint-reset"${p.changed ? '' : ' disabled'}>Reset</button><button class="btn sm grow" data-act="v-paint-reset-all"${p.any ? '' : ' disabled'}>Reset all</button></div>${tip}`;
  }

  const coloursUrl = t => `/api/projects/${encodeURIComponent(t.project)}/versions/${t.number}/colors`;
  async function loadColours(m, sel, glb) {
    if (!m || !m.project || !sel || sel.number == null) return;
    const target = { project: m.project, number: sel.number };
    try {
      const r = await fetch(coloursUrl(target));
      const saved = r.ok ? await r.json() : null;
      if (viewerUrl !== glb || !app.viewer) return;   // another version was opened meanwhile
      vs.colourFor = target;
      if (saved && (Object.keys(saved.groups || {}).length || Object.keys(saved.pieces || {}).length)) app.viewer.setColours(saved);
    } catch (e) { console.warn('colours:', e); }
  }
  let colourTimer = null;
  function saveColoursSoon(c) {
    const target = vs.colourFor;
    if (!target) return;
    clearTimeout(colourTimer);
    colourTimer = setTimeout(async () => {
      try {
        const r = await fetch(coloursUrl(target), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(c) });
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
      } catch (e) { toast('Could not save the colours: ' + e.message); }
    }, 500);
  }
  async function downloadColoured() {
    const m = app.data.model, sel = selectedVersion();
    const name = ((m && (m.project || m.name)) || 'model').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') + (sel ? '-' + sel.id : '') + '-colours.glb';
    try {
      const buf = await app.viewer.exportGlb();
      if (!buf) return;
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([buf], { type: 'model/gltf-binary' }));
      a.download = name;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10000);
      toast('Saved ' + name + (app.viewer.hasColours() ? '' : ' (no colours changed yet)'));
    } catch (e) { toast('Could not make the GLB: ' + e.message); }
  }

  // ---- the parts drawer (large view and full screen) -----------------------------------
  function buildDrawer() {
    const d = $('#viewer-drawer');
    if (!d) return;
    d.innerHTML = `<div class="vd-head row between"><span class="b5">Model</span><button class="icon-btn sm" data-act="v-parts" title="Close" aria-label="Close the parts list">${MG.icon('x')}</button></div>
      <div id="vd-stats"></div>
      <div class="vd-head row between"><span class="b5">Parts <span class="mu" id="vd-count"></span></span><button class="link xs" data-act="v-showall" id="vd-showall">Show all</button></div>
      <input class="vd-filter" id="vd-filter" placeholder="Filter parts" aria-label="Filter parts" value="${esc(vs.filter)}">
      <div class="vd-list" id="vd-list"></div>`;
    $('#vd-filter').addEventListener('input', ev => { vs.filter = ev.target.value; renderPartList(); });
    renderDrawerBody();
  }
  function renderDrawerBody() {
    if (!$('#vd-list')) return;
    $('#vd-stats').innerHTML = vs.stats ? statsHtml(vs.stats) : '<div class="xs mu">No 3D model is loaded.</div>';
    $('#vd-count').textContent = vs.parts.length || '';
    $('#vd-showall').hidden = !vs.parts.some(p => !p.visible);
    renderPartList();
  }
  function renderPartList() {
    const list = $('#vd-list');
    if (!list) return;
    const q = vs.filter.trim().toLowerCase();
    const rows = vs.parts.filter(p => !q || p.name.toLowerCase().includes(q));
    list.innerHTML = rows.length ? rows.map(p => {
      const iso = vs.isolated === p.id, on = vs.sel && vs.sel.id === p.id;
      return `<div class="vd-row${on ? ' on' : ''}${p.visible ? '' : ' off'}">
        <button class="icon-btn sm" data-act="v-eye" data-part="${p.id}" title="${p.visible ? 'Hide' : 'Show'} this part" aria-label="${p.visible ? 'Hide' : 'Show'} ${esc(p.name)}">${MG.icon(p.visible ? 'eye' : 'eye-off')}</button>
        <button class="sw-dot vd-dot" data-act="v-paint-part" data-vpop="paint" data-part="${p.id}" style="--sw:${swatchBg(p.colour)}" title="Colour ${esc(p.name)}" aria-label="Colour ${esc(p.name)}"></button>
        <button class="vd-name grow ell" data-act="v-pick" data-part="${p.id}" title="${esc(p.name)}">${esc(p.name)}</button>
        <span class="xs mu">${num(p.triangles)}</span>
        <button class="icon-btn sm${iso ? ' on' : ''}" data-act="v-iso" data-part="${p.id}" title="${iso ? 'Show all parts' : 'Show only this part'}" aria-label="${iso ? 'Show all parts' : 'Show only ' + esc(p.name)}">${MG.icon('target')}</button></div>`;
    }).join('') : `<div class="xs mu vd-none">${vs.parts.length ? 'No part matches.' : 'This model has no separate parts.'}</div>`;
    const sel = $('.vd-row.on', list);
    if (sel) sel.scrollIntoView({ block: 'nearest' });
  }

  // ---- large view, full screen, sizes ---------------------------------------------------
  function setBig(on) {
    on = !!on && !!app.data.model;
    const v = $('#viewer');
    if (!v || on === vs.big) return;
    if (isFull()) document.exitFullscreen();
    vs.big = on;
    if (on) { (byId('v-studio') || v.parentElement).appendChild(v); v.classList.remove('mini'); }
    v.classList.toggle('large', on);
    if (!on) placeViewer();
    if (!on) vs.drawer = false;
    closePop();
    renderViewerUi();
  }
  app.setBigViewer = setBig;
  function toggleFull() {
    const v = $('#viewer');
    if (isFull()) document.exitFullscreen();
    else if (v && v.requestFullscreen) v.requestFullscreen().catch(e => toast('Full screen is not available: ' + e.message));
  }
  function toggleMeasure(on) {
    vs.measure = app.viewer.setMeasure(on == null ? !vs.measure : on);
    vs.reading = null;
    renderViewerUi();
  }
  function screenshot() {
    const m = app.data.model, sel = selectedVersion();
    const name = ((m && m.name) || 'model').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') + (sel ? '-' + sel.id : '') + '.png';
    const a = document.createElement('a');
    a.href = app.viewer.screenshot();
    a.download = name;
    a.click();
    toast('Saved ' + name);
  }

  function bindViewerUi() {
    const v = $('#viewer');
    if (!v) return;
    v.addEventListener('input', ev => { const k = ev.target.dataset && ev.target.dataset.vin; if (k && ev.target.type === 'range') applyInput(k, ev.target); });
    v.addEventListener('change', ev => { const k = ev.target.dataset && ev.target.dataset.vin; if (k && ev.target.type === 'checkbox') applyInput(k, ev.target); });
    v.addEventListener('change', ev => { if (ev.target.matches('[data-vlive]')) { vs.livePin = ev.target.value || null; renderWorkspace(); } });
    // the colour picker and the hex box colour as they change, without redrawing the popover under the picker
    v.addEventListener('input', ev => {
      const k = ev.target.dataset && ev.target.dataset.vpaint;
      if (!k || !app.viewer) return;
      let hex = ev.target.value.trim().toLowerCase();
      if (hex && hex[0] !== '#') hex = '#' + hex;
      if (!/^#[0-9a-f]{6}$/.test(hex)) return;
      vs.painting = true;
      try { app.viewer.setColour(hex); } finally { vs.painting = false; }
      const other = $(k === 'picker' ? '#vp-hex' : '#vp-picker');
      if (other) other.value = hex;
    });
    v.addEventListener('change', ev => { if (ev.target.dataset && ev.target.dataset.vpaint && vs.pop === 'paint') renderPop(); });
    // where the last click on the model landed: the selection chip floats there
    const mount = $('#viewer-mount');
    if (mount) mount.addEventListener('pointerdown', ev => { const r = v.getBoundingClientRect(); vs.at = { x: ev.clientX - r.left, y: ev.clientY - r.top }; });
  }

  // Clicks on the viewer's tools; true when the action was one of them.
  function viewerAct(a, b) {
    if (!/^v-/.test(a)) return false;
    if (a === 'v-big') { setBig(!vs.big); return true; }
    if (a === 'v-compare') { if (app.cmp) setCompare(null); else setCompare(); return true; }
    if (a === 'v-ask') { const p = vs.sel, sel = shownVersion(); chatCall('open'); chatCall('askAbout', { name: b.dataset.name || (p && p.name), part: p ? p.id : null, version: sel ? sel.number : null }); return true; }
    if (vs.pop === 'more' && a !== 'v-pop') closePop();
    if (a === 'v-dl-paint' && !has3d()) { toast('The 3D view has no model to save yet'); return true; }
    if (a === 'v-full') { toggleFull(); return true; }
    if (a === 'v-pop') { openPop(b.dataset.vpop, b); return true; }
    if (a === 'v-pop-close') { closePop(); renderViewerUi(); return true; }
    if (a === 'v-live') {
      vs.live = !vs.live; vs.livePin = null; savePref('live', vs.live);
      toast(vs.live ? 'Live is on: each build step shows in 3D' : 'Live is off');
      renderWorkspace();
      return true;
    }
    if (!has3d()) { toast('The 3D view appears once a version is built'); return true; }
    const vw = app.viewer, part = b.dataset.part != null ? +b.dataset.part : null;
    if (a === 'v-view') { vw.setView(b.dataset.view, true); closePop(); }
    else if (a === 'v-fit') { vw.fit(true); closePop(); }
    else if (a === 'v-reset') { vw.reset(true); closePop(); }
    else if (a === 'v-set') applySetting(b.dataset.key, b.dataset.val);
    else if (a === 'v-grid') { vs.grid = vw.setGrid(!vs.grid); renderViewerUi(); }
    else if (a === 'v-dims') { vs.dims = vw.setDimensions(!vs.dims); renderViewerUi(); }
    else if (a === 'v-measure') toggleMeasure();
    else if (a === 'v-orbit') { vs.spin = vw.setAutoRotate(!vs.spin); renderViewerUi(); }
    else if (a === 'v-play') { vs.play = vw.setPlaying(!vs.play); renderViewerUi(); }
    else if (a === 'v-shot') screenshot();
    else if (a === 'v-parts') {
      if (!vs.big && !isFull()) { setBig(true); vs.drawer = true; }
      else vs.drawer = !vs.drawer;
      if (drawerShown()) buildDrawer();
      renderViewerUi();
    }
    else if (a === 'v-pick') vw.select(vs.sel && vs.sel.id === part ? null : part);
    else if (a === 'v-unselect') vw.select(null);
    else if (a === 'v-eye') { const p = vs.parts[part]; if (p) vw.setPartVisible(part, !p.visible); }
    else if (a === 'v-iso') { vw.isolate(part); vw.fit(true); }
    else if (a === 'v-showall') { vw.showAll(); vw.fit(true); }
    else if (a === 'v-paint') vw.setColour(b.dataset.hex);
    else if (a === 'v-paint-type') vw.selectType(b.dataset.type);
    else if (a === 'v-paint-reset') vw.resetColour();
    else if (a === 'v-paint-reset-all') vw.resetAllColours();
    else if (a === 'v-paint-part') { vw.select(part); if (vs.pop !== 'paint') openPop('paint', b); else renderPop(); }
    else if (a === 'v-dl-paint') { closeMenus(); downloadColoured(); }
    return true;
  }

  // ---- lightbox for renders and attached images ---------------------------------------
  function lightbox(src) {
    const lb = byId('lightbox');
    if (!lb) return;
    lb.innerHTML = `<button class="ib lb-x" data-act="lb-close" aria-label="Close">${MG.icon('x')}</button><img src="${esc(src)}" alt="">`;
    openLayer('lightbox');
  }

  // ---- updates, restart, settings ----------------------------------------------------------------
  function setUpdate(u) { app.update = u || null; renderInbox(); renderInboxDot(); if (isOn('#settings')) renderSettings(); }
  async function checkUpdate() {
    if (!app.handlers.updateCheck) return;
    try { setUpdate(await app.handlers.updateCheck()); toast(app.update.available ? `Version ${app.update.latest} is ready` : app.update.error ? 'Could not check: ' + app.update.error : 'ModelGen is up to date'); }
    catch (e) { toast('Could not check: ' + e.message); }
  }
  async function installUpdate(force) {
    if (!app.handlers.updateInstall || !app.update) return;
    if (!app.update.installed) { toast('This copy runs from its source folder, so it is not updated automatically.'); return; }
    try {
      const r = await app.handlers.updateInstall(!!force);
      if (r.action === 'confirm') { toast(`A build is running (${r.running.join(', ')}). What the team built so far is kept.`, 'Stop it and update', () => installUpdate(true)); return; }
      toast(`Updating to ${r.version}. ModelGen closes and starts again in a minute or two; this page reconnects by itself.`);
    } catch (e) { toast('Not updated: ' + e.message); }
  }
  app.setUpdate = setUpdate;
  async function restartServer(force) {
    if (!app.handlers.restart) return;
    try {
      const r = await app.handlers.restart(!!force);
      if (r.action === 'confirm') { toast(`Running now: ${r.running.join(', ')}. A build stops (what the team built is kept) and a job starts over.`, 'Restart anyway', () => restartServer(true)); return; }
      toast('Restarting ModelGen. This page reconnects by itself in a few seconds.');
    } catch (e) { toast('Not restarted: ' + e.message); }
  }
  async function saveSettings(change) {
    if (!app.handlers.saveSettings) return;
    try {
      const s = await app.handlers.saveSettings(change);
      app.data.settings = s;
      app.data.limits = { daily_usd: s.daily_usd, per_model_usd: s.per_model_usd };
      renderSettings();
      toast(s.warning || 'Saved');
    } catch (e) { toast('Not saved: ' + e.message); renderSettings(); }
  }

  // ---- Ctrl K: search and every command ------------------------------------------------------
  function baseCommands() {
    const m = app.data.model;
    const theme = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    const list = [
      { group: 'Review', label: m && selectedVersion() ? 'Accept ' + selectedVersion().id : 'Accept the selected version', kbd: 'A', top: 2, run: () => clickAct('accept') },
      { group: 'Review', label: 'Ask for a change', kbd: 'C', run: () => requestChange() },
      { group: 'Build', label: 'Build the next version', run: () => buildNext(false) },
      { group: 'Build', label: 'Stop the build', run: () => stopBuild() },
      { group: 'Export', label: 'Download the files of the selected version', run: () => exportSelected() },
      ...(app.presets ? Object.keys(app.presets.builtin || {}).map(p => ({ group: 'Export', label: 'Export for ' + p, top: p === 'Unity' ? 3 : 0, run: () => openExport(p) })) : []),
      ...MODES.map((t, i) => ({ group: 'Studio', label: 'Open ' + MG.cap(t), kbd: 'Alt ' + (i + 1), run: () => { showView('studio'); setMode(t); } })),
      { group: 'New', label: 'New model', kbd: 'N', run: () => newModel() },
      { group: 'Library', label: 'Models', run: () => openLibrary('models') },
      { group: 'Library', label: 'Parts library', run: () => openLibrary('parts') },
      { group: 'Library', label: 'Shots of every model', run: () => openLibrary('shots') },
      { group: 'Inbox', label: 'Inbox', run: () => openInbox('needs') },
      { group: 'Inbox', label: 'Show activity', top: 4, run: () => openInbox('act') },
      { group: 'Settings', label: 'Settings', run: () => openSettings() },
      { group: 'Settings', label: `Switch to ${theme} theme`, top: 5, run: () => setTheme(theme) },
      { group: 'Health', label: 'Connection and health', run: () => { const b = byId('healthBtn'); openMenu('health', b, 'right', renderHealth); checkHealth(); } },
      { group: 'View', label: 'Open or close the chat', kbd: 'Ctrl \\', run: () => chatCall('toggle') },
      { group: 'View', label: 'Compare with the version before', run: () => { showView('studio'); app.cmp ? setCompare(null) : setCompare(); } },
      { group: 'View', label: 'All pictures of this version', run: () => openGrid() },
      { group: 'View', label: 'About this model', run: () => openAbout() },
      { group: 'View', label: 'Studio floor over the studio', run: () => { showFloor(true); floorBig(true); } },
      { group: 'View', label: 'Toggle studio floor labels', kbd: 'L', run: () => toggleLabels() },
      { group: 'View', label: 'Toggle studio life', run: () => toggleLife() },
      { group: 'Help', label: 'Keyboard shortcuts', kbd: '?', top: 6, run: () => openLayer('keys') }
    ].filter(c => m || !['Review', 'Build', 'Export', 'Studio'].includes(c.group));
    const others = (app.data.models || []).filter(x => x.project && !(m && x.project === m.project)).slice(0, 12);
    others.reverse().forEach((x, i) => list.unshift({ group: 'Model', label: 'Open ' + x.name, hint: x.meta, top: i === others.length - 1 ? 1 : 0, run: () => selectProject(x.project) }));
    if (app.studio) app.studio.agents().filter(w => w.role !== 'director').forEach(w => list.push({ group: 'Team', label: 'Open ' + MG.displayName(app.studio, w), hint: MG.stateWord(w.state) + (w.data.doing ? ' · ' + w.data.doing : ''), run: () => openAgent(w.id) }));
    return list.concat(app.commands);
  }
  app.addCommands = list => { app.commands = app.commands.concat(list); };

  let cmdSel = 0, cmdItems = [];
  function openCmd() {
    openLayer('cmdk');
    const i = byId('cmd-input');
    if (i) { i.value = ''; cmdSel = 0; filterCmd(); i.focus(); }
    if (!app.presets) loadPresets().then(() => { if (isOn('#cmdk')) filterCmd(); });   // "Export for Unity"
  }
  function filterCmd() {
    const i = byId('cmd-input'), q = (i ? i.value : '').trim().toLowerCase();
    const all = baseCommands();
    // nothing typed: a short list, as in the design (the last model, accept, export, activity, theme, shortcuts)
    cmdItems = q ? all.filter(c => (c.label + ' ' + c.group + ' ' + (c.hint || '')).toLowerCase().includes(q)).slice(0, 40)
      : all.filter(c => c.top).sort((a, b) => a.top - b.top);
    cmdSel = Math.min(cmdSel, Math.max(0, cmdItems.length - 1));
    const list = byId('cmd-list');
    if (!list) return;
    list.innerHTML = cmdItems.map((c, k) => `<button class="${k === cmdSel ? 'on' : ''}" data-i="${k}"><span class="grow ell" dir="auto">${esc(c.label)}${c.hint ? `<span class="mu"> · ${esc(c.hint)}</span>` : ''}</span><span class="k">${esc(c.kbd || c.group)}</span></button>`).join('') || '<div class="empty">No matching command.</div>';
    const on = $('#cmd-list .on');
    if (on && on.scrollIntoView) on.scrollIntoView({ block: 'nearest' });
  }
  function runCmd(k) { const c = cmdItems[k]; closeLayer('cmdk'); if (c) c.run(); }

  function clickAct(act) { const b = $(`#decide [data-act="${act}"]`); if (b && !b.disabled) b.click(); }
  function toggleLabels() { if (!app.studio) return; const v = !app.studio.labels; app.studio.setLabels(v); const b = $('[data-act="labels"]'); if (b) b.classList.toggle('on', v); savePref('labels', v); }
  function toggleLife(force) {
    if (!app.studio) return;
    const v = force == null ? !app.studio.life : force;
    app.studio.setLife(v);
    const b = $('[data-act="life"]');
    if (b) { b.classList.toggle('on', v); b.innerHTML = MG.icon(v ? 'pause' : 'play'); b.title = v ? 'Pause studio life' : 'Resume studio life'; }
    savePref('life', v);
  }
  function savePref(k, v) { try { localStorage.setItem('mg-' + k, JSON.stringify(v)); } catch (e) { /* storage blocked */ } }
  function loadPref(k, d) { try { const v = localStorage.getItem('mg-' + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } }

  function selectProject(project, version) {
    setDraft(false);
    showView('studio');
    if (app.handlers.selectProject && project) app.handlers.selectProject(project, version);
    else if (version && app.data.model) { app.data.model.selected = version; renderWorkspace(); renderCrumb(); }
    return true;
  }
  app.selectProject = selectProject;

  function pickVersion(id) {
    const m = app.data.model;
    if (!m || !visibleVersions(m).some(v => v.id === id)) return false;
    m.selected = id;
    m.userPicked = true;
    closeMenus();
    setDraft(false);
    showView('studio');
    renderWorkspace(); renderCrumb();
    chatCall('onData', { model: m });
    return true;
  }
  app.pickVersion = pickVersion;
  // , and . step through the versions, oldest to newest.
  function stepVersion(d) {
    const m = app.data.model, list = visibleVersions(m).slice().reverse(), sel = selectedVersion();
    if (!sel || list.length < 2) return;
    const i = list.findIndex(v => v.id === sel.id), next = list[Math.max(0, Math.min(list.length - 1, i + d))];
    if (next && next.id !== sel.id) pickVersion(next.id);
  }
  // The chat's /compare a b: version numbers or ids; b, when given, becomes the selected version.
  app.compare = function (a, b) {
    const id = x => (x == null || x === '' ? null : /^v/.test(String(x)) ? String(x) : 'v' + x);
    showView('studio');
    if (id(b)) pickVersion(id(b));
    return setCompare(id(a) || undefined);
  };

  function exportSelected() {
    const sel = selectedVersion();
    if (sel && sel.export) { window.location.href = sel.export; return; }
    toast(sel ? 'Nothing to export for ' + sel.id + ' yet' : 'No model to export yet');
  }

  async function accept(project, number) {
    const m = app.data.model, sel = selectedVersion();
    project = project || (m && m.project);
    number = number != null ? number : sel && sel.number;
    if (!project || number == null) return;
    // Hange's own "accept it?" question for this version is answered, so the build loop knows
    const ask = (app.data.asks || []).find(q => q.project === project && (q.options || []).some(o => /^accept\b/i.test(o)));
    if (ask && app.handlers.answer) { await answerAsk({ dataset: { project, qid: ask.qid, agent: ask.agent || '', choice: ask.options.find(o => /^accept\b/i.test(o)) } }); return; }
    if (!app.handlers.accept) {   // the demo: mark it here, so Export opens as it does with the engine
      if (!m) return;
      m.versions.forEach(v => { v.accepted = v.number === number; });
      m.accepted = 'v' + number;
      toast('Accepted v' + number + '. Its files are in Export.');
      renderWorkspace(); renderCrumb();
      return;
    }
    try { await app.handlers.accept(project, number); toast('Accepted v' + number + '. Its files are in Export.'); app.finished = app.finished.filter(f => !(f.project === project && f.version === number)); renderInbox(); renderInboxDot(); }
    catch (e) { toast('Could not accept: ' + e.message); }
  }

  // Build the next version: from Review with what is ticked and your own changes, else with all.
  async function buildNext(fromReview) {
    const m = app.data.model, sel = selectedVersion();
    if (!m || !app.handlers.next) { toast(m ? 'Building needs the engine running' : 'No model is open'); return; }
    if (m.running) { toast('A build is running. Changes you send in the chat are queued for after it.'); return; }
    let items, comments;
    if (fromReview && sel && sel.plain && sel.plain.next) {
      items = ticked(sel).map(it => it.i);
      if (app.mine.length) comments = app.mine.join('\n');
      if (!items.length && !comments) { toast('Tick a change or add your own first'); return; }
    }
    try {
      if (fromReview && sel && !sel.base && sel.state === 'scored' && app.handlers.revert) await app.handlers.revert(m.project, sel.number);
      await app.handlers.next(m.project, items, comments);
      app.mine = []; app.addMine = false; if (sel) Object.keys(app.ticks).filter(k => k.startsWith(sel.id + ':')).forEach(k => delete app.ticks[k]);
      toast('The team starts the next version');
      setMode('build');
    } catch (e) { toast('Could not start: ' + e.message); }
  }

  async function stopBuild(queue) {
    const m = app.data.model;
    if (!m || !m.running || !app.handlers.stop) { toast('Nothing is being built right now'); return; }
    if (!queue && (m.queue || []).length) { app.stopAsk = true; renderBuild(); renderRunbar(); return; }
    app.stopAsk = false;
    try { await app.handlers.stop(m.project, queue || 'keep'); toast('Stopped the build of ' + m.name + (queue === 'drop' ? '; the queued changes are dropped' : '')); }
    catch (e) { toast('Could not stop: ' + e.message); }
    renderBuild(); renderRunbar();
  }

  async function retryBuild() {
    const m = app.data.model;
    if (!m || m.running || !app.handlers.retry) return;
    try { await app.handlers.retry(m.project); toast('Running the build of ' + m.name + ' again'); }
    catch (e) { toast('Could not try again: ' + e.message); }
  }

  async function deleteModel() {
    const m = app.data.model;
    app.delAsk = false;
    closeLayer('mmenu');
    if (!m || m.running || !app.handlers.deleteModel) return;
    try { await app.handlers.deleteModel(m.project); toast('Deleted ' + m.name); }
    catch (e) { toast('Could not delete: ' + e.message); }
  }

  // C: ask Hange for a change to the selected version (the next version starts from it).
  async function requestChange() {
    const m = app.data.model, sel = selectedVersion();
    if (m && sel && app.handlers.revert && !sel.base && sel.state === 'scored' && !m.running) {
      try { await app.handlers.revert(m.project, sel.number); toast('Your change will start from ' + sel.id); }
      catch (e) { toast('Could not start from ' + sel.id + ': ' + e.message); }
    }
    chatCall('open');
    chatCall('prefill', 'Change: ');
  }
  function openAbout() {
    showView('studio');
    const b = $('[data-act="about"]', byId('vinfo'));
    renderAbout();
    if (!isOn('#about')) { openLayer('about', b); placeAt(byId('about'), b, 'right'); }
  }

  // ---- the entry points ----------------------------------------------------------------------
  window.applyState = function (snapshot) {
    MG.state = snapshot || {};
    if (app.studio) app.studio.update(MG.state);
    if (app.panel) app.panel.refresh();
    renderBuild(); renderRunbar(); renderActivity(); renderStatus();
    autoMode(); renderDecide(); renderCrumb(); placeViewer(); renderPanels();
    transitions();
    if (app.view === 'library' && app.lib.tab === 'models') renderLibrary();
  };

  app.loadData = function (d) {
    d = d || {};
    const first = !app.loaded;
    app.loaded = true;
    // ClaudeIn is only probed by /api/health: keep the last probe over the page's "not checked yet"
    const probed = app.probed;
    Object.assign(app.data, d);
    if (probed && app.data.health) {
      const h = app.data.health = Object.assign({}, app.data.health);
      ['claudein', 'blender'].forEach(k => { if (probed[k] && (!h[k] || h[k].ok == null)) h[k] = probed[k]; });
    }
    if (!Array.isArray(app.data.asks)) app.data.asks = [];
    const key = modelKey(app.data.model);
    if (key !== app.modelFor) {
      const had = app.modelFor !== undefined;
      app.modelFor = key;
      app.mine = []; app.addMine = false; app.stopAsk = false;
      if (had) setDraft(false);
      chatCall('setModel', app.data.model ? app.data.model.project : null);
    }
    if (first) {
      chatCall('init', app);
      app.sideOpen = undefined;
      setSide(loadPref('side-open', true));
      if (loadPref('chat-shown', true)) chatCall('open', { focus: false }); else { const st = byId('v-studio'); if (st && st.classList) st.classList.add('chat-off'); }
      checkHealth(true);
      const s = app.data.settings || {};
      if (s.open_last === false) showView('library');
    }
    chatCall('onData', d);
    renderWorkspace(); renderCrumb(); renderStatus(); renderPanels();
    if (app.data.model && app.data.model.project) savePref('last-project', app.data.model.project);
    const shotsKey = (app.data.models || []).map(x => x.project + ':' + x.meta).join('|');
    if (shotsKey !== app.shotsKey) { app.shotsKey = shotsKey; app.shotsAll = null; }   // a new version: the Shots load again
    if (app.view === 'library') renderLibrary();
    if (isOn('#inbox')) renderInbox();
    if (isOn('#settings')) renderSettings();
    if (isOn('#about')) renderAbout();
    if (isOn('#mmenu')) renderModelMenu();
  };
  // A version finished while the page is open: it waits in the Inbox until accepted or opened.
  app.versionDone = function (project, data) {
    if (!data || data.version == null) return;
    app.finished = app.finished.filter(f => !(f.project === project && f.version === data.version))
      .concat({ project, version: data.version, score: (data.score / 10).toFixed(1), passed: !!data.passed, at: new Date().toISOString() }).slice(-10);
    renderInboxDot();
    if (isOn('#inbox')) renderInbox();
  };

  // ---- keys ------------------------------------------------------------------------------------
  // Escape closes the newest thing first: menus, popovers, drawers, the picture grid, the chat,
  // then the viewer's own states.
  function escape(typing, target) {
    if (app.sp) { closeShotPop(); return true; }
    if (isOn('#lightbox')) { closeLayer('lightbox'); return true; }
    if (app.layers.length) { closeLayer(app.layers[app.layers.length - 1].id); return true; }
    if (vs.pop) { closePop(); renderViewerUi(); return true; }
    if (typing && target && target.closest && target.closest('#chat')) { target.blur(); return true; }
    if (typing) { target.blur(); return true; }
    if (vs.measure && app.viewer) { toggleMeasure(false); return true; }
    if (app.cmp) { setCompare(null); return true; }
    if (vs.big) { setBig(false); return true; }
    if (app.panel && app.panel.isOpen()) { app.studio.select(null); return true; }
    if (floorIsBig()) { floorBig(false); return true; }
    if (vs.sel && app.viewer) { app.viewer.select(null); return true; }
    if (app.sideOpen && app.view === 'studio') { setSide(false); return true; }
    return false;
  }
  function onKey(ev) {
    if (ev.defaultPrevented) return;
    const t = ev.target, typing = !!(t && t.matches && t.matches('input, textarea, select, [contenteditable], [contenteditable] *'));
    const k = ev.key, ctrl = ev.ctrlKey || ev.metaKey;
    if (ctrl && !ev.altKey && String(k).toLowerCase() === 'k') { ev.preventDefault(); isOn('#cmdk') ? closeLayer('cmdk') : openCmd(); return; }
    if (ctrl && k === '\\') { ev.preventDefault(); showView('studio'); chatCall('toggle'); return; }
    if (ev.altKey && !ctrl) {
      const n = /^Digit[1-3]$/.test(ev.code || '') ? +ev.code.slice(5) : /^[1-3]$/.test(k) ? +k : 0;
      if (n && app.data.model) { ev.preventDefault(); setDraft(false); showView('studio'); setMode(MODES[n - 1]); }
      return;
    }
    if (k === 'Escape') { if (escape(typing, t)) ev.preventDefault(); return; }
    if (isOn('#cmdk') && !typing) return;
    if (typing || ctrl) return;
    // the shot popup takes the arrows and the zoom keys; every other key stays quiet while it is open
    if (app.sp) {
      if (k === 'ArrowLeft') stepShot(-1);
      else if (k === 'ArrowRight') stepShot(1);
      else if (k === '+' || k === '=') spAct('sp-in');
      else if (k === '-' || k === '_') spAct('sp-out');
      else if (k === '0') spAct('sp-fit');
      else if (k === '1') spAct('sp-one');
      else return;
      ev.preventDefault();
      return;
    }
    // letter keys stay quiet while a drawer, a modal, the picture grid or a picture is open
    if (app.layers.some(l => MODAL.includes(l.id)) || isOn('#lightbox')) return;
    if (k === '?') { ev.preventDefault(); openLayer('keys'); return; }
    const key = String(k).toLowerCase();
    if (key === 'n') { ev.preventDefault(); newModel(); return; }
    if (app.view !== 'studio') return;
    const floor = floorOpen() && app.mode === 'build';
    if (key === 'f') { if (floor) app.studio.fit(); else toggleFull(); }
    else if (key === 'l') { if (floor) toggleLabels(); else openLibrary(); }
    else if (key === 'a') clickAct('accept');
    else if (key === 'c') requestChange();
    else if (key === 'v') setBig(!vs.big);
    else if (key === 'g' && has3d()) { vs.grid = app.viewer.setGrid(!vs.grid); renderViewerUi(); }
    else if (k === ' ' && has3d()) { ev.preventDefault(); vs.spin = app.viewer.setAutoRotate(!vs.spin); renderViewerUi(); }
    else if (k === ',') stepVersion(-1);
    else if (k === '.') stepVersion(1);
    else if (/^[1-6]$/.test(key) && has3d()) app.viewer.setView(['front', 'back', 'left', 'right', 'top', 'iso'][+key - 1], true);
  }

  // ---- wiring -----------------------------------------------------------------------------
  function onClick(ev) {
    askNotifyPermission();
    const target = ev.target;
    if (vs.pop && !target.closest('#vpop, [data-vpop]') && !(vs.pop === 'paint' && target.closest('#viewer-mount, #viewer-sel, #viewer-drawer'))) closePop();
    // a click outside an open menu or popover closes it
    const inLayer = target.closest('.menu, .pop, [aria-haspopup]');
    if (!inLayer) closeMenus();
    if (target.id === 'scrim') { MODAL.forEach(closeLayer); return; }
    if (target.id === 'lightbox') { closeLayer('lightbox'); return; }
    // a click anywhere outside the shot popup's card closes it (another rail picture opens that one instead)
    if (app.sp && !target.closest('.sp-card') && !target.closest('[data-act="rail-pic"]') && Date.now() - (app.spDragEnd || 0) > 250) {
      closeShotPop();
      if (target.id === 'shotpop') return;
    }
    const go = target.closest('[data-go]');
    if (go) { closeMenus(); if (go.dataset.go === 'library') openLibrary(); else showView('studio'); return; }
    const md = target.closest('#modes [data-mode]');
    if (md) { setDraft(false); if (md.dataset.mode === app.mode && app.sideOpen) setSide(false); else setMode(md.dataset.mode); return; }
    const b = target.closest('[data-act]');
    if (!b || b.closest('.apanel') || (b.closest('#chat') && !b.closest('#cpPanels'))) return;   // the chat's panel strip is the page's
    if (b.disabled) return;
    act(b.dataset.act, b, ev);
  }
  function act(a, b, ev) {
    const m = app.data.model;
    if (a === 'cmd') openCmd();
    else if (a === 'inbox') isOn('#inbox') ? closeLayer('inbox') : openInbox();
    else if (a === 'settings') { if (b.dataset.sec) closeLayer('inbox'); isOn('#settings') && !b.dataset.sec ? closeLayer('settings') : openSettings(b.dataset.sec); }
    else if (a === 'health') { openMenu('health', b, 'right', renderHealth); if (isOn('#health')) checkHealth(); }
    else if (a === 'health-check') checkHealth();
    else if (a === 'reconnect') reconnect();
    else if (a === 'new') newModel();
    else if (a === 'close-layer') { const l = b.closest('.drawer, .modal, .lb, .cmdk, .pop, .menu'); if (l) closeLayer(l.id); }
    else if (a === 'model-switch') { if (app.draft) { setDraft(false); } openMenu('mswitch', b, 'below', renderSwitcher); }
    else if (a === 'model-menu') openMenu('mmenu', b, 'below', renderModelMenu);
    else if (a === 'open-model') { closeMenus(); MODAL.forEach(closeLayer); selectProject(b.dataset.project); }
    else if (a === 'about') { closeLayer('mmenu'); if (isOn('#about')) closeLayer('about'); else openAbout(); }
    else if (a === 'mode') { closeMenus(); showView('studio'); setMode(b.dataset.mode); }
    else if (a === 'panel') { showView('studio'); if (b.dataset.mode === app.mode && app.sideOpen) setSide(false); else setMode(b.dataset.mode); }
    else if (a === 'panel-close') setSide(false);
    else if (a === 'retry-build') { closeLayer('mmenu'); retryBuild(); }
    else if (a === 'stop-build') { closeLayer('mmenu'); stopBuild(); }
    else if (a === 'stop-keep') stopBuild('keep');
    else if (a === 'stop-drop') stopBuild('drop');
    else if (a === 'stop-no') { app.stopAsk = false; renderBuild(); renderRunbar(); }
    else if (a === 'delete-model') { app.delAsk = true; renderModelMenu(); }
    else if (a === 'delete-model-no') { app.delAsk = false; renderModelMenu(); }
    else if (a === 'delete-model-ok') deleteModel();
    else if (a === 'hint-off') { savePref('hint-off', true); renderStage(); }
    else if (a === 'open-chat') { showView('studio'); chatCall('open'); }
    else if (a === 'fold') toggleFold(b);
    else if (a === 'floor-toggle') showFloor(!isOn('#fold-floor'));
    else if (a === 'floor-big') floorBig();
    else if (a === 'zoom-in') app.studio.zoomBy(1.25);
    else if (a === 'zoom-out') app.studio.zoomBy(.8);
    else if (a === 'fit') app.studio.fit();
    else if (a === 'labels') toggleLabels();
    else if (a === 'life') toggleLife();
    else if (a === 'open-agent') openAgent(b.dataset.agent);
    else if (a === 'open-run') {
      const other = b.dataset.project && (!m || m.project !== b.dataset.project);
      if (other) { app.modes[b.dataset.project] = 'build'; selectProject(b.dataset.project); }
      else { showView('studio'); setMode('build'); }
    }
    // the picture rail, the grid, the lightbox
    else if (a === 'rail-pic') { const sel = selectedVersion(); openShotPop(railPics().map(p => ({ ...p, version: sel ? sel.id : '' })), +b.dataset.i); }
    else if (a === 'grid') { closeLayer('vermenu'); openGrid(b.dataset.v); }
    else if (a === 'grid-filter') { app.grid.filter = b.dataset.kind; renderGrid(); }
    else if (a.startsWith('sp-')) spAct(a);
    else if (a === 'fix-pic') openPicture(b.dataset.src, b.dataset.name);
    else if (a === 'shot-open') { if (isOn('#lb')) { closeLayer('lb'); openShotPop(app.shotList, +b.dataset.i); } else openShot(+b.dataset.i); }
    else if (a === 'shot-copy' || a === 'shot-attach') shotAct(a, b);
    else if (a === 'lightbox') lightbox(b.dataset.src);
    else if (a === 'lb-close') closeLayer('lightbox');
    // versions
    else if (a === 'pick-version') pickVersion(b.dataset.v);
    else if (a === 'ver-menu') openMenu('vermenu', b, 'above', () => renderVerMenu(b.dataset.v));
    else if (a === 'base-version') { closeLayer('vermenu'); const v = m && m.versions.find(x => x.id === b.dataset.v); if (v && app.handlers.revert) app.handlers.revert(m.project, v.number).then(() => toast('Your next change starts from ' + v.id)).catch(e => toast('Could not: ' + e.message)); }
    else if (a === 'cmp-pair') { closeLayer('vermenu'); pickVersion(b.dataset.v); setCompare(b.dataset.w); }
    else if (a === 'cmp-off') setCompare(null);
    else if (a === 'delete-version') { closeLayer('vermenu'); deleteVersion(b.dataset.v); }
    else if (a === 'open-version') { closeLayer('lightbox'); MODAL.forEach(closeLayer); selectProject(b.dataset.project, b.dataset.v); if (b.dataset.mode) { app.modes[b.dataset.project] = b.dataset.mode; setMode(b.dataset.mode); } }
    // review
    else if (a === 'accept') accept();
    else if (a === 'build-next') buildNext(b.dataset.from === 'review');
    else if (a === 'ask-annie') { const sel = selectedVersion(); chatCall('open'); chatCall('prefill', `@annie why ${sel && sel.plain ? sel.plain.score : sel && sel.score != null ? sel.score : 'this score'} and not more? `); }
    else if (a === 'mine-open') { app.addMine = true; renderReview(); const i = byId('my-change'); if (i) i.focus(); }
    else if (a === 'mine-add') { const i = byId('my-change'), t = i && i.value.trim(); if (t) { app.mine.push(t); renderReview(); const n = byId('my-change'); if (n) n.focus(); } }
    else if (a === 'mine-del') { ev.preventDefault(); app.mine.splice(+b.dataset.i, 1); renderReview(); }
    // export
    else if (a === 'ex-download') exportDownload();
    else if (a === 'ex-send-now') exportSend();
    else if (/^ex-/.test(a)) exportAct(a, b);
    // library
    else if (a === 'lib-tab') { app.lib.tab = b.dataset.tab; renderLibrary(); }
    else if (a === 'lib-kind') openMenu('kindmenu', b, 'right');
    else if (a === 'lib-sort') openMenu('sortmenu', b, 'right');
    else if (a === 'lib-kind-pick') { app.lib.kind = b.dataset.kind; closeMenus(); renderLibrary(); }
    else if (a === 'lib-sort-pick') { app.lib.sort = b.dataset.sort; closeMenus(); renderLibrary(); }
    // inbox, settings
    else if (a === 'inbox-tab') { app.inboxTab = b.dataset.tab; renderInbox(); }
    else if (a === 'inbox-answer') answerAsk(b);
    else if (a === 'inbox-chat') { closeLayer('inbox'); if (b.dataset.project && (!m || m.project !== b.dataset.project)) selectProject(b.dataset.project); else showView('studio'); chatCall('open'); }
    else if (a === 'inbox-accept') { b.disabled = true; accept(b.dataset.project, +b.dataset.n); }
    else if (a === 'set-sec') { app.setSec = b.dataset.sec; renderSettings(); }
    else if (a === 'set-theme') setTheme(b.dataset.theme);
    else if (a === 'set-toggle') {
      const k = b.dataset.key, s = app.data.settings || {};
      const now = k === 'auto_update' ? !(app.update && app.update.enabled === false) : s[k] !== false;
      if (k === 'notifications' && !now) askNotifyPermission();
      saveSettings({ [k]: !now }).then(() => { if (k === 'auto_update' && app.update) { app.update.enabled = !now; renderSettings(); } });
    }
    else if (a === 'update-now') installUpdate();
    else if (a === 'update-check') checkUpdate();
    else if (a === 'restart') restartServer();
    else viewerAct(a, b);
  }
  // Download: build the export with these options (once) and download its zip.
  async function exportDownload() {
    const r = await ensureExport();
    if (r && r.zip) window.location.href = r.zip;
  }
  // Send to folder: build the export first when these options have not been built yet.
  async function exportSend() {
    const m = app.data.model, r = await ensureExport();
    if (!r || !m || !app.handlers.sendExport) return;
    try { const s = await app.handlers.sendExport(m.project, r.id); toast('Copied to ' + s.path); } catch (e) { toast(e.message); }
  }
  async function ensureExport() {
    const m = app.data.model, sel = selectedVersion();
    if (!m || !sel) return null;
    const s = exState(m);
    if (!s.opts) return null;
    const key = sel.number + ':' + JSON.stringify(EX_KEYS.map(k => s.opts[k]));
    s.built = s.built || {};
    if (s.built[key]) return s.built[key];
    const r = await runExport();
    if (r) s.built[key] = r;
    return r;
  }

  function bind() {
    document.addEventListener('click', onClick);
    document.addEventListener('keydown', onKey);
    bindShotPop();
    bindResize();
    // the studio floor: picking someone opens their panel over the whole studio
    document.addEventListener('studio:select', ev => { if (!floorIsBig()) floorBig(true); app.panel.open(ev.detail.agent); });
    document.addEventListener('studio:deselect', () => app.panel.close());
    document.addEventListener('studio:director', ev => {
      const prefill = ev.detail && ev.detail.prefill;
      showView('studio');
      chatCall('open');
      if (prefill) chatCall('prefill', prefill);
    });
    document.addEventListener('studio:zoom', ev => setText('#zoom-pct', ev.detail.pct + '%'));
    document.addEventListener('studio:handoff', ev => {
      const f = app.studio.find(ev.detail.from), t = app.studio.find(ev.detail.to);
      if (!f || !t) return;
      app.feed.push({ at: new Date().toISOString(), cast: f.castId, kind: 'handoff', text: `${MG.displayName(app.studio, f)} → ${MG.displayName(app.studio, t)}: ${ev.detail.label}` });
      app.feed = app.feed.slice(-40);
      renderActivity();
    });
    document.addEventListener('studio:answer', ev => { if (app.handlers.answer) app.handlers.answer(ev.detail); });
    document.addEventListener('studio:chat', ev => { if (ev.detail.agent !== 'director' && app.handlers.chat) app.handlers.chat(ev.detail); });
    // ticks, the export's file name, the compare, settings fields, the live step, the activity filter
    document.addEventListener('change', ev => {
      const t = ev.target;
      if (t.closest && t.closest('#chat')) return;
      if (t.dataset && t.dataset.tick != null) { app.ticks[t.dataset.tick] = t.checked; renderReview(); }
      else if (t.id === 'ex-name' && app.data.model) { const o = exState(app.data.model).opts; if (o) { o.name = t.value.trim() || '{model}_{lod}'; o.preset = 'custom'; renderExport(); } }
      else if (t.id === 'cmpWith') setCompare(t.value, app.cmp ? app.cmp.f : .5);
      else if (t.matches && t.matches('[data-vlive]') && !t.closest('#viewer')) { vs.livePin = t.value || null; renderWorkspace(); }
      else if (t.id === 'f-agent') renderInboxActivity();
      else if (t.id === 'set-daily') saveSettings({ daily_usd: t.value });
      else if (t.id === 'set-model') saveSettings({ per_model_usd: t.value });
      else if (t.id === 'set-blender-path') saveSettings({ blender_path: t.value });
      else if (t.id === 'set-export-folder') saveSettings({ export_folder: t.value.trim() });
    });
    document.addEventListener('input', ev => {
      const t = ev.target;
      if (t.id === 'cmpR') wipeTo(+t.value / 100);
      else if (t.id === 'lib-q') { app.lib.q = t.value; renderLibrary(); }
      else if (t.id === 'cmd-input') { cmdSel = 0; filterCmd(); }
    });
    document.addEventListener('keydown', ev => {
      if (ev.key === 'Enter' && ev.target.id === 'my-change') { ev.preventDefault(); act('mine-add', ev.target, ev); }
      if (ev.target.id !== 'cmd-input') return;
      if (ev.key === 'ArrowDown') { cmdSel = Math.min(cmdItems.length - 1, cmdSel + 1); filterCmd(); ev.preventDefault(); }
      else if (ev.key === 'ArrowUp') { cmdSel = Math.max(0, cmdSel - 1); filterCmd(); ev.preventDefault(); }
      else if (ev.key === 'Enter') { runCmd(cmdSel); ev.preventDefault(); }
    });
    const list = byId('cmd-list');
    if (list) list.addEventListener('click', ev => { const i = ev.target.closest('button[data-i]'); if (i) runCmd(+i.dataset.i); });
    const cmdk = byId('cmdk');
    if (cmdk) cmdk.addEventListener('click', ev => { if (ev.target.id === 'cmdk') closeLayer('cmdk'); });
    // the compare: drag across the pictures too
    const w = byId('cmpw');
    if (w) {
      let drag = false;
      const at = ev => { const r = w.getBoundingClientRect(); wipeTo((ev.clientX - r.left) / r.width); };
      w.addEventListener('pointerdown', ev => { drag = true; if (w.setPointerCapture) w.setPointerCapture(ev.pointerId); at(ev); });
      w.addEventListener('pointermove', ev => { if (drag) at(ev); });
      w.addEventListener('pointerup', () => { drag = false; });
      w.addEventListener('pointercancel', () => { drag = false; });
    }
    // drop a picture anywhere: it goes to the open conversation
    document.addEventListener('dragover', ev => { if (ev.dataTransfer && [...(ev.dataTransfer.items || [])].some(i => i.kind === 'file')) ev.preventDefault(); });
    document.addEventListener('drop', ev => {
      const files = [...((ev.dataTransfer && ev.dataTransfer.files) || [])].filter(f => /^image\//.test(f.type));
      if (!files.length || (ev.target.closest && ev.target.closest('#chat'))) return;
      ev.preventDefault();
      if (!window.MGChat) { toast('The chat did not load, so pictures cannot be attached'); return; }
      showView('studio');
      chatCall('open');
      chatCall('attach', files);
    });
    document.addEventListener('fullscreenchange', () => { if (!isFull()) vs.drawer = vs.drawer && vs.big; renderViewerUi(); });
  }

  function initFilters() {
    const f = byId('f-agent');
    if (f) f.innerHTML = '<option value="">Everyone</option>' + Object.values(MG.cast).map(c => `<option value="${c.id}">${c.name} · ${c.role}</option>`).join('');
  }

  document.addEventListener('DOMContentLoaded', () => {
    initTheme();
    const floor = byId('floor');
    app.studio = new MG.Studio(byId('map'), { life: loadPref('life', !matchMedia('(prefers-reduced-motion: reduce)').matches), onHover: w => app.panel.hover(w) });
    app.panel = new MG.Panel(floor, app.studio);
    app.modes = loadPref('modes', {}) || {};
    if (floor && window.ResizeObserver) new ResizeObserver(relayout).observe(floor);
    bind(); initFilters();
    showFloor(loadPref('floor', false));
    if (!loadPref('labels', true)) toggleLabels();
    toggleLife(app.studio.life);
    showView('studio');
    renderWorkspace(); renderCrumb(); renderActivity(); renderStatus();
    setInterval(() => { renderStatus(); if (isOn('#inbox')) renderInbox(); }, 5000);
    document.dispatchEvent(new CustomEvent('mg:ready'));
  });
})();
