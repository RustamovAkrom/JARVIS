// State and drawing. Behaviour lives in app.js.
const S = {
  lang: 0, os: 'win', theme: 'auto', sysDark: false, width: 'full', zoom: '1',
  place: 'talk', status: 'idle', away: true, maxed: false, menu: null,
  items: [], title: null, files: [], draft: '', streaming: null, voice: null, micMuted: false, offline: false, local: false, dropping: false,
  tasks: [], plans: [], done: [], opened: null,
  shelf: [], query: '', kind: 'all', editing: null,
  apps: [], openApp: null, adding: null,
  set: {}, advanced: false,
  mini: { open: true, text: '', hello: 1 }, live: false, bold: false, pop: false, cc: null, venue: ROWS[0][1],
};
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const L = (v) => esc(Array.isArray(v) ? v[S.lang] : v);
const T = (k) => L(TEXT[k] || k);
const num = (n) => n.toLocaleString(['en-US', 'ru-RU', 'ru-RU'][S.lang]);
const $ = (q, root = document) => root.querySelector(q);

const ICON = {
  talk: '<path d="M4 5h16v11H11l-4 4v-4H4z"/>', activity: '<path d="M4 6h10M4 12h16M4 18h7"/>',
  library: '<path d="M5 4v16M10 4v16M14.5 5l4 14.5"/>', extensions: '<path d="M8 3v5M16 3v5M5 8h14v4a7 7 0 0 1-14 0zM12 19v2"/>',
  settings: '<path d="M4 8h9M17 8h3M4 16h3M11 16h9"/><circle cx="15" cy="8" r="2"/><circle cx="9" cy="16" r="2"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  micoff: '<path d="M9 9v2a3 3 0 0 0 5 2.200M15 10V6a3 3 0 0 0-5.800-1M5 11a7 7 0 0 0 11 5.700M19 11a7 7 0 0 1-.6 2.800M12 18v3M4 3l16 18"/>',
  clip: '<path d="M19 11l-7.500 7.500a4.500 4.500 0 0 1-6.400-6.400L13 4.300a3 3 0 0 1 4.300 4.300l-7.700 7.700a1.500 1.500 0 0 1-2.200-2.200L14 7.600"/>',
  up: '<path d="M12 19V5M6 11l6-6 6 6"/>', stop: '<rect x="7" y="7" width="10" height="10" rx="1.500" fill="currentColor"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>', plus: '<path d="M12 5v14M5 12h14"/>', go: '<path d="M9 6l6 6-6 6"/>', check: '<path d="M5 13l4 4L19 7"/>',
  find: '<circle cx="11" cy="11" r="6"/><path d="M16 16l4 4"/>', file: '<path d="M6 3h8l4 4v14H6zM14 3v4h4"/>',
  memory: '<path d="M6 4h12v16l-6-4-6 4z"/>', wifi: '<path d="M4 10a12 12 0 0 1 16 0M7 14a7.500 7.500 0 0 1 10 0M12 18h.01M4 3l16 18"/>',
  min: '<path d="M4 12h16"/>', max: '<rect x="5" y="5" width="14" height="14"/>', clock: '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
  live: '<rect x="3" y="4" width="18" height="12" rx="1.500"/><path d="M9 20h6M10 7.500l5 2.500-2.300.7-1 2.200z"/>', grow: '<path d="M14 5h5v5M19 5l-6 6M10 19H5v-5M5 19l6-6"/>', fold: '<path d="M6 10l6 6 6-6"/>',
  block: '<circle cx="12" cy="12" r="8"/><path d="M6.500 6.500l11 11"/>',
};
const icon = (n) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICON[n]}</svg>`;
const logo = '<svg class="mark" viewBox="0 0 20 20" aria-hidden="true"><rect width="20" height="20" rx="5" fill="var(--strong)"/><path d="M3 10h4l1.500-4 3 8L13 10h4" fill="none" stroke="var(--on-strong)" stroke-width="1.500" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const btn = (a, label, cls = '', extra = '') => `<button class="b ${cls}" data-a="${a}" ${extra}>${label}</button>`;
const ico = (a, name, label, cls = '') => `<button class="ico ${cls}" data-a="${a}" aria-label="${label}" title="${label}">${icon(name)}</button>`;
const seg = (a, now, options, label) => `<div class="seg" role="radiogroup" aria-label="${label}">${options.map(([v, l]) => `<button role="radio" aria-checked="${v === now}" data-a="${a}:${v}">${l}</button>`).join('')}</div>`;
const sw = (a, on, label) => `<button class="sw" role="switch" aria-checked="${!!on}" aria-label="${label}" data-a="${a}"></button>`;
const pick = (id, now, options, label) => `<select class="f" id="${id}" data-set="${id}" aria-label="${label}">${options.map(([v, l]) => `<option value="${v}" ${v === now ? 'selected' : ''}>${l}</option>`).join('')}</select>`;

/* ---------- conversation ---------- */
function askHTML(m, i) {
  const a = ASK[m.ask];
  if (m.answer) return `<div class="did">${icon(m.answer === 'yes' ? 'check' : 'x')}<span>${T(m.answer === 'yes' ? a.yesDone : a.noDone)}</span>${m.answer === 'yes' && a.danger && !m.undone ? btn(`undoAsk:${i}`, T('undo'), 'text') : ''}</div>`;
  return `<section class="ask" aria-labelledby="ask${i}"><h2 id="ask${i}">${L(a.title)}</h2>
    ${a.to ? `<div class="mail"><small>${T('to')}</small><span>${a.to}</span><small>${T('subject')}</small><span>${L(a.subject)}</span></div><p>${L(a.body)}</p>` : `<ul class="names">${a.files.map((f) => `<li>${f}</li>`).join('')}</ul>`}
    ${m.remote ? `<p><b>${T('remote')}</b></p>` : ''}
    ${a.always ? `<small>${T('always')}</small>` : `<label><input type="checkbox" id="trust${i}"><span>${T('trust')}</span></label>`}
    <div class="go">${btn(`yes:${i}`, T(a.yes), a.danger ? 'bad' : 'main')}${btn(`no:${i}`, T(a.no))}</div></section>`;
}
function itemHTML(m, i) {
  if (m.me) return `<div class="me"><span class="sr">${T('you')}: </span>${m.files?.length ? `<div class="chips">${m.files.map((f) => `<span class="chip" style="padding:2px 10px">${icon('file')}${esc(f)}</span>`).join('')}</div>` : ''}${L(m.text)}</div>`;
  const full = m.shown === undefined;
  const text = full ? L(m.text) : esc((Array.isArray(m.text) ? m.text[S.lang] : m.text).split(' ').slice(0, m.shown).join(' '));
  return `<article class="it"><span class="sr">JARVIS: </span>${text ? `<p>${text}</p>` : ''}
    ${full && m.list ? `<dl>${m.list.map(([a, b]) => `<dt>${L(a)}</dt><dd>${L(b)}</dd>`).join('')}</dl>` : ''}
    ${full && m.did ? `<div class="did">${icon('check')}<span>${m.undone ? T('undone') : L(m.did)}</span>${m.undone ? '' : btn(`undoItem:${i}`, T('undo'), 'text')}</div>` : ''}
    ${m.cut ? `<div class="did">${icon('stop')}${T('stopped')}</div>` : ''}
    ${full && m.ask ? askHTML(m, i) : ''}</article>`;
}
function noticeHTML() {
  if (S.offline && !S.local) return `<div class="note" role="status">${icon('wifi')}<div><b>${T('offline')}</b>${T('offText')}</div>${btn('local', T('useLocal'))}</div>`;
  return '';
}
function voiceHTML() {
  const v = S.voice;
  if (S.micMuted) return `<div class="voice" role="status"><div>${icon('micoff')}</div><p class="said">${T('micOff')}</p><p class="word">${T('micHelp')}</p><div class="go">${btn('micFix', T('micFix'), 'main')}${btn('endVoice', T('endVoice'))}</div></div>`;
  return `<div class="voice"><p class="word" id="vword">${T(S.status)}</p>${orbHTML('big')}<p class="said" id="vsaid">${esc(v.said) || T('sayIt')}</p>
    <div class="go">${S.status === 'speaking' ? btn('interrupt', T('interrupt'), 'main') : v.stage === 'done' ? btn('talkAgain', icon('mic') + T('sayAgain'), 'main') : ''}${btn('endVoice', T('endVoice'))}</div></div>`;
}
function talkHTML() {
  const top = `<div class="top"><h2>${S.items.length ? L(S.title || S.items[0].text) : T('newTalk')}</h2>${btn('earlier', icon('clock') + `<span>${T('earlier')}</span>`, 'text')}${btn('newTalk', icon('plus') + `<span>${T('newTalk')}</span>`, 'text')}</div>`;
  if (S.voice) return top + voiceHTML();
  const body = S.items.length
    ? `<div class="page" id="scroll"><div class="talk" role="log">${S.items.map(itemHTML).join('')}</div></div>`
    : `<div class="page"><div class="hello" style="min-height:100%;align-content:center">${orbHTML('mid')}<h1>${T('start')}</h1><div>${IDEAS.map((d) => `<button data-a="idea:${d.k}">${L(d.text)}${icon('go')}</button>`).join('')}</div></div></div>`;
  const busy = S.streaming !== null;
  return `${top}${body}${noticeHTML()}<form class="box" id="ask">
    ${S.files.length ? `<div class="chips">${S.files.map((f, i) => `<span class="chip">${esc(f)}${ico(`unfile:${i}`, 'x', `${T('remove')} ${esc(f)}`)}</span>`).join('')}</div>` : ''}
    <div class="in2">${ico('attach', 'clip', T('attach'))}<textarea id="draft" rows="1" aria-label="${T('ask')}" placeholder="${T('ask')}">${esc(S.draft)}</textarea>
    ${ico('voice', 'mic', T('speak'))}${ico('live', 'live', T('liveBtn'), S.live ? 'lit' : '')}${busy ? ico('stopTalk', 'stop', T('stop'), 'go1') : ico('send', 'up', T('send'), 'go1')}</div></form>${S.dropping ? '<div class="drop"></div>' : ''}`;
}

/* ---------- computer ---------- */
function liveHTML() {
  const runs = S.done.filter((d) => d.undo === 'sheet' || d.id === 12);
  return `<div class="page"><div class="in"><div class="stagehead">${orbHTML('mid')}<div><h1>${T(S.live ? 'liveOn' : 'liveOff')}</h1><p>${T('liveText')}</p><div class="go">${S.live ? btn('live', T('liveStop')) : btn('live', T('liveStart'), 'main')}${btn('try:do', L(TRY.do), S.live ? 'main' : '')}</div><small>${T('liveEnd')}</small></div></div>
    <section class="group"><h2>${T('lastRuns')}</h2><ul class="rows">${runs.map((d) => `<li class="${d.undone ? 'gone' : ''}"><div class="row wrap"><span class="time">${d.time}</span><div class="grow"><span>${L(d.title)}</span><small>${L(d.more)}</small></div><div class="acts">${d.undone ? `<span class="tag">${T('undone')}</span>` : btn(`undo:${d.id}`, T('undo'), 'text')}</div></div></li>`).join('')}</ul></section></div></div>`;
}

/* ---------- activity ---------- */
function activityHTML() {
  const wait = S.items.findIndex((m) => m.ask && !m.answer && m.shown === undefined);
  const cc = busyCC();
  const now = [
    wait >= 0 ? `<li><div class="row wrap">${icon('talk')}<div class="grow"><span>${L(ASK[S.items[wait].ask].title)}</span><small>${T('waiting')}</small></div><div class="acts">${btn('go:talk', T('answer'), 'main')}</div></div></li>` : '',
    ...S.tasks.map((t) => `<li class="${t.held ? 'held' : ''}"><div class="row wrap">${icon('activity')}<div class="grow"><span>${L(t.title)}</span><small>${t.held ? T('paused') : L(t.step)}</small></div><div class="acts">${btn(`hold:${t.id}`, T(t.held ? 'resume' : 'pause'), 'text')}${btn(`end:${t.id}`, T('stop'), 'text')}</div></div><div class="bar" role="progressbar" aria-valuenow="${Math.round(t.p)}" aria-valuemin="0" aria-valuemax="100" aria-label="${L(t.title)}"><i style="width:${t.p}%"></i></div></li>`),
    cc ? `<li><div class="row wrap">${icon('activity')}<div class="grow"><span>${T('ccIn')}</span><small>${L(S.cc.steps[S.cc.i].text)}</small></div><div class="acts">${btn('ccStop', T('stop'), 'text')}</div></div></li>` : '',
  ].join('');
  return `<div class="page"><div class="in"><div class="head"><h1>${T('activity')}</h1>${now ? btn('stopAll', icon('stop') + T('stopAll'), 'narrow') : ''}</div>
    <section class="group" style="margin-top:0"><h2>${T('now')}</h2>${now ? `<ul class="rows">${now}</ul>` : `<p><small>${T('nothingNow')}</small></p>`}</section>
    <section class="group"><h2>${T('done')}</h2><ul class="rows">${S.done.map((d) => `<li class="${d.undone ? 'gone' : ''}"><div class="row wrap"><span class="time">${d.time}</span><div class="grow"><span>${L(d.title)}</span></div><div class="acts">${d.undone ? `<span class="tag">${T('undone')}</span>` : d.undo ? btn(`undo:${d.id}`, T('undo'), 'text') : d.blocked ? `<span class="tag">${T('blocked')}</span>` : ''}<button class="b text" data-a="more:${d.id}" aria-expanded="${S.opened === d.id}">${T('details')}</button></div></div>${S.opened === d.id ? `<p class="more">${L(d.more)}${!d.undo && !d.blocked ? ` ${T('noUndo')}.` : ''}</p>` : ''}</li>`).join('')}</ul></section>
    <section class="group"><h2>${T('planned')}</h2><ul class="rows">${S.plans.map((p, i) => `<li><div class="row"><div class="grow"><span>${L(p.title)}</span><small>${L(p.when)}</small></div>${sw(`plan:${i}`, p.on, L(p.title))}</div></li>`).join('')}</ul></section></div></div>`;
}

/* ---------- library ---------- */
function hit(text) {
  const q = S.query.trim(), raw = Array.isArray(text) ? text[S.lang] : text, at = q ? raw.toLowerCase().indexOf(q.toLowerCase()) : -1;
  return at < 0 ? esc(raw) : `${esc(raw.slice(0, at))}<mark>${esc(raw.slice(at, at + q.length))}</mark>${esc(raw.slice(at + q.length))}`;
}
function shelfHTML() {
  const q = S.query.trim().toLowerCase();
  const list = S.shelf.filter((d) => (S.kind === 'all' || d.kind === S.kind) && (!q || [d.title, d.sub].some((t) => (Array.isArray(t) ? t[S.lang] : t).toLowerCase().includes(q))));
  const pic = { memory: 'memory', file: 'file', talk: 'talk' };
  return `<p class="sr" role="status">${T('found')}: ${list.length}</p>${list.length ? `<ul class="rows">${list.map((d) => S.editing === d.id
    ? `<li><form class="row wrap" id="editForm"><input class="f grow" id="editText" value="${L(d.title)}" aria-label="${T('edit')}"><div class="acts"><button class="b main">${T('save')}</button></div></form></li>`
    : `<li><div class="row wrap">${icon(pic[d.kind])}<div class="grow"><span>${hit(d.title)}</span><small>${hit(d.sub)}</small></div><div class="acts">${d.kind === 'memory' ? btn(`edit:${d.id}`, T('edit'), 'text') + btn(`forget:${d.id}`, T('forget'), 'text') : d.kind === 'file' ? btn(`askFile:${d.id}`, T('askFile'), 'text') : btn(`openTalk:${d.id}`, T('open'), 'text')}</div></div></li>`).join('')}</ul>` : `<p><small>${T('noFound')}</small></p>`}`;
}
function libraryHTML() {
  return `<div class="page"><div class="in"><h1 class="sr">${T('library')}</h1><label class="find">${icon('find')}<input id="query" type="search" value="${esc(S.query)}" aria-label="${T('search')}" placeholder="${T('search')}"></label>
    <div style="margin-bottom:20px">${seg('kind', S.kind, [['all', T('all')], ['memory', T('memory')], ['file', T('files')], ['talk', T('talks')]], T('library'))}</div><div id="shelf">${shelfHTML()}</div></div></div>`;
}

/* ---------- extensions ---------- */
function extensionsHTML() {
  const row = (a) => {
    const open = S.openApp === a.id;
    const right = a.add ? btn(`add:${a.id}`, T(S.adding === a.id ? 'adding' : 'add'), '', S.adding === a.id ? 'disabled' : '')
      : `${a.signin ? btn(`signin:${a.id}`, T('signIn'), 'main') : `<span class="tag">${T(a.on ? 'on' : 'isOff')}</span>`}<button class="b text" data-a="app:${a.id}" aria-expanded="${open}">${T('details')}</button>`;
    return `<li><div class="row wrap"><div class="grow"><span>${L(a.name)}</span><small>${a.signin ? T('signedOut') : L(a.can)}</small></div><div class="acts">${right}</div></div>
      ${open ? `<div class="more" style="padding-left:0"><p>${T('can')}: ${L(a.can)}.</p><p>${T('asks')}: ${L(a.asks)}.</p><div class="go" style="margin-top:10px">${btn(`toggle:${a.id}`, T(a.on ? 'turnOff' : 'turnOn'))}</div></div>` : ''}</li>`;
  };
  return `<div class="page"><div class="in"><div class="head"><h1>${T('extensions')}</h1></div><section class="group" style="margin-top:0"><h2>${T('installed')}</h2><ul class="rows">${S.apps.filter((a) => !a.add).map(row).join('')}</ul></section><section class="group"><h2>${T('available')}</h2><ul class="rows">${S.apps.filter((a) => a.add).map(row).join('')}</ul></section></div></div>`;
}
