// Runs the page's app.js in Node with a small stand-in for the browser: only the elements
// index.html has exist (the old chat, tabs and status bar are gone), the chat panel and the 3D
// viewer are missing. The shell must start, take page data and a studio snapshot, switch modes,
// open the drawers and Ctrl K, and show a toast, all without throwing. Run by
// tests/test_page_files.py; prints JSON.
const vm = require('vm');
const fs = require('fs');
const path = require('path');

const MAP = path.join(__dirname, '..', 'map');
const html = fs.readFileSync(path.join(MAP, 'index.html'), 'utf8');
const ids = new Set([...html.matchAll(/\sid="([^"]+)"/g)].map(m => m[1]));

function fakeEl(id) {
  const classes = new Set();
  const el = {
    id, innerHTML: '', textContent: '', value: '', hidden: false, title: '', className: '', dataset: {}, style: { setProperty(k, v) { this[k] = v; } }, listeners: {},
    children: [], parentElement: null, isConnected: true, offsetWidth: 200, clientWidth: 800, clientHeight: 600,
    classList: { add: (...c) => c.forEach(x => classes.add(x)), remove: (...c) => c.forEach(x => classes.delete(x)),
                 toggle: (c, on) => { const v = on === undefined ? !classes.has(c) : !!on; v ? classes.add(c) : classes.delete(c); return v; },
                 contains: c => classes.has(c) },
    setAttribute() {}, getAttribute: () => null, removeAttribute() {}, addEventListener(k, f) { (el.listeners[k] = el.listeners[k] || []).push(f); }, removeEventListener() {},
    focus() {}, blur() {}, scrollIntoView() {}, remove() {},
    appendChild(c) { el.children.push(c); c.parentElement = el; return c; },
    querySelector: () => null, querySelectorAll: () => [], closest: () => null, contains: () => false,
    getBoundingClientRect: () => ({ left: 0, top: 0, right: 800, bottom: 600, width: 800, height: 600 }),
  };
  return el;
}
const els = {};
const byId = id => (ids.has(id) ? (els[id] = els[id] || fakeEl(id)) : null);
const listeners = {};
const document = {
  documentElement: fakeEl('html'), body: fakeEl('body'), activeElement: null, fullscreenElement: null,
  getElementById: byId,
  querySelector: s => (/^#[\w-]+$/.test(s) ? byId(s.slice(1)) : null),
  querySelectorAll: () => [],
  createElement: () => { const e = fakeEl(null); const b = fakeEl(null); e.querySelector = () => b; return e; },
  addEventListener: (k, f) => { (listeners[k] = listeners[k] || []).push(f); },
  dispatchEvent: () => true,
};
const storage = {};
const errors = [];
const winListeners = {};
const listenersOf = () => winListeners;
const ctx = {
  document, console: { log() {}, warn() {}, error: (...a) => errors.push(a.join(' ')) }, setTimeout, clearTimeout,
  setInterval: () => 0, clearInterval() {}, Promise, URLSearchParams, JSON, Math, Date,
  requestAnimationFrame: f => setTimeout(f, 0), matchMedia: () => ({ matches: false, addEventListener() {} }),
  localStorage: { getItem: k => (k in storage ? storage[k] : null), setItem: (k, v) => { storage[k] = String(v); }, removeItem: k => { delete storage[k]; } },
  CustomEvent: function (type, o) { this.type = type; this.detail = o && o.detail; },
  Notification: { permission: 'denied', requestPermission: async () => 'denied' }, fetch: async () => ({ ok: true, json: async () => ({}) }),
  addEventListener: (k, f) => { (winListeners[k] = winListeners[k] || []).push(f); },
  navigator: { clipboard: {} }, location: { search: '', protocol: 'http:', host: 'x' },
};
ctx.window = ctx;
vm.createContext(ctx);
const run = f => vm.runInContext(fs.readFileSync(path.join(MAP, 'js', f), 'utf8'), ctx, { filename: f });
run('cast.js');
run('panel.js');
// the studio floor and the agent panel draw SVG: stand-ins here
vm.runInContext(`MG.Studio = function () { this.life = false; this.update = () => {}; this.find = () => null; this.select = () => {}; this.agents = () => []; this.relayout = () => {}; this.fit = () => {}; this.setLabels = () => {}; this.setLife = () => {}; this.zoom = () => {}; this.setInsets = () => {}; };
  MG.Panel = function () { this.isOpen = () => false; this.refresh = () => {}; this.hover = () => {}; this.open = () => {}; this.close = () => {}; };`, ctx);
run('app.js');

const out = { ok: false };
(async () => {
  try {
    (listeners.DOMContentLoaded || []).forEach(f => f());
    const app = ctx.MG.app;
    out.started = !!app;
    out.noChat = !ctx.MGChat;
    app.source = 'Live';
    const model = {
      project: 'sofa', name: 'Sofa', status: 'done', running: false, selected: 'v2', queue: [],
      versions: [
        { id: 'v2', number: 2, state: 'scored', score: 6.4, pictures: [{ name: 'turntable_00', url: '/a.png', kind: 'render' }, { name: 'turntable_01', url: '/a1.png', kind: 'render' }, { name: 'closeup_legs', url: '/a2.png', kind: 'close' }], thumb: '/a.png',
          plain: { score: 6.4, pass: 7, passed: false, rules: [{ key: 'score', text: 'Score 7 or more', ok: false }], trend: [{ version: 1, score: 5 }, { version: 2, score: 6.4 }],
                   sentence: 'Close.', fixable: [{ i: 0, target: 'arms', short: 'Arms', text: 'Too thin', asked: 1 }], limits: [{ short: 'Tufting' }],
                   next: { version: 3, items: [{ i: 0, target: 'arms', short: 'Arms', text: 'Thicker' }] }, details: { scores: [{ name: 'Shape', value: 6 }], checks: [{ name: 'Closed', ok: true }] } } },
        { id: 'v1', number: 1, state: 'scored', score: 5, pictures: [{ name: 'turntable_00', url: '/b.png', kind: 'render' }] },
      ],
    };
    app.loadData({ model, models: [{ project: 'sofa', name: 'Sofa', meta: 'v2 · 6.4' }], parts: [], settings: { open_last: true },
                   asks: [{ qid: 'q1', project: 'sofa', agent: 'director', text: 'Longer?', options: ['Yes', 'No'] }],
                   health: { blender: { ok: true, text: 'Ready' }, claudein: { ok: null, text: 'ClaudeIn not checked yet' } }, threads: [] });
    ctx.applyState({ agents: [], runs: [{ id: 'r', busy: true, project: 'sofa', model: 'Sofa', steps: [{ label: 'Build', state: 'active' }, { label: 'Review', state: 'todo' }] }] });
    for (const mode of ['build', 'export', 'review']) app.setMode(mode);
    out.mode = app.mode;
    out.reviewDrawn = /will ask for/.test(byId('rv-body').innerHTML) && /Build v3 with 1 fix/.test(byId('decide').innerHTML);
    out.inboxDot = byId('inboxDot').textContent;
    out.healthGrey = /\bgy\b/.test(byId('hdot').className);
    app.openInbox();
    app.show && app.show('library');
    app.selectProject('sofa', 'v1');
    out.toast = !!app.toast('Hello', 'Undo', () => {});
    out.pick = app.pickVersion('v1');
    out.compare = app.compare('v1', 'v2') !== undefined;
    // the shot popup: a rail picture opens over the model, the arrow steps on, a click outside closes it
    app.show('studio'); app.selectProject('sofa', 'v2');
    const click = (act, extra) => {
      const t = Object.assign(fakeEl(extra && extra.id || null), { dataset: { act, ...(extra && extra.data) } });
      // the popup's own buttons sit inside its card
      t.closest = sel => ((act && sel === '[data-act]') || (act && act.startsWith('sp-') && sel === '.sp-card') ? t : null);
      (listeners.click || []).forEach(f => f({ target: t, preventDefault() {} }));
    };
    const pop = byId('shotpop');
    click('rail-pic', { data: { i: '1' } });
    out.popOpen = pop.classList.contains('on') && /2 of 3/.test(pop.innerHTML) && /turntable_01/.test(pop.innerHTML);
    click('sp-next');
    out.popNext = /3 of 3/.test(pop.innerHTML) && /closeup_legs/.test(pop.innerHTML);
    click(null, { id: 'shotpop' });
    out.popClosed = !pop.classList.contains('on') && pop.innerHTML === '';
    // a panel handle: a drag widens the right panel, stops at its limit, and the width is kept
    const studio = byId('v-studio');
    studio.clientWidth = 1600;
    const handle = Object.assign(fakeEl(null), { dataset: { rz: 'side' } });
    const fire = (k, x) => (studio.listeners[k] || []).forEach(f => f({ target: { closest: s => (s === '.rz' ? handle : null) }, clientX: x, button: 0, pointerId: 1, preventDefault() {}, stopPropagation() {} }));
    const tick = () => new Promise(r => setTimeout(r, 5));
    out.sideSmall = studio.style['--side-w'];   // an 800px studio leaves the panel only its least width
    (listenersOf(ctx).resize || []).forEach(f => f()); await tick();
    out.sideBack = studio.style['--side-w'];    // a 1600px studio gives back the default 420
    fire('pointerdown', 1000); fire('pointermove', 900); await tick();
    out.sideW = studio.style['--side-w'];
    fire('pointermove', -2000); await tick(); fire('pointerup', -2000);
    out.sideMax = studio.style['--side-w'];
    out.sideKept = JSON.parse(storage['mg-widths'] || '{}').side;
    await new Promise(r => setTimeout(r, 20));
    out.errors = errors;
    out.ok = true;
  } catch (e) {
    out.error = String(e && e.stack || e);
  }
  process.stdout.write(JSON.stringify(out));
})();
