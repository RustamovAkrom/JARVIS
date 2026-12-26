import { Orb } from './orb.js';

const $ = (s) => document.querySelector(s), all = (s) => [...document.querySelectorAll(s)];
const words = JSON.parse($('#words').textContent), root = document.documentElement;
const calm = matchMedia('(prefers-reduced-motion: reduce)'), night = matchMedia('(prefers-color-scheme: dark)');
const keep = (name, value) => { try { localStorage[name] = value; } catch { /* a private window */ } };
const make = (tag, text = '', name = '') => Object.assign(document.createElement(tag), { textContent: text, className: name });

// ---- The drop: one picture that goes from place to place with the reader.
let orb = null;
const slots = all('[data-orb]'), hero = slots[0], stage = $('[data-stage]'), safe = $('[data-safe]');
const mood = $('[data-mood]'), MOODS = ['listening', 'thinking', 'speaking', 'sleeping'];
let home = null, from = { x: 0, y: 0, s: 1 }, pointer = null, last = 0, nextBlink = 3, drawn = null;

function sizeUp() {
  const side = Math.max(...slots.map((s) => s.offsetWidth)), dense = Math.min(devicePixelRatio || 1, side > 420 ? 1.5 : 2);
  orb.canvas.width = orb.canvas.height = Math.round(side * dense);
  orb.canvas.style.width = orb.canvas.style.height = `${(orb.side = side)}px`;
  drawn = null;
}
function placeOf(slot) {
  const r = slot.getBoundingClientRect();
  return { x: r.left, y: r.top, s: r.width / orb.side, seen: Math.min(r.bottom, innerHeight) - Math.max(r.top, 68), w: r.width };
}
function frame(now) {
  requestAnimationFrame(frame);
  const seconds = Math.min((now - last) / 1000, 0.05);
  last = now;
  const places = slots.map(placeOf);
  const share = (p) => Math.max(0, p.seen) / p.w;
  let best = places.indexOf(places.reduce((a, b) => (share(b) > share(a) + 0.001 ? b : a)));
  const old = slots.indexOf(home);
  if (old >= 0 && share(places[old]) > 0.45) best = old; // it does not hop to and fro
  const to = places[best];
  if (share(to) <= 0) { orb.canvas.style.visibility = 'hidden'; home = null; return; }
  if (slots[best] !== home) {
    const was = old >= 0 && share(places[old]) > 0 ? places[old] : null;
    from = calm.matches ? { x: 0, y: 0, s: 0 }
      : was ? { x: was.x + from.x - to.x, y: was.y + from.y - to.y, s: was.s + from.s - to.s }
      : { x: to.w * 0.2, y: to.w * 0.2, s: -to.s * 0.4 };
    home = slots[best];
  }
  orb.state = home.dataset.orb;
  const fade = Math.exp(-seconds * 6);
  for (const k of ['x', 'y', 's']) from[k] *= fade;
  const x = to.x + from.x, y = to.y + from.y, s = to.s + from.s, middle = (orb.side * s) / 2;
  const c = orb.canvas.style;
  c.visibility = 'visible';
  c.transform = `translate3d(${x}px,${y}px,0) scale(${s})`;
  if (pointer) orb.look((pointer.x - x - middle) / (middle * 0.78), -(pointer.y - y - middle) / (middle * 0.78));
  nextBlink -= seconds;
  if (nextBlink < 0) { orb.blink(); nextBlink = 2.5 + Math.random() * 4; }
  orb.step(seconds);
  if (calm.matches && drawn === orb.state + orb.brief) return;
  drawn = orb.state + orb.brief;
  orb.draw();
}
try {
  orb = new Orb($('#orb'), calm.matches);
  root.classList.add('live');
  sizeUp();
  new ResizeObserver(sizeUp).observe(hero);
  addEventListener('pointermove', (e) => { pointer = { x: e.clientX, y: e.clientY }; }, { passive: true });
  addEventListener('pointerdown', (e) => { pointer = { x: e.clientX, y: e.clientY }; }, { passive: true });
  orb.canvas.addEventListener('webglcontextlost', () => root.classList.remove('live'));
  requestAnimationFrame(frame);
} catch { /* without WebGL the still pictures stay */ }

hero.addEventListener('click', () => {
  const state = MOODS[(MOODS.indexOf(hero.dataset.orb) + 1) % 4];
  hero.dataset.orb = state;
  mood.textContent = words[state];
  if (state === 'listening') orb?.please();
});

// ---- Theme, menu, language, download
const isDark = () => (root.dataset.theme ? root.dataset.theme === 'dark' : night.matches);
function turnTheme() {
  root.dataset.theme = isDark() ? 'light' : 'dark';
  keep('theme', root.dataset.theme);
  return isDark();
}
$('#theme').onclick = turnTheme;
const menu = $('#menu'), nav = $('#nav');
const open = (on) => { nav.classList.toggle('open', on); menu.setAttribute('aria-expanded', on); };
menu.onclick = () => open(!nav.classList.contains('open'));
nav.onclick = () => open(false);
addEventListener('keydown', (e) => { if (e.key === 'Escape') open(false); });
document.addEventListener('click', (e) => { const a = e.target.closest('[data-lang]'); if (a) keep('lang', a.dataset.lang); });

fetch('https://api.github.com/repos/RustamovAkrom/JARVIS/releases/latest')
  .then((r) => (r.ok ? r.json() : Promise.reject()))
  .then(({ tag_name, assets }) => {
    if (!/^v[\d.]+$/.test(tag_name)) return;
    all('[data-version]').forEach((e) => { e.textContent = `${e.closest('.hero') ? ' · ' : ''}${tag_name}`; });
    const file = assets.find((a) => /Setup\.exe$/.test(a.name));
    const ours = file?.browser_download_url.startsWith('https://github.com/RustamovAkrom/JARVIS/');
    if (ours && /Windows/.test(navigator.userAgent)) all('[data-download]').forEach((a) => { a.href = file.browser_download_url; });
  })
  .catch(() => {}); // the buttons lead to the page of the newest release anyway

// ---- The rehearsal
const said = $('#said'), shown = $('#shown'), you = $('#you');
let turn = 0, stop = () => {};
const PARTS = { top: 'JARVIS', try: words.nav_try, can: words.nav_can, safe: words.nav_safe, models: words.nav_models, get: words.get_h, faq: words.nav_faq };

const ACTS = {
  theme: () => [turnTheme() ? words.say_dark : words.say_light],
  computer: () => [words.say_computer, facts],
  engine: () => [words.say_engine, motor],
  screen: () => {
    const parts = all('main > section'), part = parts.findLast((s) => s.getBoundingClientRect().top < innerHeight / 2) ?? parts[0];
    const read = Math.min(100, Math.round(((scrollY + innerHeight) / root.scrollHeight) * 100));
    const put = { part: PARTS[part.id], w: innerWidth, h: innerHeight, n: read };
    return [words.say_screen.replace(/\{(\w+)\}/g, (_, k) => put[k])];
  },
  remind: () => { setTimeout(() => note(words.say_reminded), 10000); return [words.say_remind]; },
  language: () => [words.say_language, (box) => {
    const row = make('div', '', 'speak');
    all('.langs a').forEach((a) => { const b = a.cloneNode(); b.textContent = a.title; row.append(b); });
    box.append(row);
  }],
  risky: () => [words.say_risky],
  unknown: () => [words.say_unknown],
};
const HEARD = [
  ['risky', /delet|remove|send|shut ?down|удал|отправ|выключи комп|сотри|yubor|o.?chir/i],
  ['remind', /remind|напомн|eslat/i],
  ['language', /language|russian|uzbek|english|язык|по-?русски|узбек|англий|til(da|ni)?\b|o.?zbek|rus(cha)?\b|ingliz/i],
  ['theme', /theme|dark|light|тем[аун]|тёмн|темн|светл|mavzu|qorong|yorug/i],
  ['engine', /engine|motor|двигател|мотор|dvigatel/i],
  ['screen', /screen|экран|ekran/i],
  ['computer', /computer|battery|memory|компьютер|батаре|памят|kompyuter|batareya|xotira/i],
];

async function ask(name, text) {
  const mine = ++turn;
  stop(); stop = () => {};
  you.hidden = false; you.textContent = text;
  said.textContent = `${words.thinking}…`;
  shown.replaceChildren();
  all('[data-ask]').forEach((b) => b.setAttribute('aria-pressed', b.dataset.ask === name));
  stage.dataset.orb = 'thinking';
  await new Promise((r) => setTimeout(r, calm.matches ? 0 : 750));
  if (mine !== turn) return;
  const [answer, show] = ACTS[name]();
  said.textContent = answer;
  show?.(shown);
  stage.dataset.orb = 'speaking';
  setTimeout(() => { if (mine === turn) { stage.dataset.orb = 'listening'; } }, 1200 + answer.length * 28);
}
$('#asks').onclick = (e) => {
  const button = e.target.closest('button');
  if (!button) return;
  ask(button.dataset.ask, button.textContent);
  const card = $('.card'), r = card.getBoundingClientRect();
  if (r.bottom < 120 || r.top > innerHeight - 160) $('.talk').scrollIntoView({ block: 'start' });
};
$('#line').onsubmit = (e) => {
  e.preventDefault();
  const text = $('#own').value.trim();
  if (!text) return;
  $('#own').value = '';
  ask(HEARD.find(([, sound]) => sound.test(text))?.[0] ?? 'unknown', text);
};

let noteEnds;
function note(text) {
  const box = $('#note');
  box.textContent = text; box.hidden = false;
  orb?.please();
  clearTimeout(noteEnds);
  noteEnds = setTimeout(() => { box.hidden = true; }, 9000);
}

function facts(box) {
  const list = make('dl', '', 'facts'), clock = make('dd');
  const add = (label, value) => { const row = make('div'); row.append(make('dt', label), value.nodeType ? value : make('dd', value)); list.append(row); };
  const tick = () => { clock.textContent = new Date().toLocaleTimeString(root.lang === 'en' ? undefined : 'ru', { hour: '2-digit', minute: '2-digit', second: '2-digit' }); };
  add(words.pc_time, clock);
  if (navigator.hardwareConcurrency) add(words.pc_cores, `${navigator.hardwareConcurrency}`);
  if (navigator.deviceMemory) add(words.pc_memory, `${navigator.deviceMemory} ${words.gb}`);
  add(words.pc_screen, `${screen.width} × ${screen.height}`);
  add(words.pc_net, navigator.onLine ? words.pc_online : words.pc_offline);
  navigator.getBattery?.().then((b) => add(words.pc_battery, `${Math.round(b.level * 100)}%`)).catch(() => {});
  tick();
  const beat = setInterval(tick, 1000);
  stop = () => clearInterval(beat);
  box.append(list);
}

function motor(box) {
  const wrap = make('div', '', 'motor');
  wrap.innerHTML = `<svg viewBox="0 0 200 300" aria-hidden="true">
    <rect data-gas x="52" y="50" width="96" height="60" stroke="none"/>
    <path d="M50 190V48h26M96 48h8M124 48h26v142" stroke="#c3cadb"/>
    <g data-in stroke="#6fdcf3"><path d="M86 14v34M74 48h24"/></g><g data-out stroke="#ffb45a"><path d="M114 14v34M102 48h24"/></g>
    <path data-spark d="M100 52l-5 11h9l-5 11" stroke="#fff6d8"/>
    <path data-rod stroke="#c3cadb" stroke-width="7"/>
    <g data-piston><rect x="54" y="-16" width="92" height="36" rx="4" fill="#39435a" stroke="#c3cadb"/><path d="M54-6h92" stroke="#c3cadb"/></g>
    <circle cx="100" cy="246" r="34" stroke="#56617a"/><path data-crank stroke="#6fdcf3" stroke-width="7"/><circle cx="100" cy="246" r="6" fill="#c3cadb" stroke="none"/></svg>`;
  const at = (name) => wrap.querySelector(`[data-${name}]`);
  const side = make('div'), row = make('div', '', 'strokes'), text = make('p');
  const go = make('button', words.go_on);
  const buttons = [1, 2, 3, 4].map((n) => {
    const b = make('button', words[`st${n}`]);
    b.onclick = () => { angle = (n - 0.5) * Math.PI; held = true; go.hidden = false; draw(); };
    return b;
  });
  row.append(...buttons, go); side.append(row, text); wrap.append(side); box.append(wrap);
  let angle = 0.5, held = calm.matches, on = true, before = performance.now(), told = -1;
  go.hidden = !held;
  go.onclick = () => { held = false; go.hidden = true; };
  function draw() {
    const stroke = Math.floor(angle / Math.PI) % 4, a = angle % (2 * Math.PI), lift = Math.sin(angle % Math.PI);
    const px = 100 + 34 * Math.sin(a), py = 246 - 34 * Math.cos(a), top = py - Math.sqrt(108 ** 2 - (px - 100) ** 2);
    at('piston').setAttribute('transform', `translate(0 ${top})`);
    at('rod').setAttribute('d', `M100 ${top + 8}L${px} ${py}`);
    at('crank').setAttribute('d', `M100 246L${px} ${py}`);
    const gas = at('gas');
    gas.setAttribute('height', Math.max(0, top - 66));
    gas.setAttribute('fill', ['#1c6fb8', '#7a5ac8', '#ff9a3d', '#5b6170'][stroke]);
    gas.setAttribute('opacity', stroke === 2 ? 0.95 - 0.4 * ((angle % Math.PI) / Math.PI) : 0.55);
    at('in').setAttribute('transform', `translate(0 ${stroke === 0 ? 11 * lift : 0})`);
    at('out').setAttribute('transform', `translate(0 ${stroke === 3 ? 11 * lift : 0})`);
    at('spark').setAttribute('opacity', stroke === 2 && angle % Math.PI < 0.6 ? 1 : 0);
    if (stroke !== told) {
      told = stroke;
      text.textContent = words[`st${stroke + 1}_p`];
      buttons.forEach((b, i) => b.setAttribute('aria-pressed', i === stroke));
    }
  }
  (function run(now) {
    if (!on) return;
    if (!held) { angle = (angle + Math.min(now - before, 50) * 0.00085) % (4 * Math.PI); draw(); }
    before = now;
    requestAnimationFrame(run);
  })(before);
  draw();
  stop = () => { on = false; };
}

// ---- What it may do
const ACCESS = { off: ['yes', 'no', 'no', 'no', 'no'], ask: ['yes', 'yes', 'yes', 'asks', 'asks'], on: ['yes', 'yes', 'yes', 'yes', 'asks'] };
const FACES = { off: 'muted', ask: 'listening', on: 'speaking' };
function choose() {
  const mine = $('#pick input:checked').value;
  $('#means').textContent = words[`${mine}_p`];
  safe.dataset.orb = FACES[mine];
  all('[data-right]').forEach((b, i) => { b.className = ACCESS[mine][i]; b.textContent = words[ACCESS[mine][i]]; });
}
$('#pick').onchange = choose;
choose();

$('#copy').onclick = async (e) => {
  try { await navigator.clipboard.writeText($('#cmd').textContent); e.target.textContent = words.copied; }
  catch { getSelection().selectAllChildren($('#cmd')); }
  setTimeout(() => { e.target.textContent = words.copy; }, 2000);
};
