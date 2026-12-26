// Made-up content, [English, Russian, Uzbek]. Every action maps to a tool JARVIS has or has planned.
const THREAD = [
  { me: 1, text: ['What’s left before Friday’s demo?', 'Что осталось сделать до демо в пятницу?', 'Juma kungi demogacha nima qoldi?'] },
  { text: ['Three things. The slides are finished, but the rehearsal clashes with your call.', 'Три вещи. Слайды готовы, но репетиция пересекается с вашим звонком.', 'Uchta ish. Slaydlar tayyor, lekin repetitsiya qoʻngʻirogʻingiz bilan bir vaqtga tushib qolgan.'],
    list: [
      [['Rehearsal', 'Репетиция', 'Repetitsiya'], ['Thursday 14:00, clashes with a call', 'четверг, 14:00, пересекается со звонком', 'payshanba 14:00, qoʻngʻiroq bilan bir vaqtda']],
      [['Venue', 'Площадка', 'Joy'], ['not confirmed yet', 'ещё не подтверждена', 'hali tasdiqlanmagan']],
      [['Handout', 'Раздатка', 'Tarqatma'], ['draft in Demo folder', 'черновик в папке «Демо»', '«Demo» jildida qoralama']]] },
  { me: 1, text: ['Move the rehearsal to 16:00 and tell Dilnoza', 'Перенеси репетицию на 16:00 и сообщи Дильнозе', 'Repetitsiyani 16:00 ga koʻchir va Dilnozaga ayt'] },
  { text: ['The rehearsal is now on Thursday at 16:00. Here is the message for Dilnoza.', 'Репетиция теперь в четверг в 16:00. Вот письмо для Дильнозы.', 'Repetitsiya endi payshanba kuni 16:00 da. Mana Dilnozaga xat.'], did: ['Calendar changed', 'Календарь изменён', 'Kalendar oʻzgartirildi'], ask: 'mail' },
];
const ASK = {
  mail: { title: ['Send this email?', 'Отправить это письмо?', 'Shu xat yuborilsinmi?'], to: 'Dilnoza Karimova', subject: ['Rehearsal moved', 'Репетиция перенесена', 'Repetitsiya koʻchirildi'],
    body: ['Hi Dilnoza, the rehearsal is now on Thursday at 16:00, same room.', 'Привет, Дильноза! Репетиция теперь в четверг в 16:00, в той же комнате.', 'Salom, Dilnoza! Repetitsiya endi payshanba kuni 16:00 da, oʻsha xonada.'], yes: 'send', no: 'dont', yesDone: 'sent', noDone: 'notSent', trust: 1 },
  trash: { title: ['Move 3 files to Trash?', 'Переместить 3 файла в корзину?', '3 ta fayl savatga tashlansinmi?'], files: ['export-old.csv', 'export-old-2.csv', 'export-test.csv'], yes: 'trash', no: 'keep', yesDone: 'trashed', noDone: 'kept', always: 1, danger: 1 },
};
const IDEAS = [
  { k: 'mail', text: ['Write to Dilnoza that I’m running late', 'Напиши Дильнозе, что я опаздываю', 'Dilnozaga kechikayotganimni yoz'] },
  { k: 'sheet', text: ['Fix the venue total in the budget', 'Исправь сумму за площадку в бюджете', 'Byudjetda joy summasini toʻgʻrila'] },
  { k: 'trash', text: ['Delete the old exports', 'Удали старые выгрузки', 'Eski eksport fayllarini oʻchir'] },
  { k: 'weather', text: ['Will it rain in Tashkent tomorrow?', 'Завтра в Ташкенте будет дождь?', 'Ertaga Toshkentda yomgʻir yogʻadimi?'] },
];
const REPLY = {
  mail: { text: ['Here is the message. I’ll send it when you agree.', 'Вот письмо. Отправлю, когда вы согласитесь.', 'Mana xat. Rozi boʻlsangiz, yuboraman.'], ask: 'mail' },
  trash: { text: ['I found three exports nobody has opened since October.', 'Нашёл три выгрузки, которые не открывали с октября.', 'Oktyabrdan beri ochilmagan uchta eksport faylini topdim.'], ask: 'trash' },
  weather: { text: ['No rain expected. It stays dry and cool, so a light coat is enough.', 'Дождя не ожидается. Сухо и прохладно, хватит лёгкого пальто.', 'Yomgʻir kutilmayapti. Quruq va salqin, yengil palto yetarli.'], list: [[['Morning', 'Утро', 'Ertalab'], '2°'], [['Day', 'День', 'Kunduzi'], '9°'], [['Evening', 'Вечер', 'Kechqurun'], '4°']] },
  file: { text: ['I’ve read the file. It covers the demo plan: goals, order of speakers and open questions. What do you need from it?', 'Файл прочитан. Это план демо: цели, порядок выступлений и открытые вопросы. Что из него нужно?', 'Faylni oʻqib chiqdim. Unda demo rejasi bor: maqsadlar, chiqish tartibi va ochiq savollar. Nima kerak?'] },
  other: { text: ['This is a prototype, so I only know a few answers. Try the email, the budget, the old exports or the weather.', 'Это макет, поэтому я знаю всего несколько ответов. Попробуйте письмо, бюджет, старые выгрузки или погоду.', 'Bu maket, shuning uchun bir nechta javobni bilaman, xolos. Xat, byudjet, eski eksportlar yoki ob-havoni sinab koʻring.'] },
};
const WORDS = { mail: /mail|letter|write to|messag|письм|напиш|сообщ|xat|yoz/i, sheet: /budget|sheet|venue|бюдж|таблиц|площад|byudjet|jadval|joy/i, trash: /delet|trash|export|удал|корзин|выгруз|oʻchir|o['‘’`]chir|savat|eksport/i, weather: /weather|rain|погод|дожд|havo|yomg/i };

const TASKS = [
  { id: 1, title: ['Comparing three venues', 'Сравниваю три площадки', 'Uchta joyni solishtiryapman'], step: ['Reading prices, 2 of 3', 'Читаю цены, 2 из 3', 'Narxlarni oʻqiyapman, 2 / 3'], p: 58 },
  { id: 2, title: ['Transcribing the lecture', 'Расшифровываю лекцию', 'Maʼruzani matnga aylantiryapman'], step: ['24 minutes left in the recording', 'Осталось 24 минуты записи', 'Yozuvning 24 daqiqasi qoldi'], p: 71 },
];
const PLANS = [
  { title: ['Morning brief', 'Утренняя сводка', 'Tonggi xulosa'], when: ['Weekdays at 8:30', 'По будням в 8:30', 'Ish kunlari 8:30 da'], on: 1 },
  { title: ['Drink water', 'Выпить воды', 'Suv ichish'], when: ['Every 90 minutes while you work', 'Каждые 90 минут во время работы', 'Ish paytida har 90 daqiqada'], on: 0 },
];
const DONE = [
  { id: 11, time: '14:32', title: ['Moved the rehearsal to 16:00', 'Перенёс репетицию на 16:00', 'Repetitsiya 16:00 ga koʻchirildi'], more: ['Calendar. It was Thursday 14:00.', 'Календарь. Было: четверг, 14:00.', 'Kalendar. Avval: payshanba 14:00.'], undo: 1 },
  { id: 12, time: '13:05', title: ['Renamed 12 photos', 'Переименовал 12 фото', '12 ta rasm nomi oʻzgartirildi'], more: ['Pictures / Demo. Names now start with the date.', 'Изображения / Демо. Имена начинаются с даты.', 'Rasmlar / Demo. Nomlar sana bilan boshlanadi.'], undo: 1 },
  { id: 13, time: '12:48', title: ['Refused to shut down the computer', 'Не стал выключать компьютер', 'Kompyuter oʻchirilmadi'], more: ['Asked from Telegram. This needs approval at the computer.', 'Запрос из Telegram. Нужно подтверждение за компьютером.', 'Telegram orqali soʻralgan. Kompyuter oldida tasdiqlash kerak.'], blocked: 1 },
  { id: 14, time: '11:20', title: ['Sent an email to Timur', 'Отправил письмо Тимуру', 'Temurga xat yuborildi'], more: ['You approved it at 11:19.', 'Вы одобрили в 11:19.', 'Siz 11:19 da tasdiqlagansiz.'] },
  { id: 15, time: '09:02', title: ['Turned the volume down to 40%', 'Убавил громкость до 40%', 'Ovoz 40% gacha pasaytirildi'], more: ['It was 75%.', 'Было 75%.', 'Avval 75% edi.'], undo: 1 },
];
const SHELF = [
  { id: 21, kind: 'memory', title: ['You prefer meetings after 11:00', 'Вы предпочитаете встречи после 11:00', 'Uchrashuvlarni 11:00 dan keyin afzal koʻrasiz'], sub: ['Learned on 3 December', 'Запомнил 3 декабря', '3-dekabrda eslab qolingan'] },
  { id: 22, kind: 'file', title: 'Demo-plan.docx', sub: ['Documents / Demo, today', 'Документы / Демо, сегодня', 'Hujjatlar / Demo, bugun'] },
  { id: 23, kind: 'talk', title: ['Friday demo', 'Демо в пятницу', 'Juma kungi demo'], sub: ['Today, 4 messages', 'Сегодня, 4 сообщения', 'Bugun, 4 ta xabar'] },
  { id: 24, kind: 'memory', title: ['Dilnoza runs the events team', 'Дильноза руководит командой мероприятий', 'Dilnoza tadbirlar jamoasini boshqaradi'], sub: ['You said so on 28 November', 'Вы сказали 28 ноября', '28-noyabrda aytgansiz'] },
  { id: 25, kind: 'file', title: 'Budget.xlsx', sub: ['Documents / Demo, yesterday', 'Документы / Демо, вчера', 'Hujjatlar / Demo, kecha'] },
  { id: 26, kind: 'talk', title: ['Choosing a laptop', 'Выбор ноутбука', 'Noutbuk tanlash'], sub: ['12 December, 18 messages', '12 декабря, 18 сообщений', '12-dekabr, 18 ta xabar'] },
  { id: 27, kind: 'file', title: 'Lecture-05.mp3', sub: ['Lectures, 11 December', 'Лекции, 11 декабря', 'Maʼruzalar, 11-dekabr'] },
  { id: 28, kind: 'memory', title: ['Answer briefly unless asked for detail', 'Отвечать кратко, если не просят подробностей', 'Batafsil soʻralmasa, qisqa javob berish'], sub: ['Your instruction', 'Ваше указание', 'Sizning koʻrsatmangiz'] },
];
const APPS = [
  { id: 'mail', name: 'Gmail', on: 1, can: ['read and draft mail', 'читать почту и готовить письма', 'xatlarni oʻqish va qoralama yozish'], asks: ['before sending', 'перед отправкой', 'yuborishdan oldin'] },
  { id: 'cal', name: ['Calendar', 'Календарь', 'Kalendar'], on: 1, can: ['read and change events', 'читать и менять события', 'tadbirlarni koʻrish va oʻzgartirish'], asks: ['before deleting', 'перед удалением', 'oʻchirishdan oldin'] },
  { id: 'tg', name: 'Telegram', on: 1, can: ['take requests from your phone and stop work', 'принимать запросы с телефона и останавливать работу', 'telefondan soʻrov olish va ishni toʻxtatish'], asks: ['here, never in Telegram, for anything sensitive', 'о важном только здесь, не в Telegram', 'muhim ishlarni faqat shu yerda, Telegramda emas'] },
  { id: 'gh', name: 'GitHub', on: 1, signin: 1, can: ['read issues and pull requests', 'читать задачи и запросы на слияние', 'vazifa va oʻzgarish soʻrovlarini oʻqish'], asks: ['before writing', 'перед любой записью', 'yozishdan oldin'] },
  { id: 'ob', name: 'Obsidian', on: 0, can: ['search and add notes', 'искать и добавлять заметки', 'qaydlarni qidirish va qoʻshish'], asks: ['before overwriting', 'перед перезаписью', 'ustidan yozishdan oldin'] },
  { id: 'fly', name: ['Flight search', 'Поиск авиабилетов', 'Aviachipta qidirish'], add: 1, can: ['compare flights', 'сравнивать рейсы', 'reyslarni solishtirish'], asks: ['never books', 'сам не бронирует', 'oʻzi band qilmaydi'] },
  { id: 'ha', name: 'Home Assistant', add: 1, can: ['control lights and devices', 'управлять светом и устройствами', 'chiroq va qurilmalarni boshqarish'], asks: ['before unlocking doors', 'перед открытием дверей', 'eshik ochishdan oldin'] },
  { id: 'pr', name: ['3D printing', '3D-печать', '3D chop etish'], add: 1, can: ['follow a print', 'следить за печатью', 'chop etishni kuzatish'], asks: ['before starting one', 'перед запуском', 'boshlashdan oldin'] },
];
// Spoken in the compact assistant with computer use on.
const SAY_DO = ['Fix the venue total, it should be 4,200', 'Исправь сумму за площадку, должно быть 4 200', 'Joy summasini toʻgʻrila, 4 200 boʻlishi kerak'];
const SAY = { me: ['When is the rehearsal?', 'Когда репетиция?', 'Repetitsiya qachon?'], j: ['On Thursday at 16:00, in the usual room. Dilnoza will be there.', 'В четверг в 16:00, в обычной комнате. Дильноза придёт.', 'Payshanba kuni 16:00 da, odatdagi xonada. Dilnoza ham keladi.'] };
const QUICK = { q: ['How much is left in this budget?', 'Сколько осталось в этом бюджете?', 'Bu byudjetda qancha qoldi?'], a: (n) => [`${n} of 9,000 is left. The venue is the largest cost.`, `Осталось ${n} из 9 000. Больше всего уходит на площадку.`, `9 000 dan ${n} qoldi. Eng katta xarajat: joy.`] };

const ROWS = [
  [['Venue', 'Площадка', 'Joy'], 4000, 4200], [['Catering', 'Питание', 'Ovqat'], 2100, 2100], [['Print', 'Печать', 'Chop etish'], 650, 650], [['Equipment', 'Оборудование', 'Jihozlar'], 900, 900],
];
const STEPS = [
  { at: 'sheet', text: ['Looking at Budget', 'Смотрю на «Бюджет»', '«Byudjet»ga qarayapman'] },
  { at: 'c0', text: ['Selecting the venue amount', 'Выделяю сумму за площадку', 'Joy summasini tanlayapman'] },
  { at: 'pop', pop: 1, text: ['A window got in the way, closing it', 'Помешало окно, закрываю его', 'Oyna xalaqit berdi, yopyapman'] },
  { at: 'c0', type: 1, text: ['Typing 4,200', 'Ввожу 4 200', '4 200 kirityapman'] },
  { at: 'total', text: ['Checking the total', 'Проверяю итог', 'Jami summani tekshiryapman'] },
];
const STEER = { say: ['Also highlight the total', 'Ещё выдели итог', 'Jamini ham ajratib koʻrsat'], step: { at: 'total', bold: 1, text: ['Highlighting the total', 'Выделяю итог', 'Jamini ajratyapman'] } };
const GUIDE = {
  text: ['The chart button is here. I haven’t pressed anything.', 'Кнопка диаграммы здесь. Я ничего не нажимал.', 'Diagramma tugmasi shu yerda. Men hech narsani bosmadim.'],
  tip: ['Press here, then choose Bars', 'Нажмите сюда, затем «Столбцы»', 'Shu yerni bosing, soʻng «Ustunlar»'], act: ['Fix the venue total instead', 'Лучше исправь сумму', 'Yaxshisi summani toʻgʻrila'],
};
const MINI_IDEAS = ['do', 'show', 'ask'];
const TRY = {
  do: ['Fix the venue total: 4,200', 'Исправь сумму за площадку: 4 200', 'Joy summasini toʻgʻrila: 4 200'],
  show: ['Show me how to add a chart', 'Покажи, как добавить диаграмму', 'Diagramma qoʻshishni koʻrsat'],
  ask: ['How much is left?', 'Сколько осталось?', 'Qancha qoldi?'],
};
