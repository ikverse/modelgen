// The app shell: screens, the chat with Hange (a bubble over the workspace), the open model's
// workspace (the 3D view in the centre with the picture strip and the versions, and the tabs
// Review, Build, Export, Shots and Brief on the right), the top bar with the model picker, the
// bottom bar with the running builds, the command menu, shortcuts, toasts, notifications and the
// theme. applyState(snapshot)
// is the one entry point the engine calls; it fans the snapshot out to the studio and
// to every panel that shows agent state. loadData(data) fills everything else.
// Talking back to the engine goes through MG.app.handlers, which live.js sets (demo.js
// sets canned ones); a missing handler means that action is not available.
window.MG = window.MG || {};
(function () {
  'use strict';
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => [...(r || document).querySelectorAll(s)];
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
    data: { model: null, chat: [], models: [], parts: [], activity: [], settings: {}, limits: {} },
    source: 'Waiting for data',
    commands: [],
    handlers: {},
    feed: [],
    prev: {},
    chatOpen: false,
    chatScope: 'model',   // the chat shows this model's messages, or 'all'
    screen: 'studio',
    tab: 'review',        // the open tab: review | build | export | shots | brief
    tabs: {},             // the tab each model was last left on
    auto: {},             // what autoTab saw last, to notice a build starting, a score, an accept
    pending: [],          // reference images attached to the next chat message
    newModel: { attachments: [], size: null, budget: null, target: null, detail: 'game' },
    pic: null,            // a picture of the selected version shown large in the viewer, else null
    cmp: null,            // the compare in the viewer: { a, b } pictures of two versions, else null
    shotsFilter: 'all', shotsPageFilter: 'all', modelsKind: 'All', modelsQ: '',
    exports: {}           // the export options and past exports of each model
  };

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
    $$('[data-act="theme"]').forEach(b => { b.title = t === 'dark' ? 'Light theme' : 'Dark theme'; b.setAttribute('aria-label', b.title); b.innerHTML = MG.icon(t === 'dark' ? 'sun' : 'moon'); });
    $$('input[name="theme"]').forEach(r => { r.checked = r.value === t; });
    if (app.viewer && app.viewer.refreshBackground) requestAnimationFrame(() => app.viewer.refreshBackground());
  }
  app.setTheme = setTheme;

  // ---- screens --------------------------------------------------------------------
  function show(screen) {
    app.screen = screen;
    $$('.screen').forEach(s => s.classList.toggle('on', s.dataset.screen === screen));
    $$('.topnav [data-screen]').forEach(b => { b.classList.toggle('on', b.dataset.screen === screen); b.setAttribute('aria-current', b.dataset.screen === screen ? 'page' : 'false'); });
    closeMenus();
    renderCrumb();
    if (screen === 'models') renderModels();
    if (screen === 'shots') renderShotsPage();
    if (screen === 'parts') renderParts();
    if (screen === 'activity') renderActivityScreen();
    if (screen === 'new') renderNew();
    if (screen === 'settings') renderSettings();
    if (screen === 'studio') requestAnimationFrame(relayout);
  }
  app.show = show;

  function selectedVersion() {
    const m = app.data.model;
    if (!m || !m.versions || !m.versions.length) return null;
    return m.versions.find(v => v.id === m.selected) || m.versions[0];
  }
  app.selectedVersion = selectedVersion;

  // The model picker in the top bar: the open model, and a list of the recent ones to switch to.
  function renderCrumb() {
    const el = $('#model-pick');
    if (!el) return;
    const m = app.data.model, list = app.data.models || [];
    const open = el.querySelector('.menu.on');
    const row = x => `<button class="menu-i${m && x.project === m.project ? ' on' : ''}" role="menuitem" data-go="studio" data-project="${esc(x.project || '')}"><span class="mi-pic">${MG.pic(x, 34)}</span><span class="grow"><span class="b5 block ell">${esc(x.name)}</span><span class="xs mu block ell"><span class="sq s-${esc(x.status)}"></span>${esc(x.meta || '')}</span></span></button>`;
    const html = `<button class="model-btn" data-act="model-menu" aria-haspopup="true" aria-expanded="${!!open}" title="Switch model">${m ? `<span class="mpic">${MG.pic((m.versions || []).find(v => v.thumb) || m, 24)}</span><span class="ell">${esc(m.name)}</span>` : '<span class="mpic">' + MG.icon('box') + '</span><span class="mu">No model open</span>'}${MG.icon('chevron-down', 'mu')}</button>
      <div class="menu model-menu${open ? ' on' : ''}" id="model-menu" role="menu"><div class="lbl" style="margin:6px 8px">Recent models</div>${list.slice(0, 12).map(row).join('') || '<div class="xs mu" style="padding:8px">No models yet.</div>'}<button class="menu-i mi-all" role="menuitem" data-go="models">See all ${list.length} models</button></div>`;
    setHtml(el, html);
  }

  // ---- chat with Hange ------------------------------------------------------------
  // Messages in a row from the same side form a group: Hange's picture shows on the first one only.
  function msgHTML(m, i, list) {
    const cont = i > 0 && list[i - 1].from === m.from ? ' cont' : '';
    const time = m.time ? `<div class="ctime">${esc(m.time)}</div>` : '';
    const att = (m.attachments || []).length ? `<div class="atts">${m.attachments.map(u => `<button class="att" data-act="lightbox" data-src="${esc(u)}" aria-label="Open the attached image"><img src="${esc(u)}" alt=""></button>`).join('')}</div>` : '';
    if (m.from === 'you') return `<div class="cm me${cont}"><div class="ccol"><div class="bub" dir="auto">${att}${m.text && m.text !== '(see the attached image)' ? esc(m.text) : ''}</div>${time}</div></div>`;
    let card = '';
    if (m.version) {
      const v = m.version;
      const parts = String(v.meta || '').split(' · ');
      const score = /^\d+(\.\d+)? \/ 10$/.test(parts[0]) ? parts.shift().replace(' / 10', '') : null;
      card = `<button class="vcard lift" data-act="open-version" data-project="${esc(v.project || '')}" data-v="${esc(v.number != null ? 'v' + v.number : '')}" title="Open ${esc(v.title)}"><span class="vthumb">${MG.pic(v, 64, v.kind || 'chair')}</span><span class="grow"><span class="b5 block ell">${esc(v.title)}</span><span class="xs mu block">${esc(parts.join(' · '))}</span></span>${score ? `<span class="vscore" aria-label="score ${esc(score)} out of 10">${esc(score)}</span>` : ''}</button>`;
    }
    return `<div class="cm them${cont}"><div class="cav">${cont ? '' : MG.portrait('hange', 28)}</div><div class="ccol"><div class="bub md" dir="auto">${MG.md(m.text)}</div>${card}${time}</div></div>`;
  }
  const TYPING_MAX_MS = 5 * 60 * 1000;   // stop the dots if no reply ever comes
  // The messages the chat shows: the open model's (and one just sent, not stored yet), or all of them.
  function chatList() {
    const all = app.data.chat || [], m = app.data.model;
    if (app.chatScope === 'all' || !m || !m.project) return all;
    return all.filter(x => x.project === m.project || (!x.project && (x.pending || !x.id)));
  }
  // With every model's messages showing, a small tag says where the talk moves to another model.
  function modelTag(m, i, list) {
    if (app.chatScope !== 'all' || !m.project) return '';
    let prev = null;
    for (let k = i - 1; k >= 0 && !prev; k--) prev = list[k].project;
    if (prev === m.project) return '';
    const known = (app.data.models || []).find(x => x.project === m.project);
    return `<div class="ctag-row"><button class="ctag" data-go="studio" data-project="${esc(m.project)}" title="Open this model">${esc(known ? known.name : m.project)}</button></div>`;
  }
  // The run's progress card goes under Hange's first reply to the message that started it
  // (the last message of yours before the run began); with no reply yet, at the end.
  function chatRunIndex(list) {
    const run = currentRun(), m = app.data.model;
    if (!run || !run.started) return -1;
    if (app.chatScope !== 'all' && m && m.project && run.project && run.project !== m.project) return -1;
    let mine = -1;
    list.forEach((m, i) => { if (m.from === 'you' && m.at && m.at <= run.started) mine = i; });
    if (mine < 0) return -1;
    if (Date.parse(run.started) - Date.parse(list[mine].at) > 10 * 60 * 1000) return list.length - 1;  // not started from the chat
    const reply = list.findIndex((m, i) => i > mine && m.from !== 'you');
    return reply >= 0 ? reply : list.length - 1;
  }
  function renderChatRun() {
    let el = $('#chat-run');
    const list = chatList(), at = chatRunIndex(list);
    if ((el ? Number(el.dataset.at) : -1) !== at) { renderChat(); el = $('#chat-run'); }
    if (!el) return;
    const run = currentRun();
    const html = progressCard(run, 'chat');
    if (el.innerHTML !== html) el.innerHTML = html;
  }
  function renderChat(keepScroll) {
    const box = $('#messages'), list = chatList(), before = box.scrollTop;
    const last = list[list.length - 1];
    if (!last || last.from !== 'you') app.typingSince = null;
    const typing = app.typingSince && Date.now() - app.typingSince < TYPING_MAX_MS;
    const runAt = chatRunIndex(list);
    const runSlot = i => i === runAt ? `<div class="chat-run" id="chat-run" data-at="${i}">${progressCard(currentRun(), 'chat')}</div>` : '';
    const asks = app.chatLoaded ? asking().map(w => ({ w, at: askAt(list, w.data.since) })) : [];
    app.askKey = askKey(asks);
    const askSlot = i => asks.filter(a => a.at === i).map(a => `<div class="cm them ask-row"><div class="cav">${MG.portrait(a.w.castId, 28)}</div><div class="ccol"><div class="ask" id="ask-${esc(a.w.id)}" data-agent="${esc(a.w.id)}">${askCard(a.w)}</div></div></div>`).join('');
    box.innerHTML = (askSlot(-1) + list.map((m, i, l) => modelTag(m, i, l) + msgHTML(m, i, l) + runSlot(i) + askSlot(i)).join('') +
      (typing ? `<div class="cm them"><div class="cav">${MG.portrait('hange', 28)}</div><div class="ccol"><div class="bub typing" aria-label="Hange is typing"><span></span><span></span><span></span></div></div></div>` : '')) ||
      `<div class="empty">${list.length < (app.data.chat || []).length ? 'No messages about this model yet. All models shows the rest of the chat.' : 'Describe an object and Hange starts the team on it.'}</div>`;
    asks.forEach(a => { const el = document.getElementById('ask-' + a.w.id); if (el) el._html = askCard(a.w); });
    box.scrollTop = keepScroll ? before : box.scrollHeight;
    observeAsks();
    renderStrip();
    updateBubble();
  }
  app.say = function (m) {
    if (m.project === undefined && app.data.model && app.data.model.project && app.screen === 'studio') m.project = app.data.model.project;
    app.data.chat.push(m);
    if (m.from === 'you' && m.pending) {
      app.typingSince = Date.now();
      clearTimeout(app.typingTimer);
      app.typingTimer = setTimeout(renderChat, TYPING_MAX_MS + 50);
    }
    renderChat();
    return m;
  };
  app.renderChat = renderChat;
  // Put text in the composer and open the chat, for "ask for a change" and similar.
  app.compose = function (text) {
    show('studio');
    toggleChat(true);
    const ta = $('#composer');
    ta.value = text || '';
    ta.focus();
    ta.setSelectionRange(ta.value.length, ta.value.length);
  };

  // The changes the next version acts on: one plain-words line each (who and what), the full
  // instruction one click away. The critic's come first; the fixes the checks found are marked.
  // Which <details> are open is kept across re-renders (the snapshot redraws them every few seconds).
  const openDetails = new Set();
  document.addEventListener('toggle', ev => {
    const k = ev.target.dataset && ev.target.dataset.open;
    if (k) ev.target.open ? openDetails.add(k) : openDetails.delete(k);
  }, true);
  const isOpen = k => openDetails.has(k) ? ' open' : '';

  function changeList(items, scope) {
    const who = role => { const c = MG.cast[MG.roleCast[role]]; return c ? c.name : MG.cap(role); };
    return `<ol class="changes clist">${items.map((i, n) => { const k = `${scope}:${n}:${i.target}`; return `<li dir="auto"><details data-open="${esc(k)}"${isOpen(k)}><summary>${MG.icon('chevron-right', 'chev')}<span class="grow"><span class="b5">${esc(who(i.role))}</span> · ${esc(i.short || i.target)}${i.auto ? ' <span class="badge">found by the checks</span>' : ''}</span></summary><div class="xs mu change-full"><span class="b5">${esc(i.target)}</span>: ${esc(i.text)}</div></details></li>`; }).join('')}</ol>`;
  }

  function changesCard(items, scope) {
    const annie = items.filter(i => !i.auto).length, checks = items.length - annie;
    const label = (annie ? `Annie's ${annie} change${annie !== 1 ? 's' : ''}` : '')
      + (annie && checks ? ' + ' : '') + (checks ? `${checks} from the checks` : '');
    const k = scope + ':card';
    return `<details class="changes-card" data-open="${esc(k)}"${isOpen(k)}><summary class="b5">${MG.icon('chevron-right', 'chev')}<span>${esc(label)}</span></summary>${changeList(items, scope)}</details>`;
  }

  // What the next version will change: Annie's changes, each with a tick (untick one to tell
  // Hange to skip it), and a box for your own. Unticked and added changes go to Hange as one
  // message; your words win where they disagree with Annie's.
  app.skip = new Set();
  app.mine = [];
  function nextSection(n) {
    if (!n) return '';
    const head = n.building ? `v${n.building} is changing` : 'Next version will change';
    const comments = n.comments ? `<div class="lbl">Your comments (they win where they disagree with Annie)</div><p class="xs" dir="auto">${esc(n.comments)}</p>` : '';
    const items = n.items || [];
    const ticks = !n.building && items.length ? `<ul class="landed">${items.map((i, k) => { const key = (i.short || i.target) + '|' + k; return `<li><input type="checkbox" data-skip="${esc(key)}"${app.skip.has(key) ? '' : ' checked'} aria-label="Keep this change"><span class="grow"><span class="b5">${esc(i.short || i.target)}</span>${i.auto ? ' <span class="badge">found by the checks</span>' : ''}<span class="xs mu block" dir="auto">${esc(i.text || '')}</span></span></li>`; }).join('')}</ul>` : '';
    const list = items.length ? (ticks || changeList(items, 'panel-v' + n.from))
      : `<div class="xs mu">${n.comments ? 'Nothing from Annie on top of your comments.' : 'Nothing: Annie asked for no changes on v' + n.from + '.'}</div>`;
    const mine = app.mine.length ? `<ul class="landed">${app.mine.map((t, k) => `<li class="ok">${MG.icon('plus')}<span class="grow" dir="auto">${esc(t)}</span><button class="icon-btn sm" data-act="mine-del" data-i="${k}" aria-label="Remove">${MG.icon('x')}</button></li>`).join('')}</ul>` : '';
    const add = n.building ? '' : `<div class="my-change"><input id="my-change" dir="auto" placeholder="Add your own change" aria-label="Add your own change"><button class="btn sm" data-act="mine-add">Add</button></div>
      ${app.skip.size || app.mine.length ? `<button class="btn sm primary" data-act="mine-send" style="margin-top:8px">${MG.icon('send')}Send ${app.skip.size + app.mine.length} change${app.skip.size + app.mine.length > 1 ? 's' : ''} to Hange</button>` : ''}`;
    return `<section class="sec" id="next-changes"><div class="lbl">${esc(head)} <span class="mu">· starts from v${esc(n.from)}</span></div>${comments}${list}${mine}${add}</section>`;
  }
  function sendMine() {
    const n = app.data.model && app.data.model.next, items = (n && n.items) || [];
    const skip = items.filter((i, k) => app.skip.has((i.short || i.target) + '|' + k)).map(i => i.short || i.target);
    const parts = [];
    if (skip.length) parts.push('For the next version, skip: ' + skip.join('; ') + '.');
    if (app.mine.length) parts.push((skip.length ? 'Also change: ' : 'For the next version, also change: ') + app.mine.join('; ') + '.');
    if (!parts.length) return;
    app.skip.clear(); app.mine = [];
    const text = parts.join(' ');
    app.say({ from: 'you', text, attachments: [], pending: true });
    if (app.handlers.chatDirector) app.handlers.chatDirector(text, { attachments: [] });
    toggleChat(true);
    renderReview();
  }

  // ---- questions in the chat ------------------------------------------------------------------
  // A question waiting on the person is a card in the chat: after the messages of Hange's that
  // follow the moment it was asked (so after the "v4 is ready" report), before your next message.
  // The strip pinned at the top of the chat lists the ones scrolled out of view; pressing one
  // scrolls to its card. Cards update in place, so a redraw keeps the scroll and what is open.
  const asking = () => (app.studio ? app.studio.agents() : []).filter(w => w.state === 'waiting' && w.data.question);
  function askAt(list, since) {
    const t = Date.parse(since);
    let i = -1;
    if (isNaN(t)) i = list.length - 1;
    else list.forEach((m, k) => { if (m.at && Date.parse(m.at) <= t) i = k; });
    while (i + 1 < list.length && list[i + 1].from !== 'you') i++;
    return i;
  }
  const askKey = asks => asks.map(a => a.w.data.question.id + '@' + a.at).join('|');
  const askWho = w => w.role === 'director' ? 'Hange' : MG.displayName(app.studio, w);
  function askCard(w) {
    const q = w.data.question, hange = w.role === 'director';
    const head = (hange ? 'Needs your answer' : esc(askWho(w)) + ' needs your answer') + ' · ' + esc(MG.ago(w.data.since));
    const btns = (q.options || []).map(o => `<button class="btn${/^accept\b/i.test(o) ? ' primary' : ''}" data-act="answer" data-agent="${esc(w.id)}" data-choice="${esc(o)}">${esc(o)}</button>`).join('')
      + (hange ? '' : `<button class="btn" data-act="reply-pinned" data-agent="${esc(w.id)}">Reply</button>`);
    return `<div class="ask-k">${head}</div><div class="ask-q" dir="auto">${esc(q.text)}</div><div class="ask-btns">${btns}</div>`
      + ((q.items || []).length ? changesCard(q.items, 'q-' + q.id) : '');
  }

  // Which cards are on screen in the chat (a card counts once a good part of it shows).
  const seenAsks = new Set();
  let askObs = null;
  function observeAsks() {
    const box = $('#messages');
    if (!askObs && 'IntersectionObserver' in window) {
      askObs = new IntersectionObserver(entries => {
        entries.forEach(e => {
          const shown = e.isIntersecting && (e.intersectionRatio >= .5 || e.intersectionRect.height >= 90);
          shown ? seenAsks.add(e.target.dataset.agent) : seenAsks.delete(e.target.dataset.agent);
        });
        renderStrip();
      }, { root: box, threshold: [0, .1, .25, .5, .75, 1] });
    }
    if (!askObs) return;
    askObs.disconnect();
    $$('.ask', box).forEach(el => askObs.observe(el));
  }

  const firstSentence = text => (String(text || '').split(/(?<=[.?!])\s/)[0] || '').replace(/[.]$/, '');
  function renderStrip() {
    const el = $('#pinned');
    if (!el) return;
    const hidden = app.chatLoaded ? asking().filter(w => !seenAsks.has(w.id)) : [];
    const line = w => `<button class="ask-strip" data-act="goto-ask" data-agent="${esc(w.id)}" title="Go to the question in the chat"><span class="ask-dot" aria-hidden="true"></span><span class="ask-s-t" dir="auto"><span class="b5">${esc(askWho(w))}</span> · ${esc(firstSentence(w.data.question.text))}</span><span class="ask-s-ago">${esc(MG.ago(w.data.since))}</span>${MG.icon('chevron-down')}</button>`;
    const html = hidden.slice(0, 2).map(line).join('')
      + (hidden.length > 2 ? `<button class="ask-strip more" data-act="goto-ask" data-agent="${esc(hidden[2].id)}">+${hidden.length - 2} more</button>` : '');
    if (el._html !== html) { el.innerHTML = html; el._html = html; }
  }

  // Called on every snapshot and every few seconds: a new, answered or moved question redraws
  // the chat; otherwise only the cards that changed (their "waiting for" time) are redrawn.
  function renderAsks() {
    const box = $('#messages');
    if (!box || !app.chatLoaded) return;
    const list = chatList();
    const asks = asking().map(w => ({ w, at: askAt(list, w.data.since) }));
    const key = askKey(asks);
    if (key !== (app.askKey || '')) {
      const had = (app.askKey || '').split('|').map(k => k.split('@')[0]);
      renderChat(asks.every(a => had.includes(a.w.data.question.id)));  // a new question shows: go to the end
      return;
    }
    asks.forEach(a => {
      const el = document.getElementById('ask-' + a.w.id);
      const html = askCard(a.w);
      if (el && el._html !== html) { el.innerHTML = html; el._html = html; }
    });
    renderStrip();
  }

  function gotoAsk(id) {
    show('studio');
    toggleChat(true);
    const asker = app.studio && app.studio.find && app.studio.find(id);
    if (asker && asker.data.question && app.data.model) setTab(askTab(asker));
    const box = $('#messages'), el = document.getElementById('ask-' + id);
    if (!box || !el) return;
    const er = el.getBoundingClientRect(), br = box.getBoundingClientRect();
    const tall = er.height > box.clientHeight * .8;
    const top = box.scrollTop + (er.top - br.top) - (tall ? 10 : (box.clientHeight - er.height) / 2);
    box.scrollTo({ top: Math.max(0, top), behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    el.classList.remove('flash');
    void el.offsetWidth;
    el.classList.add('flash');
    clearTimeout(el._flash);
    el._flash = setTimeout(() => el.classList.remove('flash'), 1300);
  }
  app.gotoAsk = gotoAsk;
  app.asks = { askAt, askCard, renderStrip, firstSentence };  // for the page-code test

  // Reference images waiting to go with the next message.
  function renderAttachChips() {
    const box = $('#attach-chips');
    if (!box) return;
    box.innerHTML = app.pending.map((a, i) => `<span class="achip"><img src="${esc(a.url)}" alt=""><button class="icon-btn sm" data-act="unattach" data-i="${i}" aria-label="Remove this image">${MG.icon('x')}</button></span>`).join('');
  }
  async function attachTo(list, files, after) {
    const up = app.handlers.upload;
    if (!up) { toast('Attaching images needs the engine running'); return; }
    for (const f of [...files].slice(0, 4)) {
      if (!/^image\//.test(f.type)) { toast(f.name + ' is not an image'); continue; }
      try { list.push(await up(f)); } catch (e) { toast('Could not attach ' + f.name + ': ' + e.message); }
    }
    after();
  }

  // ---- the chat bubble and the studio floor ------------------------------------------------
  // The chat is a panel over the workspace, opened from the bubble at the viewer's corner. It
  // opens by itself when a question needs you.
  function toggleChat(open) {
    const was = app.chatOpen;
    app.chatOpen = open == null ? !app.chatOpen : open;
    if (app.chatOpen && app.screen !== 'studio') show('studio');
    $('#work').classList.toggle('chat-open', app.chatOpen);
    $('#chat').setAttribute('aria-hidden', String(!app.chatOpen));
    if (app.chatOpen && !was) {
      const box = $('#messages');
      if (box) box.scrollTop = box.scrollHeight;
      requestAnimationFrame(() => { observeAsks(); renderStrip(); });
    }
    updateBubble();
  }
  app.toggleChat = toggleChat;
  // The bubble's count: the questions waiting on you.
  function updateBubble() {
    const n = $('#bubble-n');
    if (!n) return;
    const k = app.studio ? asking().length : 0;
    n.hidden = !k;
    n.textContent = k;
  }
  // The studio floor sits folded in the Build tab; it opens there at a small size, or over the
  // whole workspace. Keep the studio clear of the chips over the floor, so Fit frames it.
  function relayout() {
    if (!app.studio) return;
    const big = $('#floor') && $('#floor').classList.contains('big');
    app.studio.setInsets(big ? { l: 12, r: 12, t: 52, b: 52 } : { l: 6, r: 6, t: 6, b: 44 });
  }
  function showFloor(on) {
    const f = $('#floor');
    if (!f) return;
    f.hidden = !on;
    if (!on) f.classList.remove('big');
    $('#floor-tog').setAttribute('aria-expanded', String(on));
    savePref('floor', on);
    if (on) requestAnimationFrame(() => { relayout(); app.studio.fit(); });
  }
  function floorBig(on) {
    const f = $('#floor');
    if (!f) return;
    on = on == null ? !f.classList.contains('big') : on;
    if (on) { showFloor(true); show('studio'); setTab('build'); }
    f.classList.toggle('big', on);
    requestAnimationFrame(() => { relayout(); app.studio.fit(); });
  }
  app.relayout = relayout;

  function sendChat() {
    const ta = $('#composer');
    const text = ta.value.trim();
    if (!text && !app.pending.length) return;
    const attachments = app.pending.slice();
    ta.value = '';
    app.pending = []; renderAttachChips();
    app.say({ from: 'you', text, attachments: attachments.map(a => a.url), pending: true });
    const h = app.handlers.chatDirector;
    if (h) h(text, { attachments: attachments.map(a => a.id) });
    else document.dispatchEvent(new CustomEvent('studio:chat', { detail: { agent: 'director', text } }));
  }

  // ---- toasts ---------------------------------------------------------------------
  function toast(text, action, onAction, agent) {
    const t = document.createElement('div');
    t.className = 'toast';
    t.innerHTML = `${agent ? MG.portrait(agent, 24) : ''}<span dir="auto">${esc(text)}</span>${action ? `<button class="link">${esc(action)}</button>` : ''}`;
    if (action) t.querySelector('button').onclick = () => { onAction && onAction(); t.remove(); };
    $('#toasts').appendChild(t);
    requestAnimationFrame(() => t.classList.add('on'));
    setTimeout(() => { t.classList.remove('on'); setTimeout(() => t.remove(), 300); }, 5200);
  }
  app.toast = toast;

  // ---- the Build tab's run steps, and the running builds in the bottom bar -----------------
  function renderRun() {
    const run = MG.state && MG.state.runs && MG.state.runs[0];
    const box = $('#run');
    renderBottom();
    if (!run) { setHtml(box, `<div class="sec-h">This build</div><div class="empty">No build is running. Describe a model to Hange and the team starts here.</div>`); return; }
    const m = app.data.model;
    const other = m && m.project && run.project && run.project !== m.project;
    const runMeta = `${run.started ? 'started ' + MG.clock(run.started) : ''}${run.cost != null ? ' · $' + Number(run.cost).toFixed(2) + (run.finished ? '' : ' so far') : ''}`;
    const p = runProgress(run);
    const failed = run.steps.some(s => s.state === 'failed');
    setHtml(box, `<div class="card-h"><span class="sec-h flat ell" title="${esc(run.title)}">${esc(run.title)}</span><span class="xs mu ell" title="${esc(runMeta)}">${esc(runMeta)}</span></div>
      ${other ? `<div class="xs mu other-run">This is the build of another model. <button class="link xs" data-act="open-run" data-project="${esc(run.project)}">Open it</button></div>` : ''}
      <span class="pbar${run.busy ? ' busy' : ''}${failed ? ' failed' : ''}"><span style="width:${run.busy || failed ? p.percent : 100}%"></span></span>
      <div class="xs mu run-line">${esc(run.busy ? [run.round, `step ${p.pos} of ${p.n}`, p.eta].filter(Boolean).join(' · ') : [run.round, p.outcome].filter(Boolean).join(' · '))}</div>
      <ol class="steps">${run.steps.map(s => {
        const names = (Array.isArray(s.agent) ? s.agent : [s.agent]).map(a => { const w = app.studio.find(a); return w ? w.castId : null; }).filter(Boolean);
        return `<li class="step st-${s.state || 'todo'}"><span class="mark">${s.state === 'done' ? MG.icon('check') : ''}</span><div class="grow"><div><span class="b5">${esc(s.label)}</span> <span class="mu">· ${esc(names.map(n => MG.cast[n].name).filter((v, i, l) => l.indexOf(v) === i).join(', '))}</span></div>${s.note ? `<div class="xs mu" dir="auto">${esc(s.note)}</div>` : ''}</div><span class="xs mu">${esc(s.at ? MG.clock(s.at) : s.state === 'active' ? 'now' : s.state === 'waiting' ? 'needs you' : s.state === 'failed' ? 'failed' : '')}</span></li>`;
      }).join('')}</ol>${run.busy && app.handlers.stop && !other ? '<button class="btn sm" data-act="stop-build" style="align-self:flex-start;margin-top:8px">' + MG.icon('x') + 'Stop the build</button>' : ''}`);
  }

  // The bottom bar: every running build (model, version, step, progress) and every model waiting
  // for you; a click opens that model on Build or Review.
  function renderBottom() {
    const el = $('#st-runs');
    if (!el) return;
    const run = currentRun();
    const parts = [];
    if (run && run.busy) {
      const p = runProgress(run);
      parts.push(`<button class="st-run" data-act="open-run" data-project="${esc(run.project || '')}" title="Open the Build tab of ${esc(run.model || run.title)}"><span class="live-dot" aria-hidden="true"></span><span class="b5 ell">${esc(run.model || run.title)}</span><span class="mu ell">${esc([run.round, run.current, `step ${p.pos} of ${p.n}`].filter(Boolean).join(' · '))}</span><span class="pline busy" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${p.percent}" aria-label="Build progress"><span style="width:${p.percent}%"></span></span><span class="mu">${p.percent}%</span></button>`);
    }
    const proj = MG.state && MG.state.project;
    asking().forEach(w => {
      const q = w.data.question, project = q.project || proj || '';
      const known = (app.data.models || []).find(x => x.project === project);
      parts.push(`<button class="st-run wait" data-act="goto-ask" data-agent="${esc(w.id)}" title="Go to the question"><span class="ask-dot" aria-hidden="true"></span><span class="b5 ell">${esc(known ? known.name : askWho(w))}</span><span class="ell">${esc(q.kind === 'accept' ? 'waiting for your decision' : askWho(w) + ' needs your answer')}</span></button>`);
    });
    setHtml(el, parts.join('') || '<span class="mu">Nothing is building</span>');
  }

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

  // The run's progress as a small card under Hange's message in the chat; it opens the Build stage.
  function progressCard(run) {
    const p = runProgress(run);
    const failed = run.steps.find(s => s.state === 'failed');
    const head = run.busy ? `<span class="live-dot" aria-hidden="true"></span><span class="b5 grow ell">Building ${esc(run.model || run.title)}</span><span class="xs mu">${p.percent}%</span>`
      : `<span class="b5 grow ell">${esc(run.model || run.title)} · ${esc(p.outcome)}</span>`;
    const review = run.steps.find(s => s.label === 'Review' && s.note);
    const sub = run.busy ? [run.current ? 'Now: ' + run.current : '', `step ${p.pos} of ${p.n}`, p.eta].filter(Boolean).join(' · ')
      : failed && failed.note ? failed.note : run.finished && review ? 'Scored ' + review.note : p.line;
    return `<button class="prog-card ${run.busy ? 'busy' : ''}${failed ? ' failed' : ''}" data-act="open-run" data-project="${esc(run.project || '')}" title="Open the Build stage"><span class="row">${head}</span>
      <span class="pbar${run.busy ? ' busy' : ''}${failed ? ' failed' : ''}"><span style="width:${run.busy || failed ? p.percent : 100}%"></span></span>
      <span class="xs mu block" dir="auto">${esc(sub)}</span></button>`;
  }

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
  function renderActivity() { setHtml($('#activity'), `<div class="card-h"><span class="sec-h flat">Live activity</span><span class="xs mu">All agents</span></div><div class="evs">${allEvents().slice(0, 24).map(eventRow).join('') || '<div class="empty">Tool calls from every agent stream in here.</div>'}</div>`); }

  function renderStatus() {
    const ws = app.studio ? app.studio.agents() : [];
    const builders = ws.filter(w => w.role === 'builder' && w.state === 'working').length;
    const live = app.source === 'Live';
    $('#st-live').innerHTML = `<span class="sq ${live ? 's-done' : app.source === 'Demo data' ? 's-idle' : 's-waiting'}"></span>${esc(live ? 'ClaudeIn connected' : app.source)}`;
    const run = currentRun(), busy = !!(run && run.busy);
    const bWords = builders ? builders + (builders > 1 ? ' builders' : ' builder') + ' running' : '';
    $('#st-chip').innerHTML = `<span class="sq ${live ? 's-done' : 's-working'}"></span>${live ? 'live' : app.source === 'Demo data' ? 'demo' : esc(app.source.toLowerCase())}${busy ? ' · building ' + esc(run.model || run.title) : bWords ? ' · ' + bWords : ''}`;
    renderBottom(); updateBubble();
    const h = app.studio && app.studio.byRole('director');
    const st = h ? h.state : 'idle';
    $('#chat-who').innerHTML = `${MG.portrait('hange', 38)}<div><div class="h">Hange</div><div class="xs mu st st-${st === 'idle' && busy ? 'working' : st}"><span class="sq"></span>Director · ${st === 'working' && h.data.doing ? esc(h.data.doing) : st === 'idle' && busy ? 'team is building ' + esc(run.model || run.title) : st === 'idle' ? 'ready when you are' : MG.stateWord(st).toLowerCase()}</div></div>`;
    const asks = asking();
    setHtml($('#needs'), asks.length ? `<button class="needs-chip" data-act="goto-ask" data-agent="${esc(asks[0].id)}" title="Go to the question"><span class="ask-dot" aria-hidden="true"></span>Needs you${asks.length > 1 ? ' · ' + asks.length : ''}</button>` : '');
    const team = $('#team-free');
    if (team) team.textContent = `${ws.length} agents · ${ws.filter(w => w.state === 'idle').length} free`;
  }

  // Announce changes that matter to the person, once. A question opens the chat by itself.
  function transitions() {
    if (!app.studio) return;
    app.studio.agents().forEach(w => {
      const before = app.prev[w.id];
      if (before && before !== w.state) {
        const name = MG.displayName(app.studio, w);
        if (w.state === 'waiting' && w.data.question) {
          if (app.screen === 'studio') gotoAsk(w.id);
          else toast(name + ' needs you', 'Answer', () => gotoAsk(w.id), w.castId);
          notify(w.role === 'director' ? 'Hange needs your decision' : name + ' needs your answer', firstSentence(w.data.question.text));
        }
        else if (w.state === 'waiting') toast(name + ' needs you', 'Answer', () => openAgent(w.id), w.castId);
        else if (w.state === 'failed') toast(name + ' failed: ' + (w.data.doing || 'see details'), 'Details', () => openAgent(w.id), w.castId);
        else if (w.state === 'done' && w.role === 'critic') toast(name + ' finished the review', 'View review', () => { show('studio'); setTab('review'); }, w.castId);
      }
      app.prev[w.id] = w.state;
    });
  }

  function openAgent(id) {
    const w = app.studio.find(id);
    if (!w) return;
    if (w.role === 'director') { toggleChat(true); return; }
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

  // ---- the workspace: one model, the 3D view in the centre, five tabs on the right ----------
  // The viewer element is made once and kept, so the 3D view survives every re-render. It stays
  // in the centre (showing the part being built while a version builds and the Build tab is
  // open), and moves only over the whole workspace for the large view (V), or full screen.
  const VIEW_HINT = 'Drag to orbit · scroll to zoom · click a part to select or colour it';
  const TABS = ['review', 'build', 'export', 'shots', 'brief'];
  const TAB_NAMES = { review: 'Review', build: 'Build', export: 'Export', shots: 'Shots', brief: 'Brief' };
  // What a model is built for, chosen on the New model page and kept with the model.
  const TARGET_NAMES = { Unity: 'Unity', Unreal: 'Unreal', Godot: 'Godot', Web: 'Web', '3D print': '3D print', unsure: 'Not sure yet' };
  const DETAIL_NAMES = { low: 'Low detail · about 5k triangles', game: 'Game detail · about 20k triangles', high: 'High detail · about 60k triangles' };
  const PATHS = {
    library: ['Ready-made', 'Made from a free ready-made model, with no build team'],
    remix: ['Car generator', 'Made by the car generator from a free base car'],
    shell: ['Car body', 'The team shapes the car as one body from a sheet'],
    character: ['Character', 'Built as a rigged, animated person from a character sheet, with no build team'],
    team: ['Team build', 'The team builds it part by part']
  };
  const STUCK = ['failed', 'stopped', 'interrupted'];
  // Set an element's HTML only when it changed, so scroll, focus and open menus survive redraws.
  function setHtml(el, html) {
    if (!el || el._html === html) return;
    el.innerHTML = html; el._html = html;
  }
  const modelKey = m => (m ? m.project || m.name : null);
  const buildingVersion = m => ((m && m.versions) || []).find(v => v.state === 'building') || null;
  const acceptedId = m => (m ? m.accepted || ((m.versions || []).find(v => v.accepted) || {}).id || null : null);
  // The open model's run, when the engine's current run is this model's.
  function runOf(m) {
    const run = currentRun();
    return run && m && (!run.project || !m.project || run.project === m.project) ? run : null;
  }
  // The version the 3D view shows: the one being built in the Build stage, else the selected one.
  function shownVersion() {
    const m = app.data.model;
    if (!m) return null;
    return (app.tab === 'build' && buildingVersion(m)) || selectedVersion();
  }
  // Which stage a waiting question belongs to: "accept this version?" is a review; any other is the build's.
  const askTab = w => (w.role === 'director' && w.data.question && w.data.question.kind === 'accept' ? 'review' : 'build');
  function asksOf(m) {
    const p = MG.state && MG.state.project;
    return asking().filter(() => !p || !m.project || p === m.project);
  }

  function viewerSkeleton() {
    if ($('#viewer')) return;
    const tb = (act, icon, title, extra) => `<button class="icon-btn" data-act="${act}" title="${title}" aria-label="${title}"${extra || ''}>${MG.icon(icon)}</button>`;
    const pop = (kind, icon, title) => tb('v-pop', icon, title, ` data-vpop="${kind}" aria-haspopup="true" aria-expanded="false"`);
    const toggle = (act, icon, title) => tb(act, icon, title, ' aria-pressed="false"');
    $('#viewer-slot').innerHTML = `<div class="viewer" id="viewer"><div class="viewer-mount" id="viewer-mount"></div><div class="viewer-still" id="viewer-still"></div>
          <div class="viewer-pic" id="viewer-pic"></div>
          <div class="viewer-cmp" id="viewer-cmp" aria-label="Drag across to compare two versions"></div>
          <div class="float row viewer-tools" role="toolbar" aria-label="3D view">
            ${pop('views', 'cube', 'Views (1 to 6)')}${pop('display', 'shading', 'Display mode')}${pop('scene', 'sliders', 'Lighting, background, grid')}
            <span class="vsep"></span>
            ${toggle('v-dims', 'ruler', 'Dimensions')}${toggle('v-measure', 'measure', 'Measure')}${pop('section', 'slice', 'Section cut')}${pop('info', 'info', 'Model stats')}${toggle('v-parts', 'list', 'Parts')}
            <span class="vsep"></span>
            ${toggle('v-compare', 'split', 'Compare with the version before (renders)')}
            <span class="vsep"></span>
            ${toggle('v-orbit', 'rotate', 'Spin')}<span class="motion-only">${toggle('v-play', 'pause', 'Pause the motion')}</span>${tb('v-shot', 'camera', 'Save a screenshot')}
            <span class="vsep"></span>
            <span class="live-only">${toggle('v-live', 'eye', 'Live: watch each build step in 3D')}<span class="vsep"></span></span>
            ${tb('v-big', 'expand', 'Large view (V)', ' id="v-big-btn"')}${tb('v-full', 'fullscreen', 'Full screen', ' id="v-full-btn"')}
          </div>
          <div class="vpop" id="vpop" role="dialog" aria-label="View options"></div>
          <aside class="viewer-drawer" id="viewer-drawer" aria-label="Model and parts"></aside>
          <div class="viewer-foot"><div id="viewer-live"></div><div id="viewer-sel"></div><div id="viewer-readout"></div><span class="xs mu viewer-hint" id="viewer-hint">${VIEW_HINT}</span></div>
        </div>`;
    bindViewerUi();
  }
  function placeViewer() {
    const v = $('#viewer');
    if (!v || vs.big || isFull()) return;
    const host = $('#viewer-slot');
    if (v.parentElement !== host) { closePop(); host.appendChild(v); }
  }

  // ---- the picture strip and the pictures shown large in the viewer ------------------------
  // The strip beside the viewer holds the selected version's renders, close-ups and a before /
  // after against the version before it. A picture opens large over the 3D view; Compare wipes
  // between the same render of two versions.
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
  function picBtn(p, i, label, on) {
    return `<button class="pic-btn${on ? ' on' : ''}" data-act="film-pic" data-i="${i}" title="${esc(p.name)}"><img src="${esc(p.url)}" alt="${esc(p.name)}" loading="lazy"><span class="pic-k">${esc(label || p.name)}</span></button>`;
  }
  function renderFilm() {
    const el = $('#film'), m = app.data.model, sel = m && selectedVersion();
    if (!el) return;
    const pics = (sel && sel.pictures) || [];
    const pair = m && sel ? pairOf(m, sel, pics[0] ? fileOf(pics[0].url) : 'turntable_00.png') : null;
    $('.vwrap').classList.toggle('no-film', !pics.length && !pair);
    if (!pics.length && !pair) { setHtml(el, ''); return; }
    const group = (title, kind) => {
      const list = pics.map((p, i) => [p, i]).filter(([p]) => p.kind === kind);
      return list.length ? `<div class="film-h">${title}</div>` + list.map(([p, i]) => picBtn(p, i, p.name.replace(/^turntable /, ''), app.pic && app.pic.url === p.url)).join('') : '';
    };
    const cmp = pair ? `<div class="film-h">Before / after</div><button class="pic-btn pair${app.cmp ? ' on' : ''}" data-act="film-cmp" title="${esc(pair.a.version)} → ${esc(pair.b.version)}"><img src="${esc(pair.a.url)}" alt=""><img src="${esc(pair.b.url)}" alt=""><span class="pic-k">${esc(pair.a.version)} → ${esc(pair.b.version)}</span></button>` : '';
    setHtml(el, group('Renders', 'render') + group('Close-ups', 'close') + cmp);
  }
  // Show a picture large in the viewer, or go back to the 3D view (pic null).
  function showPic(p) {
    app.pic = p || null;
    app.cmp = null;
    const v = $('#viewer');
    if (!v) return;
    $('#viewer-pic').innerHTML = p ? `<img src="${esc(p.url)}" alt="${esc(p.name)}">` : '';
    $('#viewer-cmp').innerHTML = '';
    v.classList.toggle('show-pic', !!p);
    v.classList.remove('show-cmp');
    pressed('v-compare', false);
    renderPicChip(); renderFilm();
  }
  function showCompare(on) {
    const m = app.data.model, sel = m && selectedVersion();
    const name = app.pic ? fileOf(app.pic.url) : 'turntable_00.png';
    const pair = on && m && sel ? pairOf(m, sel, name) : null;
    if (on && !pair) { toast(sel ? sel.id + ' has no earlier version with renders to compare with' : 'No version to compare'); return; }
    app.cmp = pair; app.pic = null;
    const v = $('#viewer');
    $('#viewer-pic').innerHTML = '';
    v.classList.remove('show-pic');
    v.classList.toggle('show-cmp', !!pair);
    $('#viewer-cmp').innerHTML = pair ? `<img src="${esc(pair.a.url)}" alt="${esc(pair.a.version)}"><img class="cmp-b" src="${esc(pair.b.url)}" alt="${esc(pair.b.version)}"><span class="cmp-line"></span><span class="cmp-tag" style="left:12px">${esc(pair.a.version)}</span><span class="cmp-tag" style="right:12px">${esc(pair.b.version)}</span>` : '';
    if (pair) wipe(.5);
    pressed('v-compare', !!pair);
    renderPicChip(); renderFilm();
  }
  function wipe(f) {
    const box = $('#viewer-cmp'), b = box && box.querySelector('.cmp-b'), line = box && box.querySelector('.cmp-line');
    if (!b) return;
    f = Math.min(.99, Math.max(.01, f));
    b.style.clipPath = `inset(0 0 0 ${f * 100}%)`;
    line.style.left = `calc(${f * 100}% - 1px)`;
  }
  function renderPicChip() {
    const el = $('#viewer-sel');
    if (!el) return;
    if (!app.pic && !app.cmp) { renderSelChip(); return; }
    const sel = selectedVersion();
    el.innerHTML = `<div class="vchip row">${MG.icon(app.cmp ? 'split' : 'photo', 'mu')}<span class="b5 ell">${app.cmp ? esc(app.cmp.a.version + ' and ' + app.cmp.b.version) + ' · ' + esc(app.cmp.b.name) : esc((sel ? sel.id + ' · ' : '') + app.pic.name)}</span><span class="xs mu">${app.cmp ? 'drag across' : 'picture'}</span><button class="btn sm" data-act="pic-close">Back to 3D</button></div>`;
  }

  function reviewOf(m, sel) {
    if (sel && sel.review) return sel.review;
    if (m.review && (!sel || m.review.version === sel.id)) return m.review;   // demo data
    return null;
  }

  // ---- stages ---------------------------------------------------------------------------
  function setTab(tab) {
    if (!TABS.includes(tab)) return;
    app.tab = tab;
    const m = app.data.model, key = modelKey(m);
    if (key) { app.tabs[key] = tab; savePref('tabs', app.tabs); }
    $$('.pane').forEach(p => p.classList.toggle('on', p.dataset.pane === tab));
    if (tab !== 'build' && app.panel && app.panel.isOpen()) app.studio.select(null);
    if (tab !== 'build' && $('#floor') && $('#floor').classList.contains('big')) floorBig(false);
    renderTabs(); renderBuildSide(); placeViewer(); updateComposer();
    if (tab === 'shots') renderShotsTab();
    if (tab === 'export') renderExport();
    if (m) syncViewer(shownVersion(), m);
    if (tab === 'build') requestAnimationFrame(relayout);
  }
  app.setTab = setTab;

  // The tab follows the model by itself: a build that starts opens Build, a version that gets
  // its score opens Review, accepting opens Export. A tab the person picks stays until the next
  // of those. Opening another model goes to the tab it was last left on.
  function autoTab() {
    const m = app.data.model, a = app.auto, key = modelKey(m);
    const run = runOf(m), busy = !!(run && run.busy);
    const scored = m ? m.versions.filter(v => v.state === 'scored').map(v => v.id) : [];
    const accepted = acceptedId(m);
    const was = { key: a.key, busy: a.busy, scored: a.scored || [], accepted: a.accepted };
    Object.assign(a, { key, busy, scored, accepted });
    if (key !== was.key) {
      const first = !m ? 'brief' : busy ? 'build' : app.tabs[key] || (m.versions.length ? 'review' : STUCK.includes(m.status) ? 'build' : 'brief');
      setTab(first);
      return;
    }
    if (!m) return;
    if (accepted && accepted !== was.accepted) setTab('export');
    else if (scored.some(id => !was.scored.includes(id))) setTab('review');
    else if (busy && !was.busy) setTab('build');
  }

  function tabState(tab, m) {
    const run = runOf(m), busy = !!(run && run.busy), asks = asksOf(m);
    if (tab === 'brief') return busy && /^(Ready-made|Research|Spec)/.test(run.current || '') ? 'working' : (m.brief && m.brief.spec) || m.versions.length ? 'done' : '';
    if (tab === 'build') return asks.some(w => askTab(w) === 'build') ? 'waiting' : busy ? 'working' : !m.running && STUCK.includes(m.status) ? 'failed' : m.versions.some(v => v.state === 'scored') ? 'done' : '';
    if (tab === 'review') return asks.some(w => askTab(w) === 'review') ? 'waiting' : acceptedId(m) ? 'done' : '';
    if (tab === 'export') return acceptedId(m) ? 'done' : '';
    return '';
  }
  const picCount = m => (m.versions || []).reduce((n, v) => n + ((v.pictures || []).length), 0);
  function renderTabs() {
    const m = app.data.model, el = $('#tabs');
    if (!el) return;
    if (!m) { setHtml(el, ''); return; }
    setHtml(el, TABS.map((t, i) => {
      const st = tabState(t, m), on = app.tab === t;
      const words = { working: ' · working', waiting: ' · needs you', done: ' · done', failed: ' · stopped' }[st] || '';
      const cnt = t === 'shots' && picCount(m) ? `<span class="cnt">${picCount(m)}</span>` : '';
      return `<button class="stab${on ? ' on' : ''}${st ? ' st-' + st : ''}" role="tab" aria-selected="${on}" data-act="tab" data-tab="${t}" title="${TAB_NAMES[t]}${words} (Alt ${i + 1})">${st ? '<span class="dot" aria-hidden="true"></span>' : ''}${TAB_NAMES[t]}${cnt}</button>`;
    }).join(''));
  }

  function statusOf(m) {
    if (m.running || buildingVersion(m)) return ['working', 'Building'];
    const acc = acceptedId(m);
    if (acc) return ['done', 'Accepted ' + acc];
    return { done: ['idle', 'Ready for review'], needs_changes: ['waiting', 'Needs changes'], failed: ['failed', 'Build failed'],
             stopped: ['failed', 'Stopped'], interrupted: ['failed', 'Interrupted'] }[m.status] || ['idle', m.versions.length ? 'Ready for review' : 'New'];
  }
  function renderHead() {
    const m = app.data.model, el = $('#ws-head');
    if (!el) return;
    if (!m) { setHtml(el, ''); return; }
    const cur = selectedVersion(), st = statusOf(m);
    const path = PATHS[(cur && cur.path) || (m.brief && m.brief.path)];
    const picker = cur ? `<span class="menu-host"><button class="ver-pick" data-act="ver-menu" aria-haspopup="true" aria-expanded="false" title="Choose a version">${cur.state === 'building' ? '<span class="sq s-working"></span>' : ''}${esc(cur.id)}${cur.state === 'building' ? ' building' : cur.score != null ? ' · ' + cur.score : ''}${MG.icon('chevron-down', 'mu')}</button>
      <div class="menu" id="ver-menu" role="menu">${m.versions.map(v => `<button class="menu-i${v.id === cur.id ? ' on' : ''}" role="menuitem" data-act="pick-version" data-v="${esc(v.id)}"><span class="b5">${esc(v.id)}</span><span class="xs mu grow">${esc(v.meta || '')}</span><span class="score">${v.score != null ? v.score : '—'}</span></button>`).join('')}</div></span>` : '';
    const stuck = !m.running && STUCK.includes(m.status);
    const acts = (m.running && app.handlers.stop ? `<button class="btn sm" data-act="stop-build" title="Stop this build now">${MG.icon('x')}Stop</button>` : '')
      + (stuck && app.handlers.retry ? `<button class="btn sm" data-act="retry-build" title="Run the last build of this model again">${MG.icon('rotate')}Try again</button>` : '')
      + (stuck && app.handlers.deleteModel ? `<button class="btn sm" data-act="delete-model" title="Delete this model and all its versions">${MG.icon('x')}Delete model</button>` : '');
    // the real size and the triangle count, from the version's game-ready files
    const g = cur && cur.game, size = g && g.size ? g.size.map(n => Number(n).toFixed(2)).join(' × ') + ' m' : '';
    const tris = g && g.triangles && g.triangles.game != null ? num(g.triangles.game) + ' tris' : '';
    setHtml(el, `<h1 class="ws-title ell" dir="auto" title="${esc(m.name)}">${esc(m.name)}</h1>${picker}
      ${path ? `<span class="badge path" title="${esc(path[1])}">${esc(path[0])}</span>` : ''}
      <span class="xs st st-${st[0]}"><span class="sq"></span>${esc(st[1])}</span>
      <span class="grow"></span>${size || tris ? `<span class="xs mu ws-size">${esc([size, tris].filter(Boolean).join(' · '))}</span>` : ''}${acts}`);
  }

  // ---- Brief: what was asked for, what the research found, the spec, how it is made --------
  const lines = (label, items) => ((items || []).length ? `<div class="lbl">${esc(label)}</div><ul class="plain">${items.map(i => `<li dir="auto">${esc(typeof i === 'string' ? i : i.name || i.id || JSON.stringify(i))}</li>`).join('')}</ul>` : '');
  const dimsText = d => (d && (d.width || d.depth || d.height) ? ['width', 'depth', 'height'].filter(k => d[k]).map(k => `${k[0].toUpperCase()} ${Number(d[k]).toFixed(2)}`).join(' × ') + ' m' : '');
  const shots = (list, label) => ((list || []).length ? `<div class="lbl">${esc(label)}</div><div class="shots">${list.map(u => `<button class="shot" data-act="lightbox" data-src="${esc(u)}" aria-label="Open the image"><img src="${esc(u)}" alt="" loading="lazy"></button>`).join('')}</div>` : '');
  function renderBrief() {
    const m = app.data.model, el = $('#pane-brief');
    if (!el) return;
    if (!m) { setHtml(el, ''); return; }
    const b = m.brief || {}, spec = b.spec, res = b.research, as = b.asset;
    const size = b.size ? ['width', 'depth', 'height'].filter(k => b.size[k]).map(k => k[0].toUpperCase() + ' ' + b.size[k]).join(' × ') + ' ' + (b.size.unit || 'cm') : '';
    const path = PATHS[b.path];
    const made = !path ? '<p class="mu">Decided when the build starts: a ready-made model when the free catalogue has the object, the car generator for a car, else the team builds it.</p>'
      : `<p><span class="badge path">${esc(path[0])}</span> ${esc(path[1])}.</p>`
        + (as ? `<dl class="kvs">${[['Model', as.name || as.asset], ['Base car', as.base], ['Type', as.type], ['Era', as.era], ['Paint', as.paint_name], ['Source', as.source], ['Licence', as.licence || as.license], ['Note', as.note]].filter(r => r[1]).map(r => `<dt>${r[0]}</dt><dd dir="auto">${esc(r[1])}</dd>`).join('')}</dl>` : '')
        + (b.candidates > 1 ? `<p class="xs mu">${b.candidates - 1} other ready-made candidate${b.candidates > 2 ? 's' : ''}: "Build next version" tries the next one.</p>` : '');
    const specCard = spec ? `<dl class="kvs">${[['Object', spec.object], ['Family', spec.family], ['Style', spec.style], ['Use', spec.use], ['Size', dimsText(spec.dimensions)], ['Parts', spec.parts || null], ['Motion', spec.motion ? 'Yes, it moves' : null]].filter(r => r[1]).map(r => `<dt>${r[0]}</dt><dd dir="auto">${esc(r[1])}</dd>`).join('')}</dl>${spec.summary ? `<p dir="auto">${esc(spec.summary)}</p>` : ''}${Array.isArray(spec.materials) ? lines('Materials', spec.materials) : ''}`
      : `<p class="mu">${m.running ? 'Armin is writing the spec.' : 'No spec yet: Armin writes it when the build starts.'}</p>`;
    const resCard = res ? `${dimsText(res.dimensions) ? `<dl class="kvs"><dt>Real size</dt><dd>${esc(dimsText(res.dimensions))}</dd></dl>` : ''}${lines('Proportions', res.proportions)}${lines('Features every version needs', res.features)}${lines('Colours', res.colours)}${lines('Guessed, not known', res.unverified)}${shots(b.found, 'Photos the research kept')}`
      : shots(b.found, 'Photos the research kept') || `<p class="mu">${b.path === 'library' || b.path === 'remix' ? 'No research: this model was not built from a spec.' : 'Nothing looked up yet. Before the spec, the researcher finds the real object\'s size, proportions and photos.'}</p>`;
    const o = m.options || {};
    const target = o.target || o.detail ? `<div class="row wrap chips">${o.target ? `<span class="badge">${esc(TARGET_NAMES[o.target] || o.target)}</span>` : ''}${o.detail ? `<span class="badge">${esc(DETAIL_NAMES[o.detail] || o.detail)}</span>` : ''}</div><p class="xs mu">Set when the model was started. It fills the Export tab.</p>` : '<p class="mu">Not set. Pick a preset in the Export tab when you download.</p>';
    setHtml(el, `<div class="brief-grid">
      <div class="col">
        <section class="card pad"><div class="sec-h">Request</div><p class="req" dir="auto">${esc(b.request || m.request || 'Described in the chat.')}</p>
          ${size || b.budget != null ? `<div class="row wrap chips">${size ? `<span class="badge">${MG.icon('ruler')}Size ${esc(size)}</span>` : ''}${b.budget != null ? `<span class="badge">${MG.icon('coin')}Budget $${Number(b.budget).toFixed(2)}</span>` : ''}</div>` : ''}
          ${shots(b.references, 'Your reference images')}</section>
        <section class="card pad"><div class="sec-h">Research</div>${resCard}</section>
        <section class="card pad"><div class="sec-h">How it is made</div>${made}</section>
        <section class="card pad"><div class="sec-h">Spec</div>${specCard}</section>
        <section class="card pad"><div class="sec-h">Output target</div>${target}</section>
      </div>
    </div>`);
  }

  // ---- Build: the steps, the live note, the studio floor and the log ------------------------
  function renderBuildSide() {
    const m = app.data.model, live = $('#bs-live'), wait = $('#live-wait');
    if (!live) return;
    const run = runOf(m), busy = !!(run && run.busy), bv = buildingVersion(m);
    wait.textContent = bv ? `${bv.id} is building: the big viewer shows each part as soon as it is built (Live in the viewer's toolbar).`
      : busy ? `${run.current || 'Getting ready'} · the 3D preview starts when the parts are built`
      : 'Nothing is building. The viewer shows the selected version.';
  }

  // ---- Review: versions, the critic's review, the decision ----------------------------------
  function versionCard(v, m, sel) {
    const links = (app.handlers.revert && v.state === 'scored' && !v.base && !m.running && m.versions.length > 1 ? `<button class="link xs" data-act="base-version" data-v="${esc(v.id)}">Build changes from ${esc(v.id)}</button>` : '')
      + (app.handlers.deleteVersion && !m.running && v.state !== 'building' ? `<button class="link xs" data-act="delete-version" data-v="${esc(v.id)}">Delete</button>` : '');
    return `<div class="vs-item${sel && v.id === sel.id ? ' on' : ''}"><button class="vs-card" data-act="pick-version" data-v="${esc(v.id)}" aria-pressed="${!!(sel && v.id === sel.id)}"><span class="vthumb">${MG.pic(v, 46, m.kind || 'chair')}</span><span class="grow"><span class="row"><span class="b5">${esc(v.id)}</span>${v.accepted ? '<span class="badge ok">accepted</span>' : ''}${v.base && !v.accepted && m.versions.length > 1 ? '<span class="badge">next starts here</span>' : ''}</span><span class="xs mu block ell">${esc(v.meta || '')}</span>${v.state === 'building' ? `<span class="vbar"><span style="width:${v.progress || 0}%"></span></span>` : ''}</span><span class="score">${v.score != null ? v.score : v.state === 'failed' ? '×' : '—'}</span></button>${links ? `<div class="vs-links row">${links}</div>` : ''}</div>`;
  }
  // The one critic's verdict: pass or fail with why, the acceptance checklist (each listed feature,
  // size and colour as it came out), the kit's gaps and the sheet changes the next version makes.
  const MARK_WORDS = { present: 'there', faint: 'built, does not read', crude: 'crude', missing: 'missing', off: 'off', judged: 'judged by eye' };
  function verdictSection(r) {
    if (!r.verdict) return '';
    const v = r.verdict, list = r.checklist || [];
    const fold = (key, title, body) => `<details class="changes-card" data-open="${key}"${isOpen(key)}><summary class="b5">${MG.icon('chevron-right', 'chev')}<span>${title}</span></summary>${body}</details>`;
    return `<section class="sec" id="verdict"><div class="sec-h">${v.passed ? 'Passes' : 'Does not pass yet'}</div>${!v.passed && v.why ? `<div class="xs mu" dir="auto">${esc(v.why)}</div>` : ''}
      ${list.length ? fold('checks', `Checks · ${list.filter(c => c.mark === 'present').length} of ${list.length} there`, `<ul class="checklist">${list.map(c => `<li class="ck-${esc(c.mark)}" dir="auto"><span class="ck-id mu xs">${esc(c.id)}</span> ${esc(c.name)} <span class="xs mu">${esc(MARK_WORDS[c.mark] || c.mark)}${c.built != null ? ' · ' + esc(String(c.built)) : ''}</span></li>`).join('')}</ul>`) : ''}
      ${(v.kit_gaps || []).length ? fold('gaps', `${v.kit_gaps.length} limit${v.kit_gaps.length > 1 ? 's' : ''} of the build tool (another version cannot fix these)`, `<ul class="changes">${v.kit_gaps.map(g => `<li dir="auto">${esc(g)}</li>`).join('')}</ul>`) : ''}
      ${r.reviewers ? `<div class="xs mu" style="margin-top:8px">${r.reviewers} independent reviews; the middle score is taken${r.measured_score != null ? ' · measured against the list: ' + esc(String(r.measured_score)) + ' / 100' : ''}</div>` : ''}</section>`;
  }
  function renderReview() {
    const m = app.data.model;
    if (!$('#rv-body')) return;
    if (!m) { setHtml($('#vstrip'), ''); setHtml($('#rv-body'), ''); setHtml($('#decide'), ''); return; }
    const sel = selectedVersion(), r = reviewOf(m, sel), building = sel && sel.state === 'building';
    const base = m.versions.length > 1 ? m.versions.find(v => v.base && v.score != null) : null;
    setHtml($('#vstrip'), (m.versions.map(v => versionCard(v, m, sel)).join('') || `<div class="xs mu vs-none" dir="auto">${!m.running && STUCK.includes(m.status) ? 'The build stopped before v1' + (m.error ? ': ' + esc(m.error.slice(0, 220)) : '.') : 'No version yet. The first one shows here when it is built.'}</div>`)
      + (base ? `<span class="grow"></span><span class="xs mu vs-best">The next version starts from ${esc(base.id)} · ${base.score}</span>` : ''));
    const landed = (sel && sel.landed) || [];
    const landedSec = landed.length ? `<section class="sec"><div class="sec-h">What was asked of ${esc(landed[0].version)}</div><ul class="landed">${landed.map(l => `<li class="${l.landed ? 'ok' : 'no'}">${MG.icon(l.landed ? 'check' : 'x')}<span dir="auto"><span class="b5">${esc(l.text)}</span> <span class="xs mu">${l.landed ? 'came out in ' + esc(sel.id) : 'did not come out yet'}</span></span></li>`).join('')}</ul></section>` : '';
    const review = r ? `<section class="sec" id="review"><div class="row between"><div class="row">${MG.portrait('annie', 28)}<div><div class="sec-h flat">Annie's review of ${esc(r.version)}</div>${r.passed != null ? `<div class="xs mu">${r.passed ? 'Passed the checks' : 'Did not pass yet'}</div>` : ''}</div></div><span class="scorebig">${r.score}<span class="mu"> / 10</span></span></div>
        ${r.summary ? `<p class="review-sum" dir="auto">${esc(r.summary)}</p>` : ''}
        <div class="crit">${r.criteria.map(c => `<div class="row"><span class="cn">${esc(c.name)}</span><span class="bar"><span class="${c.score >= 7 ? 'good' : 'meh'}" style="width:${c.score * 10}%"></span></span><span class="mu cs">${c.score}</span></div>`).join('')}</div>
        ${(r.gates || []).length ? `<div class="gates">${r.gates.map(g => `<span class="gate ${g.pass ? 'ok' : 'bad'}" title="${esc(g.detail || '')}">${MG.icon(g.pass ? 'check' : 'x')}${esc(g.name)}</span>`).join('')}</div>` : ''}</section>
      ${landedSec}
      ${verdictSection(r)}
      ${(r.changes || []).length && !r.verdict && !m.next ? `<section class="sec"><div class="sec-h">Changes Annie asked for</div><ol class="changes">${r.changes.map(c => `<li dir="auto">${esc(c)}</li>`).join('')}</ol></section>` : ''}`
      : sel && sel.state === 'failed' ? `<section class="sec"><div class="mu" dir="auto">${esc(sel.id)} did not build${sel.note ? ': ' + esc(sel.note.slice(0, 220)) : '.'}</div></section>`
      : building ? `<section class="sec"><div class="mu">Annie reviews ${esc(sel.id)} when it is built and rendered. The Build stage shows the team at work.</div></section>`
      : sel ? `<section class="sec"><div class="mu" dir="auto">${esc(sel.id)} has no review${sel.note ? ': ' + esc(sel.note) : '.'}</div></section>`
      : `<section class="sec"><div class="mu">The review shows here once a version is built.</div></section>`;
    setHtml($('#rv-body'), review + nextSection(m.next));
    renderDecide();
  }
  // The decision bar: Hange's "accept, next version or comments?" question when it is about the
  // version on screen, else Request changes and Accept.
  function renderDecide() {
    const m = app.data.model, el = $('#decide');
    if (!el) return;
    if (!m || !m.versions.length) { setHtml(el, ''); return; }
    const sel = selectedVersion(), accepted = sel && sel.accepted;
    const w = asksOf(m).find(x => askTab(x) === 'review');
    const q = w && w.data.question;
    if (q && sel && (q.version == null || q.version === sel.number)) {
      setHtml(el, `<div class="decide-k xs"><span class="ask-dot" aria-hidden="true"></span>Your call on ${esc(sel.id)}</div><div class="decide-btns">${(q.options || []).map(o => `<button class="btn${/^accept\b/i.test(o) ? ' primary' : ''}" data-act="answer" data-agent="${esc(w.id)}" data-choice="${esc(o)}">${esc(o)}</button>`).join('')}</div>`);
      return;
    }
    const canAccept = sel && sel.state === 'scored' && !accepted;
    setHtml(el, `<div class="decide-btns"><button class="btn" data-act="change"${m.running ? ' title="The team is still working; your change starts when this build ends"' : ''}>Request changes<kbd>C</kbd></button><button class="btn primary" data-act="accept"${canAccept ? '' : ' disabled'}>${accepted ? 'Accepted ' + esc(sel.id) : 'Accept ' + esc(sel ? sel.id : '')}${canAccept ? '<kbd>A</kbd>' : ''}</button></div>`);
  }

  // ---- Export: the files of the selected version --------------------------------------------
  const FILES = [['glb', 'GLB', 'Viewers and game engines · carries the motion'], ['fbx', 'FBX', 'Game engines · carries the motion'],
                 ['obj', 'OBJ', 'Any 3D app · no motion'], ['stl', 'STL', '3D printing · the shape only'], ['blend', '.blend', 'The Blender file, with its shader patterns']];
  function fileRow(url, name, note, extra) {
    const body = `<span class="dl-name b5">${esc(name)}</span><span class="xs mu grow ell">${esc(note)}</span>${extra || ''}${MG.icon('download', 'mu')}`;
    return url && url !== '#' ? `<a class="dl-row" href="${esc(url)}" download>${body}</a>` : `<span class="dl-row off" title="Not in the demo">${body}</span>`;
  }
  // ---- Export with options: a preset per engine or use, every option under it, the files it
  // makes, and the past exports to download again or send to the export folder.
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
  function exportOptionsHtml(m, sel) {
    if (!app.handlers.exportVersion) return '<section class="sec"><div class="sec-h">Export with options</div><div class="mu">Needs the engine running.</div></section>';
    const s = exState(m), o = s.opts;
    if (!o) return '<section class="sec"><div class="sec-h">Export with options</div><div class="mu">Loading the presets…</div></section>';
    const opt = (key, vals, multi) => `<span class="opts">${vals.map(([v, label]) => { const on = multi ? o[key].includes(v) : String(o[key]) === String(v); return `<button class="opt${on ? ' on' : ''}" data-act="ex-opt" data-key="${key}" data-val="${esc(String(v))}"${multi ? ' data-multi="1"' : ''}>${esc(label)}</button>`; }).join('')}</span>`;
    const flag = (key, label) => `<button class="opt${o[key] ? ' on' : ''}" data-act="ex-flag" data-key="${key}">${esc(label)}</button>`;
    const tri = sel.game && sel.game.triangles && sel.game.triangles.game;
    const presets = [...Object.keys(app.presets.builtin), ...Object.keys(app.presets.saved || {})];
    const files = exFiles(o, m);
    const past = (s.list || []);
    return `<section class="sec"><div class="sec-h">Where is it going?</div>${opt('preset', presets.map(p => [p, p]).concat(o.preset === 'custom' ? [['custom', 'Custom']] : []))}
        <p class="xs mu">A preset fills everything below. Change anything and it becomes Custom.</p></section>
      <section class="sec"><div class="sec-h">Files</div>
        <div class="xf"><span>Formats</span>${opt('formats', [['glb', 'GLB'], ['fbx', 'FBX'], ['obj', 'OBJ'], ['stl', 'STL'], ['blend', '.blend']], true)}</div>
        <div class="xf"><span>Units</span>${opt('unit', [['m', 'm'], ['cm', 'cm'], ['mm', 'mm']])}</div>
        <div class="xf"><span>Up axis</span>${opt('up', [['Y', 'Y'], ['Z', 'Z']])}</div>
        <div class="xf"><span>Pivot</span>${opt('pivot', [['base', 'Base centre'], ['centre', 'Centre'], ['origin', 'World origin']])}</div>
        <div class="xf"><span>Parts</span>${opt('parts', [['one', 'One mesh'], ['separate', 'Separate parts']])}</div></section>
      <section class="sec"><div class="sec-h">Detail</div>
        <div class="xf"><span>Levels</span>${opt('lods', LOD_TRI.map((r, l) => [l, 'LOD' + l + (tri ? ' · ' + num(Math.round(tri * r)) : '')]), true)}</div>
        <div class="xf"><span>Collision</span>${opt('collision', [['none', 'None'], ['box', 'Box'], ['hulls', 'Convex hulls']])}</div>
        <div class="xf"><span>Motion</span><span class="opts">${flag('motion', 'Keep the motion (GLB, FBX)')}</span></div></section>
      <section class="sec"><div class="sec-h">Surface</div>
        <div class="xf"><span>Materials</span>${opt('materials', [['plain', 'Plain colours'], ['baked', 'Baked'], ['procedural', 'Procedural (.blend)'], ['none', 'None']])}</div>
        <div class="xf"><span>Texture size</span>${opt('texture', [[512, '512'], [1024, '1K'], [2048, '2K'], [4096, '4K']])}</div>
        <p class="xs mu">Baked draws brick, grain and wear into picture files, so they show in any engine. It runs Blender and takes a minute or more on a big model.</p></section>
      <section class="sec"><div class="sec-h">Extras and naming</div>
        <span class="opts">${flag('thumbnail', 'Thumbnail')}${flag('renders', 'All renders')}</span>
        <div class="xf"><span>File name</span><input type="text" id="ex-name" value="${esc(o.name || '{model}_{lod}')}" spellcheck="false" aria-label="File name pattern, with {model} and {lod}"></div></section>
      <section class="sec"><div class="sec-h">You get · ${files.length} file${files.length === 1 ? '' : 's'}</div>
        <div class="xfiles">${files.map(f => `<div><span>${esc(f)}</span><span></span></div>`).join('')}</div>
        <div class="row"><button class="btn primary grow" data-act="ex-run"${s.busy ? ' disabled' : ''}>${MG.icon('download')}${s.busy ? 'Exporting ' + esc(sel.id) + '…' : 'Build export of ' + esc(sel.id)}</button></div>
        ${s.saving ? `<div class="my-change"><input id="ex-preset-name" maxlength="40" placeholder="Name this preset" aria-label="Preset name"><button class="btn sm primary" data-act="ex-save-ok">Save</button><button class="btn sm" data-act="ex-save">Cancel</button></div>` : `<button class="link xs" data-act="ex-save" style="margin-top:8px">Save these options as a preset</button>`}
        ${s.busy ? '<div class="xbusy"><span class="live-dot" aria-hidden="true"></span>Blender is making the files. You can keep working.</div>' : ''}</section>
      <section class="sec"><div class="sec-h">Past exports</div>${s.list == null ? '<div class="mu">Loading…</div>' : past.length ? past.map(r => `<div class="xrec"><div class="row between"><span class="b5">${esc(r.version ? 'v' + String(r.version).replace(/^v/, '') : '')} · ${esc(r.preset)}</span><span class="xs mu">${esc(MG.clock ? MG.clock(r.created) : r.created)}</span></div>
          <div class="xfiles">${(r.files || []).map(f => `<a href="${esc(f.url)}" download><span>${esc(f.name)}</span><span>${kb(f.bytes || 0)}</span></a>`).join('')}</div>
          <div class="row"><a class="btn sm" href="${esc(r.zip)}" download>${MG.icon('download')}Zip</a><button class="btn sm" data-act="ex-send" data-id="${esc(r.id)}">${MG.icon('folder')}Send to folder</button></div></div>`).join('') : '<div class="mu">None yet. Each export you build is kept here.</div>'}</section>`;
  }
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
    } catch (e) { toast('Not exported: ' + e.message); }
    s.busy = false;
    renderExport();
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
    } else if (a === 'ex-flag' && o) { o[b.dataset.key] = !o[b.dataset.key]; o.preset = 'custom'; }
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

  function renderExport() {
    const m = app.data.model, el = $('#ex-side');
    if (!el) return;
    const sel = m && selectedVersion();
    if (!m || !sel) { setHtml(el, `<section class="sec"><div class="mu">${m ? 'Nothing to download yet. The files show here when the first version is built.' : ''}</div></section>`); return; }
    if (app.tab !== 'export') return;   // drawn when the tab opens; the options are kept meanwhile
    loadPresets();
    const d = sel.downloads || {}, g = sel.game, t = (g && g.triangles) || {};
    const std = FILES.filter(f => d[f[0]]).map(f => fileRow(d[f[0]], f[1], f[2])).join('');
    const tri = n => (n != null ? num(n) + ' triangles' : '');
    const game = g ? [['game', 'Game GLB', [tri(t.game), g.budget ? 'limit ' + num(g.budget) : ''].filter(Boolean).join(' · ')], ['lod1', 'LOD1', tri(t.LOD1) || 'Half the detail'],
                      ['lod2', 'LOD2', tri(t.LOD2) || 'A fifth of the detail'], ['collision', 'Collision', 'One box']].filter(f => g.files[f[0]]).map(f => fileRow(g.files[f[0]], f[1], f[2])).join('') : '';
    const size = g && g.size ? g.size.map(n => Number(n).toFixed(2)).join(' × ') + ' m' : '';
    const ready = `<details class="changes-card" data-open="ready"${isOpen('ready')} style="border-top:0;margin-top:0;padding-top:0"><summary class="b5">${MG.icon('chevron-right', 'chev')}<span>Made with every build · ${Object.keys(d).length + (g ? Object.keys(g.files).length : 0)} files</span></summary>
        <div style="margin-top:8px">${std || '<div class="mu">This version has no files yet.</div>'}
        ${d.glb ? `<button class="dl-row" data-act="v-dl-paint"><span class="dl-name b5">Recoloured</span><span class="xs mu grow ell">GLB with the colours you set in the view</span>${MG.icon('download', 'mu')}</button>` : ''}
        ${game ? game + `<p class="xs mu">${[size, 'pivot at the centre of the base', 'real-world scale'].filter(Boolean).join(' · ')}${g.reduced ? ' · detail was reduced to fit the limit' : ''}.</p>` : ''}
        ${sel.export && std ? `<a class="btn wide dl-all" href="${esc(sel.export)}" download>${MG.icon('download')}All of it · zip</a>` : ''}</div></details>`;
    setHtml(el, `<section class="sec"><div class="row between"><div><div class="sec-h flat">${esc(sel.id)}${sel.score != null ? ' · ' + sel.score + ' / 10' : ''}</div><div class="xs mu">${sel.accepted ? 'The accepted version' : sel.state === 'building' ? 'Still building' : 'Not accepted yet: you can still export it'}</div></div>${sel.accepted ? '<span class="badge ok">accepted</span>' : ''}</div></section>
      <section class="sec">${ready}</section>
      ${sel.state === 'scored' ? exportOptionsHtml(m, sel) : ''}`);
  }

  // ---- Shots: the pictures of every version, here in the tab and on the Shots page ----------
  // A shot is { url, name, kind, version, project, model, pair? }; kind is render, close or
  // compare (a before / after of two versions, pair = [older, newer]).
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
  function shotTile(s, i, label) {
    return `<button class="pic-btn${s.pair ? ' pair' : ''}" data-act="shot-open" data-i="${i}" title="${esc(s.model + ' · ' + s.version + ' · ' + s.name)}">${(s.pair || [s.url]).map(u => `<img src="${esc(u)}" alt="" loading="lazy">`).join('')}<span class="pic-k">${esc(label || s.name)}</span></button>`;
  }
  const kindFilter = (cur, act) => `<span class="opts">${Object.entries(SHOT_KINDS).map(([k, l]) => `<button class="opt${cur === k ? ' on' : ''}" data-act="${act}" data-kind="${k}">${l}</button>`).join('')}</span>`;
  function renderShotsTab() {
    const el = $('#pane-shots'), m = app.data.model;
    if (!el || !m || app.tab !== 'shots') return;
    const all = shotsOf(m, m.versions || []);
    app.shotList = all;
    const f = app.shotsFilter, list = all.map((s, i) => [s, i]).filter(([s]) => f === 'all' || s.kind === f);
    const byV = {};
    list.forEach(x => (byV[x[0].version] = byV[x[0].version] || []).push(x));
    setHtml(el, `<section class="sec">${kindFilter(f, 'shots-filter')}</section><section class="sec">${Object.keys(byV).map(v => `<div class="sg-h"><span>${esc(v)}</span><button class="link xs" data-act="pick-version" data-v="${esc(v)}">Open ${esc(v)}</button></div><div class="sgrid">${byV[v].map(([s, i]) => shotTile(s, i)).join('')}</div>`).join('')
      || `<div class="mu">${all.length ? 'No pictures of this kind.' : 'No pictures yet. Annie\'s renders show here once a version is reviewed.'}</div>`}
      <p class="xs mu">Every picture of this model stays here, whichever model you open next.</p></section>`);
  }
  async function renderShotsPage() {
    const el = $('#shots-list');
    $('#shots-filter').innerHTML = kindFilter(app.shotsPageFilter, 'shots-page-filter');
    if (!app.shotsAll && app.handlers.loadShots) {
      el.innerHTML = '<div class="empty">Loading…</div>';
      try { app.shotsAll = await app.handlers.loadShots(); } catch (e) { el.innerHTML = `<div class="empty">Could not load the shots: ${esc(e.message)}</div>`; return; }
    }
    const models = app.shotsAll || (app.data.model ? [{ project: app.data.model.project, name: app.data.model.name, versions: app.data.model.versions }] : []);
    const f = app.shotsPageFilter;
    const all = [];
    models.forEach(md => all.push(...shotsOf(md, md.versions || [])));
    app.shotList = all;
    let html = '';
    models.forEach(md => {
      const mine = all.map((s, i) => [s, i]).filter(([s]) => s.project === md.project && (f === 'all' || s.kind === f));
      if (!mine.length) return;
      html += `<div class="sg-h"><span>${esc(md.name)} <span class="mu">${mine.length}</span></span><button class="link xs" data-go="studio" data-project="${esc(md.project)}">Open model</button></div><div class="sgrid">${mine.map(([s, i]) => shotTile(s, i, s.version + ' · ' + s.name)).join('')}</div>`;
    });
    el.className = 'shots-page';
    el.innerHTML = html || '<div class="empty">No pictures yet. Annie\'s renders of every version show here.</div>';
  }
  function openShot(i) {
    const s = (app.shotList || [])[i];
    if (!s) return;
    const lb = $('#lightbox');
    const words = { render: 'Review render', close: 'Close-up', compare: 'Before / after' };
    lb.innerHTML = `<div class="lb-wrap"><div class="lb-pic${s.pair ? ' pair' : ''}">${(s.pair || [s.url]).map(u => `<img src="${esc(u)}" alt="">`).join('')}</div>
      <aside><div class="h" dir="auto">${esc(s.name)}</div><dl class="kvs"><dt>Model</dt><dd>${esc(s.model)}</dd><dt>Version</dt><dd>${esc(s.version)}</dd><dt>Kind</dt><dd>${esc(words[s.kind] || s.kind)}</dd>${s.created ? `<dt>Made</dt><dd>${esc(String(s.created).slice(0, 16).replace('T', ' '))}</dd>` : ''}</dl>
        <button class="btn primary" data-act="open-version" data-project="${esc(s.project || '')}" data-v="${esc(s.version)}">Open ${esc(s.version)} in the viewer</button>
        ${s.pair ? '' : `<button class="btn" data-act="shot-copy" data-i="${i}">${MG.icon('copy')}Copy picture</button><a class="btn" href="${esc(s.url)}" download>${MG.icon('download')}Download</a><button class="btn" data-act="shot-attach" data-i="${i}">${MG.icon('paperclip')}Attach to chat</button>`}
        <span class="grow"></span><button class="btn" data-act="lb-close">Close</button></aside></div>`;
    lb.classList.add('on');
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
      $('#lightbox').classList.remove('on');
      toggleChat(true);
      try {
        const blob = await (await fetch(s.url)).blob();
        const file = new File([blob], fileOf(s.url) || 'render.png', { type: blob.type || 'image/png' });
        await attachTo(app.pending, [file], renderAttachChips);
        const ta = $('#composer'); if (ta) { ta.value = ta.value || `About ${s.version} (${s.name}): `; ta.focus(); }
      } catch (e) { toast('Could not attach: ' + e.message); }
    }
  }

  function updateComposer() {
    const ta = $('#composer');
    if (!ta) return;
    const m = app.data.model, sel = m && selectedVersion();
    ta.placeholder = !m ? 'Describe a model' : app.tab === 'review' && sel ? `Tell Hange what to change in ${sel.id}`
      : app.tab === 'build' && m.running ? 'Message Hange while the team builds' : app.tab === 'export' ? 'Ask Hange for a change or a new model' : 'Describe a model or ask for a change';
  }
  function renderChatScope() {
    const el = $('#chat-scope');
    if (!el) return;
    const m = app.data.model;
    setHtml(el, m && m.project ? `<button class="${app.chatScope === 'model' ? 'on' : ''}" data-act="chat-scope" data-scope="model" title="Only the messages about ${esc(m.name)}">This model</button><button class="${app.chatScope === 'all' ? 'on' : ''}" data-act="chat-scope" data-scope="all" title="Every message, with the model it is about">All models</button>` : '');
  }

  function renderWorkspace() {
    viewerSkeleton();
    const m = app.data.model;
    $('#ws').classList.toggle('no-model', !m);
    autoTab();
    // a picture or compare belongs to one version: another version or model goes back to 3D
    const picKey = m ? modelKey(m) + '/' + ((selectedVersion() || {}).id || '') : '';
    if (picKey !== app.picKey) { app.picKey = picKey; if (app.pic || app.cmp) showPic(null); }
    renderHead(); renderTabs(); renderBrief(); renderBuildSide(); renderReview(); renderExport(); renderShotsTab(); renderChatScope(); updateComposer(); renderFilm();
    if (!m) { setBig(false); placeViewer(); syncViewer(null); return; }
    placeViewer();
    const shown = shownVersion(), bv = buildingVersion(m);
    syncViewer(shown, m);
    if (shown && bv && bv.id !== shown.id) $('#viewer-hint').textContent = bv.id + ' is building · showing ' + shown.id;
  }
  app.renderInspector = app.renderWorkspace = renderWorkspace;

  // Show the selected version in the viewer: the GLB when there is one and the viewer
  // library is installed, else its render, else the drawing (demo).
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
    if (vs.stats || vs.measure || vs.section.on) {
      if (vs.measure && app.viewer) app.viewer.setMeasure(false);
      Object.assign(vs, { stats: null, parts: [], sel: null, isolated: null, measure: false, reading: null });
      vs.section.on = false;
      closePop();
      renderViewerUi();
    }
    still.classList.remove('loading');
    still.innerHTML = sel ? MG.pic(sel, 300, m && m.kind) : '';
    hint.textContent = !sel ? '' : building ? (!vs.live ? 'Live is off · the 3D model appears when this version is built'
      : app.viewerFailed ? 'The 3D viewer could not start' : 'Live · the first part shows here as soon as a builder finishes it') : sel.thumb ? (app.viewerFailed ? 'The 3D viewer could not start · showing a render' : 'No 3D file for this version · showing a render') : '';
  }

  // ---- 3D view tools: views, display, scene, dimensions, measure, section, stats, parts,
  // spin, screenshot, the large view and full screen. vs mirrors what the viewer is doing.
  const vs = { mode: 'shaded', ortho: false, lighting: 'studio', exposure: 1, bg: 'theme', grid: true, gizmo: true,
               speed: 2, units: 'auto', dims: false, measure: false, spin: false, motion: false, play: false,
               section: { on: false, axis: 'y', pos: 0.5, flip: false },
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
      vs.section.on = false;
      vs.paint = null; vs.types = v.getColourTypes();
      if (vs.pop === 'section' || vs.pop === 'paint') closePop();
      renderViewerUi();
      if (vs.pop === 'info') renderPop();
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
    const sb = $('#viewer [data-vpop="section"]'); if (sb) sb.classList.toggle('on', vs.section.on);
    const big = $('#v-big-btn');
    if (big) { big.innerHTML = MG.icon(vs.big ? 'collapse' : 'expand'); big.title = vs.big ? 'Back to the panel (V)' : 'Large view (V)'; big.setAttribute('aria-label', big.title); }
    const full = $('#v-full-btn');
    if (full) { full.classList.toggle('on', isFull()); full.title = isFull() ? 'Leave full screen' : 'Full screen'; full.setAttribute('aria-label', full.title); }
    v.classList.toggle('drawer-open', drawerShown());
    renderSelChip(); renderReadout();
    if (drawerShown()) { if (!$('#vd-list')) buildDrawer(); else renderDrawerBody(); }
  }

  function renderSelChip() {
    const el = $('#viewer-sel'), p = vs.sel, c = vs.paint;
    if (!el) return;
    if (app.pic || app.cmp) { renderPicChip(); return; }
    const what = c ? `<span class="b5 ell">${esc(c.label)}</span><span class="xs mu">${c.pieces} piece${c.pieces === 1 ? '' : 's'}</span>`
      : p ? `<span class="b5 ell">${esc(p.name)}</span><span class="xs mu">${num(p.triangles)} triangles</span>` : '';
    el.innerHTML = p || c ? `<div class="vchip row">${what}
      ${c ? `<button class="btn sm${vs.pop === 'paint' ? ' on' : ''}" data-act="v-pop" data-vpop="paint" aria-haspopup="true" aria-expanded="${vs.pop === 'paint'}" title="Colour what is selected"><span class="sw-dot" style="--sw:${swatchBg(c.colour)}"></span>Colour</button>` : ''}
      ${p ? `<button class="btn sm" data-act="v-iso" data-part="${p.id}" title="${vs.isolated === p.id ? 'Show all parts' : 'Show only ' + esc(p.name)}">${vs.isolated === p.id ? 'Show all' : 'Isolate'}</button>
      <button class="btn sm" data-act="v-eye" data-part="${p.id}" title="${p.visible ? 'Hide' : 'Show'} ${esc(p.name)}">${p.visible ? 'Hide' : 'Show'}</button>` : ''}
      <button class="icon-btn sm" data-act="v-unselect" title="Clear the selection" aria-label="Clear the selection">${MG.icon('x')}</button></div>` : '';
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
    if (kind === 'section' && !vs.section.on && has3d()) Object.assign(vs.section, app.viewer.setSection({ axis: vs.section.axis, pos: vs.section.pos, flip: vs.section.flip }));
    if (app.viewer) app.viewer.setHighlightStyle(kind === 'paint' ? 'edges' : 'fill');
    const pop = $('#vpop');
    renderPop();
    pop.classList.add('on');
    $$('#viewer [data-vpop]').forEach(b => b.setAttribute('aria-expanded', String(b.dataset.vpop === kind)));
    const vr = $('#viewer').getBoundingClientRect(), br = btn.getBoundingClientRect();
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
    const f = app.viewer ? app.viewer.formatLength : (x => x.toFixed(2) + ' m');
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
        <div class="row vp-row"><button class="btn sm grow" data-act="v-fit">Fit to model</button><button class="btn sm grow" data-act="v-reset">Reset view</button></div>`;
    } else if (k === 'display') {
      pop.innerHTML = `<div class="vp-h">Display</div>${[['shaded', 'Shaded', 'Materials and colours'], ['wire', 'Wireframe', 'Only the edges of every face'], ['wire-shaded', 'Wireframe over shaded', 'The surface with its edges'], ['clay', 'Clay', 'Plain grey, to judge the shape'], ['xray', 'X-ray', 'See through to the inside']].map(([v, l, d]) => `<button class="menu-i${vs.mode === v ? ' on' : ''}" data-act="v-set" data-key="mode" data-val="${v}"><span class="vp-tick">${vs.mode === v ? MG.icon('check') : ''}</span><span class="grow"><span class="block">${l}</span><span class="xs mu">${d}</span></span></button>`).join('')}`;
    } else if (k === 'scene') {
      pop.innerHTML = `<div class="vp-h">Lighting</div>${seg('lighting', vs.lighting, [['studio', 'Studio'], ['soft', 'Soft'], ['contrast', 'Contrast']])}
        ${slider('exposure', vs.exposure, 0.2, 3, 0.05, 'Exposure', vs.exposure.toFixed(2))}
        <div class="vp-h">Background</div>${seg('bg', vs.bg, [['theme', 'Match theme'], ['light', 'Light'], ['dark', 'Dark']])}
        ${check('grid', vs.grid, 'Grid')}${check('gizmo', vs.gizmo, 'Axis gizmo')}
        ${slider('speed', vs.speed, 0.5, 10, 0.5, 'Spin speed', vs.speed.toFixed(1))}
        <div class="vp-h">Units</div>${seg('units', vs.units, [['auto', 'Auto'], ['mm', 'mm'], ['cm', 'cm'], ['m', 'm']])}`;
    } else if (k === 'section') {
      const s = vs.section;
      pop.innerHTML = `<div class="vp-h">Section cut</div>${seg('axis', s.axis, [['x', 'X', 'Cut side to side'], ['y', 'Y', 'Cut top to bottom'], ['z', 'Z', 'Cut front to back']])}
        ${slider('secpos', s.pos, 0, 1, 0.005, 'Position', Math.round(s.pos * 100) + '%')}
        ${check('secflip', s.flip, 'Keep the other side')}
        <div class="row vp-row"><button class="btn sm grow" data-act="v-section-off"${s.on ? '' : ' disabled'}>Turn off</button>${s.on ? '' : '<button class="btn sm primary grow" data-act="v-section-on">Turn on</button>'}</div>`;
    } else if (k === 'paint') {
      pop.innerHTML = paintPopHtml();
    } else if (k === 'info') {
      pop.innerHTML = `<div class="vp-h">Model</div>${vs.stats ? statsHtml(vs.stats) : '<div class="xs mu">No 3D model is loaded.</div>'}`;
    }
  }
  function applySetting(key, val) {
    const v = app.viewer;
    if (!v) return;
    if (key === 'mode') { vs.mode = v.setDisplayMode(val); closePop(); }
    else if (key === 'lighting') vs.lighting = v.setLighting(val);
    else if (key === 'bg') vs.bg = v.setBackground(val);
    else if (key === 'units') {
      vs.units = v.setUnits(val);
      if (vs.reading && vs.reading.distance != null) vs.reading.text = v.formatLength(vs.reading.distance);
      renderReadout();
      if (drawerShown()) renderDrawerBody();
    }
    else if (key === 'axis') Object.assign(vs.section, v.setSection({ axis: val, pos: vs.section.pos, flip: vs.section.flip }));
    renderPop();
    renderViewerUi();
  }
  function applyInput(key, el) {
    const v = app.viewer;
    if (!v) return;
    const shown = $('#vin-' + key);
    if (key === 'ortho') vs.ortho = v.setOrtho(el.checked);
    else if (key === 'grid') vs.grid = v.setGrid(el.checked);
    else if (key === 'gizmo') vs.gizmo = v.setGizmo(el.checked);
    else if (key === 'exposure') { vs.exposure = v.setExposure(+el.value); if (shown) shown.textContent = vs.exposure.toFixed(2); }
    else if (key === 'speed') { vs.speed = v.setRotateSpeed(+el.value); if (shown) shown.textContent = vs.speed.toFixed(1); }
    else if (key === 'secpos' || key === 'secflip') {
      if (key === 'secpos') vs.section.pos = +el.value; else vs.section.flip = el.checked;
      Object.assign(vs.section, v.setSection({ axis: vs.section.axis, pos: vs.section.pos, flip: vs.section.flip }));
      if (key === 'secpos' && shown) shown.textContent = Math.round(vs.section.pos * 100) + '%';
      if (key === 'secflip') renderPop();
      renderViewerUi();
    }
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
    if (on) { $('#ws').appendChild(v); v.classList.remove('mini'); }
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
    // Compare: drag across the two renders to wipe between them
    const cmp = $('#viewer-cmp');
    let drag = false;
    const at = ev => { const r = cmp.getBoundingClientRect(); wipe((ev.clientX - r.left) / r.width); };
    cmp.addEventListener('pointerdown', ev => { drag = true; cmp.setPointerCapture(ev.pointerId); at(ev); });
    cmp.addEventListener('pointermove', ev => { if (drag) at(ev); });
    cmp.addEventListener('pointerup', () => { drag = false; });
    cmp.addEventListener('pointercancel', () => { drag = false; });
  }

  // Clicks on the viewer's tools; true when the action was one of them.
  function viewerAct(a, b) {
    if (!/^v-/.test(a)) return false;
    if (a === 'v-big') { setBig(!vs.big); return true; }
    if (a === 'v-compare') { showCompare(!app.cmp); return true; }
    if (a === 'v-dl-paint' && !has3d()) { toast('The 3D view has no model to save yet'); return true; }
    if (a === 'v-full') { toggleFull(); return true; }
    if (app.pic || app.cmp) showPic(null);   // a 3D tool brings back the 3D view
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
    else if (a === 'v-section-on') { Object.assign(vs.section, vw.setSection({ axis: vs.section.axis, pos: vs.section.pos, flip: vs.section.flip })); renderPop(); renderViewerUi(); }
    else if (a === 'v-section-off') { Object.assign(vs.section, vw.setSection(null)); renderPop(); renderViewerUi(); }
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
    const lb = $('#lightbox');
    lb.innerHTML = `<button class="icon-btn lb-x" data-act="lb-close" aria-label="Close">${MG.icon('x')}</button><img src="${esc(src)}" alt="">`;
    lb.classList.add('on');
  }

  // ---- other screens ------------------------------------------------------------------
  function modelCard(m, w, cls) {
    const run = currentRun(), building = run && run.busy && run.project === m.project;
    return `<button class="mcard lift${cls || ''}" data-go="studio" data-project="${esc(m.project || '')}"><div class="mthumb">${MG.pic(m, w)}</div><div class="mbody"><div class="b5 ell">${esc(m.name)}</div><div class="xs mu ell">${m.kind ? esc(MG.cap(m.kind)) + ' · ' : ''}<span class="sq s-${esc(m.status)}"></span>${esc(m.meta)}</div>${building ? `<span class="mprog"><span style="width:${runProgress(run).percent}%"></span></span>` : ''}</div></button>`;
  }
  // Models: a name filter and kind chips; the ones waiting for you and the ones building first.
  function renderModels() {
    const all = app.data.models || [];
    const kinds = ['All', ...new Set(all.map(m => m.kind).filter(Boolean))];
    if (!kinds.includes(app.modelsKind)) app.modelsKind = 'All';
    $('#models-kinds').innerHTML = kinds.map(k => `<button class="opt${app.modelsKind === k ? ' on' : ''}" data-act="models-kind" data-kind="${esc(k)}">${esc(k === 'All' ? 'All' : MG.cap(k))}</button>`).join('');
    const waitP = asking().map(w => w.data.question.project || (MG.state && MG.state.project));
    const rank = m => (waitP.includes(m.project) ? 0 : m.status === 'working' ? 1 : 2);
    const q = app.modelsQ.trim().toLowerCase();
    const list = all.filter(m => (app.modelsKind === 'All' || m.kind === app.modelsKind) && (!q || m.name.toLowerCase().includes(q)))
      .map((m, i) => [m, i]).sort((a, b) => rank(a[0]) - rank(b[0]) || a[1] - b[1]).map(x => x[0]);
    $('#models-grid').innerHTML = `<button class="mcard new lift" data-go="new">${MG.icon('plus')}<span class="b5">New model</span><span class="xs mu">Describe it and the team starts</span></button>` +
      (list.map(m => modelCard(m, 170)).join('') || '<div class="empty">No model matches.</div>');
  }
  function renderParts() {
    $('#parts-grid').innerHTML = app.data.parts.map(p => `<div class="pcard lift" title="${esc(p.description || '')}"><div class="mthumb">${MG.pic(p, 130)}</div><div class="mbody"><div class="b5 ell"><code>${esc(p.name)}</code></div><div class="xs mu">${p.kind === 'material' ? 'Material · ' : ''}From ${esc(p.from)} · used ${p.uses || 0}×</div><div class="xs mu">Saved by Historia · ${esc(p.saved)}</div></div></div>`).join('') || '<div class="empty">Historia saves reusable parts here.</div>';
  }
  async function renderActivityScreen() {
    const who = $('#f-agent').value;
    const list = $('#activity-list');
    if (app.handlers.loadActivity) {
      if (!list.innerHTML) list.innerHTML = '<div class="empty">Loading…</div>';
      try {
        const rows = await app.handlers.loadActivity(who);
        if (app.screen === 'activity' && $('#f-agent').value === who) list.innerHTML = rows.slice(0, 150).map(eventRow).join('') || '<div class="empty">Nothing yet.</div>';
      } catch (e) { list.innerHTML = `<div class="empty">Could not load the activity: ${esc(e.message)}</div>`; }
      return;
    }
    const rows = allEvents().concat(app.data.activity).filter(e => !who || e.cast === who);
    list.innerHTML = rows.slice(0, 80).map(eventRow).join('') || '<div class="empty">Nothing yet.</div>';
  }
  function renderNew() {
    $('#recent').innerHTML = app.data.models.slice(0, 3).map(m => modelCard(m, 150)).join('') || '<div class="empty">Your models show here.</div>';
    $('#team').innerHTML = Object.values(MG.cast).map(c => `<div class="tm">${MG.portrait(c.id, 48)}<div><div class="b5">${esc(c.name)}</div><div class="xs mu">${esc(MG.cap(c.role))}</div></div></div>`).join('');
    renderNewOptions();
  }
  function renderNewOptions() {
    const n = app.newModel, lim = app.data.limits || {};
    const size = n.size ? ['width', 'depth', 'height'].filter(k => n.size[k]).map(k => k[0].toUpperCase() + ' ' + n.size[k]).join(' × ') + ' ' + (n.size.unit || 'cm') : '';
    $('[data-act="new-size"]').innerHTML = MG.icon('ruler') + (size ? 'Size ' + esc(size) : 'Size');
    const budget = n.budget != null ? n.budget : lim.per_model_usd;
    $('[data-act="new-budget"]').innerHTML = MG.icon('coin') + (budget != null ? 'Budget $' + Number(budget).toFixed(2) : 'Budget');
    $('#new-refs').innerHTML = n.attachments.map((a, i) => `<span class="achip"><img src="${esc(a.url)}" alt=""><button class="icon-btn sm" data-act="new-unref" data-i="${i}" aria-label="Remove this image">${MG.icon('x')}</button></span>`).join('');
    $('#new-target').innerHTML = Object.entries(TARGET_NAMES).map(([k, l]) => `<button class="opt${n.target === k ? ' on' : ''}" data-act="new-target" data-v="${esc(k)}">${esc(l)}</button>`).join('');
    $('#new-detail').innerHTML = [['low', 'Low · 5k'], ['game', 'Game · 20k'], ['high', 'High · 60k']].map(([k, l]) => `<button class="opt${n.detail === k ? ' on' : ''}" data-act="new-detail" data-v="${k}">${l}</button>`).join('');
  }
  function newPopover(kind) {
    const pop = $('#new-pop'), n = app.newModel, lim = app.data.limits || {};
    if (pop.dataset.kind === kind && pop.classList.contains('on')) { pop.classList.remove('on'); return; }
    pop.dataset.kind = kind;
    if (kind === 'size') {
      const s = n.size || {};
      pop.innerHTML = `<div class="lbl">Overall size</div><div class="row">${['width', 'depth', 'height'].map(k => `<label class="mini"><span class="xs mu">${MG.cap(k)}</span><input type="number" min="0" step="0.1" id="size-${k}" value="${esc(s[k] || '')}"></label>`).join('')}<label class="mini"><span class="xs mu">Unit</span><select id="size-unit">${['mm', 'cm', 'm'].map(u => `<option${(s.unit || 'cm') === u ? ' selected' : ''}>${u}</option>`).join('')}</select></label></div>
        <div class="row between"><button class="link xs" data-act="size-clear">Leave it to the team</button><button class="btn sm primary" data-act="size-ok">Set size</button></div>`;
    } else {
      pop.innerHTML = `<div class="lbl">Most this model may spend</div><label class="row"><span class="mu">$</span><input type="number" min="0.5" step="0.5" id="budget-in" value="${esc(n.budget != null ? n.budget : (lim.per_model_usd || ''))}"></label><p class="xs mu">Before going over it, the run waits and Hange asks you. The default is in Settings.</p>
        <div class="row between"><button class="link xs" data-act="budget-clear">Use the default</button><button class="btn sm primary" data-act="budget-ok">Set budget</button></div>`;
    }
    pop.classList.add('on');
    const first = pop.querySelector('input'); if (first) first.focus();
  }
  function renderSettings() {
    const s = app.data.settings || {};
    if (s.daily_usd != null) $('#set-daily').value = Number(s.daily_usd).toFixed(2);
    if (s.per_model_usd != null) $('#set-model').value = Number(s.per_model_usd).toFixed(2);
    if (document.activeElement !== $('#set-blender-path')) $('#set-blender-path').value = s.blender_path || '';
    $('#set-blender-path').placeholder = s.blender_in_use ? 'Found automatically: ' + s.blender_in_use : 'Found automatically';
    const ok = s.blender_found;
    $('#set-blender').innerHTML = s.blender_found == null ? 'Not checked yet' : ok ? `Blender ${esc(s.blender_version || '')} found` : `Not found. Install it with <code>${esc(s.install || '')}</code>`;
    $('#set-blender-sq').className = 'sq ' + (s.blender_found == null ? 's-idle' : ok ? 's-done' : 's-failed');
    $('#set-notify').checked = s.notifications !== false;
    if (document.activeElement !== $('#set-export-folder')) $('#set-export-folder').value = s.export_folder || '';
    renderNotifyState();
    const editable = !!app.handlers.saveSettings;
    $$('#set-daily, #set-model, #set-blender-path, #set-notify, #set-export-folder').forEach(i => { i.disabled = !editable; });
  }
  // ---- updates ------------------------------------------------------------------------
  function setUpdate(u) { app.update = u || null; renderUpdate(); }
  function renderUpdate() {
    const u = app.update;
    const ready = !!(u && u.installed && u.available);
    const busy = !!(u && (u.state === 'downloading' || u.state === 'installing'));
    setHtml($('#update'), ready ? `<button class="update-chip" data-act="update-now" title="Install ModelGen ${esc(u.latest)}"${busy ? ' disabled' : ''}>${MG.icon('download')}${busy ? 'Updating…' : 'Update to v' + esc(u.latest)}</button>` : '');
    const line = $('#set-update'), sq = $('#set-update-sq');
    if (!line) return;
    let text = 'Not checked yet', cls = 's-idle';
    if (u) {
      const here = `ModelGen ${esc(u.version)}`;
      if (busy) { text = `${here} · ${u.state === 'downloading' ? 'downloading' : 'installing'} ${esc(u.latest)}…`; cls = 's-working'; }
      else if (u.error) { text = `${here} · ${esc(u.error)}`; cls = 's-failed'; }
      else if (u.available) { text = `${here} · version ${esc(u.latest)} is ready`; cls = 's-waiting'; }
      else if (u.checked_at) { text = `${here} · up to date`; cls = 's-done'; }
      else text = here;
      if (!u.installed) text += ' · running from the source folder, so it is not updated automatically';
    }
    line.innerHTML = text;
    sq.className = 'sq ' + cls;
    $('#set-update-now').hidden = !ready || busy;
    $('#set-updates').checked = !u || u.enabled !== false;
  }
  async function checkUpdate() {
    if (!app.handlers.updateCheck) return;
    try { setUpdate(await app.handlers.updateCheck()); toast(app.update.available ? `Version ${app.update.latest} is ready` : app.update.error ? 'Could not check: ' + app.update.error : 'ModelGen is up to date'); }
    catch (e) { toast('Could not check: ' + e.message); }
  }
  async function installUpdate() {
    if (!app.handlers.updateInstall || !app.update) return;
    if (!app.update.installed) { toast('This copy runs from its source folder, so it is not updated automatically.'); return; }
    try {
      let r = await app.handlers.updateInstall(false);
      if (r.action === 'confirm') {
        if (!window.confirm(`A build is running (${r.running.join(', ')}). Stop it and update now? What the team built so far is kept.`)) return;
        r = await app.handlers.updateInstall(true);
      }
      toast(`Updating to ${r.version}. ModelGen closes and starts again in a minute or two; this page reconnects by itself.`);
    } catch (e) { toast('Not updated: ' + e.message); }
  }
  app.setUpdate = setUpdate;

  async function restartServer() {
    if (!app.handlers.restart) return;
    if (!window.confirm('Restart ModelGen? This page reconnects by itself in a few seconds.')) return;
    try {
      const r = await app.handlers.restart(false);
      if (r.action === 'confirm') {
        if (!window.confirm(`Running now: ${r.running.join(', ')}. Restart anyway? A build stops (what the team built so far is kept) and a job goes back in the queue and starts over.`)) return;
        await app.handlers.restart(true);
      }
      toast('Restarting ModelGen. This page reconnects by itself in a few seconds.');
    } catch (e) { toast('Not restarted: ' + e.message); }
  }

  async function saveSettings(change) {
    if (!app.handlers.saveSettings) return;
    try {
      const s = await app.handlers.saveSettings(change);
      app.data.settings = s;
      app.data.limits = { daily_usd: s.daily_usd, per_model_usd: s.per_model_usd };
      if (app.data.budget) { app.data.budget = app.data.budget.replace(/of \$[\d.]+/, 'of $' + Number(s.daily_usd).toFixed(2)); $('#st-budget').textContent = app.data.budget; }
      renderSettings();
      toast(s.warning || 'Saved');
    } catch (e) { toast('Not saved: ' + e.message); renderSettings(); }
  }

  // ---- command menu -----------------------------------------------------------------
  function baseCommands() {
    const list = [
      { group: 'Actions', icon: 'check', label: 'Accept the selected version', kbd: 'A', run: () => clickAct('accept') },
      { group: 'Actions', icon: 'message', label: 'Ask for a change', kbd: 'C', run: () => clickAct('change') },
      { group: 'Actions', icon: 'x', label: 'Stop the build', run: () => stopBuild() },
      { group: 'Actions', icon: 'plus', label: 'New model', kbd: 'N', run: () => show('new') },
      { group: 'Actions', icon: 'download', label: 'Download all files of the selected version', run: () => exportSelected() },
      ...TABS.map((t, i) => ({ group: 'Tabs', icon: 'chevron-right', label: 'Open ' + TAB_NAMES[t], kbd: 'Alt ' + (i + 1), run: () => { show('studio'); setTab(t); } })),
      { group: 'Go to', icon: 'studio', label: 'Studio', run: () => show('studio') },
      { group: 'Go to', icon: 'stack', label: 'Models', run: () => show('models') },
      { group: 'Go to', icon: 'images', label: 'Shots', run: () => show('shots') },
      { group: 'Go to', icon: 'parts', label: 'Parts library', run: () => show('parts') },
      { group: 'Go to', icon: 'history', label: 'Activity', run: () => show('activity') },
      { group: 'Go to', icon: 'settings', label: 'Settings', run: () => show('settings') },
      { group: 'View', icon: 'message', label: 'Open or close the chat', kbd: 'Ctrl \\', run: () => toggleChat() },
      { group: 'View', icon: 'split', label: 'Compare with the version before', run: () => { show('studio'); showCompare(!app.cmp); } },
      { group: 'View', icon: 'maximize', label: 'Studio floor over the workspace', run: () => floorBig(true) },
      { group: 'View', icon: 'tag', label: 'Toggle labels', kbd: 'L', run: () => toggleLabels() },
      { group: 'View', icon: 'walk', label: 'Toggle studio life', run: () => toggleLife() },
      { group: 'View', icon: 'moon', label: 'Toggle dark mode', run: () => setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark') }
    ];
    app.data.models.slice(0, 8).forEach(m => { if (m.project) list.push({ group: 'Models', icon: 'stack', label: 'Open ' + m.name, hint: m.meta, run: () => selectProject(m.project) }); });
    if (app.studio) app.studio.agents().filter(w => w.role !== 'director').forEach(w => list.push({ group: 'Agents', portrait: w.castId, label: 'Open ' + MG.displayName(app.studio, w), hint: MG.stateWord(w.state) + (w.data.doing ? ' · ' + w.data.doing : ''), run: () => openAgent(w.id) }));
    return list.concat(app.commands);
  }
  app.addCommands = list => { app.commands = app.commands.concat(list); };

  let cmdSel = 0, cmdItems = [];
  function openCmd() {
    $('#cmdk').classList.add('on');
    const i = $('#cmd-input'); i.value = ''; filterCmd(); i.focus();
  }
  function closeCmd() { $('#cmdk').classList.remove('on'); }
  function filterCmd() {
    const q = $('#cmd-input').value.trim().toLowerCase();
    cmdItems = baseCommands().filter(c => !q || (c.label + ' ' + c.group + ' ' + (c.hint || '')).toLowerCase().includes(q));
    cmdSel = Math.min(cmdSel, Math.max(0, cmdItems.length - 1));
    let g = '', html = '';
    cmdItems.forEach((c, i) => {
      if (c.group !== g) { g = c.group; html += `<div class="cmd-g">${esc(g)}</div>`; }
      html += `<button class="cmd-i${i === cmdSel ? ' on' : ''}" data-i="${i}">${c.portrait ? MG.portrait(c.portrait, 22) : MG.icon(c.icon || 'chevron-right', 'mu')}<span class="grow">${esc(c.label)}${c.hint ? `<span class="xs mu"> · ${esc(c.hint)}</span>` : ''}</span>${c.kbd ? `<kbd>${esc(c.kbd)}</kbd>` : ''}</button>`;
    });
    $('#cmd-list').innerHTML = html || '<div class="empty">No matching command.</div>';
    const on = $('#cmd-list .on'); if (on) on.scrollIntoView({ block: 'nearest' });
  }
  function runCmd(i) { const c = cmdItems[i]; closeCmd(); if (c) c.run(); }

  function clickAct(act) { const b = $(`#decide [data-act="${act}"]`); if (b && !b.disabled) b.click(); }
  function toggleLabels() { const on = !app.studio.labels; app.studio.setLabels(on); $('[data-act="labels"]').classList.toggle('on', on); savePref('labels', on); const s = $('#set-labels'); if (s) s.checked = on; }
  function toggleLife(force) { const on = force == null ? !app.studio.life : force; app.studio.setLife(on); $('[data-act="life"]').classList.toggle('on', on); $('[data-act="life"]').innerHTML = MG.icon(on ? 'pause' : 'play'); $('[data-act="life"]').title = on ? 'Pause studio life' : 'Resume studio life'; savePref('life', on); const s = $('#set-life'); if (s) s.checked = on; }
  function savePref(k, v) { try { localStorage.setItem('mg-' + k, JSON.stringify(v)); } catch (e) { /* storage blocked */ } }
  function loadPref(k, d) { try { const v = localStorage.getItem('mg-' + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } }

  function closeMenus(except) { $$('.menu.on').forEach(mn => { if (mn !== except) { mn.classList.remove('on'); const b = mn.parentElement.querySelector('[aria-expanded]'); if (b) b.setAttribute('aria-expanded', 'false'); } }); }
  function toggleMenu(btn, id) {
    const mn = document.getElementById(id);
    if (!mn) return;
    closeMenus(mn);
    const on = !mn.classList.contains('on');
    mn.classList.toggle('on', on);
    btn.setAttribute('aria-expanded', String(on));
  }

  function selectProject(project, version) {
    show('studio');
    if (app.handlers.selectProject && project) app.handlers.selectProject(project, version);
    else if (version && app.data.model) { app.data.model.selected = version; renderWorkspace(); renderCrumb(); }
  }
  app.selectProject = selectProject;

  function pickVersion(id) {
    if (!app.data.model) return;
    app.data.model.selected = id;
    app.data.model.userPicked = true;
    closeMenus();
    show('studio');
    renderWorkspace(); renderCrumb();
  }

  function exportSelected() {
    const sel = selectedVersion();
    if (sel && sel.export) { window.location.href = sel.export; return; }
    toast(sel ? 'Nothing to export for ' + sel.id + ' yet' : 'No model to export yet');
  }

  async function accept() {
    const m = app.data.model, sel = selectedVersion();
    if (!m || !sel) return;
    if (!app.handlers.accept) {   // the demo: mark it here, so Export opens as it does with the engine
      m.versions.forEach(v => { v.accepted = v.id === sel.id; });
      m.accepted = sel.id;
      toast('Accepted ' + sel.id + '. Its files are in Export.');
      renderWorkspace();
      return;
    }
    try { await app.handlers.accept(m.project, sel.number); toast('Accepted ' + sel.id + '. Its files are in Export.'); }
    catch (e) { toast('Could not accept: ' + e.message); }
  }

  async function stopBuild() {
    const m = app.data.model;
    if (!m || !m.running || !app.handlers.stop) { toast('Nothing is being built right now'); return; }
    if (!window.confirm(`Stop the build of ${m.name}? What the team built so far is kept.`)) return;
    try { await app.handlers.stop(m.project); toast('Stopped the build of ' + m.name); }
    catch (e) { toast('Could not stop: ' + e.message); }
  }

  async function retryBuild() {
    const m = app.data.model;
    if (!m || m.running || !app.handlers.retry) return;
    try { await app.handlers.retry(m.project); toast('Running the build of ' + m.name + ' again'); }
    catch (e) { toast('Could not try again: ' + e.message); }
  }

  async function deleteModel() {
    const m = app.data.model;
    if (!m || m.running || !app.handlers.deleteModel) return;
    if (!window.confirm(`Delete ${m.name} and all its versions? This cannot be undone.`)) return;
    try { await app.handlers.deleteModel(m.project); toast('Deleted ' + m.name); }
    catch (e) { toast('Could not delete: ' + e.message); }
  }

  async function requestChange() {
    const m = app.data.model, sel = selectedVersion();
    if (m && sel && app.handlers.revert && !sel.base && sel.state === 'scored' && !m.running) {
      try { await app.handlers.revert(m.project, sel.number); toast('Your change will start from ' + sel.id); }
      catch (e) { toast('Could not start from ' + sel.id + ': ' + e.message); }
    }
    app.compose('Change: ');
  }

  // ---- the one entry point -----------------------------------------------------------
  window.applyState = function (snapshot) {
    MG.state = snapshot || {};
    app.studio.update(MG.state);
    app.panel.refresh();
    renderAsks(); renderRun(); renderActivity(); renderStatus(); renderChatRun();
    autoTab(); renderTabs(); renderBuildSide(); renderDecide(); placeViewer();
    transitions();
    if (app.screen === 'models') renderModels();
  };

  app.loadData = function (d) {
    d = d || {};
    const chatChanged = 'chat' in d;
    if (chatChanged) app.chatLoaded = true;
    Object.assign(app.data, d);
    const key = modelKey(app.data.model), moved = key !== app.chatFor;   // another model: the chat shows its messages
    app.chatFor = key;
    if (chatChanged || moved) renderChat();
    renderWorkspace(); renderCrumb(); renderRun();
    $('#st-budget').textContent = [app.data.spend, app.data.budget].filter(Boolean).join(' · ');
    $('#st-blender').textContent = app.data.blender || '';
    $('#st-version').textContent = app.data.version ? 'v' + app.data.version : '';
    if (app.data.model && app.data.model.project) savePref('last-project', app.data.model.project);
    const shotsKey = (app.data.models || []).map(x => x.project + ':' + x.meta).join('|');
    if (shotsKey !== app.shotsKey) { app.shotsKey = shotsKey; app.shotsAll = null; }   // a new version: the Shots page loads again
    if (app.screen !== 'studio' && app.screen !== 'activity') show(app.screen);
  };

  // ---- wiring -------------------------------------------------------------------------
  function bind() {
    document.addEventListener('click', ev => {
      askNotifyPermission();
      if (!ev.target.closest('.menu-host') && !ev.target.closest('#new-pop') && !ev.target.closest('[data-act="new-size"],[data-act="new-budget"]')) { closeMenus(); $('#new-pop').classList.remove('on'); }
      if (vs.pop && !ev.target.closest('#vpop, [data-vpop]') && !(vs.pop === 'paint' && ev.target.closest('#viewer-mount, #viewer-sel, #viewer-drawer'))) closePop();
      const go = ev.target.closest('[data-go]');
      if (go) {
        closeMenus(); $('#lightbox').classList.remove('on');
        if (go.dataset.project) selectProject(go.dataset.project);
        else show(go.dataset.go);
        return;
      }
      const scr = ev.target.closest('.topnav [data-screen]');
      if (scr) { show(app.screen === scr.dataset.screen ? 'studio' : scr.dataset.screen); return; }
      const b = ev.target.closest('[data-act]');
      if (!b || b.closest('.apanel')) return;
      const a = b.dataset.act;
      if (a === 'theme') setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
      else if (a === 'cmd') openCmd();
      else if (a === 'model-menu') { toggleMenu(b, 'model-menu'); }
      else if (a === 'floor-toggle') showFloor($('#floor').hidden);
      else if (a === 'floor-big') floorBig();
      else if (a === 'film-pic') { const sel = selectedVersion(), p = sel && (sel.pictures || [])[+b.dataset.i]; if (p) showPic(app.pic && app.pic.url === p.url ? null : p); }
      else if (a === 'film-cmp') showCompare(!app.cmp);
      else if (a === 'pic-close') showPic(null);
      else if (a === 'shot-open') openShot(+b.dataset.i);
      else if (a === 'shot-copy' || a === 'shot-attach') shotAct(a, b);
      else if (a === 'shots-filter') { app.shotsFilter = b.dataset.kind; renderShotsTab(); }
      else if (a === 'shots-page-filter') { app.shotsPageFilter = b.dataset.kind; renderShotsPage(); }
      else if (a === 'models-kind') { app.modelsKind = b.dataset.kind; renderModels(); }
      else if (/^ex-/.test(a)) exportAct(a, b);
      else if (a === 'mine-add') { const i = $('#my-change'), t = i && i.value.trim(); if (t) { app.mine.push(t); setHtml($('#rv-body'), ''); renderReview(); const n = $('#my-change'); if (n) n.focus(); } }
      else if (a === 'mine-del') { app.mine.splice(+b.dataset.i, 1); setHtml($('#rv-body'), ''); renderReview(); }
      else if (a === 'mine-send') sendMine();
      else if (a === 'new-target') { app.newModel.target = app.newModel.target === b.dataset.v ? null : b.dataset.v; renderNewOptions(); }
      else if (a === 'new-detail') { app.newModel.detail = b.dataset.v; renderNewOptions(); }
      else if (a === 'collapse-chat') toggleChat(false);
      else if (a === 'open-chat') toggleChat(true);
      else if (a === 'tab') setTab(b.dataset.tab);
      else if (a === 'open-run') {
        const other = b.dataset.project && (!app.data.model || app.data.model.project !== b.dataset.project);
        if (other) { app.tabs[b.dataset.project] = 'build'; selectProject(b.dataset.project); }
        else { show('studio'); setTab('build'); }
      }
      else if (a === 'chat-scope') { app.chatScope = b.dataset.scope; savePref('chat-scope', app.chatScope); renderChatScope(); renderChat(); }
      else if (a === 'send') sendChat();
      else if (a === 'zoom-in') app.studio.zoomBy(1.25);
      else if (a === 'zoom-out') app.studio.zoomBy(.8);
      else if (a === 'fit') app.studio.fit();
      else if (a === 'labels') toggleLabels();
      else if (a === 'life') toggleLife();
      else if (a === 'open-agent') openAgent(b.dataset.agent);
      else if (a === 'answer') document.dispatchEvent(new CustomEvent('studio:answer', { detail: { agent: b.dataset.agent, choice: b.dataset.choice } }));
      else if (a === 'reply-pinned') openAgent(b.dataset.agent);
      else if (a === 'goto-ask') gotoAsk(b.dataset.agent);
      else if (a === 'accept') accept();
      else if (a === 'change') requestChange();
      else if (a === 'stop-build') stopBuild();
      else if (a === 'update-now') installUpdate();
      else if (a === 'update-check') checkUpdate();
      else if (a === 'restart') restartServer();
      else if (a === 'retry-build') retryBuild();
      else if (a === 'delete-model') deleteModel();
      else if (a === 'export') exportSelected();
      else if (a === 'dl-menu') toggleMenu(b, 'dl-menu');
      else if (a === 'ver-menu') toggleMenu(b, 'ver-menu');
      else if (a === 'pick-version') pickVersion(b.dataset.v);
      else if (a === 'delete-version') {
        const m = app.data.model, v = m && m.versions.find(x => x.id === b.dataset.v);
        if (v && app.handlers.deleteVersion && window.confirm(`Delete ${v.id} of ${m.name}? Its model, renders, exports and review are removed for good.`))
          app.handlers.deleteVersion(m.project, v.number).then(() => toast(`Deleted ${v.id}`)).catch(e => toast('Could not delete: ' + e.message));
      }
      else if (a === 'base-version') { const m = app.data.model, v = m && m.versions.find(x => x.id === b.dataset.v); if (v && app.handlers.revert) app.handlers.revert(m.project, v.number).then(() => toast('Your next change starts from ' + v.id)).catch(e => toast('Could not: ' + e.message)); }
      else if (a === 'open-version') { $('#lightbox').classList.remove('on'); selectProject(b.dataset.project, b.dataset.v); }
      else if (a === 'lightbox') lightbox(b.dataset.src);
      else if (a === 'lb-close') $('#lightbox').classList.remove('on');
      else if (viewerAct(a, b)) { /* handled by the 3D view tools */ }
      else if (a === 'attach-image') $('#file-chat').click();
      else if (a === 'unattach') { app.pending.splice(+b.dataset.i, 1); renderAttachChips(); }
      else if (a === 'new-ref') $('#file-new').click();
      else if (a === 'new-unref') { app.newModel.attachments.splice(+b.dataset.i, 1); renderNewOptions(); }
      else if (a === 'new-size') newPopover('size');
      else if (a === 'new-budget') newPopover('budget');
      else if (a === 'size-ok') {
        const s = { unit: $('#size-unit').value };
        ['width', 'depth', 'height'].forEach(k => { const v = parseFloat($('#size-' + k).value); if (v > 0) s[k] = v; });
        app.newModel.size = (s.width || s.depth || s.height) ? s : null; $('#new-pop').classList.remove('on'); renderNewOptions();
      }
      else if (a === 'size-clear') { app.newModel.size = null; $('#new-pop').classList.remove('on'); renderNewOptions(); }
      else if (a === 'budget-ok') { const v = parseFloat($('#budget-in').value); app.newModel.budget = v > 0 ? v : null; $('#new-pop').classList.remove('on'); renderNewOptions(); }
      else if (a === 'budget-clear') { app.newModel.budget = null; $('#new-pop').classList.remove('on'); renderNewOptions(); }
      else if (a === 'start') startModel();
      else if (a === 'example') { $('#prompt').value = b.textContent; $('#prompt').focus(); }
    });
    // Studio events bubble from the map; answers and chats can come from the panel too.
    document.addEventListener('studio:select', ev => { if (!$('#floor').classList.contains('big')) floorBig(true); app.panel.open(ev.detail.agent); });
    // ticks on the next version's changes, the export's file name, the Models filter, settings
    document.addEventListener('change', ev => {
      const t = ev.target;
      if (t.dataset && t.dataset.skip != null) { t.checked ? app.skip.delete(t.dataset.skip) : app.skip.add(t.dataset.skip); setHtml($('#rv-body'), ''); renderReview(); }
      else if (t.id === 'ex-name' && app.data.model) { const o = exState(app.data.model).opts; if (o) { o.name = t.value.trim() || '{model}_{lod}'; o.preset = 'custom'; renderExport(); } }
    });
    $('#models-q').addEventListener('input', ev => { app.modelsQ = ev.target.value; renderModels(); });
    $('#set-notify').addEventListener('change', ev => { saveSettings({ notifications: ev.target.checked }); if (ev.target.checked) askNotifyPermission(); });
    $('#set-export-folder').addEventListener('change', ev => saveSettings({ export_folder: ev.target.value.trim() }));
    document.addEventListener('keydown', ev => { if (ev.key === 'Enter' && ev.target.id === 'my-change') { ev.preventDefault(); $('[data-act="mine-add"]').click(); } });
    document.addEventListener('studio:deselect', () => app.panel.close());
    document.addEventListener('studio:director', ev => {
      const prefill = ev.detail && ev.detail.prefill;
      if (prefill) { toggleChat(true); const ta = $('#composer'); ta.value = prefill; ta.focus(); }
      else toggleChat();
    });
    document.addEventListener('studio:zoom', ev => { $('#zoom-pct').textContent = ev.detail.pct + '%'; });
    document.addEventListener('studio:handoff', ev => {
      const f = app.studio.find(ev.detail.from), t = app.studio.find(ev.detail.to);
      if (!f || !t) return;
      app.feed.push({ at: new Date().toISOString(), cast: f.castId, kind: 'handoff', text: `${MG.displayName(app.studio, f)} → ${MG.displayName(app.studio, t)}: ${ev.detail.label}` });
      app.feed = app.feed.slice(-40);
      renderActivity();
    });
    document.addEventListener('studio:answer', ev => { if (app.handlers.answer) app.handlers.answer(ev.detail); });
    document.addEventListener('studio:chat', ev => { if (ev.detail.agent !== 'director' && app.handlers.chat) app.handlers.chat(ev.detail); });

    const ta = $('#composer');
    ta.addEventListener('keydown', ev => { if (ev.key === 'Enter' && !ev.shiftKey) { ev.preventDefault(); sendChat(); } });
    ta.addEventListener('paste', ev => { const files = [...(ev.clipboardData || {}).files || []].filter(f => /^image\//.test(f.type)); if (files.length) { ev.preventDefault(); attachTo(app.pending, files, renderAttachChips); } });
    $('#file-chat').addEventListener('change', ev => { attachTo(app.pending, ev.target.files, renderAttachChips); ev.target.value = ''; });
    $('#file-new').addEventListener('change', ev => { attachTo(app.newModel.attachments, ev.target.files, renderNewOptions); ev.target.value = ''; });
    $('#cmd-input').addEventListener('input', () => { cmdSel = 0; filterCmd(); });
    $('#cmd-input').addEventListener('keydown', ev => {
      if (ev.key === 'ArrowDown') { cmdSel = Math.min(cmdItems.length - 1, cmdSel + 1); filterCmd(); ev.preventDefault(); }
      else if (ev.key === 'ArrowUp') { cmdSel = Math.max(0, cmdSel - 1); filterCmd(); ev.preventDefault(); }
      else if (ev.key === 'Enter') { runCmd(cmdSel); ev.preventDefault(); }
    });
    $('#cmd-list').addEventListener('click', ev => { const i = ev.target.closest('.cmd-i'); if (i) runCmd(+i.dataset.i); });
    $('#cmdk').addEventListener('click', ev => { if (ev.target.id === 'cmdk') closeCmd(); });
    $('#lightbox').addEventListener('click', ev => { if (ev.target.id === 'lightbox') $('#lightbox').classList.remove('on'); });
    $('#f-agent').addEventListener('change', renderActivityScreen);
    $$('input[name="theme"]').forEach(r => r.addEventListener('change', () => setTheme(r.value)));
    $('#set-labels').addEventListener('change', ev => { if (ev.target.checked !== app.studio.labels) toggleLabels(); });
    $('#set-life').addEventListener('change', ev => toggleLife(ev.target.checked));
    $('#set-daily').addEventListener('change', ev => saveSettings({ daily_usd: ev.target.value }));
    $('#set-model').addEventListener('change', ev => saveSettings({ per_model_usd: ev.target.value }));
    $('#set-blender-path').addEventListener('change', ev => saveSettings({ blender_path: ev.target.value }));
    $('#set-updates').addEventListener('change', ev => saveSettings({ auto_update: ev.target.checked }).then(() => { if (app.update) { app.update.enabled = ev.target.checked; renderUpdate(); } }));
    $('#prompt').addEventListener('keydown', ev => { if (ev.key === 'Enter' && ev.ctrlKey) startModel(); });

    document.addEventListener('keydown', ev => {
      const typing = ev.target.matches('input, textarea, select, [contenteditable]');
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'k') { ev.preventDefault(); $('#cmdk').classList.contains('on') ? closeCmd() : openCmd(); return; }
      if ((ev.ctrlKey || ev.metaKey) && ev.key === '\\') { ev.preventDefault(); toggleChat(); return; }
      if (ev.altKey && !ev.ctrlKey && !ev.metaKey && /^[1-5]$/.test(ev.key) && app.data.model) { ev.preventDefault(); show('studio'); setTab(TABS[+ev.key - 1]); return; }
      if (ev.key === 'Escape') {
        if ($('#lightbox').classList.contains('on')) $('#lightbox').classList.remove('on');
        else if ($('#cmdk').classList.contains('on')) closeCmd();
        else if ($('.menu.on') || $('#new-pop.on')) { closeMenus(); $('#new-pop').classList.remove('on'); }
        else if (vs.pop) closePop();
        else if (vs.measure && app.viewer) toggleMeasure(false);
        else if (app.pic || app.cmp) showPic(null);
        else if (vs.big) setBig(false);
        else if (app.panel.isOpen()) app.studio.select(null);
        else if ($('#floor').classList.contains('big')) floorBig(false);
        else if (app.chatOpen && !typing) toggleChat(false);
        else if (typing) ev.target.blur();
        return;
      }
      if (typing || ev.ctrlKey || ev.metaKey || ev.altKey || app.screen !== 'studio') return;
      const k = ev.key.toLowerCase();
      const floorOn = !$('#floor').hidden && app.tab === 'build';
      if (k === 'f' && floorOn) app.studio.fit();
      else if (k === 'l' && floorOn) toggleLabels();
      else if (k === 'a') clickAct('accept');
      else if (k === 'c') clickAct('change');
      else if (k === 'n') show('new');
      else if (k === 'v') setBig(!vs.big);
      else if (/^[1-6]$/.test(k) && has3d()) app.viewer.setView(['front', 'back', 'left', 'right', 'top', 'iso'][+k - 1], true);
    });
    document.addEventListener('fullscreenchange', () => { if (!isFull()) vs.drawer = vs.drawer && vs.big; renderViewerUi(); });
  }

  function startModel() {
    const p = $('#prompt'), text = p.value.trim();
    if (!text) { $('#prompt-err').textContent = 'Describe the object first.'; p.focus(); return; }
    $('#prompt-err').textContent = '';
    const n = app.newModel;
    const options = {};
    if (n.size) options.size = n.size;
    if (n.budget != null) options.budget_usd = n.budget;
    if (n.target) options.target = n.target;
    if (n.detail) options.detail = n.detail;
    const attachments = n.attachments.slice();
    p.value = '';
    app.newModel = { attachments: [], size: null, budget: null, target: null, detail: 'game' };
    renderNewOptions();
    show('studio');
    toggleChat(true);
    app.say({ from: 'you', text, attachments: attachments.map(a => a.url), pending: true });
    if (app.handlers.chatDirector) app.handlers.chatDirector(text, { attachments: attachments.map(a => a.id), options });
  }

  function initFilters() {
    $('#f-agent').innerHTML = '<option value="">All agents</option>' + Object.values(MG.cast).map(c => `<option value="${c.id}">${c.name} · ${c.role}</option>`).join('');
  }

  document.addEventListener('DOMContentLoaded', () => {
    initTheme();
    const floor = $('#floor');
    app.studio = new MG.Studio($('#map'), { life: loadPref('life', !matchMedia('(prefers-reduced-motion: reduce)').matches), onHover: w => app.panel.hover(w) });
    app.panel = new MG.Panel(floor, app.studio);
    app.chatScope = loadPref('chat-scope', 'model') === 'all' ? 'all' : 'model';
    app.tabs = loadPref('tabs', {}) || {};
    new ResizeObserver(relayout).observe(floor);
    bind(); initFilters();
    showFloor(loadPref('floor', false));
    if (!loadPref('labels', true)) toggleLabels();
    toggleLife(app.studio.life);
    $('#set-labels').checked = app.studio.labels;
    show('studio');
    renderWorkspace(); renderRun(); renderActivity(); renderStatus(); renderChat();
    setInterval(() => { renderAsks(); renderStatus(); }, 5000);
    document.dispatchEvent(new CustomEvent('mg:ready'));
  });
})();
