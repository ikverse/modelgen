// The chat with Hange and the team: a panel that slides over the right panel. One conversation
// per model (switched in the header), draft conversations for a new model, and the "Before
// conversations" archive of older messages that belong to no model. Messages carry action
// cards (version, plan with tick boxes, live progress, questions, brief, queued, export).
// The composer knows @team members, /commands, a part chip from "Ask about this" and pictures.
// The page shell (app.js) calls window.MGChat; this file calls the shell only through MG.app.
// It never opens by itself and never swaps the conversation while you are typing.
window.MG = window.MG || {};
(function () {
  'use strict';
  const esc = s => (MG.esc ? MG.esc(s) : String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
  const icon = (n, cls) => (MG.icon ? MG.icon(n, cls) : '');
  const md = t => (MG.md ? MG.md(t) : `<p>${esc(t)}</p>`);
  const arr = x => (Array.isArray(x) ? x : []);
  const obj = x => (x && typeof x === 'object' ? x : {});
  const isDraft = k => typeof k === 'string' && k.indexOf('draft:') === 0;
  const isModel = k => !!k && k !== 'archive' && !isDraft(k);
  const PAGE = 50;

  let app = null, root = null;
  const S = {
    open: false, wide: false, thread: null, page: {}, threads: [], asks: [],
    cache: {},          // thread key -> { msgs, more, loaded, loading }
    drafts: [],         // [{ id, title, options }], kept in this browser
    part: null,         // { name, version } from "Ask about this"
    files: [],          // pictures attached to the next message: { id, url, name }
    uploading: 0,
    typing: {},         // thread key -> since (ms)
    pendingSwitch: null, unread: {}, seenAsks: null, answered: {}, unticked: new Set(), built: {},
    unfolded: new Set(), stopAsk: null, menu: null, cmenu: null, sig: ''
  };

  // ---- small helpers ---------------------------------------------------------------------
  const ref = name => (root ? root.querySelector('[data-r="' + name + '"]') : null);
  const toast = (t, a, fn) => { if (app && typeof app.toast === 'function') app.toast(t, a, fn); };
  const callApp = (fn, ...args) => {
    if (app && typeof app[fn] === 'function') { try { app[fn](...args); return true; } catch (e) { console.warn('chat: app.' + fn, e); } }
    return false;
  };
  async function api(path, body) {
    const opt = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
    const res = await fetch(path, opt);
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok) throw new Error((data && data.detail) || res.statusText || 'request failed');
    return data;
  }
  const enc = encodeURIComponent;
  function loadDrafts() {
    try { return arr(JSON.parse(localStorage.getItem('mg-chat-drafts') || '[]')).filter(d => d && d.id); } catch (e) { return []; }
  }
  function saveDrafts() { try { localStorage.setItem('mg-chat-drafts', JSON.stringify(S.drafts)); } catch (e) { /* storage blocked */ } }
  const draftOf = k => S.drafts.find(d => 'draft:' + d.id === k) || null;
  const cacheOf = k => (S.cache[k] = S.cache[k] || { msgs: [], more: true, loaded: false, loading: false });
  const model = () => obj(app && app.data).model || null;
  const openModel = k => { const m = model(); return m && m.project === k ? m : null; };
  const threadOf = k => S.threads.find(t => t && t.project === k) || null;
  const modelRow = k => arr(obj(app && app.data).models).find(x => x && x.project === k) || null;
  function titleOf(k) {
    if (k === 'archive') return 'Before conversations';
    if (isDraft(k)) { const d = draftOf(k); return (d && d.title) || 'New model'; }
    const t = threadOf(k), m = openModel(k), r = modelRow(k);
    return (t && t.title) || (m && m.name) || (r && r.name) || k || '';
  }
  function thumbOf(k) {
    const m = openModel(k);
    const v = m && arr(m.versions).find(x => x && x.thumb);
    const r = modelRow(k);
    return (v && v.thumb) || (r && r.thumb) || null;
  }
  const composer = () => ref('cin');
  const composerText = () => { const c = composer(); return c ? String(c.value || '') : ''; };
  const firstSentence = t => (String(t || '').split(/(?<=[.?!])\s/)[0] || '').replace(/[.]$/, '');

  // ---- the team -------------------------------------------------------------------------
  const ROLE_WORD = { director: 'director', brief: 'spec', architect: 'plan', builder: 'build', assembler: 'assemble',
                      materials: 'materials', animator: 'motion', critic: 'critic', librarian: 'library' };
  const AV = { hange: ['H', '#3d3a52', '#d8d0ff'], annie: ['A', '#5b4636', '#f3d9c0'], armin: ['Ar', '#22384f', '#cfe3ff'], historia: ['Hi'] };
  function castId(agent) {
    const a = String(agent || '').toLowerCase().replace(/^@/, '').split('-')[0];
    const cast = MG.cast || {}, roles = MG.roleCast || {};
    if (cast[a]) return a;
    if (roles[a]) return roles[a];
    return Object.keys(cast).find(id => String(cast[id].name || '').toLowerCase() === a) || null;
  }
  function team() {
    const cast = MG.cast || {};
    return Object.keys(cast).map(id => ({ id, name: cast[id].name || id, role: cast[id].role || '' }));
  }
  function avatar(id) {
    const c = obj((MG.cast || {})[id]), a = AV[id] || [];
    const letter = a[0] || String(c.name || id || '?').charAt(0).toUpperCase();
    const style = a[1] ? `background:${a[1]};color:${a[2]}` : c.colour ? `background:color-mix(in srgb, ${c.colour} 40%, #18181b);color:color-mix(in srgb, ${c.colour} 30%, #fff)` : '';
    return `<div class="cp-av" style="${style}" aria-hidden="true">${esc(letter)}</div>`;
  }

  // ---- messages -------------------------------------------------------------------------
  // Messages come in today's shape ({role, text, created, meta}) or the older page shape
  // ({from, text, at, attachments}); both become one shape here.
  function norm(m, key) {
    if (!m || typeof m !== 'object') return null;
    const meta = Object.assign({}, obj(m.meta));
    let role = m.role || (m.from === 'you' ? 'user' : 'director');
    if (role === 'assistant') role = 'director';
    const url = a => (/^(\/|https?:|data:|blob:)/.test(a) ? a : '/uploads/' + a);
    meta.attachments = arr(meta.attachments && meta.attachments.length ? meta.attachments : m.attachments)
      .map(a => (typeof a === 'string' ? { url: url(a), name: '' } : a && a.url ? a : null)).filter(Boolean);
    if (meta.version == null && m.version != null && typeof m.version !== 'object') meta.version = m.version;
    return { id: m.id == null ? null : m.id, project: m.project || key || null, role, text: String(m.text == null ? '' : m.text),
             created: String(m.created || m.at || ''), meta, pending: !!m.pending, local: !!m.local, queued: !!m.queued, failed: !!m.failed };
  }
  function merge(fresh, old) {
    const byId = new Map();
    fresh.concat(old).forEach(m => { if (m && m.id != null && !byId.has(String(m.id))) byId.set(String(m.id), m); });
    const withId = [...byId.values()];
    if (withId.every(m => typeof m.id === 'number')) withId.sort((a, b) => a.id - b.id);
    const loose = old.filter(m => m && m.id == null && !withId.some(x => x.role === m.role && x.text === m.text && m.pending));
    return withId.concat(loose);
  }

  function dayOf(created) {
    const d = String(created || '').slice(0, 10);
    if (!/^\d{4}-\d\d-\d\d$/.test(d)) return '';
    const iso = t => { const x = new Date(t); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`; };
    const now = Date.now();
    if (d === iso(now)) return 'Today';
    if (d === iso(now - 864e5)) return 'Yesterday';
    const x = new Date(d + 'T12:00:00');
    return isNaN(x) ? d : x.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: x.getFullYear() === new Date().getFullYear() ? undefined : 'numeric' });
  }

  function attsHTML(list) {
    return list.length ? `<div class="cp-atts">${list.map(a => `<a class="cp-att" href="${esc(a.url)}" target="_blank" rel="noopener"><img src="${esc(a.url)}" alt="${esc(a.name || 'attached picture')}"></a>`).join('')}</div>` : '';
  }
  function cardsOf(m) { return arr(m.meta.cards).filter(c => c && typeof c === 'object' && c.type); }

  function msgHTML(m, idx) {
    const mid = m.id != null ? String(m.id) : 'i' + idx;
    if (m.role === 'system') return `<div class="cp-sys" dir="auto">${esc(m.text)}</div>`;
    const cards = cardsOf(m);
    if (m.role === 'user') {
      const part = m.meta.part && m.meta.part.name ? ` <span class="cp-about">· about ${esc(m.meta.part.name)}</span>` : '';
      const to = m.meta.to ? `<span class="cp-to">@${esc(obj((MG.cast || {})[m.meta.to]).name || m.meta.to)}</span> ` : '';
      const text = m.text && m.text !== '(see the attached image)' ? esc(m.text) : '';
      const queued = m.queued && !cards.some(c => c.type === 'queued') ? '<br><span class="cp-queued">Queued for the next version</span>' : '';
      const failed = m.failed ? '<br><span class="cp-failed">Not sent</span>' : '';
      return `<div class="cp-m me${m.pending ? ' pending' : ''}"><div class="cp-tx" dir="auto">${attsHTML(m.meta.attachments)}${to}${text}${part}${queued}${failed}${cards.map(c => cardHTML(c, m, mid)).join('')}</div></div>`;
    }
    const who = castId(m.meta.agent) || 'hange', c = obj((MG.cast || {})[who]);
    const long = m.text.split('\n').length > 6 || m.text.length > 520;
    const fold = long && !S.unfolded.has(mid);
    const body = m.text ? `<div class="cp-tx md${fold ? ' fold' : ''}" dir="auto">${md(m.text)}</div>${fold ? `<button class="cp-lnk sm" data-act="unfold" data-id="${esc(mid)}">Show all</button>` : ''}` : '';
    return `<div class="cp-m" data-id="${esc(mid)}">${avatar(who)}<div class="cp-mb"><div class="cp-mn"><b>${esc(c.name || 'Hange')}</b>${esc(ROLE_WORD[c.role] || c.role || '')}</div>${body}${attsHTML(m.meta.attachments)}${cards.map(cd => cardHTML(cd, m, mid)).join('')}</div></div>`;
  }

  // ---- action cards ---------------------------------------------------------------------
  function cardHTML(c, m, mid) {
    try {
      switch (c.type) {
        case 'version': return versionCard(c, m);
        case 'plan': return planCard(c, m, mid);
        case 'progress': return `<div class="cp-card" data-progress="${esc(m.project || S.thread || '')}|${esc(c.version)}">${progressInner(m.project || S.thread, c.version)}</div>`;
        case 'question': return questionCard(c, m);
        case 'brief': return briefCard(c, m);
        case 'queued': return `<span class="cp-queued">${c.version != null ? 'Queued for v' + esc(c.version) : 'Queued for the next version'}</span>`;
        case 'export': return exportCard(c);
        default: return '';
      }
    } catch (e) { console.warn('chat: card', c, e); return ''; }
  }
  const vnum = v => (v == null || v === '' ? null : Number(String(v).replace(/^v/, '')));
  function versionCard(c, m) {
    const v = vnum(c.version);
    if (v == null || isNaN(v)) return '';
    const om = openModel(m.project), ver = om && arr(om.versions).find(x => x && x.number === v);
    const score = c.score != null ? ` · ${esc(c.score)} / 10` : '';
    const sub = [c.passed === true ? 'passed' : c.passed === false ? 'needs changes' : '', ver && ver.accepted ? 'you accepted it' : ''].filter(Boolean).join(' · ');
    const pic = c.picture || (ver && ver.thumb);
    return `<div class="cp-card"><div class="cp-row">${pic ? `<img src="${esc(pic)}" alt="">` : ''}<div class="grow"><b>v${esc(v)}${score}</b>${sub ? `<div class="cp-sub">${esc(sub)}</div>` : ''}</div></div>
      <div class="cp-acts"><button class="cp-bt sm" data-act="review" data-p="${esc(m.project || '')}" data-v="${esc(v)}">Open the review</button>${v > 1 ? `<button class="cp-bt sm" data-act="compare" data-p="${esc(m.project || '')}" data-a="${esc(v - 1)}" data-b="${esc(v)}">Compare with v${esc(v - 1)}</button>` : ''}</div></div>`;
  }
  function planBuilt(c, m, mid) {
    if (S.built[mid]) return true;
    const om = openModel(m.project), v = vnum(c.version);
    return !!(om && v != null && arr(om.versions).some(x => x && x.number >= v));
  }
  function planCard(c, m, mid) {
    const items = arr(c.items).filter(i => i && typeof i === 'object');
    const v = vnum(c.version);
    const om = openModel(m.project), from = c.from != null ? c.from : om && om.next && om.next.from;
    const rows = items.map((it, k) => {
      const key = mid + ':' + (it.i != null ? it.i : k);
      const who = it.auto ? 'Found by the checks' : 'Annie';
      return `<label><input type="checkbox" data-act="tick" data-k="${esc(key)}"${S.unticked.has(key) ? '' : ' checked'}><span>${esc(it.short || it.target || it.text || '')}<small>${esc(who)}${it.target && it.short ? ' · ' + esc(it.target) : ''}</small></span></label>`;
    }).join('');
    const acts = planBuilt(c, m, mid) ? '<span class="cp-ok">Sent to the team</span>'
      : `<button class="cp-bt p sm" data-act="build" data-id="${esc(mid)}">Build${v != null ? ' v' + esc(v) : ''}</button><button class="cp-bt sm" data-act="prefill" data-text="/change ">Add a change</button>`;
    return `<div class="cp-card"><h5>Plan${v != null ? ' for v' + esc(v) : ''}${from != null ? ' · starts from v' + esc(String(from).replace(/^v/, '')) : ''}</h5>${rows || '<div class="cp-sub">No changes listed.</div>'}<div class="cp-acts">${acts}</div></div>`;
  }
  function runFor(k) {
    const runs = arr(MG.state && MG.state.runs);
    return runs.find(r => r && r.project === k && r.busy) || null;
  }
  const etaWords = s => (s == null || isNaN(s) ? '' : s < 60 ? 'under a minute' : `about ${Math.round(s / 60)} minute${Math.round(s / 60) === 1 ? '' : 's'}`);
  function progressInner(k, version) {
    const v = vnum(version), label = v != null && !isNaN(v) ? 'v' + v : 'The build';
    const run = runFor(k);
    if (run) {
      const steps = arr(run.steps), n = steps.length, done = steps.filter(s => s && s.state === 'done').length;
      const pct = run.percent != null ? Number(run.percent) : n ? Math.round(100 * done / n) : 5;
      const line = [run.current, n ? `step ${Math.min(done + 1, n)} of ${n}` : '', etaWords(run.eta_s)].filter(Boolean).join(' · ');
      return `<b>${esc(label)} · building</b><div class="cp-prog"><i style="width:${Math.max(3, Math.min(100, pct || 0))}%"></i></div>${line ? `<div class="cp-sub">${esc(line)}</div>` : ''}
        <div class="cp-acts"><button class="cp-bt sm" data-act="mode" data-mode="build">Watch the build</button><button class="cp-bt sm" data-act="stop">Stop</button></div>`;
    }
    const om = openModel(k), ver = om && v != null && arr(om.versions).find(x => x && x.number === v);
    if (ver && ver.state === 'scored') return `<b>${esc(label)} · done</b>${ver.score != null ? `<div class="cp-sub">Scored ${esc(ver.score)} / 10</div>` : ''}`;
    if (ver && ver.state === 'failed') return `<b>${esc(label)} · stopped</b>`;
    const t = threadOf(k);
    if ((t && t.building) || (om && om.running) || (ver && ver.state === 'building')) return `<b>${esc(label)} · building</b><div class="cp-prog"><i style="width:4%"></i></div>`;
    return `<b>${esc(label)}</b><div class="cp-sub">Not building right now</div>`;
  }
  function questionCard(c, m) {
    const opts = arr(c.options).slice(0, 4).map(String);
    if (!opts.length) return '';
    const picked = c.answered || S.answered[c.qid] || null;
    return `<div class="cp-choices${picked ? ' done' : ''}">${opts.map(o => `<button data-act="choice" data-qid="${esc(c.qid == null ? '' : c.qid)}" data-p="${esc(m.project || '')}" data-choice="${esc(o)}"${picked === o ? ' class="pick"' : ''}>${esc(o)}</button>`).join('')}</div>`;
  }
  const TARGETS = [['Unity', 'Unity'], ['Unreal', 'Unreal'], ['Godot', 'Godot'], ['Web', 'Web'], ['3D print', '3D print'], ['unsure', 'Not sure']];
  const DETAILS = [['low', 'Low 5k'], ['game', 'Game 20k'], ['high', 'High 60k']];
  const label = (list, v) => (list.find(x => x[0] === v) || [])[1] || v;
  function sizeWords(s) {
    if (!s) return '';
    if (typeof s === 'string' || typeof s === 'number') return String(s);
    const d = ['width', 'depth', 'height'].map(k => s[k]).filter(x => x != null && x !== '');
    return d.length ? d.join(' × ') + ' ' + (s.unit || 'cm') : '';
  }
  function draftOpts(d) { return Object.assign({ target: 'Unity', detail: 'game', size: null, budget_usd: null }, obj(d && d.options)); }
  function briefCard(c, m) {
    const k = m.project || S.thread, d = isDraft(k) ? draftOf(k) : null, o = draftOpts(d);
    const rows = [['What', c.request], ['Kind', c.kind], ['Size', sizeWords(c.size)],
                  ['For', d ? `${label(TARGETS, o.target)} · ${label(DETAILS, c.detail || o.detail)}` : c.detail ? label(DETAILS, c.detail) : ''],
                  ['Budget', c.budget != null && c.budget !== '' ? (typeof c.budget === 'number' ? '$' + c.budget.toFixed(2) : c.budget) : ''],
                  ['Pictures', d ? `${S.files.length ? S.files.length + ' attached' : 'None'} · <button class="cp-lnk sm" data-act="pick-file">add one</button>` : '']]
      .filter(r => r[1] != null && r[1] !== '');
    const started = !isDraft(k) || c.started;
    return `<div class="cp-card cp-brief"><h5>${esc(c.title || 'New model')}</h5><div class="cp-kv">${rows.map(r => `<span>${esc(r[0])}</span><span>${r[0] === 'Pictures' ? r[1] : esc(r[1])}</span>`).join('')}</div>
      <div class="cp-acts">${started ? '<span class="cp-ok">Started</span>' : `<button class="cp-bt p sm" data-act="start" data-draft="${esc(c.draft || (d && d.id) || '')}">Start building</button><button class="cp-bt sm" data-act="prefill" data-text="Change the brief: ">Change something</button>`}</div></div>`;
  }
  function exportCard(c) {
    const v = vnum(c.version);
    return `<div class="cp-card"><b>Exported${v != null ? ' v' + esc(v) : ''}</b><div class="cp-acts">${c.url ? `<a class="cp-bt p sm" href="${esc(c.url)}" download>Download</a>` : ''}<button class="cp-bt sm" data-act="mode" data-mode="export">Change the settings</button></div></div>`;
  }

  // ---- the panel ------------------------------------------------------------------------
  function shell() {
    return `<div class="cp-ch">
        <button class="cp-thread" data-act="threads" aria-haspopup="true" aria-label="Switch conversation" data-r="thread"></button>
        <button class="cp-ib" data-act="wide" aria-label="Wider chat" data-r="wide">${icon('expand')}</button>
        <button class="cp-ib" data-act="close" aria-label="Hide the chat (Ctrl \)" title="Hide the chat (Ctrl \)">${icon('x')}</button>
      </div>
      <nav class="cp-panels" id="cpPanels" aria-label="Panels"></nav>
      <div class="cp-menu" data-r="threads" role="menu"></div>
      <div class="cp-ctx" data-r="ctx"></div>
      <div class="cp-switch" data-r="switch" hidden></div>
      <div class="cp-msgs" data-r="msgs" aria-live="polite"></div>
      <div class="cp-sugg" data-r="sugg"></div>
      <div class="cp-compw">
        <div class="cp-cmenu" data-r="cmenu" role="listbox"></div>
        <div class="cp-cbox">
          <div class="cp-chips" data-r="chips"></div>
          <textarea data-r="cin" rows="2" dir="auto" aria-label="Message Hange" placeholder="Ask for a change, or type / for commands"></textarea>
          <div class="cp-crow">
            <button class="cp-ib" data-act="pick-file" aria-label="Attach a reference image">${icon('photo')}</button>
            <input type="file" data-r="file" accept="image/*" multiple hidden>
            <button class="cp-ib cp-k" data-act="at" aria-label="Mention a team member">@</button>
            <button class="cp-ib cp-k" data-act="slash" aria-label="Commands">/</button>
            <span class="cp-hint" data-r="hint"></span>
            <span class="grow"></span>
            <button class="cp-bt p sm" data-act="send">Send</button>
          </div>
        </div>
      </div>`;
  }
  function set(el, html) { if (el && el._html !== html) { el.innerHTML = html; el._html = html; } }

  function statusOf(k) {
    if (k === 'archive') return ['', 'Older messages that belong to no model'];
    if (isDraft(k)) return ['', 'Hange · ready when you are'];
    const t = threadOf(k) || {}, m = openModel(k);
    if (t.waiting || S.asks.some(a => a && a.project === k)) return ['wait', 'Hange · waiting for your answer'];
    if (t.building || (m && m.running)) return ['work', 'Hange · the team is building'];
    return ['', 'Hange · the team is free'];
  }
  function renderHead() {
    const k = S.thread, pic = isModel(k) ? thumbOf(k) : null;
    const st = statusOf(k);
    set(ref('thread'), `${pic ? `<img src="${esc(pic)}" alt="">` : isModel(k) ? `<span class="cp-noimg">${icon('box')}</span>` : ''}<span class="grow"><span class="cp-tn ell">${esc(k ? titleOf(k) : 'Chat with Hange')}</span><span class="cp-ts"><i class="${st[0]}"></i>${esc(st[1])}</span></span>${icon('chevron-down', 'cp-chev')}`);
    const w = ref('wide');
    if (w) set(w, icon(S.wide ? 'collapse' : 'expand'));
    renderThreads();
  }
  function renderThreads() {
    const el = ref('threads');
    if (!el) return;
    if (S.menu !== 'threads') { el.classList.remove('on'); return; }
    const row = (k, name, last, pic, dot) => `<button role="menuitem" data-act="pick-thread" data-k="${esc(k)}"${k === S.thread ? ' class="on"' : ''}>${pic ? `<img src="${esc(pic)}" alt="">` : `<span class="cp-noimg sm">${icon(isDraft(k) ? 'plus' : 'box')}</span>`}<span class="grow"><b class="ell">${esc(name)}</b><span class="ell">${esc(last || '')}</span></span>${dot ? '<i class="cp-sd"></i>' : ''}</button>`;
    const drafts = S.drafts.map(d => row('draft:' + d.id, d.title || 'New model', 'Draft · nothing is built yet', null, false));
    const models = S.threads.filter(t => t && t.project).map(t => row(t.project, titleOf(t.project), t.last || '', thumbOf(t.project), t.waiting || S.unread[t.project]));
    set(el, `<div class="cp-mh">Conversations · one per model</div><button role="menuitem" data-act="new">${icon('plus')}<b>New model</b><span class="cp-kk">N</span></button>${drafts.join('')}${models.join('')}<button role="menuitem" data-act="pick-thread" data-k="archive" class="cp-arch${S.thread === 'archive' ? ' on' : ''}">${icon('history')}<span class="grow">Before conversations</span></button>`);
    el.classList.add('on');
  }
  function ctxVersion(k) {
    const m = openModel(k);
    if (!m) return null;
    let v = null;
    if (typeof app.selectedVersion === 'function') { try { v = app.selectedVersion(); } catch (e) { v = null; } }
    return v || arr(m.versions).find(x => x && x.id === m.selected) || arr(m.versions)[0] || null;
  }
  function renderCtx() {
    const k = S.thread, el = ref('ctx');
    if (!el) return;
    let html = '';
    if (isDraft(k)) {
      const o = draftOpts(draftOf(k));
      html = `New model<span class="grow"></span><button class="cp-lnk" data-act="opts" aria-haspopup="true">For ${esc(label(TARGETS, o.target))} · ${esc(label(DETAILS, o.detail))} ▾</button>${S.menu === 'opts' ? optsMenu(o) : ''}`;
    } else if (k === 'archive') {
      html = 'Messages from before each model had its own conversation';
    } else if (k) {
      const v = ctxVersion(k);
      if (v && v.id) {
        const bits = [v.score != null ? esc(v.score) : '', v.accepted ? 'accepted' : v.state === 'building' ? 'building' : v.passed === false ? 'needs changes' : ''].filter(Boolean);
        html = `${v.thumb ? `<img src="${esc(v.thumb)}" alt="">` : ''}Talking about <b>${esc(v.id)}</b>${bits.length ? ' · ' + bits.join(' · ') : ''}<span class="grow"></span><button class="cp-lnk" data-act="mode" data-mode="review">Open review</button>`;
      } else html = `Talking about <b>${esc(titleOf(k))}</b>`;
    } else html = 'Pick a conversation';
    set(el, html);
    const sw = ref('switch');
    if (sw) {
      const p = S.pendingSwitch;
      sw.hidden = !p;
      set(sw, p ? `<span class="grow"><b>${esc(titleOf(p))}</b> is open in the studio</span><button class="cp-lnk" data-act="switch" data-k="${esc(p)}">Switch to its conversation</button>` : '');
    }
  }
  function optsMenu(o) {
    const seg = (key, list, cur) => `<span class="cp-o">${list.map(x => `<button data-act="opt" data-key="${key}" data-val="${esc(x[0])}"${x[0] === cur ? ' class="on"' : ''}>${esc(x[1])}</button>`).join('')}</span>`;
    const sz = obj(o.size);
    const size = o.size ? `<span class="cp-o"><button data-act="opt" data-key="size" data-val="">Hange asks</button><button class="on">Type it</button></span><span></span><span class="cp-dims">${['width', 'depth', 'height'].map(d => `<input data-opt="${d}" inputmode="decimal" placeholder="${d}" value="${esc(sz[d] == null ? '' : sz[d])}" aria-label="${d} in cm">`).join('×')}<span>cm</span></span>`
      : `<span class="cp-o"><button class="on">Hange asks</button><button data-act="opt" data-key="size" data-val="type">Type it</button></span>`;
    const budget = o.budget_usd != null ? `<span class="cp-o"><button data-act="opt" data-key="budget" data-val="">Default</button><button class="on">Set one</button></span><span></span><span class="cp-dims">$<input data-opt="budget" inputmode="decimal" value="${esc(o.budget_usd === '' ? '' : o.budget_usd)}" aria-label="Budget in dollars"></span>`
      : `<span class="cp-o"><button class="on">Default</button><button data-act="opt" data-key="budget" data-val="set">Set one</button></span>`;
    return `<div class="cp-menu cp-opts on" role="dialog" aria-label="New model options"><div class="cp-opt"><span>Built for</span>${seg('target', TARGETS, o.target)}<span>Detail</span>${seg('detail', DETAILS, o.detail)}<span>Size</span>${size}<span>Budget</span>${budget}</div></div>`;
  }

  // What to suggest next, from the model's state.
  function suggestions() {
    const k = S.thread;
    if (!k || k === 'archive') return [];
    if (isDraft(k)) {
      const c = cacheOf(k);
      return c.msgs.length ? [] : ['A low walnut coffee table with a lower shelf', 'A ceramic mug with a thick handle', 'A desk lamp with a hinged arm'].map(t => ({ t }));
    }
    const t = threadOf(k) || {}, m = openModel(k);
    if (t.building || (m && m.running) || runFor(k)) return [{ t: 'How is it going?' }, { t: 'Stop the build', run: () => confirmStop() }];
    if (S.asks.some(a => a && a.project === k)) return [{ t: 'What else would you change?' }];
    if (!m) return [];
    const out = [], v = ctxVersion(k), n = obj(m.next);
    const nextV = arr(m.versions).reduce((a, x) => Math.max(a, (x && x.number) || 0), 0) + 1;
    if (arr(n.items).length) out.push({ t: `Build v${nextV} with this plan`, run: () => buildNext() });
    const plain = v && obj(v.plain);
    if (v && v.score != null && plain && plain.pass != null && !plain.passed) out.push({ t: `Why ${v.score} and not ${plain.pass}?` });
    if (v && v.score != null) out.push({ t: '@Annie what would you change first?', prefill: true });
    if (v && v.accepted) out.push({ t: '/export Unity', prefill: true });
    if (!arr(m.versions).length) out.push({ t: 'How is it going?' });
    return out.slice(0, 4);
  }
  function renderSugg() {
    S.suggList = suggestions();
    set(ref('sugg'), S.suggList.map((s, i) => `<button data-act="sugg" data-i="${i}">${esc(s.t)}</button>`).join(''));
  }

  function renderChips() {
    const chips = [];
    if (S.part && S.part.name) chips.push(`<span>Part: ${esc(String(S.part.name).toLowerCase())}<button data-act="unpart" aria-label="Remove">${icon('x')}</button></span>`);
    S.files.forEach((f, i) => chips.push(`<span class="cp-fchip"><img src="${esc(f.url)}" alt="">${esc(f.name || 'picture')}<button data-act="unfile" data-i="${i}" aria-label="Remove this picture">${icon('x')}</button></span>`));
    if (S.uploading) chips.push('<span class="cp-up">Uploading…</span>');
    set(ref('chips'), chips.join(''));
    const k = S.thread, hint = ref('hint');
    if (hint) hint.textContent = k === 'archive' ? 'Read only' : isDraft(k) ? 'Pictures and options stay with this draft'
      : S.part ? 'Hange sees what you pointed at' : 'Select a part, then Ask about this';
    const c = composer();
    if (c) {
      const draft = isDraft(k), empty = draft && !cacheOf(k).msgs.length;
      c.placeholder = k === 'archive' ? 'These older messages are read only' : empty ? 'A low walnut coffee table with a lower shelf…' : draft ? 'Type your own answer' : 'Ask for a change, or type / for commands';
      c.disabled = k === 'archive';
    }
  }

  function orphanAsks(k, list) {
    const qids = new Set();
    list.forEach(m => cardsOf(m).forEach(c => { if (c.type === 'question' && c.qid != null) qids.add(String(c.qid)); }));
    return S.asks.filter(a => a && a.project === k && a.qid != null && !qids.has(String(a.qid)));
  }
  function renderMsgs(keep) {
    const box = ref('msgs'), k = S.thread;
    if (!box) return;
    const c = k ? cacheOf(k) : null, list = c ? c.msgs : [];
    const before = keep === 'older' ? box.scrollHeight - box.scrollTop : box.scrollTop;
    let html = '';
    if (!k) html = '<div class="cp-empty">Pick a conversation above, or start a new model.</div>';
    else if (!list.length && isDraft(k)) html = '<div class="cp-empty-new"><h4>What should the studio build?</h4><div>Describe it in your own words or drop in a reference picture. Hange asks at most two questions, then shows you a brief before anything is built.</div></div>';
    else {
      if (c.loading && c.loaded) html += '<div class="cp-day">Loading older messages…</div>';
      let day = '';
      list.forEach((m, i) => {
        const d = dayOf(m.created);
        if (d && d !== day) { day = d; html += `<div class="cp-day">${esc(d)}</div>`; }
        html += msgHTML(m, i);
      });
      orphanAsks(k, list).forEach(a => {
        html += msgHTML({ id: 'ask-' + a.qid, project: k, role: 'agent', text: a.text || '', created: a.created || '',
                          meta: { agent: a.agent || 'hange', attachments: [], cards: [{ type: 'question', qid: a.qid, options: a.options }] } }, 0);
      });
      if (!list.length && !html) html = `<div class="cp-empty">${c.loading ? 'Loading…' : k === 'archive' ? 'No older messages.' : 'No messages about this model yet. Ask Hange for a change, or press a suggestion below.'}</div>`;
    }
    if (k && S.stopAsk === k) html += stopCard(k);
    if (k && S.typing[k] && Date.now() - S.typing[k] < 5 * 60 * 1000) html += `<div class="cp-m">${avatar('hange')}<div class="cp-mb"><div class="cp-typing" aria-label="Hange is typing"><i></i><i></i><i></i></div></div></div>`;
    box.innerHTML = html;
    box._html = html;
    if (keep === 'older') box.scrollTop = box.scrollHeight - before;
    else box.scrollTop = keep ? before : box.scrollHeight;
  }
  function renderAll() {
    if (!root) return;
    renderHead(); renderCtx(); renderMsgs(); renderSugg(); renderChips();
  }
  // The live parts of progress cards follow the build in place, so the scroll stays.
  function updateProgress() {
    const box = ref('msgs');
    if (!box || !box.querySelectorAll) return;
    [...box.querySelectorAll('[data-progress]')].forEach(el => {
      const [k, v] = String(el.dataset.progress || '').split('|');
      const html = progressInner(k, v);
      if (el._html !== html) { el.innerHTML = html; el._html = html; }
    });
  }

  // ---- threads --------------------------------------------------------------------------
  function seedFromPage(k) {
    const pg = S.page || {}, m = pg.model;
    const c = cacheOf(k);
    if (c.loaded || !m || m.project !== k || !Array.isArray(pg.chat)) return;
    const mine = pg.chat.filter(x => x && (x.project === k || x.project === undefined)).map(x => norm(x, k)).filter(Boolean);
    if (mine.length) c.msgs = merge(mine, c.msgs);
  }
  async function loadThread(k, older) {
    if (!k) return;
    const c = cacheOf(k);
    if (c.loading || (older && (!c.loaded || !c.more))) return;
    const oldest = c.msgs.find(m => m.id != null);
    if (older && !oldest) return;
    c.loading = true;
    const q = new URLSearchParams({ project: k, limit: String(PAGE) });
    if (older) q.set('before', String(oldest.id));
    if (older && k === S.thread) renderMsgs(true);
    try {
      const r = await api('/api/messages?' + q);
      let list = Array.isArray(r) ? r.filter(x => x && (x.project || 'archive') === k) : arr(obj(r).messages);
      list = list.map(x => norm(x, k)).filter(Boolean);
      c.msgs = older ? merge(list, c.msgs) : merge(list, c.msgs);
      c.more = !Array.isArray(r) && list.length >= PAGE;
      c.loaded = true;
    } catch (e) {
      c.loaded = true; c.more = false;
      if (k === S.thread && !c.msgs.length) toast('Could not load the conversation: ' + e.message);
    }
    c.loading = false;
    if (k === S.thread) { renderMsgs(older ? 'older' : false); renderSugg(); renderChips(); }
  }
  function setThread(k, force) {
    if (!k) return false;
    if (k === S.thread) { S.pendingSwitch = null; renderCtx(); return true; }
    if (!force && composerText().trim()) { S.pendingSwitch = k; renderCtx(); return false; }
    S.thread = k; S.pendingSwitch = null; S.part = null; S.menu = null; S.stopAsk = null; S.unread[k] = false; S.cmenu = null;
    showCmenu(null);
    seedFromPage(k);
    renderAll();
    if (!cacheOf(k).loaded) loadThread(k);
    return true;
  }
  function pickThread(k) {
    S.menu = null;
    setThread(k, true);
    if (isModel(k)) { const m = model(); if (!m || m.project !== k) callApp('selectProject', k); }
    focusComposer();
  }

  // ---- sending --------------------------------------------------------------------------
  function push(k, m) {
    const c = cacheOf(k);
    c.msgs.push(m);
    if (k === S.thread) renderMsgs();
    return m;
  }
  function clearComposer() {
    const c = composer();
    if (c) c.value = '';
    S.part = null; S.files = [];
    showCmenu(null);
    renderChips();
  }
  function versionNumber(k) { const v = ctxVersion(k); return v && v.number != null ? v.number : undefined; }
  function send(textArg) {
    const k = S.thread;
    const text = String(textArg != null ? textArg : composerText()).trim();
    if (!k) { toast('Pick a conversation first'); return; }
    if (k === 'archive') { toast('These older messages are read only'); return; }
    if (!text && !S.files.length) return;
    if (S.uploading) { toast('Wait for the picture to finish uploading'); return; }
    if (text.charAt(0) === '/' && command(text)) { if (textArg == null) clearComposer(); return; }
    const at = text.match(/^@([A-Za-z]+)[\s,:]*([\s\S]*)$/);
    if (at) {
      const id = castId(at[1]);
      if (id && id !== 'hange') { askMember(id, at[2].trim(), text); if (textArg == null) clearComposer(); return; }
    }
    const files = textArg == null ? S.files.slice() : [], part = textArg == null ? S.part : null;
    const body = { text, attachments: files.map(f => f.id) };
    if (isDraft(k)) {
      body.draft = k.slice(6);
      const d = draftOf(k);
      if (d && !d.title && text) { d.title = text.length > 42 ? text.slice(0, 40).trim() + '…' : text; saveDrafts(); renderHead(); }
      body.options = optionsBody(draftOpts(d));
    } else {
      body.project = k;
      const vn = versionNumber(k);
      if (vn != null) body.version = vn;
      if (part) body.part = { name: part.name, version: part.version };
    }
    const mine = { id: null, project: k, role: 'user', text, created: new Date().toISOString().slice(0, 19), pending: true,
                   meta: { attachments: files.map(f => ({ url: f.url, name: f.name })), part: part || undefined } };
    if (textArg == null) clearComposer();
    S.typing[k] = Date.now();
    push(k, mine);
    renderSugg();
    return api('/api/chat', body).then(r => {
      r = obj(r);
      if (r.queued) mine.queued = true;
      if (r.role && r.text && (r.role === 'assistant' || r.role === 'director')) addIfMissing(k, norm(Object.assign({ project: k }, r), k));
      if (S.typing[k]) setTimeout(() => { delete S.typing[k]; if (k === S.thread) renderMsgs(true); }, 400);
      if (k === S.thread) renderMsgs(true);
    }).catch(e => {
      delete S.typing[k];
      mine.pending = false; mine.failed = true;
      if (k === S.thread) renderMsgs(true);
      toast('Not sent: ' + e.message);
    });
  }
  function addIfMissing(k, m) {
    if (!m) return;
    const c = cacheOf(k);
    if (c.msgs.some(x => (m.id != null && x.id === m.id) || (x.role === m.role && x.text === m.text && x.role !== 'user'))) return;
    c.msgs.push(m);
  }
  function optionsBody(o) {
    const out = { target: o.target, detail: o.detail };
    if (o.size && typeof o.size === 'object') {
      const s = {};
      ['width', 'depth', 'height'].forEach(d => { if (o.size[d] !== '' && o.size[d] != null && !isNaN(Number(o.size[d]))) s[d] = Number(o.size[d]); });
      if (Object.keys(s).length) out.size = Object.assign(s, { unit: 'cm' });
    }
    if (o.budget_usd !== '' && o.budget_usd != null && !isNaN(Number(o.budget_usd))) out.budget_usd = Number(o.budget_usd);
    return out;
  }

  async function askMember(id, text, raw) {
    const k = S.thread, c = obj((MG.cast || {})[id]);
    if (!isModel(k)) { toast(`Ask ${c.name || 'the team'} from a model's conversation`); return; }
    if (!text) { prefill('@' + (c.name || id) + ' '); return; }
    push(k, { id: null, project: k, role: 'user', text, created: new Date().toISOString().slice(0, 19), pending: true, meta: { attachments: [], to: id } });
    S.typing[k] = Date.now();
    try {
      const r = obj(await api(`/api/agents/${enc(c.role || id)}/chat`, { text, project: k }));
      const reply = r.text || r.reply || r.answer;
      if (reply) addIfMissing(k, norm({ project: k, role: 'agent', text: reply, meta: { agent: id } }, k));
    } catch (e) { toast('Not sent: ' + e.message); }
    delete S.typing[k];
    if (k === S.thread) renderMsgs();
  }

  // ---- commands -------------------------------------------------------------------------
  const COMMANDS = [['/new', 'Start a new model'], ['/change ', 'Add a change to the next version'], ['/build', 'Build the next version'],
                    ['/stop', 'Stop the build'], ['/export Unity', 'Export this version'], ['/review', 'Ask Annie to review again'],
                    ['/compare v2 v3', 'Compare two versions']];
  function command(text) {
    const [cmd, ...rest] = text.split(/\s+/), arg = text.slice(cmd.length).trim(), k = S.thread;
    const needModel = () => { if (isModel(k)) return true; toast(cmd + ' works in a model\'s conversation'); return false; };
    switch (cmd.toLowerCase()) {
      case '/new': newDraft(); return true;
      case '/change':
        if (!arg) { prefill('/change '); return true; }
        send(arg); return true;
      case '/build': if (needModel()) buildNext(); return true;
      case '/stop': if (needModel()) confirmStop(); return true;
      case '/export':
        if (!needModel()) return true;
        showModel(k);
        if (!callApp('openExport', arg || null)) goMode('export');
        return true;
      case '/review':
        if (!needModel()) return true;
        goMode('review');
        if (arg) askMember('annie', arg, text);
        return true;
      case '/compare': {
        if (!needModel()) return true;
        const vs = rest.map(vnum).filter(x => x != null && !isNaN(x));
        showModel(k);
        if (!callApp('compare', vs[0], vs[1])) toast('Compare two versions from a version\'s ⋯ menu');
        return true;
      }
      default: return false;
    }
  }
  function showModel(k) { if (isModel(k)) { const m = model(); if (!m || m.project !== k) callApp('selectProject', k); } }
  function goMode(mode) {
    showModel(S.thread);
    if (!callApp('setMode', mode)) callApp('show', 'studio');
  }
  function lastPlan(k) {
    const list = cacheOf(k).msgs;
    for (let i = list.length - 1; i >= 0; i--) {
      const c = cardsOf(list[i]).find(x => x.type === 'plan');
      if (c) return { c, m: list[i], mid: list[i].id != null ? String(list[i].id) : 'i' + i };
    }
    return null;
  }
  async function buildNext(mid) {
    const k = S.thread;
    if (!isModel(k)) return;
    const list = cacheOf(k).msgs;
    let plan = null;
    if (mid != null) {
      const i = list.findIndex((m, n) => (m.id != null ? String(m.id) : 'i' + n) === String(mid));
      const c = i >= 0 && cardsOf(list[i]).find(x => x.type === 'plan');
      if (c) plan = { c, m: list[i], mid: String(mid) };
    } else plan = lastPlan(k);
    const body = {};
    if (plan) {
      const items = arr(plan.c.items).map((it, n) => ({ i: it && it.i != null ? it.i : n })).filter(it => !S.unticked.has(plan.mid + ':' + it.i)).map(it => it.i);
      if (!items.length && arr(plan.c.items).length) { toast('Tick at least one change, or add your own'); return; }
      body.items = items;
    }
    try {
      await api(`/api/projects/${enc(k)}/next`, body);
      if (plan) S.built[plan.mid] = true;
      toast('Sent to the team');
    } catch (e) { toast('Could not start the build: ' + e.message); }
    if (k === S.thread) { renderMsgs(true); renderSugg(); }
  }
  function confirmStop() {
    const k = S.thread;
    if (!isModel(k)) return;
    S.stopAsk = k;
    renderMsgs();
  }
  function stopCard(k) {
    const m = openModel(k), q = arr(m && m.queue);
    const name = titleOf(k);
    const acts = q.length
      ? `<button class="cp-bt p sm" data-act="stop-go" data-q="keep">Stop, keep the queue</button><button class="cp-bt sm" data-act="stop-go" data-q="drop">Stop and drop the queue</button>`
      : '<button class="cp-bt p sm" data-act="stop-go" data-q="keep">Stop the build</button>';
    return `<div class="cp-card cp-stop"><b>Stop the build of ${esc(name)}?</b><div class="cp-sub">What the team built so far is kept.${q.length ? ` ${q.length} queued change${q.length > 1 ? 's are' : ' is'} waiting: keep ${q.length > 1 ? 'them' : 'it'} for the next build, or drop ${q.length > 1 ? 'them' : 'it'}?` : ''}</div><div class="cp-acts">${acts}<button class="cp-bt sm" data-act="stop-cancel">Cancel</button></div></div>`;
  }
  async function stopGo(queue) {
    const k = S.stopAsk;
    S.stopAsk = null;
    if (!k) return;
    try { await api(`/api/projects/${enc(k)}/stop`, { queue: queue === 'drop' ? 'drop' : 'keep' }); toast('Stopped the build of ' + titleOf(k)); }
    catch (e) { toast('Could not stop: ' + e.message); }
    if (k === S.thread) renderMsgs();
  }

  // ---- answers, drafts ------------------------------------------------------------------
  async function choose(qid, choice, project) {
    const k = project || S.thread;
    if (isDraft(k)) { if (qid) S.answered[qid] = choice; send(choice); return; }
    if (qid) S.answered[qid] = choice;
    if (k === S.thread) renderMsgs(true);
    try {
      const r = obj(await api('/api/answer', { project: k, qid, choice }));
      if (r.action === 'compose') prefill(r.prefill || 'Comments for the next version: ');
      else if (r.action === 'accepted') toast(`Accepted v${r.version}. Its files are in Export.`);
      else toast('Sent: ' + choice);
      S.asks = S.asks.filter(a => !(a && String(a.qid) === String(qid)));
    } catch (e) {
      delete S.answered[qid];
      toast('Not sent: ' + e.message);
    }
    if (k === S.thread) { renderMsgs(true); renderHead(); }
  }
  async function newDraft() {
    open();
    try {
      const r = obj(await api('/api/drafts', {}));
      const id = r.draft || r.id;
      if (!id) throw new Error('no draft id');
      S.drafts.unshift({ id: String(id), title: '', options: {} });
      saveDrafts();
      cacheOf('draft:' + id).loaded = true;
      cacheOf('draft:' + id).more = false;
      setThread('draft:' + id, true);
      focusComposer();
      return 'draft:' + id;
    } catch (e) { toast('Could not start a new model: ' + e.message); return null; }
  }
  async function startDraft(id) {
    const k = id ? 'draft:' + id : S.thread;
    const d = draftOf(k);
    if (!isDraft(k)) return;
    try {
      const r = obj(await api(`/api/drafts/${enc(k.slice(6))}/start`, { options: optionsBody(draftOpts(d)) }));
      if (!r.project) throw new Error('the model was not created');
      S.drafts = S.drafts.filter(x => 'draft:' + x.id !== k);
      saveDrafts();
      const moved = cacheOf(k).msgs.map(m => Object.assign({}, m, { project: r.project }));
      delete S.cache[k];
      const c = cacheOf(r.project);
      c.msgs = merge(c.msgs, moved);
      if (!threadOf(r.project)) S.threads.unshift({ project: r.project, title: (d && d.title) || r.title || r.project, building: true, last: 'Building v1' });
      setThread(r.project, true);
      loadThread(r.project);
      callApp('selectProject', r.project);
    } catch (e) { toast('Could not start: ' + e.message); }
  }
  function setOpt(key, val) {
    const d = draftOf(S.thread);
    if (!d) return;
    d.options = draftOpts(d);
    if (key === 'target' || key === 'detail') d.options[key] = val;
    if (key === 'size') d.options.size = val ? { width: '', depth: '', height: '' } : null;
    if (key === 'budget') d.options.budget_usd = val ? '' : null;
    saveDrafts();
    renderCtx();
  }
  function optInput(el) {
    const d = draftOf(S.thread);
    if (!d || !el || !el.dataset) return;
    d.options = draftOpts(d);
    const k = el.dataset.opt;
    if (k === 'budget') d.options.budget_usd = el.value;
    else { d.options.size = Object.assign({ width: '', depth: '', height: '' }, obj(d.options.size)); d.options.size[k] = el.value; }
    saveDrafts();
  }

  // ---- pictures -------------------------------------------------------------------------
  function readFile(file) {
    return new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(r.result);
      r.onerror = () => reject(new Error('could not read the file'));
      r.readAsDataURL(file);
    });
  }
  async function attach(files) {
    const list = [...(files && files.length != null ? files : [files])].filter(Boolean);
    if (!list.length) return;
    if (S.thread === 'archive' || !S.thread) { toast('Open a model\'s conversation to attach pictures'); return; }
    open();
    for (const f of list) {
      if (S.files.length + S.uploading >= 4) { toast('Up to four pictures per message'); break; }
      S.uploading++;
      renderChips();
      try {
        let blob = f, name = f.name || '';
        if (typeof f === 'string' || (f.url && typeof Blob !== 'undefined' && !(f instanceof Blob))) {
          const url = typeof f === 'string' ? f : f.url;
          name = (f && f.name) || String(url).split('/').pop().split('?')[0];
          blob = await (await fetch(url)).blob();
        }
        if (!/^image\//.test(blob.type || '')) throw new Error((name || 'that file') + ' is not an image');
        const up = obj(await api('/api/uploads', { data: await readFile(blob) }));
        if (!up.id) throw new Error('the upload failed');
        S.files.push({ id: up.id, url: up.url || '/uploads/' + up.id, name });
      } catch (e) { toast('Could not attach: ' + e.message); }
      S.uploading--;
      renderChips();
      if (isDraft(S.thread)) renderMsgs(true);
    }
    focusComposer();
  }

  // ---- @ and / menu ---------------------------------------------------------------------
  function cmenuItems(v) {
    const sl = v.match(/^(\/\S*)$/);
    if (sl) return COMMANDS.filter(c => c[0].indexOf(sl[1].toLowerCase()) === 0 || sl[1] === '/').map(c => ({ ins: c[0], label: c[0].trim(), hint: c[1], whole: true }));
    const at = v.match(/(^|\s)@([A-Za-z]*)$/);
    if (at) {
      const q = at[2].toLowerCase();
      return team().filter(p => !q || p.name.toLowerCase().indexOf(q) === 0).map(p => ({ ins: '@' + p.name + ' ', label: '@' + p.name, hint: ROLE_WORD[p.role] || p.role, start: v.length - at[2].length - 1 }));
    }
    return [];
  }
  function showCmenu(items) {
    S.cmenu = items && items.length ? { items, i: 0 } : null;
    drawCmenu();
  }
  function drawCmenu() {
    const el = ref('cmenu');
    if (!el) return;
    const m = S.cmenu;
    if (!m) { el.classList.remove('on'); set(el, ''); return; }
    set(el, m.items.map((it, i) => `<button role="option" data-act="cmd" data-i="${i}"${i === m.i ? ' class="on" aria-selected="true"' : ''}><b>${esc(it.label)}</b><span>${esc(it.hint)}</span></button>`).join(''));
    el.classList.add('on');
  }
  function pickCmenu(i) {
    const m = S.cmenu, c = composer();
    const it = m && m.items[i];
    if (!it || !c) return;
    const v = String(c.value || '');
    c.value = it.whole ? it.ins : v.slice(0, it.start) + it.ins;
    showCmenu(null);
    focusComposer();
  }
  function onInput() {
    const v = composerText();
    showCmenu(cmenuItems(v));
    if (!v.trim() && S.pendingSwitch) { const p = S.pendingSwitch; setThread(p); }
  }
  function onKey(e) {
    const m = S.cmenu;
    if (m && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      e.preventDefault();
      m.i = (m.i + (e.key === 'ArrowDown' ? 1 : m.items.length - 1)) % m.items.length;
      drawCmenu();
      return;
    }
    if (m && (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey))) { e.preventDefault(); pickCmenu(m.i); return; }
    if (e.key === 'Escape' && (m || S.menu)) { e.preventDefault(); e.stopPropagation(); showCmenu(null); S.menu = null; renderThreads(); renderCtx(); return; }
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
  }
  function focusComposer() {
    const c = composer();
    if (c && c.focus && !c.disabled) {
      try { c.focus({ preventScroll: true }); const n = String(c.value || '').length; if (c.setSelectionRange) c.setSelectionRange(n, n); } catch (e) { /* not focusable */ }
    }
  }

  // ---- clicks ---------------------------------------------------------------------------
  function act(name, d, el) {
    d = d || {};
    switch (name) {
      case 'close': close(); break;
      case 'wide': S.wide = app && app.toggleChatWide ? !!app.toggleChatWide() : !S.wide; if (root) root.classList.toggle('wide', S.wide); renderHead(); break;
      case 'threads': S.menu = S.menu === 'threads' ? null : 'threads'; renderThreads(); break;
      case 'pick-thread': pickThread(d.k); break;
      case 'switch': setThread(d.k, true); break;
      case 'new': S.menu = null; renderThreads(); newDraft(); break;
      case 'opts': S.menu = S.menu === 'opts' ? null : 'opts'; renderCtx(); break;
      case 'opt': setOpt(d.key, d.val); break;
      case 'sugg': { const s = (S.suggList || [])[Number(d.i)]; if (!s) break; if (s.run) s.run(); else if (s.prefill) prefill(s.t + ' '); else send(s.t); break; }
      case 'send': send(); break;
      case 'pick-file': { const f = ref('file'); if (f && f.click) f.click(); break; }
      case 'at': case 'slash': {
        const c = composer();
        if (!c) break;
        const v = String(c.value || '');
        c.value = name === 'slash' ? '/' : v + (v && !/\s$/.test(v) ? ' @' : '@');
        showCmenu(cmenuItems(c.value)); focusComposer(); break;
      }
      case 'cmd': pickCmenu(Number(d.i)); break;
      case 'unpart': S.part = null; renderChips(); break;
      case 'unfile': S.files.splice(Number(d.i), 1); renderChips(); break;
      case 'unfold': S.unfolded.add(String(d.id)); renderMsgs(true); break;
      case 'choice': choose(d.qid || null, d.choice, d.p || S.thread); break;
      case 'tick': { const on = el ? !!el.checked : S.unticked.has(d.k); on ? S.unticked.delete(d.k) : S.unticked.add(d.k); break; }
      case 'build': buildNext(d.id); break;
      case 'prefill': prefill(d.text || ''); break;
      case 'start': startDraft(d.draft); break;
      case 'review': showModelVersion(d.p || S.thread, d.v); goMode('review'); break;
      case 'compare': showModel(d.p || S.thread); if (!callApp('compare', Number(d.a), Number(d.b))) toast('Compare two versions from a version\'s ⋯ menu'); break;
      case 'mode': goMode(d.mode); break;
      case 'stop': confirmStop(); break;
      case 'stop-go': stopGo(d.q); break;
      case 'stop-cancel': S.stopAsk = null; renderMsgs(true); break;
      default: break;
    }
  }
  function showModelVersion(k, v) {
    if (!isModel(k)) return;
    const m = model();
    if (m && m.project === k && v) {
      if (!callApp('pickVersion', 'v' + v)) callApp('selectProject', k, 'v' + v);
    } else callApp('selectProject', k, v ? 'v' + v : undefined);
  }

  function bind() {
    root.addEventListener('click', e => {
      const t = e.target && e.target.closest ? e.target.closest('[data-act]') : null;
      if (t && root.contains(t)) {
        if (t.tagName === 'INPUT') return;   // tick boxes go through 'change'
        e.preventDefault();
        act(t.dataset.act, t.dataset, t);
        return;
      }
      if (S.menu && !(e.target.closest && e.target.closest('.cp-menu'))) { S.menu = null; renderThreads(); renderCtx(); }
    });
    root.addEventListener('change', e => {
      const t = e.target;
      if (t && t.dataset && t.dataset.act === 'tick') act('tick', t.dataset, t);
      if (t && t.dataset && t.dataset.r === 'file') { attach(t.files); t.value = ''; }
    });
    root.addEventListener('input', e => {
      const t = e.target;
      if (t && t.dataset && t.dataset.r === 'cin') onInput();
      if (t && t.dataset && t.dataset.opt) optInput(t);
    });
    const c = composer();
    if (c) c.addEventListener('keydown', onKey);
    const box = ref('msgs');
    if (box) box.addEventListener('scroll', () => { if (box.scrollTop < 60 && S.thread) loadThread(S.thread, true); }, { passive: true });
    root.addEventListener('paste', e => {
      const files = [...((e.clipboardData && e.clipboardData.files) || [])].filter(f => /^image\//.test(f.type));
      if (files.length) { e.preventDefault(); attach(files); }
    });
  }

  // ---- the interface the page shell uses -------------------------------------------------
  function open(opts) {
    if (!root) return;
    S.open = true;
    root.hidden = false;
    root.classList.add('on');
    if (root.setAttribute) root.setAttribute('aria-hidden', 'false');
    sideRoom(true);
    if (opts && opts.thread) setThread(opts.thread, true);
    if (!S.thread) { const m = model(); setThread((m && m.project) || (S.threads[0] && S.threads[0].project) || null, true); }
    if (S.thread) S.unread[S.thread] = false;
    renderAll();
    if (!opts || opts.focus !== false) setTimeout(focusComposer, 60);
  }
  function close() {
    if (!root) return;
    S.open = false; S.menu = null;
    root.classList.remove('on');   // its width (and widened state) stays for next time
    if (root.setAttribute) root.setAttribute('aria-hidden', 'true');
    showCmenu(null);
    sideRoom(false);
  }
  // The chat is a column of the studio: the studio's bars and handles make room for it while it shows.
  function sideRoom(on) {
    const st = document.getElementById('v-studio');
    if (st && st.classList) st.classList.toggle('chat-off', !on);
    if (app && app.chatShown) app.chatShown(on);
  }
  function prefill(text) {
    open({ focus: false });
    const c = composer();
    if (c) { c.value = text || ''; showCmenu(cmenuItems(c.value)); }
    focusComposer();
  }
  function askAbout(part) {
    if (!part || !part.name) return;
    const m = model();
    if (m && m.project && S.thread !== m.project) setThread(m.project, !composerText().trim());
    S.part = { name: String(part.name), version: part.version != null ? part.version : versionNumber(S.thread) };
    open();
    renderChips();
  }
  function setModel(project) {
    if (!project) { if (!S.thread && S.threads[0]) setThread(S.threads[0].project); return; }
    setThread(project, false);
  }
  function askSig(list) { return list.map(a => a && a.qid).join(','); }
  function onData(page) {
    page = obj(page);
    S.page = page;
    if (Array.isArray(page.threads)) S.threads = page.threads.filter(t => t && t.project);
    const prevAsks = askSig(S.asks.filter(a => a && a.project === S.thread));
    if (Array.isArray(page.asks)) {
      S.asks = page.asks.filter(a => a && a.qid != null && !S.answered[a.qid]);
      const fresh = S.asks.filter(a => S.seenAsks && !S.seenAsks.has(String(a.qid)));
      S.seenAsks = new Set([...(S.seenAsks || []), ...S.asks.map(a => String(a.qid))]);
      fresh.forEach(a => {
        if (S.open && S.thread === a.project) return;
        const who = obj((MG.cast || {})[castId(a.agent) || 'hange']).name || 'Hange';
        toast(`${who} asks about ${titleOf(a.project)}: ${firstSentence(a.text)}`, 'Answer', () => { open(); setThread(a.project, !composerText().trim()); });
      });
    }
    if (!S.thread) {
      const m = page.model;
      if (m && m.project) setThread(m.project);
      else if (S.threads[0]) setThread(S.threads[0].project);
    } else seedFromPage(S.thread);
    if (!root) return;
    renderHead(); renderCtx(); renderSugg();
    const m = model(), k = S.thread;
    const sig = [askSig(S.asks.filter(a => a && a.project === k)), m && m.project === k ? arr(m.versions).map(v => v && v.id + v.state).join(',') + (m.running ? 'r' : '') : '', !!runFor(k)].join('|');
    if (sig !== S.sig || prevAsks !== askSig(S.asks.filter(a => a && a.project === k))) { S.sig = sig; renderMsgs(true); }
    else updateProgress();
  }
  function onMessage(msg) {
    const m = norm(msg);
    if (!m) return;
    const k = m.project || 'archive';
    const c = cacheOf(k);
    if (m.id != null && c.msgs.some(x => x.id === m.id)) return;
    if (m.role === 'user') {
      const i = c.msgs.findIndex(x => x.pending && x.role === 'user' && (x.text === m.text || (!x.text && m.text === '(see the attached image)')));
      if (i >= 0) { m.queued = m.queued || c.msgs[i].queued; c.msgs.splice(i, 1, m); } else c.msgs.push(m);
    } else {
      c.msgs.push(m);
      delete S.typing[k];
      if (k !== S.thread) S.unread[k] = true;
      else if (!S.open) {
        const who = obj((MG.cast || {})[castId(m.meta.agent) || 'hange']).name || 'Hange';
        toast(`${who}: ${m.text.slice(0, 80)}${m.text.length > 80 ? '…' : ''}`, 'Open chat', () => open());
      }
    }
    const t = threadOf(k);
    if (t) { t.last = m.text.slice(0, 80); t.last_at = m.created; }
    if (k === S.thread) { renderMsgs(); renderSugg(); renderChips(); }
    renderThreads();
  }
  function init(a) {
    app = a || MG.app || {};
    root = document.getElementById('chat');
    S.drafts = loadDrafts();
    if (!root) return;
    if (root.classList) root.classList.add('chat-panel');
    root.innerHTML = shell();
    root.hidden = false;
    if (root.setAttribute) root.setAttribute('aria-hidden', 'true');
    bind();
    if (app.data) onData(Object.assign({}, app.data, S.page));
    renderAll();
    const tick = setInterval(() => { if (S.open) updateProgress(); }, 2000);
    if (tick && tick.unref) tick.unref();
  }

  window.MGChat = {
    init, open, close, isOpen: () => S.open,
    toggle(opts) { S.open ? close() : open(opts); },
    setModel, newDraft, onData, onMessage, askAbout, attach, prefill,
    _t: { S, act, send, setThread, norm, msgHTML, cardHTML, renderMsgs, onKey, cmenuItems, suggestions }   // for tests/page_asks.js
  };
})();
