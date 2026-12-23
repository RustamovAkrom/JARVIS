// Behaviour of the prototype. Nothing here talks to a real assistant.
const copy = (v) => JSON.parse(JSON.stringify(v));
let timers = [];
const later = (fn, ms, tag) => { const t = { tag, id: setTimeout(() => { timers = timers.filter((x) => x !== t); fn(); }, ms) }; timers.push(t); };
const cancel = (tag) => { timers.filter((t) => !tag || t.tag === tag).forEach((t) => clearTimeout(t.id)); timers = timers.filter((t) => tag && t.tag !== tag); };
const VIEW = { talk: talkHTML, activity: activityHTML, library: libraryHTML, extensions: extensionsHTML, settings: settingsHTML };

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
  setLines(S.status, $('#main'));
}
function toEnd() { const s = $('#scroll'); if (s) s.scrollTop = s.scrollHeight; }
function grow() { const d = $('#draft'); if (d) { d.style.height = 'auto'; d.style.height = `${d.scrollHeight}px`; } }
function drawNav() { put($('#nav'), navHTML()); setLines(S.offline && !S.local ? 'offline' : S.status, $('#nav')); }
function drawDesk() {
  put($('#sysbar'), sysbarHTML()); put($('#dock'), dockHTML());
  $('#menu')?.remove();
  if (S.menu) { $('#stage').insertAdjacentHTML('beforeend', menuHTML()); $('#menu button').focus(); }
}
function drawSheet() { put($('#sheet'), sheetHTML()); }
function drawControl() { put($('#control'), controlHTML()); setLines(S.cc?.stage === 'run' ? 'working' : 'idle', $('#control')); drawMarks(); }
function drawQuick() { put($('#quick'), quickHTML()); setLines(S.quick?.busy ? 'thinking' : 'idle', $('#quick')); }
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
  drawDesk(); drawSheet(); drawNav(); drawMain(); drawControl(); drawQuick();
}
function status(s) {
  if (S.status === s) return;
  S.status = s; drawNav();
  if (S.voice && S.place === 'talk') drawMain(); else setLines(s, $('#main'));
}
function rest() { status(S.cc?.stage === 'run' ? 'working' : S.items.some((m) => m.ask && !m.answer) ? 'needs' : 'idle'); }
function toast(html, action) {
  const el = document.createElement('div');
  el.className = 'toast'; el.innerHTML = `<span>${html}</span>`;
  if (action) { const b = document.createElement('button'); b.innerHTML = T('undo'); b.onclick = () => { el.remove(); action(); }; el.append(b); }
  $('#toasts').replaceChildren(el);
  setTimeout(() => el.remove(), 7000);
}
function go(place) { S.place = place; drawNav(); drawMain(true); }
function show(away) { S.away = away; $('#win').classList.toggle('away', away); $('#win').inert = away; }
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
  rest(); drawNav(); drawMain();
  $('#draft')?.focus();
}

/* ---------- voice ---------- */
function startVoice() {
  if (S.streaming !== null) stopTalk();
  show(false); S.place = 'talk'; S.voice = { stage: 'hear', said: '' };
  if (S.micMuted) { status('idle'); drawNav(); drawMain(); return; }
  status('listening'); drawNav(); drawMain();
  const words = SAY.me[S.lang].split(' ');
  words.forEach((_, i) => later(() => { S.voice.said = words.slice(0, i + 1).join(' '); $('#vsaid').textContent = S.voice.said; }, 1500 + i * 330, 'voice'));
  const heard = 1500 + words.length * 330 + 700;
  later(() => { S.items.push({ me: 1, text: SAY.me }); status('thinking'); }, heard, 'voice');
  later(() => {
    S.voice.stage = 'speak'; S.items.push({ text: SAY.j }); S.voice.said = ''; status('speaking');
    const out = SAY.j[S.lang].split(' ');
    out.forEach((_, i) => later(() => { S.voice.said = out.slice(0, i + 1).join(' '); $('#vsaid').textContent = S.voice.said; }, i * 260, 'voice'));
    later(() => { S.voice.stage = 'done'; status('idle'); drawMain(); }, out.length * 260 + 900, 'voice');
  }, heard + 1100, 'voice');
}
function endVoice() { cancel('voice'); S.voice = null; rest(); drawNav(); drawMain(true); $('#draft')?.focus(); }

/* ---------- computer control ---------- */
function openControl() {
  cancel('cc'); S.quick = null; drawQuick(); show(true); S.venue = ROWS[0][1]; drawSheet();
  S.cc = { stage: S.set.control === 'on' ? 'run' : S.set.control === 'off' ? 'off' : 'ask', i: 0 };
  if (S.cc.stage === 'run') runControl(); else { rest(); if (S.cc.stage === 'ask') status('needs'); drawControl(); $('#control button')?.focus(); }
}
function runControl() {
  S.cc.stage = 'run'; S.cc.since = Date.now(); status('working');
  if (STEPS[S.cc.i].type) { S.venue = ROWS[0][2]; drawSheet(); }
  drawControl();
  later(() => {
    if (S.cc.i + 1 < STEPS.length) { S.cc.i += 1; runControl(); return; }
    S.cc.stage = 'done'; addDone(['Changed the venue amount to 4,200', 'Изменил сумму за площадку на 4 200', 'Joy summasi 4 200 ga oʻzgartirildi'], ['Budget.xlsx. It was 4,000.', 'Budget.xlsx. Было 4 000.', 'Budget.xlsx. Avval 4 000 edi.'], 'sheet');
    S.items.push({ text: TEXT.ccDone }); rest(); drawControl(); drawMain(true);
  }, 2400, 'cc');
}
function pauseControl(mouse) { if (S.cc?.stage !== 'run') return; cancel('cc'); S.cc.stage = 'paused'; S.cc.mouse = mouse; rest(); drawControl(); }
function stopControl() { if (!S.cc) return; cancel('cc'); S.cc.stage = 'stopped'; rest(); drawControl(); drawMain(); }
function drawMarks() {
  const box = $('#marks'), c = S.cc;
  if (!c || !['run', 'paused'].includes(c.stage)) { box.innerHTML = ''; return; }
  const base = $('#stage').getBoundingClientRect();
  const place = (el) => { const r = el.getBoundingClientRect(); return { x: r.left - base.left, y: r.top - base.top, w: r.width, h: r.height }; };
  const s = place($('#sheet')), t = place($(`#${STEPS[c.i].at}`));
  if (!box.children.length) box.innerHTML = '<i class="win"></i><i></i><svg viewBox="0 0 24 24"><path d="M5 3l13 8-6 1.500L9 19z"/></svg>';
  const set = (el, r, pad) => { el.style.cssText = `left:${r.x - pad}px;top:${r.y - pad}px;width:${r.w + pad * 2}px;height:${r.h + pad * 2}px`; };
  set(box.children[0], s, 3); set(box.children[1], t, 2);
  box.children[1].hidden = STEPS[c.i].at === 'sheet';
  box.children[2].style.cssText = `left:${t.x + t.w * 0.6}px;top:${t.y + Math.min(t.h * 0.6, 120)}px`;
}

/* ---------- quick bar ---------- */
function openQuick() {
  if (!S.set.quickOn) return;
  S.quick = { text: '', answer: null }; S.menu = null; drawDesk(); drawQuick(); $('#qtext').focus();
}
function quickAsk(text) {
  if (!text.trim() || S.quick.busy) return;
  const kind = Object.keys(WORDS).find((k) => WORDS[k].test(text));
  const about = S.away && (kind === 'sheet' || !kind);
  S.quick = { text, busy: 1 }; drawQuick();
  later(() => { S.quick = { text, kind: about ? null : kind || 'other', answer: about ? QUICK.a(num(9000 - sum())) : REPLY[kind === 'sheet' ? 'other' : kind || 'other'].text }; drawQuick(); }, 900, 'quick');
}
function closeQuick() { cancel('quick'); S.quick = null; drawQuick(); }

/* ---------- stop everything ---------- */
function stopAll() {
  const had = S.tasks;
  cancel(); S.voice = null;
  if (S.streaming !== null) stopTalk();
  S.items.forEach((m) => { if (m.ask && !m.answer) m.answer = 'no'; });
  S.tasks = []; S.quick = null; S.menu = null;
  if (S.cc && !['done', 'stopped'].includes(S.cc.stage)) S.cc = { ...S.cc, stage: 'stopped' };
  had.forEach((t) => addDone(t.title, TEXT.stopped));
  S.status = 'idle'; draw(); toast(T('stoppedAll')); $('#live').textContent = TEXT.stoppedAll[S.lang];
}
