// Behaviour of the prototype. Nothing here talks to a real assistant.
const copy = (v) => JSON.parse(JSON.stringify(v));
let timers = [];
const later = (fn, ms, tag) => { const t = { tag, id: setTimeout(() => { timers = timers.filter((x) => x !== t); fn(); }, ms) }; timers.push(t); };
const cancel = (tag) => { timers.filter((t) => !tag || t.tag === tag).forEach((t) => clearTimeout(t.id)); timers = timers.filter((t) => tag && t.tag !== tag); };
const VIEW = { talk: talkHTML, live: liveHTML, activity: activityHTML, library: libraryHTML, extensions: extensionsHTML, settings: settingsHTML };

/* ---------- drawing ---------- */
function put(el, html) {
  // Keeps the keyboard focus on the same control across a redraw.
  const had = el.contains(document.activeElement) ? document.activeElement : null;
  const key = had && (had.id ? `#${had.id}` : had.dataset.a ? `[data-a="${had.dataset.a}"]` : had.dataset.set ? `[data-set="${had.dataset.set}"]` : '');
  const at = had && 'selectionStart' in had ? had.selectionStart : null;
  el.innerHTML = html;
  if (!key) return;
  const to = $(key, el);
  if (to) { to.focus({ preventScroll: true }); if (at !== null) try { to.setSelectionRange(at, at); } catch { /* not a text field */ } }
}
function drawMain(top) {
  const page = $('#main .page'), y = page ? page.scrollTop : 0;
  put($('#main'), VIEW[S.place]());
  const now = $('#main .page');
  if (now && !top) now.scrollTop = y;
  if (S.place === 'talk') { if (top) toEnd(); grow(); }
  setOrbs(S.status, $('#main'));
}
function toEnd() { const s = $('#scroll'); if (s) s.scrollTop = s.scrollHeight; }
function grow() { const d = $('#draft'); if (d) { d.style.height = 'auto'; d.style.height = `${d.scrollHeight}px`; } }
function drawNav() { put($('#nav'), navHTML()); setOrbs(S.offline && !S.local ? 'offline' : S.status, $('#nav')); }
function drawDesk() {
  put($('#sysbar'), sysbarHTML()); put($('#dock'), dockHTML());
  $('#menu')?.remove();
  if (S.menu) { $('#stage').insertAdjacentHTML('beforeend', menuHTML()); $('#menu button').focus(); }
}
function drawSheet() { put($('#sheet'), sheetHTML()); }
function draw() {
  const root = document.documentElement;
  root.lang = ['en', 'ru', 'uz'][S.lang];
  root.dataset.os = S.os;
  root.dataset.mode = S.theme === 'auto' ? (dark.matches ? 'dark' : 'light') : S.theme;
  const win = $('#win');
  document.body.classList.toggle('sized', S.width !== 'full');
  win.style.setProperty('--w', S.width === 'full' ? '1180px' : `${S.width}px`);
  win.style.setProperty('--zoom', S.zoom);
  win.classList.toggle('away', S.away); win.classList.toggle('maxed', S.maxed);
  put($('#bench'), benchHTML()); put($('#chrome'), chromeHTML());
  drawDesk(); drawSheet(); drawNav(); drawMain(); drawMini(); drawMarks();
}
function status(s) {
  if (S.status === s) return;
  S.status = s; drawNav();
  if (S.voice && S.place === 'talk') drawMain(); else setOrbs(s, $('#main'));
  if (S.away) drawMini();
}
function rest() { status(S.cc?.stage === 'run' ? 'working' : S.cc?.stage === 'ask' || S.items.some((m) => m.ask && !m.answer) ? 'needs' : 'idle'); }
function toast(html, action) {
  const el = document.createElement('div');
  el.className = 'toast'; el.innerHTML = `<span>${html}</span>`;
  if (action) { const b = document.createElement('button'); b.innerHTML = T('undo'); b.onclick = () => { el.remove(); action(); }; el.append(b); }
  $('#toasts').replaceChildren(el);
  setTimeout(() => el.remove(), 7000);
}
function go(place) { S.place = place; drawNav(); drawMain(true); }
function show(away) { S.away = away; $('#win').classList.toggle('away', away); $('#win').inert = away; drawMini(); drawMarks(); }
function addDone(title, more, undo) {
  S.done.unshift({ id: Date.now() + Math.random(), time: clock(), title, more, undo });
}

/* ---------- conversation ---------- */
function reply(kind, extra = {}) {
  status('thinking');
  if (S.offline && !S.local) { status('idle'); return; }
  S.streaming = -1; drawMain(true);
  later(() => {
    const m = { ...copy(REPLY[kind]), ...extra, shown: 0 };
    S.items.push(m); S.streaming = S.items.length - 1; status('speaking');
    const count = m.text[S.lang].split(' ').length;
    const step = () => {
      m.shown += 1;
      if (m.shown > count) { delete m.shown; S.streaming = null; drawMain(true); rest(); drawNav(); if (m.ask) $('#live').textContent = ASK[m.ask].title[S.lang]; return; }
      const p = $('#scroll .talk')?.lastElementChild;
      if (p?.classList.contains('it') && $('p', p)) $('p', p).textContent = m.text[S.lang].split(' ').slice(0, m.shown).join(' ');
      else drawMain(true);
      toEnd(); later(step, 45, 'talk');
    };
    step();
  }, 800, 'talk');
}
function say(text) {
  const words = text.trim(), files = S.files;
  if ((!words && !files.length) || S.streaming !== null) return;
  S.items.push({ me: 1, text: words, files }); S.files = []; S.draft = '';
  const kind = Object.keys(WORDS).find((k) => WORDS[k].test(words));
  drawMain(true);
  if (kind === 'sheet') return openControl();
  if (ASKS_WHERE.test(words)) return guide();
  reply(kind || (files.length ? 'file' : 'other'));
}
function stopTalk() {
  cancel('talk');
  if (S.streaming > -1 && S.items[S.streaming]) {
    const m = S.items[S.streaming], cut = m.text[S.lang].split(' ').slice(0, m.shown).join(' ');
    S.items[S.streaming] = { text: cut, cut: 1 };
  }
  S.streaming = null; rest(); drawMain(true);
}
function answer(i, yes) {
  const m = S.items[i], a = ASK[m.ask];
  m.answer = yes ? 'yes' : 'no';
  if (yes) addDone(TEXT[a.yesDone], a.to ? ['You approved it here.', 'Вы одобрили здесь.', 'Siz shu yerda tasdiqladingiz.'] : a.files.join(', '), !!a.danger);
  if (S.mini.ask) { S.mini.ask = 0; S.mini.out = TEXT[yes ? a.yesDone : a.noDone]; }
  rest(); drawNav(); drawMain(); drawMini();
  $(S.away ? '#mtext' : '#draft')?.focus();
}

/* ---------- voice ---------- */
function startVoice() {
  if (S.streaming !== null) stopTalk();
  cancel('voice'); S.mini = { open: true, text: '' }; S.voice = { stage: 'hear', said: '' };
  if (!S.away) S.place = 'talk';
  const redraw = () => { drawNav(); if (S.away) drawMini(); else drawMain(); };
  const heardSoFar = (list, n) => { S.voice.said = list.slice(0, n).join(' '); const el = $(S.away ? '#mini #vsaid' : '#main #vsaid'); if (el) el.textContent = S.voice.said; };
  if (S.micMuted) { S.status = 'idle'; redraw(); return; }
  S.status = 'listening'; redraw();
  const act = S.away && S.live, ask = act ? SAY_DO : SAY.me, words = ask[S.lang].split(' ');
  words.forEach((_, i) => later(() => heardSoFar(words, i + 1), 1300 + i * 300, 'voice'));
  const heard = 1300 + words.length * 300 + 600;
  if (act) { later(() => { S.voice = null; S.items.push({ me: 1, text: ask }); openControl(); }, heard, 'voice'); return; }
  later(() => { S.items.push({ me: 1, text: ask }); status('thinking'); }, heard, 'voice');
  later(() => {
    S.items.push({ text: SAY.j });
    if (S.away && S.set.reply !== 'speak' && S.set.reply !== 'talk') { S.voice = null; S.mini.out = SAY.j; rest(); drawMini(); return; }
    S.voice.stage = 'speak'; S.voice.said = ''; status('speaking');
    const out = SAY.j[S.lang].split(' ');
    out.forEach((_, i) => later(() => heardSoFar(out, i + 1), i * 260, 'voice'));
    later(() => { S.voice.stage = 'done'; if (S.away) { S.voice = null; S.mini.out = SAY.j; } status('idle'); redraw(); }, out.length * 260 + 900, 'voice');
  }, heard + 1000, 'voice');
}
function endVoice() { cancel('voice'); S.voice = null; rest(); drawNav(); drawMain(true); drawMini(); $(S.away ? '#mtext' : '#draft')?.focus(); }

/* ---------- stop everything ---------- */
function stopAll() {
  const had = S.tasks;
  cancel(); S.voice = null;
  if (S.streaming !== null) stopTalk();
  S.items.forEach((m) => { if (m.ask && !m.answer) m.answer = 'no'; });
  S.tasks = []; S.menu = null; S.live = false; S.pop = false; S.mini = { open: true, text: '' };
  if (S.cc && !['done', 'stopped'].includes(S.cc.stage)) S.cc = { ...S.cc, stage: 'stopped' };
  had.forEach((t) => addDone(t.title, TEXT.stopped));
  S.status = 'idle'; draw(); toast(T('stoppedAll')); $('#live').textContent = TEXT.stoppedAll[S.lang];
}
