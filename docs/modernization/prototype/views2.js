// Settings, desktop surfaces and the test bench.
const mod = () => (S.os === 'mac' ? '⌘' : 'Ctrl+');
const quickKey = () => (S.os === 'mac' ? '⌥ Space' : 'Alt+Space');
const SECTIONS = ['sGeneral', 'sAssistant', 'sVoice', 'sControl', 'sMemory', 'sMore'];

function settingsHTML() {
  const s = S.set, row = (title, sub, control) => `<li><div class="grow"><span>${L(title)}</span>${sub ? `<small>${L(sub)}</small>` : ''}</div>${control}</li>`;
  const flip = (k, title, sub) => row(title, sub, sw(`set:${k}`, s[k], L(title)));
  const choose = (k, title, sub, options) => row(title, sub, pick(k, s[k], options.map(([v, l]) => [v, L(l)]), L(title)));
  const text = (k, title, sub) => row(title, sub, `<input class="f" id="${k}" data-set="${k}" value="${esc(s[k])}" aria-label="${L(title)}">`);
  const sys = ['Same as the system', 'Как в системе', 'Tizimdagidek'];
  const body = {
    sGeneral: [
      row(TEXT.bLang, null, pick('lang', String(S.lang), [['0', 'English'], ['1', 'Русский'], ['2', 'Oʻzbekcha']], T('bLang'))),
      row(TEXT.bTheme, null, seg('theme', S.theme, [['auto', T('auto')], ['light', T('light')], ['dark', T('dark')]], T('bTheme'))),
      flip('login', ['Start with the computer', 'Запускать вместе с компьютером', 'Kompyuter bilan birga ishga tushsin']),
      flip('tray', S.os === 'mac' ? ['Show in the menu bar', 'Показывать в строке меню', 'Menyu satrida koʻrsatish'] : ['Keep running when the window is closed', 'Работать, когда окно закрыто', 'Oyna yopilganda ham ishlasin']),
    ],
    sAssistant: [
      text('name', ['Assistant’s name', 'Имя ассистента', 'Yordamchi ismi']),
      text('me', ['Your name', 'Ваше имя', 'Sizning ismingiz']),
      choose('engine', ['Where it thinks', 'Где он думает', 'Qayerda ishlaydi'], s.engine === 'cloud' ? ['Your words are sent to Google.', 'Ваши слова отправляются в Google.', 'Soʻzlaringiz Googlega yuboriladi.'] : ['Nothing leaves this computer. Answers are slower.', 'Ничего не покидает компьютер. Отвечает медленнее.', 'Hech narsa kompyuterdan chiqmaydi. Javoblar sekinroq.'], [['cloud', 'Google Gemini'], ['local', ['On this computer', 'На этом компьютере', 'Shu kompyuterda']]]),
      choose('style', ['Style', 'Манера', 'Uslub'], null, [['short', ['Short and direct', 'Коротко и по делу', 'Qisqa va aniq']], ['warm', ['Friendly', 'Дружелюбно', 'Doʻstona']], ['full', ['Detailed', 'Подробно', 'Batafsil']]]),
      `<li><div class="grow" style="flex-basis:100%"><label for="wish">${L(['Anything it should always remember to do', 'О чём ему всегда помнить', 'Doim nimalarga amal qilsin'])}</label><textarea class="f" id="wish" data-set="wish" rows="2" style="margin-top:6px">${L(s.wish)}</textarea></div></li>`,
    ],
    sVoice: [
      choose('voice', ['Voice', 'Голос', 'Ovoz'], null, [['charon', 'Charon'], ['kore', 'Kore'], ['puck', 'Puck']]),
      choose('mic', ['Microphone', 'Микрофон', 'Mikrofon'], S.micMuted ? TEXT.micOff : null, [['sys', sys], ['usb', ['USB microphone', 'USB-микрофон', 'USB mikrofon']]]),
      choose('out', ['Speaker', 'Динамик', 'Karnay'], null, [['sys', sys], ['head', ['Headphones', 'Наушники', 'Quloqchin']]]),
      choose('wake', ['How to start talking', 'Как начать разговор', 'Suhbat qanday boshlansin'], s.wake === 'word' ? ['Say “Hey Jarvis”. The word is recognised on this computer.', 'Скажите «Hey Jarvis». Слово распознаётся на этом компьютере.', '«Hey Jarvis» deng. Soʻz shu kompyuterda aniqlanadi.'] : null, [['word', ['By name', 'По имени', 'Ismi bilan']], ['key', ['Hold a key', 'Удерживать клавишу', 'Tugmani bosib turish']], ['click', ['Button only', 'Только кнопкой', 'Faqat tugma bilan']]]),
    ],
    sControl: [
      row(['Computer control', 'Управление компьютером', 'Kompyuterni boshqarish'], { off: ['JARVIS can’t use the mouse, keyboard or screen.', 'JARVIS не может пользоваться мышью, клавиатурой и экраном.', 'JARVIS sichqoncha, klaviatura va ekrandan foydalana olmaydi.'], ask: ['JARVIS asks once for each task.', 'JARVIS спрашивает один раз на каждую задачу.', 'JARVIS har bir ish uchun bir marta soʻraydi.'], on: ['Works without asking. Sending and deleting still ask.', 'Работает без вопросов. Перед отправкой и удалением всё равно спросит.', 'Soʻramasdan ishlaydi. Yuborish va oʻchirishdan oldin baribir soʻraydi.'] }[s.control],
        seg('control', s.control, [['off', L(['Off', 'Выкл.', 'Oʻchiq'])], ['ask', L(['Ask', 'Спрашивать', 'Soʻrasin'])], ['on', L(['On', 'Вкл.', 'Yoqiq'])]], T('bControl'))),
      flip('lock', ['Lock JARVIS with a password', 'Защитить JARVIS паролем', 'JARVISni parol bilan qulflash']),
      flip('phone', ['Phone and Telegram', 'Телефон и Telegram', 'Telefon va Telegram'], ['Can send requests and stop work. Can’t approve sensitive actions.', 'Можно давать задания и останавливать. Одобрять важное нельзя.', 'Topshiriq berish va toʻxtatish mumkin. Muhim ishlarni tasdiqlab boʻlmaydi.']),
    ],
    sMemory: [flip('remember', ['Remember useful facts', 'Запоминать полезное', 'Foydali maʼlumotlarni eslab qolish'], ['See and correct them in Library.', 'Посмотреть и исправить можно в Библиотеке.', 'Ularni Kutubxonada koʻrish va tuzatish mumkin.'])],
    sMore: [
      flip('quickOn', TEXT.quick, [`Opens over any window with ${quickKey()}.`, `Открывается поверх любого окна: ${quickKey()}.`, `Istalgan oyna ustida ochiladi: ${quickKey()}.`]),
      flip('greet', ['Greet me when I come back', 'Встречать, когда я возвращаюсь', 'Qaytganimda kutib olsin']),
    ],
  };
  const adv = [
    choose('country', ['Country', 'Страна', 'Mamlakat'], null, [['auto', ['Detected: Uzbekistan', 'Определено: Узбекистан', 'Aniqlangan: Oʻzbekiston']], ['kz', ['Kazakhstan', 'Казахстан', 'Qozogʻiston']]]),
    choose('quiet', ['Quiet hours', 'Тихие часы', 'Sokin soatlar'], null, [['auto', sys], ['night', '22:00–7:00']]),
    choose('folder', ['Project folder', 'Папка проектов', 'Loyihalar jildi'], null, [['auto', ['Documents / JARVIS', 'Документы / JARVIS', 'Hujjatlar / JARVIS']], ['other', ['Another folder', 'Другая папка', 'Boshqa jild']]]),
    flip('dev', ['Developer mode', 'Режим разработчика', 'Dasturchi rejimi']),
  ];
  return `<div class="page"><div class="in"><h1>${T('settings')}</h1><p style="margin:4px 0 26px"><small>${T('saved')}</small></p><nav class="jump" aria-label="${T('settings')}">${SECTIONS.map((k) => btn(`jump:${k}`, T(k), 'text')).join('')}</nav>
    ${SECTIONS.map((k) => `<section class="group" id="${k}"><h2>${T(k)}</h2><ul class="set">${body[k].join('')}</ul></section>`).join('')}
    <details class="group" id="adv" ${S.advanced ? 'open' : ''}><summary>${T('advanced')}</summary><p style="margin-bottom:10px"><small>${T('advText')}</small></p><ul class="set">${adv.join('')}</ul></details></div></div>`;
}

/* ---------- window frame, desktop ---------- */
const PLACES = ['talk', 'activity', 'library', 'extensions', 'settings'];
function navHTML() {
  const waiting = S.items.some((m) => m.ask && !m.answer && m.shown === undefined);
  const count = { activity: S.tasks.length || '', talk: waiting && S.place !== 'talk' ? '1' : '' };
  return PLACES.map((p, i) => `<button class="n" data-a="go:${p}" ${S.place === p ? 'aria-current="page"' : ''} title="${T(p)} (${mod()}${i + 1})">${icon(p)}<span class="w">${T(p)}</span>${count[p] ? `<span class="count">${count[p]}</span>` : ''}</button>`).join('')
    + `<div class="state ${S.status === 'idle' ? '' : 'busy'}">${S.status !== 'idle' || S.tasks.length ? `<button class="b stopall" data-a="stopAll" title="${T('stopAll')}" aria-label="${T('stopAll')}">${icon('stop')}<span class="w">${T('stopAll')}</span></button>` : ''}${lineHTML()}<span class="w" id="word" role="status">${T(S.offline && !S.local ? 'offline' : S.status)}</span></div>`;
}
const chromeHTML = () => `<div class="t">${logo}<span>JARVIS</span></div><div class="c"><button class="n" data-a="minimize" aria-label="${T('minimize')}">${icon('min')}</button><button class="m" data-a="maximize" aria-label="${T('maximize')}">${icon('max')}</button><button class="x" data-a="closeWin" aria-label="${T('close')}">${icon('x')}</button></div>`;
const clock = () => new Date().toLocaleTimeString(['en-GB', 'ru-RU', 'ru-RU'][S.lang], { hour: '2-digit', minute: '2-digit' });
const trayBtn = () => `<button class="ico" data-a="tray" aria-label="JARVIS, ${T(S.status)}" title="JARVIS, ${T(S.status)}" aria-expanded="${S.menu === 'tray'}">${logo}</button>`;
function sysbarHTML() {
  if (S.os === 'mac') return `<b>JARVIS</b>${[['File', 'Файл', 'Fayl'], ['Edit', 'Правка', 'Tahrir'], ['View', 'Вид', 'Koʻrinish'], ['Window', 'Окно', 'Oyna'], ['Help', 'Справка', 'Yordam']].map((m) => `<i style="font-style:normal">${L(m)}</i>`).join('')}<span class="gap"></span>${trayBtn()}<span>${clock()}</span>`;
  if (S.os === 'linux') return `<b>${L(['Activities', 'Обзор', 'Sharh'])}</b><span class="gap"></span>${trayBtn()}<span>${clock()}</span>`;
  return '';
}
function dockHTML() {
  if (S.os === 'linux') return '';
  return `<button class="app run" data-a="showWin" aria-label="${T('showJarvis')}" title="${T('showJarvis')}"><svg viewBox="0 0 20 20" width="26" height="26">${logo.replace(/^<svg[^>]*>|<\/svg>$/g, '')}</svg></button><button class="app run" data-a="minimize" aria-label="Budget.xlsx" title="Budget.xlsx">${icon('file')}</button>${S.os === 'win' ? `<div class="right">${trayBtn()}<span>${clock()}</span></div>` : ''}`;
}
function menuHTML() {
  if (S.menu !== 'tray') return '';
  const item = (a, pic, l) => `<button role="menuitem" data-a="${a}">${icon(pic)}${l}</button>`;
  return `<div class="menu" id="menu" role="menu" style="right:10px;${S.os === 'win' ? 'bottom:52px' : 'top:32px'}"><small style="display:block;padding:8px 10px;max-width:230px">${T('tray')}</small>${item('showWin', 'talk', T('showJarvis'))}${item('trayTalk', 'mic', T('speak'))}${item('quick', 'find', T('quick'))}${item('stopAll', 'stop', T('stopAll'))}</div>`;
}
const sum = () => ROWS.reduce((n, r, i) => n + (i ? r[1] : S.venue), 0);
function sheetHTML() {
  return `<header>Budget.xlsx</header><table><tbody>${ROWS.map(([n, v], i) => `<tr><td>${L(n)}</td><td id="c${i}">${num(i ? v : S.venue)}</td></tr>`).join('')}<tr><td>${L(['Total', 'Итого', 'Jami'])}</td><td id="total">${num(sum())}</td></tr></tbody></table>`;
}
function controlHTML() {
  const c = S.cc;
  if (!c) return '';
  if (c.stage === 'off') return `<p>${T('ccOff')}</p><div class="go">${btn('ccSetting', T('ccSet'), 'main')}${btn('ccClose', T('close'))}</div>`;
  if (c.stage === 'ask') return `<h2>${T('ccAsk')}</h2><p>${L(['Change the venue amount to 4,200 and check the total.', 'Изменить сумму за площадку на 4 200 и проверить итог.', 'Joy summasini 4 200 ga oʻzgartirish va jamini tekshirish.'])}</p><div class="go">${btn('ccAllow', T('allowTask'), 'main')}${btn('ccClose', T('notNow'))}</div>`;
  if (c.stage === 'done' || c.stage === 'stopped') return `<div class="row"><div class="grow">${T(c.stage === 'done' ? 'ccDone' : 'ccStopped')}</div>${c.stage === 'done' ? btn('ccUndo', T('undo')) : ''}${btn('showWin', T('showJarvis'))}${ico('ccClose', 'x', T('close'))}</div>`;
  const held = c.stage === 'paused';
  return `${lineHTML()}<div class="row"><div class="grow"><b style="font-weight:600">${held ? T(c.mouse ? 'ccMouse' : 'paused') : T('ccIn')}</b><small id="ccStep">${c.i + 1}/${STEPS.length} · ${L(STEPS[c.i].text)}</small></div><div class="acts">${btn(held ? 'ccResume' : 'ccPause', T(held ? 'resume' : 'pause'))}${btn('ccStop', `${T('stop')} <small style="color:inherit">Esc</small>`, 'bad')}</div></div>`;
}
function quickHTML() {
  const q = S.quick;
  if (!q) return '';
  return `<form id="qform"><input id="qtext" autocomplete="off" aria-label="${T('quickAsk')}" placeholder="${T('quickAsk')}" value="${esc(q.text)}"></form>${lineHTML()}${q.answer ? `<p role="status">${L(q.answer)}</p>` : ''}
    <div class="foot"><small>${S.away ? `${T('sees')}: Budget.xlsx` : ''}</small>${q.answer ? btn('quickOpen', T('openIn')) : S.away && !q.busy ? btn('quickIdea', L(QUICK.q), 'text') : ''}${ico('quickClose', 'x', T('close'))}</div>`;
}

/* ---------- test bench ---------- */
function benchHTML() {
  const f = (id, label, options, now) => `<label>${T(label)}<select id="b_${id}" data-bench="${id}">${options.map(([v, l]) => `<option value="${v}" ${String(now) === v ? 'selected' : ''}>${l}</option>`).join('')}</select></label>`;
  return `<b>${T('bTitle')}</b>${f('show', 'bShow', [['', '…'], ['window', T('bWindow')], ['quick', T('quick')], ['control', T('bControl')], ['remote', T('bRemote')], ['mic', (S.micMuted ? '✓ ' : '') + T('bMic')], ['net', (S.offline ? '✓ ' : '') + T('bOff')]], '')}
    ${f('os', 'bSystem', [['win', 'Windows'], ['mac', 'macOS'], ['linux', 'Linux']], S.os)}${f('theme', 'bTheme', [['auto', T('auto')], ['light', T('light')], ['dark', T('dark')]], S.theme)}
    ${f('width', 'bSize', [['full', T('full')], ['820', '820'], ['420', '420']], S.width)}${f('zoom', 'bText', [['1', '100%'], ['1.5', '150%'], ['2', '200%']], S.zoom)}${f('lang', 'bLang', [['0', 'English'], ['1', 'Русский'], ['2', 'Oʻzbekcha']], S.lang)}`;
}
