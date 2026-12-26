// Clicks, keys and the test bench. Loaded last; starts the prototype.
const dark = matchMedia('(prefers-color-scheme: dark)');
const byId = (list, id) => list.find((d) => String(d.id) === String(id));
const ACT = {
  go: (p) => go(p), newTalk: () => { stopTalk(); endVoiceQuiet(); S.items = []; S.title = null; rest(); drawNav(); drawMain(true); $('#draft').focus(); },
  earlier: () => { endVoiceQuiet(); S.kind = 'talk'; S.query = ''; go('library'); },
  idea: (k) => { say(IDEAS.find((d) => d.k === k).text[S.lang]); },
  send: () => say(S.draft), stopTalk, voice: startVoice, endVoice,
  interrupt: () => { cancel('voice'); const cut = S.items[S.items.length - 1]; cut.text = S.voice.said || cut.text; cut.cut = 1; startVoice(); },
  talkAgain: startVoice, micFix: () => { S.micMuted = false; draw(); startVoice(); },
  local: () => { S.local = true; S.set.engine = 'local'; drawNav(); drawMain(); },
  attach: () => $('#picker').click(), unfile: (i) => { S.files.splice(i, 1); drawMain(); $('#draft').focus(); },
  yes: (i) => answer(+i, true), no: (i) => answer(+i, false),
  undoItem: (i) => { S.items[i].undone = 1; const d = byId(S.done, 11); if (d) d.undone = 1; drawMain(); },
  undoAsk: (i) => { S.items[i].undone = 1; S.items[i].answer = 'no'; const d = S.done.find((x) => x.title === TEXT.trashed); if (d) d.undone = 1; drawMain(); toast(T('undone')); },
  hold: (id) => { const t = byId(S.tasks, id); t.held = !t.held; drawMain(); },
  end: (id) => { const t = byId(S.tasks, id); S.tasks = S.tasks.filter((x) => x !== t); addDone(t.title, TEXT.stopped); drawNav(); drawMain(); },
  more: (id) => { S.opened = String(S.opened) === id ? null : byId(S.done, id).id; drawMain(); },
  undo: (id) => { const d = byId(S.done, id); d.undone = 1; if (d.undo === 'sheet') { S.venue = ROWS[0][1]; drawSheet(); } drawMain(); toast(`${T('undone')}: ${L(d.title)}`); },
  plan: (i) => { S.plans[i].on = !S.plans[i].on; drawMain(); },
  kind: (k) => { S.kind = k; drawMain(); },
  edit: (id) => { S.editing = +id; drawMain(); $('#editText').focus(); },
  forget: (id) => { const at = S.shelf.findIndex((d) => d.id === +id), d = S.shelf[at]; S.shelf.splice(at, 1); drawMain(); toast(`${T('forgot')}: ${L(d.title)}`, () => { S.shelf.splice(at, 0, d); if (S.place === 'library') drawMain(); }); },
  askFile: (id) => { S.files = [L(byId(S.shelf, id).title)]; endVoiceQuiet(); go('talk'); $('#draft').focus(); },
  openTalk: (id) => { stopTalk(); endVoiceQuiet(); S.items = +id === 23 ? copy(THREAD) : [{ me: 1, text: byId(S.shelf, id).title }, { text: REPLY.other.text }]; S.title = byId(S.shelf, id).title; rest(); go('talk'); },
  app: (id) => { S.openApp = S.openApp === id ? null : id; drawMain(); },
  add: (id) => { S.adding = id; drawMain(); setTimeout(() => { const a = byId(S.apps, id); a.add = 0; a.on = 1; S.adding = null; S.openApp = id; if (S.place === 'extensions') drawMain(); }, 1100); },
  signin: (id) => { byId(S.apps, id).signin = 0; drawMain(); }, toggle: (id) => { const a = byId(S.apps, id); a.on = !a.on; if (!a.on) a.signin = 0; drawMain(); },
  set: (k) => { S.set[k] = !S.set[k]; drawMain(); }, control: (v) => { S.set.control = v; drawMain(); },
  theme: (v) => { S.theme = v; draw(); }, jump: (k) => $(`#${k}`).scrollIntoView({ behavior: still.matches ? 'auto' : 'smooth' }),
  minimize: () => { endVoiceQuiet(); rest(); S.mini = { open: false, text: '' }; show(true); }, maximize: () => { S.maxed = !S.maxed; $('#win').classList.toggle('maxed', S.maxed); setOrbs(S.status); },
  closeWin: () => { endVoiceQuiet(); rest(); S.mini = { open: false, text: '' }; show(true); },
  showWin: () => { S.menu = null; S.mini.guide = 0; if (S.cc && !busyCC()) S.cc = null; endVoiceQuiet(); rest(); show(false); drawDesk(); drawNav(); drawMain(true); $('#main').focus(); },
  tray: () => { S.menu = S.menu ? null : 'tray'; drawDesk(); }, trayTalk: () => { S.menu = null; show(true); drawDesk(); startVoice(); },
  mini: () => openMini(), full1: () => ACT.showWin(),
  orb: () => { if (S.voice) endVoice(); else if (busyCC()) { S.mini.open = true; drawMini(); } else startVoice(); },
  mic: () => ACT.orb(), fold: () => { if (S.voice) endVoice(); S.mini = { open: false, text: '' }; drawMini(); drawMarks(); },
  live: () => { S.live = !S.live; if (!S.live && busyCC()) stopControl(); S.mini.hello = false; if (S.set.control === 'off' && S.live) { S.live = false; openControl(); return; } drawMini(); if (!S.away) drawMain(); },
  try: (k) => { show(true); S.mini.open = true; miniAsk(TRY[k][S.lang]); },
  miniMore: () => { S.mini = { open: true, text: '' }; S.place = 'talk'; ACT.showWin(); },
  steer: () => steer(STEER.say[S.lang]), guideEnd: () => { S.mini.guide = 0; drawMini(); drawMarks(); }, guideDo: () => { S.mini.guide = 0; openControl(); },
  stopAll,
  ccAllow: runControl, ccPause: () => pauseControl(false), ccResume: runControl, ccStop: stopControl, ccClose: endControl,
  ccUndo: () => { S.venue = ROWS[0][1]; S.bold = false; const d = S.done.find((x) => x.undo === 'sheet' && !x.undone); if (d) d.undone = 1; endControl(); S.mini.out = TEXT.undone; drawMini(); },
  ccSetting: () => { endControl(); show(false); go('settings'); $('#sControl').scrollIntoView(); },
};
function openMini() { S.menu = null; endVoiceQuiet(); S.mini = { open: true, text: '' }; rest(); show(true); drawDesk(); $('#mtext').focus(); }
function endVoiceQuiet() { cancel('voice'); S.voice = null; }

const SHOW = {
  window: () => { endControl(); ACT.showWin(); }, mini: () => { endControl(); openMini(); }, control: () => { S.live = true; openControl(); },
  remote: () => { stopTalk(); endVoiceQuiet(); show(false); S.items.push({ me: 1, text: ['Telegram: delete the old exports', 'Telegram: удали старые выгрузки', 'Telegram: eski eksport fayllarini oʻchir'] }, { ...copy(REPLY.trash), remote: 1 }); rest(); go('talk'); },
  mic: () => { S.micMuted = !S.micMuted; endVoiceQuiet(); draw(); if (S.micMuted) startVoice(); },
  net: () => { S.offline = !S.offline; S.local = false; endVoiceQuiet(); if (!S.away) S.place = 'talk'; draw(); },
};
const BENCH = {
  show: (v) => SHOW[v]?.(), os: (v) => { S.os = v; S.menu = null; }, theme: (v) => { S.theme = v; }, width: (v) => { S.width = v; }, zoom: (v) => { S.zoom = v; }, lang: setLang,
};
function setLang(v) { S.lang = +v; if (S.streaming !== null) stopTalk(); if (S.voice) endVoice(); }

document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-a]');
  if (!b) { if (S.menu && !e.target.closest('#menu')) { S.menu = null; drawDesk(); } return; }
  e.preventDefault();
  const at = b.dataset.a.indexOf(':');
  ACT[at < 0 ? b.dataset.a : b.dataset.a.slice(0, at)](at < 0 ? undefined : b.dataset.a.slice(at + 1));
});
document.addEventListener('submit', (e) => {
  e.preventDefault();
  if (e.target.id === 'ask') say(S.draft);
  if (e.target.id === 'mform') miniAsk($('#mtext').value);
  if (e.target.id === 'editForm') { const d = byId(S.shelf, S.editing), v = $('#editText').value.trim(); if (v) d.title = [v, v, v]; S.editing = null; drawMain(); }
});
document.addEventListener('input', (e) => {
  if (e.target.id === 'draft') { S.draft = e.target.value; grow(); }
  if (e.target.id === 'mtext') S.mini.text = e.target.value;
  if (e.target.id === 'query') { S.query = e.target.value; $('#shelf').innerHTML = shelfHTML(); }
});
document.addEventListener('change', (e) => {
  const t = e.target;
  if (t.dataset.bench) { BENCH[t.dataset.bench](t.value); draw(); if (t.dataset.bench === 'show') t.value = ''; }
  if (t.id === 'picker') { S.files.push(...[...t.files].map((f) => f.name)); t.value = ''; drawMain(); $('#draft').focus(); }
  if (t.dataset.set === 'lang') { setLang(t.value); draw(); } else if (t.dataset.set) { S.set[t.dataset.set] = t.value; if (t.tagName === 'SELECT') drawMain(); }
});
document.addEventListener('keydown', (e) => {
  const cmd = e.ctrlKey || e.metaKey, t = e.target;
  if (e.key === 'Escape') {
    if (S.menu) { S.menu = null; drawDesk(); } else if (busyCC()) stopControl(); else if (S.mini.guide) ACT.guideEnd();
    else if (S.voice) endVoice(); else if (S.streaming !== null) stopTalk(); else if (S.away && S.mini.open) ACT.fold(); else if (S.editing) { S.editing = null; drawMain(); }
  } else if (t.id === 'draft' && e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); say(S.draft); }
  else if (cmd && e.key >= '1' && e.key <= '6') { e.preventDefault(); show(false); go(PLACES[e.key - 1]); }
  else if (cmd && e.key.toLowerCase() === 'k') { e.preventDefault(); show(false); go('library'); $('#query').focus(); }
  else if (e.altKey && e.code === 'Space') { e.preventDefault(); if (S.away && S.mini.open) ACT.fold(); else openMini(); }
  else if (t.closest?.('[role=radiogroup],[role=menu]') && /^Arrow/.test(e.key)) {
    e.preventDefault();
    const all = [...t.closest('[role=radiogroup],[role=menu]').querySelectorAll('button')], step = /Right|Down/.test(e.key) ? 1 : -1;
    all[(all.indexOf(t) + step + all.length) % all.length].focus();
  }
});
// Real mouse movement over the sample file pauses JARVIS, as it will on the desktop.
let moved = 0;
$('#sheet').addEventListener('mousemove', (e) => {
  if (S.cc?.stage !== 'run' || Date.now() - S.cc.since < 500) { moved = 0; return; }
  moved += Math.abs(e.movementX) + Math.abs(e.movementY);
  if (moved > 60) { moved = 0; pauseControl(true); }
});
const main = $('#main');
main.addEventListener('dragover', (e) => { if (S.place !== 'talk' || S.voice) return; e.preventDefault(); if (!S.dropping) { S.dropping = true; drawMain(); } });
main.addEventListener('dragleave', (e) => { if (S.dropping && !main.contains(e.relatedTarget)) { S.dropping = false; drawMain(); } });
main.addEventListener('drop', (e) => { e.preventDefault(); S.dropping = false; S.files.push(...[...e.dataTransfer.files].map((f) => f.name)); drawMain(); });
dark.addEventListener('change', draw);
addEventListener('resize', drawMarks);

Object.assign(S, { items: [], title: null, tasks: copy(TASKS), plans: copy(PLANS), done: copy(DONE), shelf: copy(SHELF), apps: copy(APPS) });
S.set = { login: true, tray: true, name: 'JARVIS', me: 'Alex', engine: 'cloud', style: 'short', wish: ['Answer in the language I write in.', 'Отвечай на том языке, на котором я пишу.', 'Men yozgan tilda javob ber.'], voice: 'charon', mic: 'sys', out: 'sys', wake: 'word', control: 'ask', lock: false, phone: true, remember: true, reply: 'show', speed: 'normal', greet: true, country: 'auto', quiet: 'auto', folder: 'auto', dev: false };
S.lang = Math.max(0, ['en', 'ru', 'uz'].indexOf(navigator.language.slice(0, 2)));
S.os = /Mac/.test(navigator.platform) ? 'mac' : /Linux/.test(navigator.platform) ? 'linux' : 'win';
setInterval(() => {
  let end = false;
  S.tasks.filter((t) => !t.held).forEach((t) => { t.p += 0.6; if (t.p >= 100) { S.tasks = S.tasks.filter((x) => x !== t); addDone(t.title, TEXT.done); end = true; } });
  if (end) { drawNav(); if (S.place === 'activity') drawMain(); }
  if (S.place === 'activity') document.querySelectorAll('#main .bar i').forEach((b, i) => { if (S.tasks[i]) b.style.width = `${S.tasks[i].p}%`; });
}, 1000);
rest();
draw(); show(true);
