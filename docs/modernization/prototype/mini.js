// The compact assistant: the first thing a person sees, and all of JARVIS most of the time.
const ASKS_WHERE = /show me|where|how do|покажи|где|как |koʻrsat|ko'rsat|qayer|qanday/i;
const busyCC = () => ['run', 'paused'].includes(S.cc?.stage);
const live = () => S.live || busyCC();

function progressHTML(c) {
  return `<div class="steps" role="progressbar" aria-valuemin="0" aria-valuemax="${c.steps.length}" aria-valuenow="${c.i + 1}" aria-label="${T('working')}">${c.steps.map((_, i) => `<i class="${i < c.i ? 'was' : i === c.i ? 'is' : ''}"></i>`).join('')}</div>`;
}
function miniBody() {
  const m = S.mini, c = S.cc;
  if (S.micMuted && S.voice) return `<p><b>${T('micOff')}</b></p><p><small>${T('micHelp')}</small></p><div class="go">${btn('micFix', T('micFix'), 'main')}</div>`;
  if (c?.stage === 'off') return `<p>${T('ccOff')}</p><div class="go">${btn('ccSetting', T('ccSet'), 'main')}${btn('ccClose', T('close'))}</div>`;
  if (c?.stage === 'ask') return `<p><b>${T('ccAsk')}</b></p><p><small>${T('ccScope')}</small></p><div class="go">${btn('ccAllow', T('allowTask'), 'main')}${btn('ccClose', T('notNow'))}</div>`;
  if (busyCC()) {
    const held = c.stage === 'paused';
    return `<p class="now"><b>${held ? T(c.mouse ? 'ccMouse' : 'paused') : L(c.steps[c.i].text)}</b></p>${progressHTML(c)}<div class="go">${btn(held ? 'ccResume' : 'ccPause', T(held ? 'resume' : 'pause'), held ? 'main' : '')}${btn('ccStop', `${T('stop')} <small>Esc</small>`, 'bad')}${c.steered || held ? '' : btn('steer', L(STEER.say), 'text')}</div>`;
  }
  if (c?.stage === 'done') return `<p role="status">${icon('check')}<b>${T('ccDone')}</b></p><div class="go">${btn('ccUndo', T('undo'))}${btn('ccClose', T('hide'), 'text')}</div>`;
  if (c?.stage === 'stopped') return `<p role="status">${T('ccStopped')}</p><div class="go">${btn('ccClose', T('hide'), 'text')}</div>`;
  if (m.guide) return `<p role="status">${L(GUIDE.text)}</p><div class="go">${btn('guideDo', L(GUIDE.act))}${btn('guideEnd', T('clear'), 'text')}</div>`;
  if (S.voice) return `<p class="heard" id="vsaid">${esc(S.voice.said) || T('sayIt')}</p>${S.status === 'speaking' ? `<div class="go">${btn('interrupt', T('interrupt'))}</div>` : ''}`;
  if (m.ask) return askHTML(S.items[m.ask - 1], m.ask - 1);
  if (m.out) return `<p role="status">${L(m.out)}</p><div class="go">${btn('miniMore', T('openIn'), 'text')}</div>`;
  if (m.busy) return '';
  if (m.hello) return `<p><b>${T('hello')}</b></p><p><small>${T('helloMore')}</small></p><div class="tries">${MINI_IDEAS.map((k) => btn(`try:${k}`, L(TRY[k]))).join('')}</div>`;
  return '';
}
function miniHTML() {
  const m = S.mini, name = `JARVIS, ${T(S.offline && !S.local ? 'offline' : S.status)}`;
  const orb = `<button class="face" data-a="orb" aria-label="${name}. ${T(S.voice ? 'endVoice' : 'speak')}" title="${T(S.voice ? 'endVoice' : 'speak')}">${orbHTML()}</button>`;
  if (!m.open) return orb + (live() || S.status !== 'idle' ? `<span class="word">${T(S.status)}</span>` : '');
  const body = miniBody(), busy = S.status !== 'idle' || busyCC();
  return `<div class="bar1">${orb}<form id="mform"><label class="word" for="mtext">${T(S.offline && !S.local ? 'offline' : S.status)}${live() ? ` · ${T('sees')}: Budget` : ''}</label>
      <input id="mtext" autocomplete="off" placeholder="${T(busyCC() ? 'addMore' : 'sayType')}" value="${esc(m.text)}"></form>
    <button class="ico ${S.voice ? 'lit' : ''}" data-a="mic" aria-pressed="${!!S.voice}" aria-label="${T('speak')}" title="${T('speak')}">${icon(S.micMuted ? 'micoff' : 'mic')}</button>
    <button class="ico ${S.live ? 'lit' : ''}" data-a="live" aria-pressed="${S.live}" aria-label="${T('liveBtn')}" title="${T('liveBtn')}">${icon('live')}</button>
    ${busy && !busyCC() && S.status !== 'needs' ? ico('stopAll', 'stop', T('stopAll')) : ''}${ico('full1', 'grow', T('showJarvis'))}${ico('fold', 'fold', T('hide'))}</div>${body ? `<div class="body">${body}</div>` : ''}`;
}
function drawMini() {
  const box = $('#mini'), win = !S.away;
  box.className = `${S.mini.open ? 'open' : ''}${win ? ' behind' : ''}`;
  put(box, win ? '' : miniHTML());
  setOrbs(S.offline && !S.local ? 'offline' : S.cc?.stage === 'paused' ? 'paused' : S.status, box);
  $('#stage').classList.toggle('seen', live());
}

/* ---------- requests in the compact assistant ---------- */
function miniAsk(text) {
  const words = text.trim(), m = S.mini;
  if (!words) return;
  m.text = ''; m.hello = false; m.out = null; m.ask = 0;
  if (busyCC()) { steer(words); return; }
  if (S.voice) { cancel('voice'); S.voice = null; }
  S.items.push({ me: 1, text: words });
  if (ASKS_WHERE.test(words)) return guide();
  const kind = Object.keys(WORDS).find((k) => WORDS[k].test(words));
  if (/how much|left|сколько|остал|qancha|qoldi/i.test(words)) return miniReply({ text: QUICK.a(num(9000 - sum())) });
  if (kind === 'sheet') return openControl();
  miniReply(copy(REPLY[kind || 'other']));
}
function miniReply(answer) {
  S.mini.busy = 1; status('thinking'); drawMini();
  later(() => {
    S.items.push(answer); S.mini.busy = 0;
    if (answer.ask) { S.mini.ask = S.items.length; rest(); } else { S.mini.out = answer.text; if (S.set.reply === 'speak') { status('speaking'); later(rest, 2600, 'talk'); } else rest(); }
    drawMini();
  }, 900, 'talk');
}

/* ---------- showing instead of doing ---------- */
function guide() {
  S.mini.guide = 1; S.items.push({ text: GUIDE.text }); show(true); rest(); drawMini(); drawMarks();
}

/* ---------- working on the computer ---------- */
function openControl() {
  cancel('cc'); show(true); S.mini = { open: true, text: '' }; S.venue = ROWS[0][1]; S.bold = S.pop = false; drawSheet();
  const go = S.set.control === 'on' || (S.set.control === 'ask' && S.live);
  S.cc = { stage: go ? 'run' : S.set.control === 'off' ? 'off' : 'ask', i: 0, steps: copy(STEPS) };
  if (go) runControl(); else { rest(); drawMini(); $('#mini .go button')?.focus(); }
}
function runControl() {
  const c = S.cc, step = c.steps[c.i];
  c.stage = 'run'; c.mouse = false; c.since = Date.now(); status('working');
  if (step.pop) S.pop = true;
  if (step.type) S.venue = ROWS[0][2];
  if (step.bold) S.bold = true;
  drawSheet(); drawMini(); drawMarks();
  later(() => {
    if (step.pop) { S.pop = false; drawSheet(); }
    if (c.i + 1 < c.steps.length) { c.i += 1; runControl(); return; }
    c.stage = 'done';
    addDone(['Changed the venue amount to 4,200', 'Изменил сумму за площадку на 4 200', 'Joy summasi 4 200 ga oʻzgartirildi'], ['Budget.xlsx. It was 4,000.', 'Budget.xlsx. Было 4 000.', 'Budget.xlsx. Avval 4 000 edi.'], 'sheet');
    S.items.push({ text: TEXT.ccDone });
    if (S.set.reply === 'speak' || S.set.reply === 'talk') { S.status = 'speaking'; later(rest, 2400, 'talk'); } else rest();
    drawNav(); drawMini(); drawMarks();
  }, { calm: 3000, normal: 1900, fast: 1000 }[S.set.speed], 'cc');
}
function steer(words) {
  const c = S.cc; c.steered = 1;
  if (/stop|cancel|стоп|останов|отмен|toʻxta|to'xta/i.test(words)) return stopControl();
  c.steps.push(copy(STEER.step)); drawMini();
}
function pauseControl(mouse) { if (S.cc?.stage !== 'run') return; cancel('cc'); S.cc.stage = 'paused'; S.cc.mouse = mouse; rest(); drawMini(); drawMarks(); }
function stopControl() { if (!S.cc) return; cancel('cc'); S.cc.stage = 'stopped'; S.live = false; S.pop = false; rest(); drawSheet(); drawMini(); drawMarks(); }
function endControl() { cancel('cc'); S.cc = null; S.pop = false; rest(); drawSheet(); drawMini(); drawMarks(); }

function drawMarks() {
  const box = $('#marks'), c = S.cc, showing = S.mini.guide && S.away;
  if (!showing && !busyCC()) { box.innerHTML = ''; return; }
  const base = $('#stage').getBoundingClientRect(), step = showing ? { at: 'chart' } : c.steps[c.i];
  const place = (el) => { const r = el.getBoundingClientRect(); return { x: r.left - base.left, y: r.top - base.top, w: r.width, h: r.height }; };
  const t = place($(`#${step.at}`) || $('#sheet'));
  if (box.dataset.kind !== (showing ? 'show' : 'do') || !box.children.length) {
    box.dataset.kind = showing ? 'show' : 'do';
    box.innerHTML = showing ? `<i></i><span class="hint">${L(GUIDE.tip)}</span>` : '<i></i><svg viewBox="0 0 24 24"><path d="M5 3l13 8-6 1.5L9 19z"/></svg>';
  }
  const [mark, other] = box.children;
  mark.style.cssText = `left:${t.x - 3}px;top:${t.y - 3}px;width:${t.w + 6}px;height:${t.h + 6}px`;
  mark.hidden = step.at === 'sheet';
  other.style.cssText = showing ? `left:${Math.max(8, t.x + t.w - 220)}px;top:${t.y + t.h + 12}px` : `left:${t.x + t.w * 0.6}px;top:${t.y + Math.min(t.h * 0.6, 120)}px`;
}
