// Runs the page's own chat.js in Node with a small stand-in for the browser, and checks the chat:
// a question card's answer goes to the right model and question, each conversation shows only
// its own model's messages, a draft's brief card offers Start building, and a build elsewhere
// never swaps the conversation while you type. Run by tests/test_web.py; prints JSON.
const vm = require('vm');
const fs = require('fs');
const path = require('path');

function fakeEl(name) {
  const classes = new Set();
  return {
    name, innerHTML: '', value: '', hidden: true, scrollTop: 0, scrollHeight: 1000, clientHeight: 400, dataset: {},
    classList: { add: (...c) => c.forEach(x => classes.add(x)), remove: (...c) => c.forEach(x => classes.delete(x)),
                 toggle: (c, on) => ((on === undefined ? !classes.has(c) : on) ? classes.add(c) : classes.delete(c)), contains: c => classes.has(c) },
    setAttribute() {}, addEventListener() {}, focus() {}, setSelectionRange() {}, querySelectorAll: () => [],
  };
}
const parts = {};
const root = fakeEl('chat');
root.querySelector = sel => (parts[sel] = parts[sel] || fakeEl(sel));
const part = name => root.querySelector('[data-r="' + name + '"]');
const document = { getElementById: id => (id === 'chat' ? root : null), addEventListener() {} };

const posts = [];
const fetch = async (url, opt) => {
  const body = opt && opt.body ? JSON.parse(opt.body) : null;
  if (body) posts.push({ url, body });
  let data = { ok: true };
  if (url.startsWith('/api/messages')) {
    const project = new URL(url, 'http://x').searchParams.get('project');
    data = { messages: (store[project] || []) };
  }
  return { ok: true, json: async () => data };
};
const store = {
  sofa: [
    { id: 1, project: 'sofa', role: 'user', text: 'Make the buttons darker', created: '2026-11-07T11:00:00', meta: {} },
    { id: 2, project: 'sofa', role: 'director', text: 'One question first.', created: '2026-11-07T11:00:05',
      meta: { cards: [{ type: 'question', qid: 'q-7', options: ['Keep 5.5 m', '7 m', '8.5 m, long reach'], answered: null }] } },
  ],
  exc: [{ id: 3, project: 'exc', role: 'director', text: 'Excavator talk', created: '2026-11-07T11:05:00', meta: {} }],
  'draft:d1': [
    { id: 4, project: 'draft:d1', role: 'user', text: 'a low walnut coffee table', created: '2026-11-07T12:00:00', meta: {} },
    { id: 5, project: 'draft:d1', role: 'director', text: 'Here is the brief. Start when it looks right.', created: '2026-11-07T12:00:09',
      meta: { cards: [{ type: 'brief', draft: 'd1', title: 'Walnut coffee table', request: 'a low walnut coffee table', kind: 'table', size: '120 × 60 cm', detail: 'game' }] } },
  ],
};

const toasts = [];
const ctx = { document, console, setTimeout, clearTimeout, setInterval, clearInterval, fetch, URLSearchParams, Promise,
              localStorage: { getItem: () => null, setItem() {} } };
ctx.window = ctx;
ctx.MG = {
  esc: s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])),
  md: s => '<p>' + ctx.MG.esc(s) + '</p>', icon: () => '',
  cast: { hange: { name: 'Hange', role: 'director' }, annie: { name: 'Annie', role: 'critic' }, eren: { name: 'Eren', role: 'builder' } },
  roleCast: { director: 'hange', critic: 'annie', builder: 'eren' },
};
const picked = [];
const app = {
  data: { model: { project: 'sofa', name: 'Victorian sofa', versions: [{ id: 'v3', number: 3, score: 6.9, state: 'scored', accepted: true }], selected: 'v3' },
          models: [{ project: 'sofa', name: 'Victorian sofa' }, { project: 'exc', name: 'Excavator' }] },
  toast: (t, a) => toasts.push(t), selectProject: (p, v) => picked.push([p, v]),
};
app.selectedVersion = () => app.data.model.versions[0];
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'map', 'js', 'chat.js'), 'utf8'), ctx);
const chat = ctx.MGChat, T = chat._t;
const tick = () => new Promise(r => setTimeout(r, 20));

(async () => {
  const out = {};
  chat.init(app);
  chat.onData({ model: app.data.model, threads: [{ project: 'sofa', title: 'Victorian sofa' }, { project: 'exc', title: 'Excavator' }],
                asks: [{ qid: 'q-7', project: 'sofa', agent: 'director', text: 'How far should the arm reach?', options: ['Keep 5.5 m', '7 m'] }] });
  await tick();
  out.thread = T.S.thread;
  out.opensItself = chat.isOpen();
  let html = part('msgs').innerHTML;
  out.ownMessages = html.includes('Make the buttons darker') && !html.includes('Excavator talk');
  out.questionButtons = (html.match(/data-act="choice"/g) || []).length;
  out.oneCard = !html.includes('How far should the arm reach?');   // the ask with a card in the thread is not shown twice

  // a message for another model stays out of this conversation
  chat.onMessage({ id: 9, project: 'exc', role: 'director', text: 'Arm is longer now', created: '2026-11-07T12:00:00', meta: {} });
  out.otherModelHidden = !part('msgs').innerHTML.includes('Arm is longer now') && T.S.unread.exc === true;
  chat.onMessage({ id: 10, project: 'sofa', role: 'director', text: 'Buttons noted', created: '2026-11-07T12:01:00', meta: {} });
  out.ownMessageShown = part('msgs').innerHTML.includes('Buttons noted');
  out.closedToast = toasts.some(t => t.startsWith('Hange: Buttons noted'));

  // answering a question card names the model and the question
  T.act('choice', { qid: 'q-7', choice: '7 m', p: 'sofa' });
  await tick();
  const ans = posts.find(p => p.url === '/api/answer');
  out.answer = ans ? ans.body : null;
  out.answeredShown = /class="cp-choices done"/.test(part('msgs').innerHTML) && /data-choice="7 m" class="pick"/.test(part('msgs').innerHTML);

  // no thread swap while typing: a build on another model only offers the switch
  part('cin').value = 'make the legs';
  chat.setModel('exc');
  out.keptWhileTyping = T.S.thread === 'sofa' && T.S.pendingSwitch === 'exc' && part('switch').hidden === false;
  part('cin').value = '';
  chat.setModel('exc');
  await tick();
  out.swappedWhenEmpty = T.S.thread === 'exc' && part('msgs').innerHTML.includes('Excavator talk') && !part('msgs').innerHTML.includes('Make the buttons darker');

  // a draft conversation: the brief card offers Start building, which starts the draft
  T.S.drafts.push({ id: 'd1', title: 'Walnut coffee table', options: {} });
  T.setThread('draft:d1', true);
  await tick();
  html = part('msgs').innerHTML;
  out.briefStart = /data-act="start" data-draft="d1"[^>]*>Start building</.test(html) && html.includes('Walnut coffee table');
  out.draftContext = part('ctx').innerHTML.includes('New model');
  T.act('start', { draft: 'd1' });
  await tick();
  out.startPosted = posts.some(p => p.url === '/api/drafts/d1/start');

  // sending in a model thread posts the project and the part
  T.setThread('sofa', true);
  await tick();
  chat.askAbout({ name: 'Seat cushion', version: 3 });
  part('cin').value = 'make it softer';
  T.send();
  await tick();
  const sent = posts.filter(p => p.url === '/api/chat').pop();
  out.chatBody = sent ? { project: sent.body.project, part: sent.body.part, text: sent.body.text } : null;

  console.log(JSON.stringify(out));
})().catch(e => { console.error(e && e.stack || e); process.exit(1); });
